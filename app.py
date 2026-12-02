import base64
import hashlib
import hmac
import io
import json
import os
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional

import httpx
import numpy as np
import pandas as pd
import uvicorn
from fastapi import Body, Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, ConfigDict, Field

import config
from counterfactuals import generate_constraint_aware_counterfactuals
from db import (
    apply_review_override,
    fetch_audit_history,
    fetch_review_queue,
    get_history_pg,
    init_db,
    log_decision_pg,
    record_audit_and_queue,
    verify_log_pg,
)
from debate_agents import run_adversarial_debate
from governance_engine import (
    run_regulatory_simulation,
    run_self_correcting_fairness_and_drift,
)
from nl_policy import compile_natural_language_policy, evaluate_compiled_policy
from pipeline import engine
from receipts import generate_decision_receipt, verify_decision_receipt
from security import constant_time_equal, safe_text

MCP_SERVER_URL = config.MCP_URL
MCP_TOKEN = config.secret("UW_MCP_TOKEN")
ARTIFACT_SECRET = config.secret("UW_ARTIFACT_KEY")
JWT_SECRET = ARTIFACT_SECRET.encode("utf-8")
OLLAMA_URL = config.OLLAMA_URL
OLLAMA_MODEL = os.environ.get("UW_OLLAMA_MODEL", "qwen3:8b")

MAX_BATCH_CSV_BYTES = 50 * 1024 * 1024

_TEST_DF_CACHE: Optional[pd.DataFrame] = None
_TEST_DF_MTIME: float = 0.0
_TRAIN_DF_CACHE: Optional[pd.DataFrame] = None

USERS = {
    "officer": {
        "password": os.environ.get("UW_OFFICER_PASS", "officer123"),
        "role": "LOAN_OFFICER",
        "full_name": "Aarav Mehta (Loan Officer)",
    },
    "underwriter": {
        "password": os.environ.get("UW_UNDERWRITER_PASS", "underwriter123"),
        "role": "SENIOR_UNDERWRITER",
        "full_name": "Priya Nair (Senior Underwriter)",
    },
    "admin": {
        "password": os.environ.get("UW_ADMIN_PASS", "admin123"),
        "role": "RISK_ADMIN",
        "full_name": "Vikram Rao (Risk Admin)",
    },
}

ROLE_PERMISSIONS = {
    "LOAN_OFFICER": {"underwrite", "lookup", "batch", "view_history"},
    "SENIOR_UNDERWRITER": {
        "underwrite",
        "lookup",
        "batch",
        "view_history",
        "override_review",
        "manage_policies",
    },
    "RISK_ADMIN": {
        "underwrite",
        "lookup",
        "batch",
        "view_history",
        "override_review",
        "manage_policies",
        "fairness_audit",
        "retrain",
    },
}


class LoginRequest(BaseModel):
    username: str
    password: str


class OverrideRequest(BaseModel):
    override_decision: str = Field(..., pattern="^(APPROVED|DECLINED|CONDITIONAL_APPROVAL)$")
    reviewer_notes: str = Field(..., min_length=3, max_length=500)


class ReceiptVerifyRequest(BaseModel):
    receipt: Dict[str, Any]
    expected_ledger_hash: Optional[str] = None


class DebateRequest(BaseModel):
    applicant_id: str = Field("100001")
    consent_given: bool = Field(True)
    applicant_data: Dict[str, Any] = Field(default_factory=dict)
    enable_llm: bool = Field(True)


class CompilePolicyRequest(BaseModel):
    policy_text: str = Field(..., min_length=5, max_length=1000)
    policy_name: str = Field("Custom Underwriting Rule", max_length=120)


class EvaluatePolicyRequest(BaseModel):
    compiled_rule: Dict[str, Any]
    context: Dict[str, Any] = Field(default_factory=dict)


class CounterfactualRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    applicant_data: Optional[Dict[str, Any]] = None
    target_score: float = Field(default=60.0, ge=0.0, le=100.0)
    max_foir: float = Field(default=0.55, gt=0.0, le=2.0)


class RegulatorySimRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    applicant_data: Optional[Dict[str, Any]] = None
    rate_shock_bps: int = Field(default=200, ge=0, le=2000)
    max_stressed_foir: float = Field(default=0.60, gt=0.0, le=2.0)


class SelfCorrectFairnessRequest(BaseModel):
    sample_rows: int = Field(default=5000, ge=100, le=50000)
    base_threshold: float = Field(default=60.0, ge=0.0, le=100.0)
    target_di_ratio: float = Field(default=0.80, gt=0.0, le=2.0)


class FullApplicantSchema(BaseModel):
    model_config = ConfigDict(extra="allow")

    applicant_id: str = Field("100001")
    consent_given: bool = Field(True)

    AMT_INCOME_TOTAL: Optional[float] = Field(default=None, ge=0)
    AMT_CREDIT: Optional[float] = Field(default=None, ge=0)
    AMT_ANNUITY: Optional[float] = Field(default=None, ge=0)
    AMT_GOODS_PRICE: Optional[float] = Field(default=None, ge=0)
    REGION_POPULATION_RELATIVE: Optional[float] = Field(default=None, ge=0)
    DAYS_EMPLOYED: Optional[float] = None
    DAYS_REGISTRATION: Optional[float] = None
    DAYS_ID_PUBLISH: Optional[float] = None
    DAYS_BIRTH: Optional[float] = None
    CNT_CHILDREN: Optional[float] = Field(default=None, ge=0)
    CNT_FAM_MEMBERS: Optional[float] = Field(default=None, ge=0)
    HOUR_APPR_PROCESS_START: Optional[float] = Field(default=None, ge=0, le=23)
    FLAG_OWN_CAR: Optional[str] = None
    FLAG_OWN_REALTY: Optional[str] = None
    NAME_INCOME_TYPE: Optional[str] = None
    NAME_EDUCATION_TYPE: Optional[str] = None
    NAME_FAMILY_STATUS: Optional[str] = None
    NAME_HOUSING_TYPE: Optional[str] = None
    OCCUPATION_TYPE: Optional[str] = None
    WEEKDAY_APPR_PROCESS_START: Optional[str] = None
    ORGANIZATION_TYPE: Optional[str] = None


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_jwt(username: str, role: str, full_name: str, ttl_seconds: int = 28800) -> str:
    header = _b64url_encode(
        json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")
    )
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": username,
                "role": role,
                "name": full_name,
                "iat": int(time.time()),
                "exp": int(time.time()) + ttl_seconds,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64url_encode(hmac.new(JWT_SECRET, signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def verify_jwt(token: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Malformed authentication token.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(hmac.new(JWT_SECRET, signing_input, hashlib.sha256).digest())
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid token signature.")
    try:
        claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        exp = int(claims["exp"])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token payload.")
    if exp < int(time.time()):
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    return claims


def require_permission(permission: str):
    def dependency(authorization: Optional[str] = Header(None)) -> dict:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing Bearer authentication token.")
        token = authorization[len("Bearer ") :].strip()
        claims = verify_jwt(token)
        role = claims.get("role", "")
        if permission not in ROLE_PERMISSIONS.get(role, set()):
            raise HTTPException(
                status_code=403,
                detail=f"Role '{role}' is not authorized for action '{permission}'.",
            )
        return claims

    return dependency


def get_cached_test_df(max_rows: Optional[int] = None) -> pd.DataFrame:
    global _TEST_DF_CACHE, _TEST_DF_MTIME

    if not os.path.exists(config.HOME_CREDIT_TEST_PATH):
        raise FileNotFoundError("Home Credit application_test.csv not found.")

    current_mtime = os.path.getmtime(config.HOME_CREDIT_TEST_PATH)
    if _TEST_DF_CACHE is None or current_mtime != _TEST_DF_MTIME:
        _TEST_DF_CACHE = pd.read_csv(config.HOME_CREDIT_TEST_PATH)
        _TEST_DF_MTIME = current_mtime

    if max_rows is not None:
        return _TEST_DF_CACHE.head(max_rows)
    return _TEST_DF_CACHE


def _get_optional_train_df(nrows: int = 10000) -> Optional[pd.DataFrame]:
    global _TRAIN_DF_CACHE
    train_path = getattr(config, "HOME_CREDIT_TRAIN_PATH", "")
    if _TRAIN_DF_CACHE is None and train_path and os.path.exists(train_path):
        try:
            _TRAIN_DF_CACHE = pd.read_csv(train_path, nrows=nrows)
        except Exception:
            _TRAIN_DF_CACHE = None
    return _TRAIN_DF_CACHE


def _mcp_headers() -> dict:
    return {"Authorization": f"Bearer {MCP_TOKEN}"}


async def call_mcp_tool(tool_name: str, arguments: dict, timeout: float = 8.0):
    async with httpx.AsyncClient(headers=_mcp_headers(), timeout=timeout) as http_client:
        async with streamable_http_client(MCP_SERVER_URL, http_client=http_client) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await session.call_tool(tool_name, arguments=arguments)


def extract_mcp_result(result):
    if hasattr(result, "structured_content") and result.structured_content is not None:
        return result.structured_content

    if hasattr(result, "content"):
        output = []
        for item in result.content:
            if hasattr(item, "text"):
                try:
                    output.append(json.loads(item.text))
                except Exception:
                    output.append(item.text)
            else:
                output.append(str(item))
        return output[0] if len(output) == 1 else output

    return str(result)


def _get_latest_ledger_hash() -> str:
    try:
        status = verify_log_pg()
        if isinstance(status, dict):
            for key in ("latest_hash", "head_hash", "last_hash", "chain_head"):
                if status.get(key):
                    return str(status[key])
    except Exception:
        pass

    try:
        history = fetch_audit_history(1)
        if history and isinstance(history, list):
            latest = history[0]
            for key in ("entry_hash", "block_hash", "hash", "timestamp"):
                if latest.get(key):
                    return str(latest[key])
    except Exception:
        pass

    return hashlib.sha256(str(time.time_ns()).encode("utf-8")).hexdigest()


def _score_row_for_counterfactuals(row: Dict[str, Any]) -> Dict[str, Any]:
    eval_out = engine.evaluate_single(row, True)
    risk_res = eval_out.get("risk_res", {})
    fraud_res = eval_out.get("fraud_res", {})
    fraud_level = str(fraud_res.get("fraud_risk_level", "")).upper()
    is_anomaly = bool(
        fraud_res.get("is_anomaly", False)
        or fraud_level in {"HIGH", "CRITICAL", "ANOMALY"}
    )
    return {
        "credit_risk_score": float(risk_res.get("credit_risk_score", 0.0)),
        "is_anomaly": is_anomaly,
        "decision": eval_out.get("decision_res", {}).get("decision"),
    }


def _score_df_for_fairness(df: pd.DataFrame) -> np.ndarray:
    batch_res = engine.evaluate_batch_df(df)
    return np.array([float(r.get("credit_risk_score", 0.0)) for r in batch_res], dtype=float)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    engine.ensure_loaded(True)
    if os.path.exists(config.HOME_CREDIT_TEST_PATH):
        get_cached_test_df()
    print("PostgreSQL Ledger, Autonomous Agents & RBAC Security Initialized.")
    yield


allowed_origins_env = os.environ.get(
    "UW_CORS_ORIGINS",
    "http://localhost:5000,http://127.0.0.1:5000,http://localhost:8000,http://127.0.0.1:8000",
)
allowed_origins = [origin.strip() for origin in allowed_origins_env.split(",") if origin.strip()]

app = FastAPI(title="Enterprise Agentic Underwriting Workstation", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.post("/api/v1/auth/login")
def login(creds: LoginRequest):
    user = USERS.get(creds.username.strip().lower())
    if not user or not constant_time_equal(creds.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    token = create_jwt(creds.username.strip().lower(), user["role"], user["full_name"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": creds.username.strip().lower(),
        "role": user["role"],
        "full_name": user["full_name"],
        "permissions": sorted(list(ROLE_PERMISSIONS[user["role"]])),
    }


@app.get("/api/v1/auth/me")
def whoami(claims: dict = Depends(require_permission("view_history"))):
    role = claims["role"]
    return {
        "username": claims["sub"],
        "role": role,
        "full_name": claims["name"],
        "permissions": sorted(list(ROLE_PERMISSIONS.get(role, set()))),
    }


@app.get("/api/v1/mcp-status")
async def mcp_status(claims: dict = Depends(require_permission("lookup"))):
    try:
        async with httpx.AsyncClient(headers=_mcp_headers(), timeout=8.0) as http_client:
            async with streamable_http_client(MCP_SERVER_URL, http_client=http_client) as (
                read_stream,
                write_stream,
                _,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools_result = await session.list_tools()
                    return {
                        "mcp_connected": True,
                        "mcp_server": MCP_SERVER_URL,
                        "tools": [t.name for t in tools_result.tools],
                    }
    except Exception as e:
        return {"mcp_connected": False, "mcp_server": MCP_SERVER_URL, "error": str(e)}


@app.get("/api/v1/mcp-applicant/{applicant_id}")
async def mcp_applicant(applicant_id: str, claims: dict = Depends(require_permission("lookup"))):
    try:
        result = await call_mcp_tool("get_applicant_data", {"applicant_id": applicant_id})
        extracted = extract_mcp_result(result)
        return {"mcp_connected": True, "applicant_id": applicant_id, "result": extracted}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"MCP lookup failed: {str(e)}")


@app.post("/api/v1/underwrite", status_code=200)
async def underwrite(
    applicant: FullApplicantSchema,
    claims: dict = Depends(require_permission("underwrite")),
):
    c_res = engine.consent_agent.verify_consent(applicant.consent_given, applicant.applicant_id)
    if not c_res["verified"]:
        raise HTTPException(status_code=403, detail=c_res["message"])

    raw_dict = applicant.model_dump(exclude_none=True)
    has_supplied_features = any(
        k in raw_dict
        for k in (
            "AMT_INCOME_TOTAL",
            "AMT_CREDIT",
            "AMT_ANNUITY",
            "AMT_GOODS_PRICE",
            "DAYS_EMPLOYED",
            "NAME_INCOME_TYPE",
            "NAME_EDUCATION_TYPE",
        )
    )

    mcp_extracted = None
    mcp_status_flag = "SKIPPED_SUPPLIED" if has_supplied_features else "PENDING"

    if not has_supplied_features:
        try:
            mcp_result = await call_mcp_tool(
                "get_applicant_data", {"applicant_id": applicant.applicant_id}, timeout=4.0
            )
            mcp_extracted = extract_mcp_result(mcp_result)
            mcp_status_flag = "SUCCESS"
        except Exception as e:
            mcp_status_flag = "FAILED"
            print("MCP lookup warning:", e)

    if (
        isinstance(mcp_extracted, dict)
        and mcp_extracted.get("success")
        and isinstance(mcp_extracted.get("applicant"), dict)
    ):
        merged = mcp_extracted["applicant"].copy()
        merged.update(raw_dict)
        raw_dict = merged

    engine.ensure_loaded()
    out = engine.evaluate_single(raw_dict, applicant.consent_given)
    decision_res = out["decision_res"]
    risk_res = out["risk_res"]
    fraud_res = out["fraud_res"]
    alt_res = out["alt_res"]
    shap_drivers = out["shap_drivers"]
    letter = out["letter"]
    review_res = out["review_res"]

    log_decision_pg(
        {
            "applicant_id": applicant.applicant_id,
            "decision": decision_res["decision"],
            "credit_risk_score": risk_res["credit_risk_score"],
            "risk_tier": risk_res["risk_tier"],
            "fraud_risk_level": fraud_res["fraud_risk_level"],
            "self_check_passed": review_res["self_check_passed"],
        }
    )

    enqueue = decision_res["decision"] in {"FLAGGED_FOR_MANUAL_REVIEW", "CONDITIONAL_APPROVAL"}
    audit_entry = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "applicant_id": applicant.applicant_id,
        "submitted_by": claims["sub"],
        "decision": decision_res["decision"],
        "decision_reason": decision_res["reason"],
        "credit_risk_score": risk_res["credit_risk_score"],
        "risk_tier": risk_res["risk_tier"],
        "default_probability": risk_res["default_probability"],
        "fraud_risk_level": fraud_res["fraud_risk_level"],
        "top_shap_drivers": shap_drivers[:4],
        "self_check": review_res,
        "override_by": None,
        "override_notes": None,
        "override_timestamp": None,
    }
    record_audit_and_queue(audit_entry, enqueue_review=enqueue)

    receipt = generate_decision_receipt(
        applicant_id=applicant.applicant_id,
        decision=decision_res["decision"],
        credit_risk_score=float(risk_res["credit_risk_score"]),
        risk_tier=str(risk_res["risk_tier"]),
        top_reasons=shap_drivers[:3] if isinstance(shap_drivers, list) else [],
        consent_verified=bool(c_res["verified"]),
        ledger_hash=_get_latest_ledger_hash(),
        secret_key=ARTIFACT_SECRET,
    )

    return {
        "applicant_id": applicant.applicant_id,
        "mcp": {"server": MCP_SERVER_URL, "status": mcp_status_flag, "result": mcp_extracted},
        "decision": decision_res["decision"],
        "decision_reason": decision_res["reason"],
        "credit_risk_score": risk_res["credit_risk_score"],
        "risk_tier": risk_res["risk_tier"],
        "default_probability": risk_res["default_probability"],
        "alt_data_metrics": alt_res,
        "fraud_assessment": fraud_res,
        "top_shap_drivers": shap_drivers[:4],
        "explanation_letter": letter,
        "self_check": review_res,
        "decision_receipt": receipt,
    }


@app.post("/api/v1/debate")
def api_adversarial_debate(
    req: DebateRequest,
    claims: dict = Depends(require_permission("underwrite")),
):
    c_res = engine.consent_agent.verify_consent(req.consent_given, req.applicant_id)
    if not c_res["verified"]:
        raise HTTPException(status_code=403, detail=c_res["message"])

    engine.ensure_loaded()
    payload = dict(req.applicant_data or {})
    payload.setdefault("applicant_id", req.applicant_id)

    out = engine.evaluate_single(payload, req.consent_given)
    decision_res = out.get("decision_res", {})
    risk_res = out.get("risk_res", {})
    fraud_res = out.get("fraud_res", {})
    shap_drivers = out.get("shap_drivers", [])

    debate = run_adversarial_debate(
        applicant_id=req.applicant_id,
        decision=str(decision_res.get("decision", "UNKNOWN")),
        credit_risk_score=float(risk_res.get("credit_risk_score", 0.0)),
        default_probability=float(risk_res.get("default_probability", 0.0)),
        fraud_risk_level=str(fraud_res.get("fraud_risk_level", "UNKNOWN")),
        top_shap_drivers=shap_drivers[:4] if isinstance(shap_drivers, list) else [],
        ollama_url=OLLAMA_URL,
        model=OLLAMA_MODEL,
        enable_llm=req.enable_llm,
    )

    audit_entry = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "applicant_id": req.applicant_id,
        "submitted_by": claims["sub"],
        "decision": decision_res.get("decision", "UNKNOWN"),
        "decision_reason": f"Adversarial Debate ({debate.get('mode')}): {debate.get('synthesizer', {}).get('reconciliation_summary', '')}",
        "credit_risk_score": risk_res.get("credit_risk_score", 0.0),
        "risk_tier": risk_res.get("risk_tier", "UNKNOWN"),
        "default_probability": risk_res.get("default_probability", 0.0),
        "fraud_risk_level": fraud_res.get("fraud_risk_level", "UNKNOWN"),
        "top_shap_drivers": shap_drivers[:4] if isinstance(shap_drivers, list) else [],
        "self_check": {"debate_mode": debate.get("mode")},
        "override_by": None,
        "override_notes": None,
        "override_timestamp": None,
    }
    record_audit_and_queue(audit_entry, enqueue_review=False)

    return {
        "applicant_id": req.applicant_id,
        "deterministic_decision": decision_res.get("decision"),
        "credit_risk_score": risk_res.get("credit_risk_score"),
        "debate": debate,
    }


@app.post("/api/v1/policies/compile")
def api_compile_policy(
    req: CompilePolicyRequest,
    claims: dict = Depends(require_permission("manage_policies")),
):
    try:
        return compile_natural_language_policy(
            req.policy_text,
            ollama_url=OLLAMA_URL,
            model=OLLAMA_MODEL,
            policy_name=req.policy_name,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to compile policy via Ollama ({OLLAMA_MODEL}): {exc}",
        )


@app.post("/api/v1/policies/evaluate")
def api_evaluate_policy(
    req: EvaluatePolicyRequest,
    claims: dict = Depends(require_permission("underwrite")),
):
    return evaluate_compiled_policy(req.compiled_rule, req.context)


@app.post("/api/v1/receipt/verify")
def api_verify_receipt(payload: ReceiptVerifyRequest = Body(...)):
    return verify_decision_receipt(
        receipt=payload.receipt,
        secret_key=ARTIFACT_SECRET,
        expected_ledger_hash=payload.expected_ledger_hash,
    )


@app.post("/api/v1/counterfactuals")
def api_counterfactuals(
    req: CounterfactualRequest = Body(...),
    claims: dict = Depends(require_permission("underwrite")),
):
    engine.ensure_loaded()
    raw = req.model_dump(exclude={"applicant_data", "target_score", "max_foir"}, exclude_none=True)
    if isinstance(req.applicant_data, dict):
        merged = dict(req.applicant_data)
        merged.update(raw)
        applicant_row = merged
    else:
        applicant_row = raw

    return generate_constraint_aware_counterfactuals(
        applicant_row=applicant_row,
        score_fn=_score_row_for_counterfactuals,
        target_score=req.target_score,
        max_foir=req.max_foir,
    )


@app.post("/api/v1/regulatory-sim")
def api_regulatory_sim(
    req: RegulatorySimRequest = Body(...),
    claims: dict = Depends(require_permission("underwrite")),
):
    raw = req.model_dump(
        exclude={"applicant_data", "rate_shock_bps", "max_stressed_foir"}, exclude_none=True
    )
    if isinstance(req.applicant_data, dict):
        payload = dict(req.applicant_data)
        payload.update(raw)
    else:
        payload = raw

    consent_given = bool(payload.get("consent_given", True))
    c_res = engine.consent_agent.verify_consent(consent_given, str(payload.get("applicant_id", "UNKNOWN")))
    if not c_res["verified"]:
        raise HTTPException(status_code=403, detail=c_res["message"])

    engine.ensure_loaded()
    eval_out = engine.evaluate_single(payload, consent_given)
    decision_res = eval_out.get("decision_res", {})
    risk_res = eval_out.get("risk_res", {})
    shap_drivers = eval_out.get("shap_drivers") or []

    receipt = generate_decision_receipt(
        applicant_id=str(payload.get("applicant_id", "UNKNOWN")),
        decision=str(decision_res.get("decision", "UNKNOWN")),
        credit_risk_score=float(risk_res.get("credit_risk_score", 0.0)),
        risk_tier=str(risk_res.get("risk_tier", "UNKNOWN")),
        top_reasons=shap_drivers[:3] if isinstance(shap_drivers, list) else [],
        consent_verified=bool(c_res["verified"]),
        ledger_hash=_get_latest_ledger_hash(),
        secret_key=ARTIFACT_SECRET,
    )

    sim_result = run_regulatory_simulation(
        applicant_data=payload,
        evaluation_output=eval_out,
        rate_shock_bps=req.rate_shock_bps,
        max_stressed_foir=req.max_stressed_foir,
        has_verifiable_receipt=bool(receipt and receipt.get("signature")),
    )
    sim_result["decision_receipt"] = receipt
    return sim_result


@app.get("/api/v1/review-queue")
def get_review_queue(claims: dict = Depends(require_permission("view_history"))):
    items = fetch_review_queue()
    return {"count": len(items), "items": items}


@app.post("/api/v1/review-queue/{applicant_id}/override")
def override_application(
    applicant_id: str,
    body: OverrideRequest,
    claims: dict = Depends(require_permission("override_review")),
):
    clean_notes = safe_text(body.reviewer_notes, 500)
    updated = apply_review_override(
        applicant_id=applicant_id,
        override_decision=body.override_decision,
        reviewer_username=claims["sub"],
        clean_notes=clean_notes,
        override_timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
    )
    if not updated:
        raise HTTPException(
            status_code=404, detail=f"Applicant '{applicant_id}' is not in the manual review queue."
        )
    return {"success": True, "updated_record": updated}


@app.post("/api/v1/underwrite/batch")
async def batch_underwrite(
    file: UploadFile = File(...),
    claims: dict = Depends(require_permission("batch")),
):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a valid .csv file.")

    content = await file.read()
    if len(content) > MAX_BATCH_CSV_BYTES:
        raise HTTPException(status_code=413, detail="Batch CSV exceeds 50 MB limit.")

    try:
        df = pd.read_csv(io.BytesIO(content))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse CSV: {exc}")

    if df.empty:
        raise HTTPException(status_code=400, detail="Uploaded CSV is empty.")

    engine.ensure_loaded()
    results = engine.evaluate_batch_df(df)
    summary = {
        "total_processed": len(results),
        "approved": sum(1 for r in results if r["decision"] == "APPROVED"),
        "conditional": sum(1 for r in results if r["decision"] == "CONDITIONAL_APPROVAL"),
        "manual_review": sum(1 for r in results if r["decision"] == "FLAGGED_FOR_MANUAL_REVIEW"),
        "declined": sum(1 for r in results if r["decision"] == "DECLINED"),
    }

    return {"summary": summary, "results": results}


@app.get("/api/v1/audit-history")
def get_all_audit_history(claims: dict = Depends(require_permission("view_history"))):
    return {"items": fetch_audit_history(100)}


@app.get("/api/v1/decision-history/{applicant_id}")
def decision_history(applicant_id: str, claims: dict = Depends(require_permission("view_history"))):
    return {"applicant_id": applicant_id, "history": get_history_pg(applicant_id)}


@app.get("/api/v1/ledger-verify")
def ledger_verify(claims: dict = Depends(require_permission("view_history"))):
    return verify_log_pg()


@app.get("/api/v1/fairness-audit")
def audit_fairness(
    max_rows: int = Query(default=5000, ge=100, le=50000),
    claims: dict = Depends(require_permission("fairness_audit")),
):
    try:
        df = get_cached_test_df(max_rows=max_rows)
    except FileNotFoundError:
        raise HTTPException(
            status_code=404, detail="Home Credit application_test.csv not found."
        )
    engine.ensure_loaded()
    return engine.fairness_agent.audit_home_credit(df)


@app.post("/api/v1/admin/self-correct-fairness")
def api_self_correct_fairness(
    req: SelfCorrectFairnessRequest = Body(default=SelfCorrectFairnessRequest()),
    claims: dict = Depends(require_permission("fairness_audit")),
):
    try:
        test_df = get_cached_test_df(max_rows=req.sample_rows)
    except FileNotFoundError:
        raise HTTPException(
            status_code=404, detail="Home Credit application_test.csv not found."
        )
    engine.ensure_loaded()
    scores = _score_df_for_fairness(test_df)
    train_df = _get_optional_train_df()
    return run_self_correcting_fairness_and_drift(
        test_df=test_df,
        scores=scores,
        train_df=train_df,
        base_threshold=req.base_threshold,
        target_di_ratio=req.target_di_ratio,
    )


@app.post("/api/v1/admin/retrain")
def trigger_retrain(claims: dict = Depends(require_permission("retrain"))):
    train_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "train_model.py")
    if not os.path.exists(train_script):
        raise HTTPException(status_code=404, detail="train_model.py not found.")

    proc = subprocess.run(
        [sys.executable, train_script],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0:
        raise HTTPException(status_code=500, detail=f"Retraining failed: {proc.stderr[-800:]}")

    engine.ensure_loaded(True)
    return {
        "success": True,
        "triggered_by": claims["sub"],
        "output": proc.stdout[-1500:],
    }


if __name__ == "__main__":
    uvicorn.run("app:app", host=config.API_HOST, port=config.API_PORT, reload=False)