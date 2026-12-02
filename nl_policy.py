import json
from typing import Any, Dict, List, Literal, Optional, Union
import httpx
from pydantic import BaseModel, Field


ALLOWED_FIELDS = {
    "foir",
    "credit_risk_score",
    "default_probability",
    "years_employed",
    "recent_delinquencies",
    "amt_credit",
    "amt_income_total",
}

ALLOWED_OPS = {">", ">=", "<", "<=", "==", "!="}


class LeafCondition(BaseModel):
    field: str
    op: Literal[">", ">=", "<", "<=", "==", "!="]
    value: Union[float, int, str, bool]


class ConditionGroup(BaseModel):
    logic: Literal["ALL", "ANY"]
    conditions: List[LeafCondition] = Field(default_factory=list, max_length=6)


class CompiledPolicyRule(BaseModel):
    policy_name: str
    action: Literal["REJECT", "FLAG_FOR_MANUAL_REVIEW", "CONDITIONAL_APPROVAL", "APPROVE"]
    when_all: List[LeafCondition] = Field(default_factory=list, max_length=6)
    unless_any: List[LeafCondition] = Field(default_factory=list, max_length=6)
    plain_summary: str


def _compare(left: Any, op: str, right: Any) -> bool:
    if left is None or op not in ALLOWED_OPS:
        return False
    try:
        if isinstance(right, (int, float)) and not isinstance(right, bool):
            l_val = float(left)
            r_val = float(right)
        else:
            l_val, r_val = left, right

        if op == ">":
            return l_val > r_val
        if op == ">=":
            return l_val >= r_val
        if op == "<":
            return l_val < r_val
        if op == "<=":
            return l_val <= r_val
        if op == "==":
            return l_val == r_val
        if op == "!=":
            return l_val != r_val
    except (TypeError, ValueError):
        return False
    return False


def compile_natural_language_policy(
    policy_text: str,
    *,
    ollama_url: str,
    model: str = "qwen3:8b",
    policy_name: str = "Custom Underwriting Rule",
) -> Dict[str, Any]:
    """Parse plain-English policy text into a validated, non-executable-eval rule JSON."""
    endpoint = f"{ollama_url.rstrip('/')}/api/chat"
    system_prompt = (
        "Convert the underwriter's English rule into the required JSON schema. "
        f"Allowed fields ONLY: {sorted(ALLOWED_FIELDS)}. "
        f"Allowed operators ONLY: {sorted(ALLOWED_OPS)}. "
        "Note: if FOIR is written as '55%', represent numeric threshold as 0.55 when foir is a ratio (0.0 to 1.0). "
        "Put trigger conditions in 'when_all' and exception/override clauses in 'unless_any'."
    )
    body = {
        "model": model,
        "stream": False,
        "format": CompiledPolicyRule.model_json_schema(),
        "options": {"temperature": 0.0},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Policy name: {policy_name}\nRule: {policy_text}"},
        ],
    }

    with httpx.Client(timeout=12.0) as client:
        resp = client.post(endpoint, json=body)
        resp.raise_for_status()
        content = (resp.json().get("message") or {}).get("content", "")
        parsed = CompiledPolicyRule.model_validate_json(content)

    # Sanitize to whitelisted fields only
    clean_when = [c.model_dump() for c in parsed.when_all if c.field in ALLOWED_FIELDS]
    clean_unless = [c.model_dump() for c in parsed.unless_any if c.field in ALLOWED_FIELDS]

    compiled_rule = {
        "policy_name": parsed.policy_name or policy_name,
        "action": parsed.action,
        "when_all": clean_when,
        "unless_any": clean_unless,
        "plain_summary": parsed.plain_summary,
    }
    return {
        "original_text": policy_text,
        "compiled_rule": compiled_rule,
        "side_by_side": {
            "english": policy_text,
            "structured_rule": compiled_rule,
        },
    }


def evaluate_compiled_policy(compiled_rule: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """Safely evaluate a compiled policy dictionary against applicant/model context."""
    when_all = compiled_rule.get("when_all") or []
    unless_any = compiled_rule.get("unless_any") or []
    action = str(compiled_rule.get("action", "FLAG_FOR_MANUAL_REVIEW"))

    triggers_matched = bool(when_all) and all(
        _compare(context.get(cond.get("field")), str(cond.get("op")), cond.get("value"))
        for cond in when_all
    )
    exception_matched = any(
        _compare(context.get(cond.get("field")), str(cond.get("op")), cond.get("value"))
        for cond in unless_any
    )

    triggered = triggers_matched and not exception_matched
    return {
        "triggered": triggered,
        "triggers_matched": triggers_matched,
        "exception_matched": exception_matched,
        "suggested_action": action if triggered else None,
        "policy_name": compiled_rule.get("policy_name", "Custom Policy"),
    }