from typing import Any, Dict, List

import numpy as np
import pandas as pd


class RiskPredictionAgent:
    def __init__(self, model: Any, feature_names: List[str]):
        self.model = model
        self.feature_names = list(feature_names)

    def _prepare_model_df(self, input_df: pd.DataFrame) -> pd.DataFrame:
        missing_columns = [
            column for column in self.feature_names
            if column not in input_df.columns
        ]
        if missing_columns:
            raise ValueError(
                "Missing prediction features: "
                + ", ".join(missing_columns)
            )

        df_ordered = input_df[self.feature_names].copy()
        if "DAYS_EMPLOYED" in df_ordered.columns:
            days_emp = pd.to_numeric(df_ordered["DAYS_EMPLOYED"], errors="coerce")
            df_ordered["DAYS_EMPLOYED"] = days_emp.where(days_emp != 365243, np.nan)

        return df_ordered.replace([np.inf, -np.inf], np.nan)

    def predict_risk(self, input_df: pd.DataFrame) -> Dict[str, Any]:
        df_ordered = self._prepare_model_df(input_df)
        probability = float(self.model.predict_proba(df_ordered)[0, 1])
        if not np.isfinite(probability):
            probability = 0.5
        probability = float(np.clip(probability, 0.0, 1.0))

        risk_score = round((1.0 - probability) * 100.0, 1)

        risk_tier = (
            "TIER_1_EXCELLENT" if risk_score >= 75.0 else
            "TIER_2_GOOD" if risk_score >= 60.0 else
            "TIER_3_MODERATE" if risk_score >= 45.0 else
            "TIER_4_HIGH_RISK"
        )

        return {
            "default_probability": round(probability, 4),
            "credit_risk_score": risk_score,
            "risk_tier": risk_tier,
        }