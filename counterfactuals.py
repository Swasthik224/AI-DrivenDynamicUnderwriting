from copy import deepcopy
from typing import Any, Callable, Dict, List


IMMUTABLE_FEATURES = {
    "CODE_GENDER",
    "DAYS_BIRTH",
    "DAYS_EMPLOYED",
    "NAME_EDUCATION_TYPE",
    "NAME_FAMILY_STATUS",
    "FLAG_OWN_CAR",
}


def generate_constraint_aware_counterfactuals(
    applicant_row: Dict[str, Any],
    score_fn: Callable[[Dict[str, Any]], Dict[str, Any]],
    *,
    target_score: float = 60.0,
    max_foir: float = 0.55,
    min_credit_ratio: float = 0.50,
    max_candidates: int = 3,
) -> Dict[str, Any]:
    """
    Find minimal, actionable adjustments to mutable loan parameters that reach
    target_score without violating FOIR limits or triggering anomaly detection.
    """
    baseline = score_fn(applicant_row)
    base_score = float(baseline.get("credit_risk_score", 0.0))

    if base_score >= target_score and not baseline.get("is_anomaly", False):
        return {
            "status": "ALREADY_ELIGIBLE",
            "current_score": round(base_score, 1),
            "target_score": target_score,
            "recourse_options": [],
        }

    orig_credit = float(applicant_row.get("AMT_CREDIT") or 0.0)
    orig_annuity = float(applicant_row.get("AMT_ANNUITY") or 0.0)
    orig_goods = float(applicant_row.get("AMT_GOODS_PRICE") or orig_credit)
    income = float(applicant_row.get("AMT_INCOME_TOTAL") or 0.0)

    if orig_credit <= 0:
        return {
            "status": "INSUFFICIENT_MUTABLE_DATA",
            "current_score": round(base_score, 1),
            "target_score": target_score,
            "recourse_options": [],
        }

    valid_options: List[Dict[str, Any]] = []

    # Step down requested loan size & proportional EMI from 95% down to min_credit_ratio
    for step in range(1, int((1.0 - min_credit_ratio) / 0.05) + 1):
        factor = round(1.0 - step * 0.05, 2)
        candidate = deepcopy(applicant_row)

        new_credit = round(orig_credit * factor, 2)
        new_annuity = round(orig_annuity * factor, 2) if orig_annuity > 0 else 0.0
        new_goods = round(min(orig_goods, new_credit), 2) if orig_goods > 0 else new_credit

        candidate["AMT_CREDIT"] = new_credit
        if orig_annuity > 0:
            candidate["AMT_ANNUITY"] = new_annuity
        if orig_goods > 0:
            candidate["AMT_GOODS_PRICE"] = new_goods

        # Business & regulatory constraint: annual EMI / annual income <= max_foir
        if income > 0 and new_annuity > 0:
            projected_foir = (new_annuity * 12.0) / income
            if projected_foir > max_foir:
                continue
        else:
            projected_foir = None

        eval_result = score_fn(candidate)
        cand_score = float(eval_result.get("credit_risk_score", 0.0))
        cand_anomaly = bool(eval_result.get("is_anomaly", False))

        if cand_score >= target_score and not cand_anomaly:
            changes = [
                {
                    "feature": "AMT_CREDIT",
                    "from": orig_credit,
                    "to": new_credit,
                    "delta": round(new_credit - orig_credit, 2),
                }
            ]
            if orig_annuity > 0:
                changes.append(
                    {
                        "feature": "AMT_ANNUITY",
                        "from": orig_annuity,
                        "to": new_annuity,
                        "delta": round(new_annuity - orig_annuity, 2),
                    }
                )

            valid_options.append(
                {
                    "option_rank": len(valid_options) + 1,
                    "credit_reduction_pct": round((1.0 - factor) * 100, 1),
                    "projected_score": round(cand_score, 1),
                    "score_gain": round(cand_score - base_score, 1),
                    "projected_foir": round(projected_foir, 3) if projected_foir is not None else None,
                    "anomaly_clean": True,
                    "changes": changes,
                    "summary": (
                        f"Reduce requested credit from {orig_credit:,.0f} to {new_credit:,.0f} "
                        f"(-{round((1.0 - factor) * 100)}%) to lift score from "
                        f"{base_score:.1f} to {cand_score:.1f}."
                    ),
                }
            )

            if len(valid_options) >= max_candidates:
                break

    return {
        "status": "RECOURSE_FOUND" if valid_options else "NO_FEASIBLE_RECOURSE_WITHIN_CONSTRAINTS",
        "current_score": round(base_score, 1),
        "target_score": target_score,
        "constraints_applied": {
            "immutable_features_locked": sorted(IMMUTABLE_FEATURES),
            "max_foir": max_foir,
            "min_credit_retention_pct": round(min_credit_ratio * 100, 1),
            "anomaly_guard_enabled": True,
        },
        "recourse_options": valid_options,
    }