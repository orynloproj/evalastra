import json
from typing import Any

import httpx

from app.evaluators.types import EvalContext, EvalOutcome

JUDGE_VERSION = "1.0.0"
REQUIRED_FIELDS = ("score", "passed", "reason", "evidence")


def parse_judge_payload(data: Any, *, key: str, model: str, rubric_version: str) -> EvalOutcome:
    if not isinstance(data, dict):
        raise ValueError("Judge response must be an object")
    for field in REQUIRED_FIELDS:
        if field not in data:
            raise ValueError(f"Judge response missing {field}")
    try:
        score = float(data["score"])
    except (TypeError, ValueError) as exc:
        raise ValueError("Judge score must be numeric") from exc
    if score < 0 or score > 1:
        raise ValueError("Judge score must be between 0 and 1")
    if not isinstance(data["passed"], bool):
        raise ValueError("Judge passed must be boolean")
    if not isinstance(data["reason"], str) or not data["reason"].strip():
        raise ValueError("Judge reason must be a non-empty string")
    if not isinstance(data["evidence"], dict):
        raise ValueError("Judge evidence must be an object")
    return EvalOutcome(
        evaluator_key=key,
        version=JUDGE_VERSION,
        status="passed" if data["passed"] else "failed",
        score=score,
        passed=data["passed"],
        reason=data["reason"].strip(),
        evidence=data["evidence"],
        judge_model=model,
        rubric_version=rubric_version,
    )


def unscored(key: str, reason: str) -> EvalOutcome:
    return EvalOutcome(
        evaluator_key=key,
        version=JUDGE_VERSION,
        status="unscored",
        score=None,
        passed=None,
        reason=reason,
        evidence={"configured": False},
    )


def _rubric(key: str, config: dict[str, Any]) -> str:
    custom = config.get("rubric")
    if isinstance(custom, str) and custom.strip():
        return custom.strip()
    if key == "llm_completeness":
        return "Score whether the answer covers every required part of the expected response."
    return "Score whether the actual answer is semantically correct relative to the expected answer."


async def llm_judge(
    ctx: EvalContext,
    config: dict[str, Any],
    *,
    key: str,
    api_key: str | None,
    base_url: str,
    model: str,
) -> EvalOutcome:
    rubric_version = str(config.get("rubric_version") or "v1")
    if not api_key:
        return unscored(key, "No LLM provider is configured")
    threshold = float(config.get("threshold", 0.7))
    rubric = _rubric(key, config)
    system = (
        "You are an evaluation judge. Return only a JSON object with keys "
        "score (0 to 1), passed (boolean), reason (string), and evidence (object)."
    )
    user = json.dumps(
        {
            "question": ctx.question,
            "expected_response": ctx.expected,
            "actual_response": ctx.actual,
            "history": ctx.history,
            "rubric": rubric,
            "threshold": threshold,
            "rubric_version": rubric_version,
        }
    )
    last_error = "Judge response invalid"
    url = base_url.rstrip("/") + "/chat/completions"
    for _ in range(3):
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "temperature": 0,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                    },
                )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            outcome = parse_judge_payload(
                parsed, key=key, model=model, rubric_version=rubric_version
            )
            if outcome.score is not None and outcome.passed is not None:
                outcome.passed = outcome.score >= threshold and outcome.passed
                outcome.status = "passed" if outcome.passed else "failed"
            return outcome
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
    return EvalOutcome(
        evaluator_key=key,
        version=JUDGE_VERSION,
        status="error",
        score=None,
        passed=None,
        reason=f"Judge failed after retries: {last_error}",
        judge_model=model,
        rubric_version=rubric_version,
    )
