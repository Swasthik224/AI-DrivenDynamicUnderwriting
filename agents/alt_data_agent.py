from typing import Any, Dict, Optional


class AltDataAgent:
    @staticmethod
    def _optional_float(raw_data: Dict[str, Any], key: str) -> Optional[float]:
        if key not in raw_data or raw_data[key] is None:
            return None
        try:
            val = float(raw_data[key])
            return val if val == val and abs(val) != float("inf") else None
        except (TypeError, ValueError):
            return None

    def process_signals(self, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        upi_vol = self._optional_float(raw_data, "upi_monthly_tx_volume")
        bnpl_rate = self._optional_float(raw_data, "bnpl_repayment_rate")
        telecom_reg = self._optional_float(raw_data, "telecom_recharge_regularity")
        gig_stab = self._optional_float(raw_data, "gig_income_stability_index")
        utility_punct = self._optional_float(raw_data, "utility_pay_punctuality")
        footprint_cons = self._optional_float(raw_data, "digital_footprint_consistency")

        available_signals = [
            v for v in (upi_vol, bnpl_rate, telecom_reg, gig_stab, utility_punct, footprint_cons)
            if v is not None
        ]
        if not available_signals:
            return {
                "status": "NO_ALT_SIGNALS_PROVIDED",
                "alt_composite_score": None,
                "financial_footprint_index": None,
                "digital_reliability_index": None,
            }

        upi_health = min((upi_vol or 0.0) / 50.0, 1.0) * 25.0
        bnpl_health = max(0.0, min(bnpl_rate or 0.0, 1.0)) * 25.0
        telecom_health = max(0.0, min(telecom_reg or 0.0, 1.0)) * 25.0
        gig_health = max(0.0, min(gig_stab or 0.0, 1.0)) * 25.0

        alt_composite_score = round(upi_health + bnpl_health + telecom_health + gig_health, 1)

        ffi = None
        if bnpl_rate is not None or utility_punct is not None:
            ffi = round(((bnpl_rate if bnpl_rate is not None else 0.0) + (utility_punct if utility_punct is not None else 0.0)) / 2.0, 2)

        dri = None
        if telecom_reg is not None or footprint_cons is not None:
            dri = round(((telecom_reg if telecom_reg is not None else 0.0) + (footprint_cons if footprint_cons is not None else 0.0)) / 2.0, 2)

        return {
            "status": "COMPUTED",
            "alt_composite_score": alt_composite_score,
            "financial_footprint_index": ffi,
            "digital_reliability_index": dri,
        }