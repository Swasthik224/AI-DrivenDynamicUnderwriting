import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any, Dict, List


def _canonical_json(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _mask_applicant_id(applicant_id: str, salt: str) -> str:
    digest = hashlib.sha256(f"{salt}:{applicant_id}".encode("utf-8")).hexdigest()[:16]
    return f"DP-{digest.upper()}"


def generate_decision_receipt(
    *,
    applicant_id: str,
    decision: str,
    credit_risk_score: float,
    risk_tier: str,
    top_reasons: List[Dict[str, Any]],
    consent_verified: bool,
    ledger_hash: str,
    secret_key: str,
) -> Dict[str, Any]:
    """Generate a tamper-evident, privacy-preserving applicant decision receipt."""
    issued_at = datetime.now(timezone.utc).isoformat()
    masked_id = _mask_applicant_id(str(applicant_id), secret_key)

    reason_summary = [
        {
            "feature": str(r.get("feature", "")),
            "impact": round(float(r.get("impact", 0.0)), 4),
            "direction": "increases_risk" if float(r.get("impact", 0.0)) > 0 else "supports_approval",
        }
        for r in (top_reasons or [])[:3]
    ]

    core_payload: Dict[str, Any] = {
        "schema_version": "1.0",
        "receipt_id": f"RCPT-{hashlib.sha256(f'{masked_id}:{issued_at}:{ledger_hash}'.encode()).hexdigest()[:12].upper()}",
        "issued_at": issued_at,
        "data_principal_ref": masked_id,
        "decision": str(decision),
        "credit_risk_score": round(float(credit_risk_score), 1),
        "risk_tier": str(risk_tier),
        "consent_verified": bool(consent_verified),
        "ledger_block_hash": str(ledger_hash),
        "top_reasons": reason_summary,
    }

    signature = hmac.new(
        secret_key.encode("utf-8"),
        _canonical_json(core_payload),
        hashlib.sha256,
    ).hexdigest()

    return {
        **core_payload,
        "signature_alg": "HMAC-SHA256",
        "signature": signature,
    }


def verify_decision_receipt(
    receipt: Dict[str, Any],
    secret_key: str,
    expected_ledger_hash: str | None = None,
) -> Dict[str, Any]:
    """Verify receipt HMAC signature and optional ledger hash match."""
    provided_sig = str(receipt.get("signature", ""))
    alg = str(receipt.get("signature_alg", ""))

    if alg != "HMAC-SHA256" or not provided_sig:
        return {"valid": False, "reason": "Missing or unsupported signature algorithm."}

    core_payload = {k: v for k, v in receipt.items() if k not in {"signature", "signature_alg"}}
    expected_sig = hmac.new(
        secret_key.encode("utf-8"),
        _canonical_json(core_payload),
        hashlib.sha256,
    ).hexdigest()

    sig_valid = hmac.compare_digest(provided_sig, expected_sig)
    if not sig_valid:
        return {"valid": False, "reason": "Cryptographic signature mismatch (receipt altered)."}

    if expected_ledger_hash and str(receipt.get("ledger_block_hash")) != str(expected_ledger_hash):
        return {"valid": False, "reason": "Ledger block hash does not match audit trail."}

    return {
        "valid": True,
        "receipt_id": receipt.get("receipt_id"),
        "decision": receipt.get("decision"),
        "credit_risk_score": receipt.get("credit_risk_score"),
        "issued_at": receipt.get("issued_at"),
    }