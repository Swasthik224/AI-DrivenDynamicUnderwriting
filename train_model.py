import os
import json
import joblib
import numpy as np
import pandas as pd
import shap

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    roc_auc_score,
    precision_recall_curve,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from xgboost import XGBClassifier

import config
from security import write_signature



BASE_NUMERIC = [
    "AMT_INCOME_TOTAL",
    "AMT_CREDIT",
    "AMT_ANNUITY",
    "AMT_GOODS_PRICE",
    "REGION_POPULATION_RELATIVE",
    "DAYS_EMPLOYED",
    "DAYS_REGISTRATION",
    "DAYS_ID_PUBLISH",
    "CNT_CHILDREN",
    "CNT_FAM_MEMBERS",
    "HOUR_APPR_PROCESS_START",
]

ENGINEERED_NUMERIC = [
    "CREDIT_INCOME_RATIO",
    "ANNUITY_INCOME_RATIO",
    "GOODS_CREDIT_RATIO",
    "EMPLOYED_YEARS",
    "INCOME_PER_FAMILY",
]

NUMERIC_COLUMNS = BASE_NUMERIC + ENGINEERED_NUMERIC

CATEGORICAL_COLUMNS = [
    "FLAG_OWN_CAR",
    "FLAG_OWN_REALTY",
    "NAME_INCOME_TYPE",
    "NAME_EDUCATION_TYPE",
    "NAME_HOUSING_TYPE",
    "WEEKDAY_APPR_PROCESS_START",
]

FEATURE_COLUMNS = NUMERIC_COLUMNS + CATEGORICAL_COLUMNS

ANOMALY_COLUMNS = [
    "AMT_INCOME_TOTAL",
    "AMT_CREDIT",
    "AMT_ANNUITY",
    "AMT_GOODS_PRICE",
    "DAYS_EMPLOYED",
    "DAYS_REGISTRATION",
    "CREDIT_INCOME_RATIO",
    "ANNUITY_INCOME_RATIO",
]


def _to_dense(matrix) -> np.ndarray:
    return matrix.toarray() if hasattr(matrix, "toarray") else np.asarray(matrix)


def add_engineered_features(df: pd.DataFrame) -> pd.DataFrame:

    df = df.copy()
    income = df["AMT_INCOME_TOTAL"].replace(0, np.nan)

    df["CREDIT_INCOME_RATIO"] = df["AMT_CREDIT"] / income
    df["ANNUITY_INCOME_RATIO"] = df["AMT_ANNUITY"] / income
    df["GOODS_CREDIT_RATIO"] = df["AMT_GOODS_PRICE"] / df["AMT_CREDIT"].replace(0, np.nan)
    df["EMPLOYED_YEARS"] = (-df["DAYS_EMPLOYED"] / 365.25).clip(lower=0)
    df["INCOME_PER_FAMILY"] = income / df["CNT_FAM_MEMBERS"].replace(0, np.nan)

    return df


def find_best_threshold(y_true, y_prob, beta: float = 1.0) -> float:

    precision, recall, thresholds = precision_recall_curve(y_true, y_prob)

    if len(thresholds) == 0:
        return 0.45

    fbeta = (1 + beta**2) * (precision[:-1] * recall[:-1]) / (
        beta**2 * precision[:-1] + recall[:-1] + 1e-12
    )
    best_idx = int(np.nanargmax(fbeta))
    return float(thresholds[best_idx])


def train_and_save():
    config.secret("UW_ARTIFACT_KEY")

    dataset_path = config.HOME_CREDIT_TRAIN_PATH
    if not os.path.isfile(dataset_path):
        raise FileNotFoundError(f"Home Credit training file not found: {dataset_path}")

    print("Loading Home Credit training dataset...")
    df = pd.read_csv(dataset_path)

    required = BASE_NUMERIC + CATEGORICAL_COLUMNS + ["TARGET"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError("Missing columns: " + ", ".join(missing))
    if "SK_ID_CURR" not in df.columns:
        raise ValueError("SK_ID_CURR column is missing.")

    df = df.copy()
    df["TARGET"] = pd.to_numeric(df["TARGET"], errors="coerce")
    df = df.dropna(subset=["TARGET"])

    if not df["TARGET"].isin([0, 1]).all():
        raise ValueError("TARGET must contain only 0 and 1.")

    # Home Credit sentinel for unemployed
    df["DAYS_EMPLOYED"] = pd.to_numeric(df["DAYS_EMPLOYED"], errors="coerce")
    df.loc[df["DAYS_EMPLOYED"] == 365243, "DAYS_EMPLOYED"] = np.nan

    for col in BASE_NUMERIC:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    for col in CATEGORICAL_COLUMNS:
        df[col] = df[col].astype(object).where(df[col].notna(), np.nan)

    df = add_engineered_features(df)
    df[FEATURE_COLUMNS] = df[FEATURE_COLUMNS].replace([np.inf, -np.inf], np.nan)

    X = df[FEATURE_COLUMNS].copy()
    y = df["TARGET"].astype(int)

    class_counts = y.value_counts()
    if len(class_counts) != 2 or class_counts.min() < 2:
        raise ValueError("Need both classes with at least 2 samples for stratified split.")

    print("\nDataset distribution:")
    print(y.value_counts().sort_index())

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42, stratify=y
    )

    numeric_transformer = Pipeline(
        steps=[("imputer", SimpleImputer(strategy="median"))]
    )
    categorical_transformer = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="Unknown")),
            ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=True)),
        ]
    )
    preprocessor = ColumnTransformer(
        transformers=[
            ("numeric", numeric_transformer, NUMERIC_COLUMNS),
            ("categorical", categorical_transformer, CATEGORICAL_COLUMNS),
        ],
        remainder="drop",
    )

    print("\nPreprocessing training features...")
    X_train_t = preprocessor.fit_transform(X_train)
    X_test_t = preprocessor.transform(X_test)

    neg = int((y_train == 0).sum())
    pos = int((y_train == 1).sum())
    scale_pos_weight = neg / max(pos, 1)

    print("Training XGBoost model (with early stopping)...")
    xgb_model = XGBClassifier(
        n_estimators=500,
        max_depth=5,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        scale_pos_weight=scale_pos_weight,
        random_state=42,
        eval_metric="aucpr",
        objective="binary:logistic",
        tree_method="hist",
        n_jobs=-1,
        early_stopping_rounds=40,
    )

    xgb_model.fit(
        X_train_t,
        y_train,
        eval_set=[(X_test_t, y_test)],
        verbose=False,
    )

    y_prob = xgb_model.predict_proba(X_test_t)[:, 1]

    best_threshold = find_best_threshold(y_test, y_prob, beta=1.0)
    y_pred = (y_prob >= best_threshold).astype(int)

    roc = roc_auc_score(y_test, y_prob)
    pr = average_precision_score(y_test, y_prob)

    print("\nModel Evaluation")
    print("-" * 50)
    print(f"ROC-AUC : {roc:.4f}")
    print(f"PR-AUC  : {pr:.4f}")
    print(f"Best threshold (F1) : {best_threshold:.4f}")
    print("\nClassification Report:")
    print(
        classification_report(
            y_test,
            y_pred,
            labels=[0, 1],
            target_names=["Non-Default", "Default"],
            zero_division=0,
        )
    )

    print("Training Isolation Forest...")
    anomaly_imputer = SimpleImputer(strategy="median")
    X_anom_train = anomaly_imputer.fit_transform(X_train[ANOMALY_COLUMNS])

    iso = IsolationForest(
        n_estimators=150,
        contamination=0.05,
        random_state=42,
        n_jobs=-1,
    )
    iso.fit(X_anom_train)

    isolation_pipeline = Pipeline(
        steps=[
            ("imputer", anomaly_imputer),
            ("isolation_forest", iso),
        ]
    )

    print("Creating SHAP explainer...")
    transformed_names = preprocessor.get_feature_names_out().tolist()
    background = _to_dense(X_train_t[: min(400, X_train_t.shape[0])])
    explainer = shap.TreeExplainer(xgb_model, data=background)

    metrics = {
        "roc_auc": round(float(roc), 4),
        "pr_auc": round(float(pr), 4),
        "decision_threshold": round(float(best_threshold), 4),
        "n_train": int(len(X_train)),
        "n_test": int(len(X_test)),
        "n_features_raw": len(FEATURE_COLUMNS),
        "n_features_transformed": len(transformed_names),
        "best_iteration": int(getattr(xgb_model, "best_iteration", xgb_model.n_estimators)),
    }

    artifacts = {
        "model": Pipeline(
            steps=[
                ("preprocessor", preprocessor),
                ("classifier", xgb_model),
            ]
        ),
        "isolation_forest": isolation_pipeline,
        "explainer": explainer,
        "feature_names": FEATURE_COLUMNS,
        "anomaly_columns": ANOMALY_COLUMNS,
        "transformed_feature_names": transformed_names,
        "dataset_name": "Home Credit Default Risk",
        "target_column": "TARGET",
        "decision_threshold": best_threshold,
        "metrics": metrics,
    }

    artifact_dir = os.path.dirname(os.path.abspath(config.ARTIFACT_PATH))
    os.makedirs(artifact_dir, exist_ok=True)
    tmp_path = config.ARTIFACT_PATH + ".tmp"

    try:
        joblib.dump(artifacts, tmp_path)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, config.ARTIFACT_PATH)
        try:
            os.chmod(config.ARTIFACT_PATH, 0o600)
        except OSError:
            pass
        write_signature(config.ARTIFACT_PATH)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    metrics_path = config.ARTIFACT_PATH + ".metrics.json"
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    print("\nTraining completed successfully.")
    print(f"Total records     : {len(df)}")
    print(f"Train / Test      : {len(X_train)} / {len(X_test)}")
    print(f"Defaults          : {int(y.sum())}")
    print(f"Artifacts signed  : {config.ARTIFACT_PATH}")
    print(f"Metrics written   : {metrics_path}")


if __name__ == "__main__":
    train_and_save()