import json
from typing import Any, Dict, List, Optional
import httpx
from pydantic import BaseModel, Field


class AdvocateArgument(BaseModel):
    stance: str
    headline: str
    key_points: List[str] = Field(default_factory=list, max_length=4)
    cited_metrics: List[str] = Field(default_factory=list, max_length=4)


class DebateSynthesis(BaseModel):
    recommended_stance: str
    confidence_level: str = Field(pattern="^(LOW|MEDIUM|HIGH)$")
    winning_factors: List[str] = Field(default_factory=list, max_length=4)
    unresolved_tensions: List[str] = Field(default_factory=list, max_length=4)
    reconciliation_summary: str


def _call_ollama_json(
    ollama_url: str,
    model: str,
    system_prompt: str,
    user_payload: Dict[str, Any],
    schema_cls: type[BaseModel],
    timeout: float = 12.0,
) -> Optional[Dict[str, Any]]:
    endpoint = f"{ollama_url.rstrip('/')}/api/chat"
    body = {
        "model": model,
        "stream": False,
        "format": schema_cls.model_json_schema(),
        "options": {"temperature": 0.0},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=True)},
        ],
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(endpoint, json=body)
            resp.raise_for_status()
            data = resp.json()
            raw_content = (data.get("message") or {}).get("content", "")
            parsed = schema_cls.model_validate_json(raw_content)
            return parsed.model_dump()
    except Exception:
        return None


def _deterministic_fallback_debate(fact_pack: Dict[str, Any]) -> Dict[str, Any]:
    score = float(fact_pack.get("credit_risk_score", 0.0))
    prob = float(fact_pack.get("default_probability", 0.0))
    fraud_level = str(fact_pack.get("fraud_risk_level", "UNKNOWN"))
    decision = str(fact_pack.get("decision", "UNKNOWN"))
    drivers = fact_pack.get("top_shap_drivers") or []

    pos_drivers = [
        f"{d.get('feature')} (impact {float(d.get('impact', 0.0)):.4f})"
        for d in drivers
        if float(d.get("impact", 0.0)) <= 0
    ][:3]
    neg_drivers = [
        f"{d.get('feature')} (impact {float(d.get('impact', 0.0)):.4f})"
        for d in drivers
        if float(d.get("impact", 0.0)) > 0
    ][:3]

    approval_arg = {
        "stance": "APPROVAL_ADVOCATE",
        "headline": f"Baseline credit risk score is {score:.1f} with fraud risk at {fraud_level}.",
        "key_points": pos_drivers or ["Standard feature profile evaluated without missing core consent."],
        "cited_metrics": [f"credit_risk_score={score:.1f}", f"fraud_risk_level={fraud_level}"],
    }
    risk_arg = {
        "stance": "RISK_ADVOCATE",
        "headline": f"Estimated default probability is {prob:.1%} under deterministic risk model.",
        "key_points": neg_drivers or ["Monitor repayment capacity and borderline risk indicators."],
        "cited_metrics": [f"default_probability={prob:.1%}", f"decision={decision}"],
    }
    synthesis = {
        "recommended_stance": decision,
        "confidence_level": "HIGH" if score >= 70 or score < 40 else "MEDIUM",
        "winning_factors": pos_drivers[:2] if score >= 60 else neg_drivers[:2],
        "unresolved_tensions": [] if decision in {"APPROVED", "DECLINED"} else [f"Outcome is {decision}; review conditions/flags."],
        "reconciliation_summary": (
            f"Deterministic scoring produced {decision} (score {score:.1f}, default prob {prob:.1%}, fraud {fraud_level})."
        ),
    }
    return {
        "mode": "deterministic_fallback",
        "approval_advocate": approval_arg,
        "risk_advocate": risk_arg,
        "synthesizer": synthesis,
    }


def run_adversarial_debate(
    *,
    applicant_id: str,
    decision: str,
    credit_risk_score: float,
    default_probability: float,
    fraud_risk_level: str,
    top_shap_drivers: List[Dict[str, Any]],
    ollama_url: str,
    model: str = "qwen3:8b",
    enable_llm: bool = True,
) -> Dict[str, Any]:
    fact_pack = {
        "applicant_id": str(applicant_id),
        "decision": str(decision),
        "credit_risk_score": round(float(credit_risk_score), 1),
        "default_probability": round(float(default_probability), 4),
        "fraud_risk_level": str(fraud_risk_level),
        "top_shap_drivers": (top_shap_drivers or [])[:4],
    }

    if not enable_llm:
        return _deterministic_fallback_debate(fact_pack)

    common_rules = (
        "You are analyzing a credit underwriting fact pack. "
        "Use ONLY numbers and features explicitly present in the provided JSON. "
        "Never invent scores, probabilities, or external facts."
    )

    app_arg = _call_ollama_json(
        ollama_url,
        model,
        f"{common_rules} Argue the strongest case for approving or supporting the applicant.",
        fact_pack,
        AdvocateArgument,
    )
    risk_arg = _call_ollama_json(
        ollama_url,
        model,
        f"{common_rules} Argue the strongest risk and fraud/default concerns against approval.",
        fact_pack,
        AdvocateArgument,
    )

    if not app_arg or not risk_arg:
        return _deterministic_fallback_debate(fact_pack)

    synth_input = {
        "fact_pack": fact_pack,
        "approval_advocate": app_arg,
        "risk_advocate": risk_arg,
    }
    synth_out = _call_ollama_json(
        ollama_url,
        model,
        f"{common_rules} Synthesize both arguments objectively alongside the deterministic metrics.",
        synth_input,
        DebateSynthesis,
    )

    if not synth_out:
        return _deterministic_fallback_debate(fact_pack)

    return {
        "mode": "ollama_structured",
        "model": model,
        "approval_advocate": app_arg,
        "risk_advocate": risk_arg,
        "synthesizer": synth_out,
    }