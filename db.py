import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import config

DATABASE_URL = config.DATABASE_URL

GENESIS_HASH = "0" * 64
LEDGER_LOCK_ID = 94827101

FIELDS = [
    "timestamp",
    "applicant_id",
    "decision",
    "credit_risk_score",
    "risk_tier",
    "fraud_risk_level",
    "self_check_passed",
    "previous_hash",
    "record_hash",
]


def get_conn():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS decision_ledger (
                    id BIGSERIAL PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    applicant_id VARCHAR(100) NOT NULL,
                    decision VARCHAR(64) NOT NULL,
                    credit_risk_score TEXT NOT NULL,
                    risk_tier TEXT NOT NULL,
                    fraud_risk_level TEXT NOT NULL,
                    self_check_passed TEXT NOT NULL,
                    previous_hash CHAR(64) NOT NULL,
                    record_hash CHAR(64) NOT NULL UNIQUE
                );
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_decision_ledger_applicant
                ON decision_ledger (applicant_id, id);
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS review_queue (
                    applicant_id VARCHAR(100) PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    submitted_by VARCHAR(100) NOT NULL,
                    decision VARCHAR(64) NOT NULL,
                    decision_reason TEXT NOT NULL,
                    credit_risk_score DOUBLE PRECISION NOT NULL,
                    risk_tier VARCHAR(64) NOT NULL,
                    default_probability DOUBLE PRECISION NOT NULL,
                    fraud_risk_level VARCHAR(64) NOT NULL,
                    top_shap_drivers JSONB NOT NULL DEFAULT '[]'::jsonb,
                    self_check JSONB NOT NULL DEFAULT '{}'::jsonb
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS audit_events (
                    id BIGSERIAL PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    applicant_id VARCHAR(100) NOT NULL,
                    submitted_by VARCHAR(100) NOT NULL,
                    decision VARCHAR(64) NOT NULL,
                    decision_reason TEXT NOT NULL,
                    credit_risk_score DOUBLE PRECISION NOT NULL,
                    risk_tier VARCHAR(64) NOT NULL,
                    default_probability DOUBLE PRECISION NOT NULL,
                    fraud_risk_level VARCHAR(64) NOT NULL,
                    top_shap_drivers JSONB NOT NULL DEFAULT '[]'::jsonb,
                    self_check JSONB NOT NULL DEFAULT '{}'::jsonb,
                    override_by VARCHAR(100),
                    override_notes TEXT,
                    override_timestamp TEXT
                );
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_audit_events_id_desc
                ON audit_events (id DESC);
            """)
        conn.commit()


def normalize_record(record: dict) -> dict:
    return {
        key: "" if record.get(key) is None else str(record.get(key))
        for key in FIELDS
        if key != "record_hash"
    }


def calculate_hash(record: dict) -> str:
    payload = normalize_record(record)
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def validate_record(record: dict):
    if not isinstance(record, dict):
        raise ValueError("Decision record must be a dictionary.")

    applicant_id = record.get("applicant_id")
    if not isinstance(applicant_id, str):
        raise ValueError("Applicant ID must be a string.")

    applicant_id = applicant_id.strip()
    if not applicant_id or len(applicant_id) > 100:
        raise ValueError("Invalid applicant ID.")

    if not all(char.isalnum() or char in "_-" for char in applicant_id):
        raise ValueError("Applicant ID contains invalid characters.")

    decision = record.get("decision")
    if not isinstance(decision, str) or not decision.strip():
        raise ValueError("Decision is required.")

    score = record.get("credit_risk_score")
    if score is not None and score != "":
        try:
            score_val = float(score)
        except (TypeError, ValueError):
            raise ValueError("Credit risk score must be numeric.")

        if not 0.0 <= score_val <= 100.0:
            raise ValueError("Credit risk score must be between 0 and 100.")


def _verify_chain_in_cursor(cur) -> dict:
    cur.execute("""
        SELECT timestamp, applicant_id, decision, credit_risk_score,
               risk_tier, fraud_risk_level, self_check_passed,
               previous_hash, record_hash
        FROM decision_ledger
        ORDER BY id ASC;
    """)
    rows = cur.fetchall()
    if not rows:
        return {
            "valid": True,
            "total_records": 0,
            "message": "Decision ledger is empty.",
        }

    previous_hash = GENESIS_HASH
    for idx, row in enumerate(rows, start=1):
        if row["previous_hash"] != previous_hash:
            return {
                "valid": False,
                "total_records": idx,
                "message": f"Hash chain mismatch at record {idx}.",
            }
        if row["record_hash"] != calculate_hash(row):
            return {
                "valid": False,
                "total_records": idx,
                "message": f"Record integrity check failed at record {idx}.",
            }
        previous_hash = row["record_hash"]

    return {
        "valid": True,
        "total_records": len(rows),
        "message": "All decision records passed integrity verification.",
    }


def log_decision_pg(record: dict) -> dict:
    validate_record(record)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s);", (LEDGER_LOCK_ID,))
            integrity = _verify_chain_in_cursor(cur)
            if not integrity["valid"]:
                raise RuntimeError(integrity["message"])

            cur.execute("SELECT record_hash FROM decision_ledger ORDER BY id DESC LIMIT 1;")
            last = cur.fetchone()
            previous_hash = last["record_hash"] if last else GENESIS_HASH

            new_record = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "applicant_id": record["applicant_id"].strip(),
                "decision": record["decision"].strip(),
                "credit_risk_score": ""
                if record.get("credit_risk_score") is None
                else str(record.get("credit_risk_score")),
                "risk_tier": "" if record.get("risk_tier") is None else str(record.get("risk_tier")),
                "fraud_risk_level": ""
                if record.get("fraud_risk_level") is None
                else str(record.get("fraud_risk_level")),
                "self_check_passed": ""
                if record.get("self_check_passed") is None
                else str(record.get("self_check_passed")),
                "previous_hash": previous_hash,
            }
            new_record["record_hash"] = calculate_hash(new_record)

            cur.execute(
                """
                INSERT INTO decision_ledger (
                    timestamp, applicant_id, decision, credit_risk_score,
                    risk_tier, fraud_risk_level, self_check_passed,
                    previous_hash, record_hash
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    new_record["timestamp"],
                    new_record["applicant_id"],
                    new_record["decision"],
                    new_record["credit_risk_score"],
                    new_record["risk_tier"],
                    new_record["fraud_risk_level"],
                    new_record["self_check_passed"],
                    new_record["previous_hash"],
                    new_record["record_hash"],
                ),
            )
        conn.commit()
    return new_record


def get_history_pg(applicant_id: str) -> List[Dict[str, Any]]:
    if not isinstance(applicant_id, str) or not applicant_id.strip():
        raise ValueError("A valid applicant ID is required.")

    with get_conn() as conn:
        with conn.cursor() as cur:
            integrity = _verify_chain_in_cursor(cur)
            if not integrity["valid"]:
                raise RuntimeError(integrity["message"])

            cur.execute(
                """
                SELECT timestamp, applicant_id, decision, credit_risk_score,
                       risk_tier, fraud_risk_level, self_check_passed,
                       previous_hash, record_hash
                FROM decision_ledger
                WHERE applicant_id = %s
                ORDER BY id ASC;
                """,
                (applicant_id.strip(),),
            )
            return list(cur.fetchall())


def verify_log_pg() -> dict:
    with get_conn() as conn:
        with conn.cursor() as cur:
            return _verify_chain_in_cursor(cur)


def record_audit_and_queue(entry: dict, enqueue_review: bool):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_events (
                    timestamp, applicant_id, submitted_by, decision, decision_reason,
                    credit_risk_score, risk_tier, default_probability, fraud_risk_level,
                    top_shap_drivers, self_check, override_by, override_notes, override_timestamp
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    entry["timestamp"],
                    entry["applicant_id"],
                    entry["submitted_by"],
                    entry["decision"],
                    entry["decision_reason"],
                    float(entry["credit_risk_score"]),
                    entry["risk_tier"],
                    float(entry["default_probability"]),
                    entry["fraud_risk_level"],
                    Jsonb(entry.get("top_shap_drivers", [])),
                    Jsonb(entry.get("self_check", {})),
                    entry.get("override_by"),
                    entry.get("override_notes"),
                    entry.get("override_timestamp"),
                ),
            )
            if enqueue_review:
                cur.execute(
                    """
                    INSERT INTO review_queue (
                        applicant_id, timestamp, submitted_by, decision, decision_reason,
                        credit_risk_score, risk_tier, default_probability, fraud_risk_level,
                        top_shap_drivers, self_check
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (applicant_id) DO UPDATE SET
                        timestamp = EXCLUDED.timestamp,
                        submitted_by = EXCLUDED.submitted_by,
                        decision = EXCLUDED.decision,
                        decision_reason = EXCLUDED.decision_reason,
                        credit_risk_score = EXCLUDED.credit_risk_score,
                        risk_tier = EXCLUDED.risk_tier,
                        default_probability = EXCLUDED.default_probability,
                        fraud_risk_level = EXCLUDED.fraud_risk_level,
                        top_shap_drivers = EXCLUDED.top_shap_drivers,
                        self_check = EXCLUDED.self_check;
                    """,
                    (
                        entry["applicant_id"],
                        entry["timestamp"],
                        entry["submitted_by"],
                        entry["decision"],
                        entry["decision_reason"],
                        float(entry["credit_risk_score"]),
                        entry["risk_tier"],
                        float(entry["default_probability"]),
                        entry["fraud_risk_level"],
                        Jsonb(entry.get("top_shap_drivers", [])),
                        Jsonb(entry.get("self_check", {})),
                    ),
                )
        conn.commit()


def fetch_review_queue() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT applicant_id, timestamp, submitted_by, decision, decision_reason,
                       credit_risk_score, risk_tier, default_probability, fraud_risk_level,
                       top_shap_drivers, self_check
                FROM review_queue
                ORDER BY timestamp DESC;
            """)
            return list(cur.fetchall())


def apply_review_override(
    applicant_id: str,
    override_decision: str,
    reviewer_username: str,
    clean_notes: str,
    override_timestamp: str,
) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM review_queue WHERE applicant_id = %s FOR UPDATE;",
                (applicant_id,),
            )
            item = cur.fetchone()
            if not item:
                conn.rollback()
                return None

            updated = dict(item)
            updated["decision"] = override_decision
            updated["decision_reason"] = (
                f"Senior Underwriter Override ({reviewer_username}): {clean_notes}"
            )
            updated["override_by"] = reviewer_username
            updated["override_notes"] = clean_notes
            updated["override_timestamp"] = override_timestamp

            cur.execute("DELETE FROM review_queue WHERE applicant_id = %s;", (applicant_id,))
            cur.execute(
                """
                INSERT INTO audit_events (
                    timestamp, applicant_id, submitted_by, decision, decision_reason,
                    credit_risk_score, risk_tier, default_probability, fraud_risk_level,
                    top_shap_drivers, self_check, override_by, override_notes, override_timestamp
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    override_timestamp,
                    updated["applicant_id"],
                    updated["submitted_by"],
                    updated["decision"],
                    updated["decision_reason"],
                    float(updated["credit_risk_score"]),
                    updated["risk_tier"],
                    float(updated["default_probability"]),
                    updated["fraud_risk_level"],
                    Jsonb(updated.get("top_shap_drivers", [])),
                    Jsonb(updated.get("self_check", {})),
                    updated["override_by"],
                    updated["override_notes"],
                    updated["override_timestamp"],
                ),
            )
        conn.commit()

    log_decision_pg({
        "applicant_id": applicant_id,
        "decision": override_decision,
        "credit_risk_score": updated["credit_risk_score"],
        "risk_tier": updated["risk_tier"],
        "fraud_risk_level": updated["fraud_risk_level"],
        "self_check_passed": True,
    })
    return updated


def fetch_audit_history(limit: int = 100) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT timestamp, applicant_id, submitted_by, decision, decision_reason,
                       credit_risk_score, risk_tier, default_probability, fraud_risk_level,
                       top_shap_drivers, self_check, override_by, override_notes, override_timestamp
                FROM audit_events
                ORDER BY id DESC
                LIMIT %s;
                """,
                (limit,),
            )
            return list(cur.fetchall())