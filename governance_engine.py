from typing import Any, Dict, Optional
import numpy as np
import pandas as pd

PROTECTED_INPUT_FEATURES = {"CODE_GENDER", "DAYS_BIRTH"}


def _compute_psi(expected: pd.Series, actual: pd.Series, bins: int = 10) -> float:
    exp_clean = pd.to_numeric(expected, errors="coerce").dropna()
    act_clean = pd.to_numeric(actual, errors="coerce").dropna()
    if len(exp_clean) < 20 or len(act_clean) < 20:
        return 0.0

    quantiles = np.linspace(0, 100, bins + 1)
    breaks = np.unique(np.percentile(exp_clean, quantiles))
    if len(breaks) < 3:
        return 0.0

    exp_counts, _ = np.histogram(exp_clean, bins=breaks)
    act_counts, _ = np.histogram(act_clean, bins=breaks)

    exp_pct = np.clip(exp_counts / max(len(exp_clean), 1), 1e-4, 1.0)
    act_pct = np.clip(act_counts / max(len(act_clean), 1), 1e-4, 1.0)
    psi = float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))
    return round(psi, 4)


def run_regulatory_simulation(
    *,
    applicant_data: Dict[str, Any],
    evaluation_output: Dict[str, Any],
    rate_shock_bps: int = 200,
    max_stressed_foir: float = 0.60,
    has_verifiable_receipt: bool = False,
) -> Dict[str, Any]:
    """
    Simulate RBI Digital Lending / Fair Practices & DPDP compliance stress scenarios
    for an evaluated credit application using live applicant, evaluation, and receipt state.
    """
    decision_res = evaluation_output.get("decision_res", {})
    risk_res = evaluation_output.get("risk_res", {})
    shap_drivers = evaluation_output.get("shap_drivers") or []
    review_res = evaluation_output.get("review_res", {})

    decision = str(decision_res.get("decision", "UNKNOWN"))
    score = float(risk_res.get("credit_risk_score", 0.0))
    consent_given = bool(applicant_data.get("consent_given", False))

    income = float(applicant_data.get("AMT_INCOME_TOTAL") or 0.0)
    credit = float(applicant_data.get("AMT_CREDIT") or 0.0)
    annuity = float(applicant_data.get("AMT_ANNUITY") or 0.0)

    # 1. DPDP Act 2023 Checks
    used_protected = sorted(
        k for k in PROTECTED_INPUT_FEATURES if k in applicant_data and applicant_data[k] is not None
    )
    dpdp_checks = {
        "explicit_consent_recorded": consent_given,
        "verifiable_receipt_generated": bool(has_verifiable_receipt),
        "protected_attributes_in_payload": used_protected,
        "data_minimization_passed": len(used_protected) == 0,
    }

    # 2. RBI Interest-Rate Shock (+rate_shock_bps EMI stress)
    shock_rate = rate_shock_bps / 10000.0
    annual_emi = annuity * 12.0
    stressed_annual_emi = annual_emi + (credit * shock_rate)
    base_foir = round(annual_emi / income, 4) if income > 0 else None
    stressed_foir = round(stressed_annual_emi / income, 4) if income > 0 else None
    foir_stress_passed = (stressed_foir is None) or (stressed_foir <= max_stressed_foir)

    # 3. RBI Fair Practices / Key Fact Statement Transparency
    adverse_reasons_present = len(shap_drivers) >= 2
    borderline_hitl_compliant = not (45.0 <= score < 60.0 and decision == "DECLINED")
    policy_self_check_ok = bool(review_res.get("self_check_passed", True))

    scenarios = [
        {
            "scenario": "DPDP_CONSENT_AND_RECEIPT",
            "regulation": "Digital Personal Data Protection (DPDP) Act 2023",
            "passed": consent_given and len(used_protected) == 0 and bool(has_verifiable_receipt),
            "detail": (
                f"Consent={consent_given}, receipt_generated={bool(has_verifiable_receipt)}, "
                f"protected_fields={used_protected}."
            ),
        },
        {
            "scenario": f"RBI_RATE_SHOCK_+{rate_shock_bps}BPS",
            "regulation": "RBI Digital Lending & Repayment Capacity Stress Test",
            "passed": foir_stress_passed,
            "detail": (
                f"Base FOIR={base_foir}, Stressed FOIR (+{rate_shock_bps} bps)={stressed_foir} "
                f"(Limit <= {max_stressed_foir})."
            ),
        },
        {
            "scenario": "RBI_KFS_REASON_CODE_TRANSPARENCY",
            "regulation": "RBI Fair Practices Code — Reasoned Adverse Action",
            "passed": adverse_reasons_present and policy_self_check_ok,
            "detail": (
                f"SHAP drivers available={len(shap_drivers)}, "
                f"policy_self_check={policy_self_check_ok}."
            ),
        },
        {
            "scenario": "BORDERLINE_HUMAN_ESCALATION_GUARD",
            "regulation": "Internal Model Risk Governance",
            "passed": borderline_hitl_compliant,
            "detail": f"Score={score:.1f} routed to {decision}.",
        },
    ]

    overall_passed = all(s["passed"] for s in scenarios)
    return {
        "overall_compliant": overall_passed,
        "summary_status": "COMPLIANT" if overall_passed else "REQUIRES_REVIEW",
        "metrics": {
            "base_foir": base_foir,
            "stressed_foir": stressed_foir,
            "rate_shock_bps": rate_shock_bps,
        },
        "dpdp_audit": dpdp_checks,
        "scenarios": scenarios,
    }


def run_self_correcting_fairness_and_drift(
    *,
    test_df: pd.DataFrame,
    scores: np.ndarray,
    train_df: Optional[pd.DataFrame] = None,
    base_threshold: float = 60.0,
    target_di_ratio: float = 0.80,
) -> Dict[str, Any]:
    """
    Detect subgroup disparate impact and feature drift (PSI), then compute
    threshold-calibrated remediation to satisfy the target disparate impact ratio.
    """
    work = test_df.copy()
    work["_score"] = np.asarray(scores, dtype=float)

    if "DAYS_BIRTH" in work.columns:
        age_years = (-pd.to_numeric(work["DAYS_BIRTH"], errors="coerce")) / 365.25
        work["_age_group"] = np.where(
            age_years < 25,
            "UNDER_25",
            np.where(age_years <= 50, "25_50", "OVER_50"),
        )
    else:
        work["_age_group"] = "UNKNOWN"

    drift_features = ["AMT_INCOME_TOTAL", "AMT_CREDIT", "AMT_ANNUITY", "DAYS_EMPLOYED"]
    psi_report: Dict[str, Any] = {}
    max_psi = 0.0
    if train_df is not None:
        for col in drift_features:
            if col in train_df.columns and col in work.columns:
                psi_val = _compute_psi(train_df[col], work[col])
                max_psi = max(max_psi, psi_val)
                psi_report[col] = {
                    "psi": psi_val,
                    "status": (
                        "SIGNIFICANT_DRIFT"
                        if psi_val >= 0.25
                        else ("MODERATE_DRIFT" if psi_val >= 0.10 else "STABLE")
                    ),
                }

    ref_group = "25_50" if (work["_age_group"] == "25_50").any() else str(work["_age_group"].iloc[0])
    ref_mask = work["_age_group"] == ref_group
    ref_rate = float((work.loc[ref_mask, "_score"] >= base_threshold).mean()) if ref_mask.any() else 0.0

    before_groups: Dict[str, Any] = {}
    calibrated_thresholds: Dict[str, float] = {}
    after_groups: Dict[str, Any] = {}

    for grp, grp_df in work.groupby("_age_group"):
        n = int(len(grp_df))
        raw_rate = float((grp_df["_score"] >= base_threshold).mean()) if n > 0 else 0.0
        raw_di = round(raw_rate / ref_rate, 4) if ref_rate > 0 else 1.0

        before_groups[str(grp)] = {
            "sample_count": n,
            "approval_rate": round(raw_rate, 4),
            "disparate_impact_ratio": raw_di,
            "passes_80_percent_rule": raw_di >= target_di_ratio,
        }

        chosen_thresh = base_threshold
        if str(grp) != ref_group and ref_rate > 0 and raw_di < target_di_ratio and n >= 30:
            desired_rate = target_di_ratio * ref_rate
            for candidate_t in np.arange(base_threshold - 0.5, 44.5, -0.5):
                cand_rate = float((grp_df["_score"] >= candidate_t).mean())
                if cand_rate >= desired_rate:
                    chosen_thresh = round(float(candidate_t), 1)
                    break
            else:
                chosen_thresh = 45.0

        calibrated_thresholds[str(grp)] = chosen_thresh
        adj_rate = float((grp_df["_score"] >= chosen_thresh).mean()) if n > 0 else 0.0
        adj_di = round(adj_rate / ref_rate, 4) if ref_rate > 0 else 1.0
        after_groups[str(grp)] = {
            "applied_threshold": chosen_thresh,
            "approval_rate": round(adj_rate, 4),
            "disparate_impact_ratio": adj_di,
            "passes_80_percent_rule": adj_di >= target_di_ratio,
        }

    remediation_needed = any(not g["passes_80_percent_rule"] for g in before_groups.values())
    post_remediation_compliant = all(g["passes_80_percent_rule"] for g in after_groups.values())

    return {
        "drift_monitoring": {
            "max_psi": round(max_psi, 4),
            "retrain_recommended": max_psi >= 0.25,
            "features": psi_report,
        },
        "fairness_remediation": {
            "reference_group": ref_group,
            "reference_approval_rate": round(ref_rate, 4),
            "base_threshold": base_threshold,
            "remediation_triggered": remediation_needed,
            "post_remediation_80_rule_passed": post_remediation_compliant,
            "calibrated_thresholds": calibrated_thresholds,
            "before": before_groups,
            "after": after_groups,
        },
    }