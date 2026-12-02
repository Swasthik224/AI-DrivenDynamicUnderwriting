import os
import threading
import numpy as np
import pandas as pd

import config
from agents import (
    AltDataAgent,
    ConsentAgent,
    DecisionAgent,
    FairnessAgent,
    FraudAgent,
    ReviewAgent,
    RiskPredictionAgent,
    XAIAgent,
)
from security import load_verified_artifacts


class UnderwritingEngine:
    def __init__(self):
        self._lock = threading.RLock()
        self._artifact_mtime = 0.0
        self.artifacts = None
        self.consent_agent = ConsentAgent()
        self.alt_agent = AltDataAgent()
        self.decision_agent = DecisionAgent()
        self.review_agent = ReviewAgent()
        self.fraud_agent = None
        self.risk_agent = None
        self.xai_agent = None
        self.fairness_agent = None

    def ensure_loaded(self, force=False):
        if not os.path.exists(config.ARTIFACT_PATH):
            raise FileNotFoundError("Model artifacts not found. Run 'python train_model.py' first.")

        current_mtime = os.path.getmtime(config.ARTIFACT_PATH)
        if not force and self.artifacts is not None and current_mtime == self._artifact_mtime:
            return

        with self._lock:
            current_mtime = os.path.getmtime(config.ARTIFACT_PATH)
            if not force and self.artifacts is not None and current_mtime == self._artifact_mtime:
                return

            artifacts = load_verified_artifacts(config.ARTIFACT_PATH)
            preprocessor = artifacts["model"].named_steps["preprocessor"]

            xai_feature_names = artifacts.get("transformed_feature_names")
            if not xai_feature_names:
                xai_feature_names = preprocessor.get_feature_names_out().tolist()

            self.fraud_agent = FraudAgent(artifacts["isolation_forest"], artifacts["anomaly_columns"])
            self.risk_agent = RiskPredictionAgent(artifacts["model"], artifacts["feature_names"])
            self.xai_agent = XAIAgent(
                explainer=artifacts["explainer"],
                feature_names=list(xai_feature_names),
                preprocessor=preprocessor,
                raw_feature_names=list(artifacts["feature_names"]),
            )
            self.fairness_agent = FairnessAgent(artifacts["model"], artifacts["feature_names"])
            self.artifacts = artifacts
            self._artifact_mtime = current_mtime

    def prepare_feature_df(self, data_dict):
        self.ensure_loaded()
        clean_dict = data_dict.copy()
        if clean_dict.get("DAYS_EMPLOYED") == 365243:
            clean_dict["DAYS_EMPLOYED"] = np.nan

        for feat in self.artifacts["feature_names"]:
            if feat not in clean_dict or clean_dict[feat] is None:
                clean_dict[feat] = np.nan

        return pd.DataFrame([clean_dict])[self.artifacts["feature_names"]]

    def evaluate_single(self, raw_dict, consent_given):
        self.ensure_loaded()
        input_df = self.prepare_feature_df(raw_dict)

        try:
            alt_res = self.alt_agent.process_signals(raw_dict)
        except Exception as alt_exc:
            alt_res = {"status": "NOT_AVAILABLE_IN_HOME_CREDIT", "note": str(alt_exc)}

        fraud_res = self.fraud_agent.evaluate_fraud_risk(input_df)
        risk_res = self.risk_agent.predict_risk(input_df)
        decision_res = self.decision_agent.render_decision(
            risk_res["credit_risk_score"], fraud_res, consent_given
        )

        shap_drivers = self.xai_agent.compute_shap_importance(input_df)
        letter = self.xai_agent.generate_explanation_letter(
            decision_res["decision"], risk_res["credit_risk_score"], shap_drivers
        )

        review_res = self.review_agent.review(decision_res, risk_res, fraud_res, shap_drivers, letter)

        if not review_res["self_check_passed"]:
            previous_decision = decision_res["decision"]
            decision_res = {
                "decision": "FLAGGED_FOR_MANUAL_REVIEW",
                "reason": "Automated policy check flagged: " + "; ".join(review_res["issues"]),
                "previous_decision": previous_decision,
            }
            letter = self.xai_agent.generate_explanation_letter(
                decision_res["decision"], risk_res["credit_risk_score"], shap_drivers
            )

        return {
            "decision_res": decision_res,
            "risk_res": risk_res,
            "fraud_res": fraud_res,
            "alt_res": alt_res,
            "shap_drivers": shap_drivers,
            "letter": letter,
            "review_res": review_res,
        }

    def evaluate_batch_df(self, df):
        self.ensure_loaded()
        work_df = df.head(500).copy()
        if "DAYS_EMPLOYED" in work_df.columns:
            work_df.loc[work_df["DAYS_EMPLOYED"] == 365243, "DAYS_EMPLOYED"] = np.nan

        for feat in self.artifacts["feature_names"]:
            if feat not in work_df.columns:
                work_df[feat] = np.nan

        X_batch = work_df[self.artifacts["feature_names"]]
        probs = self.artifacts["model"].predict_proba(X_batch)[:, 1]
        scores = np.round((1.0 - probs) * 100.0, 1)

        anomaly_scores = self.artifacts["isolation_forest"].decision_function(
            X_batch[self.artifacts["anomaly_columns"]]
        )
        is_anomalous = (
            self.artifacts["isolation_forest"].predict(X_batch[self.artifacts["anomaly_columns"]])
            == -1
        )

        id_col = (
            "SK_ID_CURR"
            if "SK_ID_CURR" in work_df.columns
            else ("applicant_id" if "applicant_id" in work_df.columns else None)
        )
        has_consent_col = "consent_given" in work_df.columns

        results = []
        for idx in range(len(work_df)):
            row = work_df.iloc[idx]
            app_id = str(row[id_col]).strip() if id_col else f"BATCH_{idx + 1}"
            score = float(scores[idx])
            prob = float(probs[idx])
            anom = bool(is_anomalous[idx])

            if has_consent_col:
                raw_c = str(row["consent_given"]).strip().lower()
                consent_ok = raw_c in {"true", "1", "yes"}
            else:
                consent_ok = True

            if not consent_ok:
                decision = "REJECTED_NON_COMPLIANT"
            elif anom:
                decision = "FLAGGED_FOR_MANUAL_REVIEW"
            elif score >= 60.0:
                decision = "APPROVED"
            elif score >= 45.0:
                decision = "CONDITIONAL_APPROVAL"
            else:
                decision = "DECLINED"

            results.append({
                "applicant_id": app_id,
                "credit_risk_score": score,
                "default_probability": round(prob, 4),
                "anomaly_score": round(float(anomaly_scores[idx]), 4),
                "is_anomalous": anom,
                "consent_verified": consent_ok,
                "decision": decision,
            })

        return results


engine = UnderwritingEngine()