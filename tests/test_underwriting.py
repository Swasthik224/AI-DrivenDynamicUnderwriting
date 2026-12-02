import sys
from pathlib import Path

ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import pytest
from fastapi.testclient import TestClient

from app import app
from db import get_conn, init_db, log_decision_pg, verify_log_pg
from pipeline import engine


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, username, password):
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_rbac_enforcement(client):
    officer_headers = _login(client, "officer", "officer123")
    res = client.get("/api/v1/fairness-audit", headers=officer_headers)
    assert res.status_code == 403

    res_override = client.post(
        "/api/v1/review-queue/100001/override",
        json={"override_decision": "APPROVED", "reviewer_notes": "Valid override note"},
        headers=officer_headers,
    )
    assert res_override.status_code == 403


def test_dpdp_consent_enforced(client):
    officer_headers = _login(client, "officer", "officer123")
    res = client.post(
        "/api/v1/underwrite",
        json={"applicant_id": "100001", "consent_given": False, "AMT_INCOME_TOTAL": 120000},
        headers=officer_headers,
    )
    assert res.status_code == 403


def test_negative_financial_bounds_rejected(client):
    officer_headers = _login(client, "officer", "officer123")
    res = client.post(
        "/api/v1/underwrite",
        json={"applicant_id": "100001", "consent_given": True, "AMT_INCOME_TOTAL": -5000},
        headers=officer_headers,
    )
    assert res.status_code == 422


def test_shap_single_and_double_transform_safety():
    engine.ensure_loaded()
    raw_df = engine.prepare_feature_df({"AMT_INCOME_TOTAL": 135000, "AMT_CREDIT": 568800})
    drivers = engine.xai_agent.compute_shap_importance(raw_df)
    assert len(drivers) > 0
    assert "feature" in drivers[0] and "shap_value" in drivers[0]


def test_postgres_hash_chain_integrity():
    init_db()
    log_decision_pg({
        "applicant_id": "TEST_PG_01",
        "decision": "APPROVED",
        "credit_risk_score": 82.5,
        "risk_tier": "LOW_RISK",
        "fraud_risk_level": "LOW",
        "self_check_passed": True,
    })
    check = verify_log_pg()
    assert check["valid"] is True
    assert check["total_records"] >= 1

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM decision_ledger WHERE applicant_id = 'TEST_PG_01';")
        conn.commit()