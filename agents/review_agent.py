"""agents/review_agent.py"""
import re
from typing import Any, Dict, List

PROTECTED_TERMS = {"gender", "age_group", "religion", "caste", "ethnicity", "sex"}


class ReviewAgent:
    @staticmethod
    def _has_protected_term(feature_name: str) -> bool:
        lower = str(feature_name).lower()
        if any(term in lower for term in PROTECTED_TERMS):
            return True
        tokens = set(re.split(r"[^a-z0-9]+", lower))
        return "age" in tokens

    def review(
        self,
        decision: Dict[str, Any],
        risk_res: Dict[str, Any],
        fraud_res: Dict[str, Any],
        shap_drivers: List[Dict[str, Any]],
        explanation_letter: str,
    ) -> Dict[str, Any]:
        issues: List[str] = []

        score = float(risk_res["credit_risk_score"])
        dec_name = decision["decision"]
        expected_tier_ok = (
            (dec_name == "APPROVED" and score >= 60.0)
            or (dec_name == "CONDITIONAL_APPROVAL" and 45.0 <= score < 60.0)
            or (dec_name == "DECLINED" and score < 45.0)
            or dec_name in ("FLAGGED_FOR_MANUAL_REVIEW", "REJECTED_NON_COMPLIANT")
        )
        if not expected_tier_ok:
            issues.append("Decision does not match the score-tier policy — possible logic drift.")

        if fraud_res.get("is_anomalous") and dec_name == "APPROVED":
            issues.append("Fraud flag present but decision is APPROVED — policy violation.")

        flagged_features = [
            d["feature"] for d in shap_drivers
            if self._has_protected_term(d.get("feature", ""))
        ]
        if flagged_features:
            issues.append(f"Protected-attribute-like feature(s) found in SHAP drivers: {flagged_features}")

        letter_lower = (explanation_letter or "").lower()
        if (
            dec_name.split("_")[0].lower() not in letter_lower
            and "declined" not in letter_lower
            and "approved" not in letter_lower
        ):
            issues.append("Explanation letter does not clearly state the decision outcome.")

        score_variants = {str(score), f"{score:.1f}", f"{score:.2f}"}
        if not any(v in (explanation_letter or "") for v in score_variants):
            issues.append("Explanation letter does not cite the numeric risk score.")

        passed = len(issues) == 0

        return {
            "self_check_passed": passed,
            "issues": issues,
            "note": "Automated pre-release review against business policy and explainability requirements.",
        }