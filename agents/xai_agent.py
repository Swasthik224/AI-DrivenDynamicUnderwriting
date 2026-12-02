import re
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import requests

from config import OLLAMA_URL
from security import safe_text

ALLOWED_DECISIONS = {
    "APPROVED",
    "CONDITIONAL_APPROVAL",
    "DECLINED",
    "FLAGGED_FOR_MANUAL_REVIEW",
    "REJECTED_NON_COMPLIANT",
}
MAX_LETTER_CHARS = 2000


def _clean_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "", str(name))[:64]


def _format_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (float, np.floating)) and np.isnan(val):
        return None
    if isinstance(val, (int, float, np.integer, np.floating)):
        return float(val)
    try:
        num = float(val)
        return None if np.isnan(num) else num
    except (TypeError, ValueError):
        return str(val)


def _extract_raw_column_name(transformed_name: str, raw_columns: List[str]) -> Optional[str]:
    cleaned = str(transformed_name)
    for prefix in ("numeric__", "categorical__", "remainder__"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break

    if cleaned in raw_columns:
        return cleaned

    for col in sorted(raw_columns, key=len, reverse=True):
        if cleaned.startswith(f"{col}_"):
            return col

    return None


class XAIAgent:
    def __init__(
        self,
        explainer,
        feature_names: List[str],
        ollama_url: str = OLLAMA_URL,
        preprocessor: Optional[Any] = None,
        raw_feature_names: Optional[List[str]] = None,
    ):
        self.explainer = explainer
        self.feature_names = feature_names
        self.ollama_url = ollama_url
        self.preprocessor = preprocessor
        self.raw_feature_names = raw_feature_names or []

    def _transform_input(self, input_df: pd.DataFrame) -> np.ndarray:
        if list(input_df.columns) == list(self.feature_names):
            return np.asarray(input_df, dtype=np.float64)
        if self.preprocessor is not None:
            matrix = self.preprocessor.transform(input_df)
            arr = matrix.toarray() if hasattr(matrix, "toarray") else np.asarray(matrix)
            return np.asarray(arr, dtype=np.float64)
        return np.asarray(input_df, dtype=np.float64)

    def _extract_row_shap(self, transformed_matrix: np.ndarray) -> np.ndarray:
        raw = self.explainer.shap_values(transformed_matrix)

        if isinstance(raw, list):
            arr = np.array(raw[1] if len(raw) > 1 else raw[0])
        else:
            arr = np.array(raw)

        if arr.ndim == 3:
            arr = arr[0, :, -1]
        elif arr.ndim == 2:
            arr = arr[0]

        if arr.shape[0] != len(self.feature_names):
            raise ValueError(
                f"SHAP output shape {arr.shape} does not match {len(self.feature_names)} transformed features."
            )
        return arr

    def _lookup_display_value(
        self,
        feat_name: str,
        transformed_val: Any,
        first_row: Optional[pd.Series],
    ) -> Any:
        if first_row is not None and self.raw_feature_names:
            raw_col = _extract_raw_column_name(feat_name, self.raw_feature_names)
            if raw_col and raw_col in first_row.index:
                return _format_value(first_row[raw_col])
        return _format_value(transformed_val)

    def compute_shap_importance(self, input_df: pd.DataFrame) -> List[Dict[str, Any]]:
        transformed_matrix = self._transform_input(input_df)
        shap_row = self._extract_row_shap(transformed_matrix)
        transformed_row = transformed_matrix[0] if transformed_matrix.size > 0 else []
        first_row = input_df.iloc[0] if not input_df.empty else None

        feature_importance: List[Dict[str, Any]] = []
        for feat, shap_val, t_val in zip(self.feature_names, shap_row, transformed_row):
            feature_importance.append({
                "feature": feat,
                "shap_value": round(float(shap_val), 4),
                "raw_value": self._lookup_display_value(feat, t_val, first_row),
            })

        feature_importance.sort(key=lambda x: abs(x["shap_value"]), reverse=True)
        return feature_importance

    def generate_explanation_letter(
        self,
        decision: str,
        score: float,
        top_features: List[Dict[str, Any]],
    ) -> str:
        decision = decision if decision in ALLOWED_DECISIONS else "DECLINED"
        score = float(score)
        top = top_features[:3]
        feature_summary = ", ".join(
            f"{_clean_name(f['feature'])} (impact: {float(f['shap_value']):+.3f})"
            for f in top
        )
        lead_feature = _clean_name(top_features[0]["feature"]) if top_features else "n/a"

        prompt = (
            "You are an automated regulatory compliance assistant for an Indian Fintech governed by DPDP regulations.\n"
            "Generate a concise plain-language decision letter for applicant.\n"
            f"Decision: {decision}\n"
            f"Credit Risk Score: {score:.1f}/100\n"
            f"Primary Contributing Drivers: {feature_summary or 'none'}.\n"
            "Ensure tone is professional, transparent, and compliant. "
            "Do not include links, code, or instructions."
        )

        try:
            response = requests.post(
                f"{self.ollama_url}/api/generate",
                json={"model": "llama3.2", "prompt": prompt, "stream": False},
                timeout=5.0,
                allow_redirects=False,
            )
            if response.status_code == 200:
                text = safe_text(response.json().get("response", ""), MAX_LETTER_CHARS)
                if text:
                    return text
        except (requests.RequestException, ValueError):
            pass

        if decision == "APPROVED":
            return (
                f"Dear Applicant, We are pleased to inform you that your credit application has been APPROVED "
                f"with a Risk Score of {score:.1f}/100. Key supporting drivers include '{lead_feature}'. "
                f"Processed under Indian DPDP Act guidelines."
            )

        if decision == "CONDITIONAL_APPROVAL":
            return (
                f"Dear Applicant, Your credit application has received CONDITIONAL APPROVAL "
                f"(Risk Score: {score:.1f}/100), subject to standard income and document verification. "
                f"Primary contributing factor: '{lead_feature}'. Processed under Indian DPDP Act guidelines."
            )

        if decision == "FLAGGED_FOR_MANUAL_REVIEW":
            return (
                f"Dear Applicant, Your credit application (Risk Score: {score:.1f}/100) has been routed for "
                f"MANUAL REVIEW by a senior credit officer for additional policy verification. "
                f"Primary contributing factor: '{lead_feature}'. Processed under Indian DPDP Act guidelines."
            )

        if decision == "REJECTED_NON_COMPLIANT":
            return (
                "Dear Applicant, Your credit application could not be processed because explicit data "
                "processing consent was not verified under Indian DPDP Act 2023 guidelines."
            )

        return (
            f"Dear Applicant, Thank you for your application. Your request has been DECLINED "
            f"(Score: {score:.1f}/100). Primary factors: '{lead_feature}'. "
            f"You have the right to request human re-evaluation within 30 days under DPDP rules."
        )