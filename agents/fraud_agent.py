from typing import Any, Dict, List

import numpy as np
import pandas as pd


class FraudAgent:
    def __init__(self, iso_forest: Any, anomaly_columns: List[str]):
        self.model = iso_forest
        self.anomaly_columns = list(anomaly_columns)

    def _prepare_anomaly_df(self, input_df: pd.DataFrame) -> pd.DataFrame:
        df = input_df.copy()

        if "DAYS_EMPLOYED" in df.columns:
            days_emp = pd.to_numeric(df["DAYS_EMPLOYED"], errors="coerce")
            df["DAYS_EMPLOYED"] = days_emp.where(days_emp != 365243, np.nan)

        for col in self.anomaly_columns:
            if col not in df.columns:
                df[col] = np.nan
            else:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        return df[self.anomaly_columns].replace([np.inf, -np.inf], np.nan)

    @staticmethod
    def _num(row: pd.Series, col: str, default: float = np.nan) -> float:
        if col not in row.index:
            return default
        val = pd.to_numeric(row[col], errors="coerce")
        return float(val) if pd.notna(val) else default

    def evaluate_fraud_risk(self, input_df: pd.DataFrame) -> Dict[str, Any]:
        if input_df is None or input_df.empty:
            return {
                "is_anomalous": False,
                "ml_anomaly_score": 0.0,
                "fraud_risk_level": "LOW",
                "triggered_flags": [],
            }

        anomaly_input = self._prepare_anomaly_df(input_df)
        pred = self.model.predict(anomaly_input)[0]
        anomaly_score = float(self.model.decision_function(anomaly_input)[0])
        if not np.isfinite(anomaly_score):
            anomaly_score = 0.0

        row = anomaly_input.iloc[0]
        flags: List[str] = []

        # Optional alternative-data heuristics if present
        dev_freq = self._num(row, "device_change_frequency", 0.0)
        ecom_ret = self._num(row, "ecommerce_return_rate", 0.0)
        footprint = self._num(row, "digital_footprint_consistency", 1.0)

        if dev_freq > 3:
            flags.append("HIGH_DEVICE_TURNOVER")
        if ecom_ret > 0.6:
            flags.append("SUSPICIOUS_ECOM_RETURN_PATTERN")
        if footprint < 0.4:
            flags.append("INCONSISTENT_IDENTITY_FOOTPRINT")

        # Home Credit numeric anomaly checks
        income = self._num(row, "AMT_INCOME_TOTAL")
        credit = self._num(row, "AMT_CREDIT")
        annuity = self._num(row, "AMT_ANNUITY")
        goods_price = self._num(row, "AMT_GOODS_PRICE")
        days_reg = self._num(row, "DAYS_REGISTRATION")

        if np.isfinite(credit) and np.isfinite(income) and income > 0 and (credit / income) > 15.0:
            flags.append("EXTREME_CREDIT_TO_INCOME")
        if np.isfinite(annuity) and np.isfinite(income) and income > 0 and (annuity / income) > 0.75:
            flags.append("EXTREME_ANNUITY_TO_INCOME")
        if np.isfinite(credit) and np.isfinite(goods_price) and goods_price > 0 and (credit / goods_price) > 1.5:
            flags.append("CREDIT_EXCEEDS_GOODS_PRICE")
        if np.isfinite(days_reg) and abs(days_reg) < 15:
            flags.append("VERY_RECENT_REGISTRATION")

        is_anomalous = bool((pred == -1) or (len(flags) >= 2))

        if len(flags) >= 2:
            fraud_risk_level = "CRITICAL"
        elif is_anomalous or len(flags) == 1:
            fraud_risk_level = "ELEVATED"
        else:
            fraud_risk_level = "LOW"

        return {
            "is_anomalous": is_anomalous,
            "ml_anomaly_score": round(anomaly_score, 4),
            "fraud_risk_level": fraud_risk_level,
            "triggered_flags": flags,
        }