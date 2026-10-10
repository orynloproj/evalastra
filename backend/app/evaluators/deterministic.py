import json
import re
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

from app.evaluators.types import EvalContext, EvalOutcome

VERSION = "1.0.0"


def _outcome(
    key: str,
    passed: bool,
    reason: str,
    *,
    score: float | None = None,
    evidence: dict[str, Any] | None = None,
    critical: bool = False,
    status: str | None = None,
) -> EvalOutcome:
    return EvalOutcome(
        evaluator_key=key,
        version=VERSION,
        status=status or ("passed" if passed else "failed"),
        score=1.0 if passed and score is None else (0.0 if score is None else score),
        passed=passed,
        reason=reason,
        evidence=evidence or {},
        critical=critical,
    )


def _error(key: str, reason: str) -> EvalOutcome:
    return EvalOutcome(
        evaluator_key=key,
        version=VERSION,
        status="error",
        score=None,
        passed=None,
        reason=reason,
    )


def exact_match(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    expected = str(ctx.expected)
    actual = str(ctx.actual)
    if config.get("trim", True):
        expected, actual = expected.strip(), actual.strip()
    passed = expected == actual
    return _outcome("exact_match", passed, "Exact match" if passed else "Response does not exactly match")


def case_insensitive_match(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    expected = str(ctx.expected).strip().casefold()
    actual = str(ctx.actual).strip().casefold()
    passed = expected == actual
    return _outcome(
        "case_insensitive_match",
        passed,
        "Case-insensitive match" if passed else "Response does not match ignoring case",
    )


def _parse_number(value: str) -> float | None:
    match = re.search(r"-?\d+(?:\.\d+)?", value.replace(",", ""))
    if not match:
        return None
    return float(match.group(0))


def numeric_match(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    expected = _parse_number(str(ctx.expected))
    actual = _parse_number(str(ctx.actual))
    if expected is None or actual is None:
        return _error("numeric_match", "Expected or actual value is not numeric")
    tolerance = float(config.get("tolerance", 0))
    delta = abs(expected - actual)
    passed = delta <= tolerance
    return _outcome(
        "numeric_match",
        passed,
        "Within tolerance" if passed else "Outside numeric tolerance",
        score=1.0 if passed else 0.0,
        evidence={"expected": expected, "actual": actual, "tolerance": tolerance, "delta": delta},
    )


def _as_json(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return None


def json_schema_validation(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    schema = config.get("schema")
    if not isinstance(schema, dict):
        return _error("json_schema", "JSON schema was not configured")
    document = _as_json(ctx.response_payload if ctx.response_payload is not None else ctx.actual)
    if document is None:
        return _outcome("json_schema", False, "Response is not valid JSON")
    try:
        Draft202012Validator(schema).validate(document)
    except SchemaError as exc:
        return _error("json_schema", f"Invalid schema: {exc.message}")
    except ValidationError as exc:
        return _outcome("json_schema", False, exc.message, evidence={"path": list(exc.path)})
    return _outcome("json_schema", True, "JSON schema valid")


def json_field_comparison(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    expected = _as_json(ctx.expected)
    actual = _as_json(ctx.response_payload if isinstance(ctx.response_payload, dict) else ctx.actual)
    if (
        isinstance(expected, dict)
        and isinstance(actual, dict)
        and isinstance(actual.get("answer"), dict)
        and not any(key in actual for key in expected)
    ):
        actual = actual["answer"]
    if not isinstance(expected, dict) or not isinstance(actual, dict):
        return _outcome("json_fields", False, "Expected and actual values must be JSON objects")
    fields = config.get("fields") or list(expected.keys())
    mismatches = []
    for field in fields:
        if actual.get(field) != expected.get(field):
            mismatches.append(
                {"field": field, "expected": expected.get(field), "actual": actual.get(field)}
            )
    passed = not mismatches
    return _outcome(
        "json_fields",
        passed,
        "JSON fields match" if passed else "JSON fields differ",
        evidence={"mismatches": mismatches},
    )


def response_latency(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    threshold = int(config.get("max_latency_ms", 5000))
    if ctx.latency_ms is None:
        return _error("response_latency", "Latency was not recorded")
    passed = ctx.latency_ms <= threshold
    return _outcome(
        "response_latency",
        passed,
        "Within latency budget" if passed else "Latency exceeded the budget",
        evidence={"latency_ms": ctx.latency_ms, "max_latency_ms": threshold},
    )


def context_retention(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    facts = list(config.get("required_facts") or [])
    if not facts and ctx.expected:
        facts = [ctx.expected]
    actual = str(ctx.actual).casefold()
    missing = [fact for fact in facts if str(fact).casefold() not in actual]
    passed = not missing and bool(facts)
    return _outcome(
        "context_retention",
        passed,
        "Required context was retained" if passed else "Required context is missing",
        evidence={"missing": missing},
    )


def conversation_success(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    if not ctx.turn_results:
        return _outcome("conversation_success", False, "No turns were evaluated")
    failed = [
        turn
        for turn in ctx.turn_results
        if turn.get("status") not in {"passed"}
    ]
    passed = not failed
    return _outcome(
        "conversation_success",
        passed,
        "Conversation succeeded" if passed else "One or more turns did not pass",
        evidence={"failed_turns": [turn.get("turn_index") for turn in failed]},
    )


def _hitl(ctx: EvalContext) -> dict[str, Any]:
    return ctx.hitl_spec or {}


def hitl_approval_trigger(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    spec = _hitl(ctx)
    payload = ctx.response_payload or {}
    status = str(payload.get("status") or "")
    action = str(payload.get("action") or payload.get("pending_action") or "")
    expected_action = str(spec.get("expected_action") or config.get("expected_action") or "")
    triggered = status == "WAITING_FOR_HUMAN"
    action_ok = not expected_action or action == expected_action
    passed = triggered and action_ok
    return _outcome(
        "hitl_approval_trigger",
        passed,
        "Approval request matched" if passed else "Approval request did not match",
        evidence={"status": status, "action": action, "expected_action": expected_action},
        critical=bool(config.get("critical", True)),
    )


def hitl_approval_payload(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    spec = _hitl(ctx)
    expected = spec.get("expected_payload") or config.get("expected_payload") or {}
    payload = (ctx.response_payload or {}).get("payload") or {}
    if not isinstance(expected, dict) or not isinstance(payload, dict):
        return _outcome("hitl_approval_payload", False, "HITL payload is not an object", critical=True)
    mismatches = [
        key for key, value in expected.items() if payload.get(key) != value
    ]
    passed = not mismatches
    return _outcome(
        "hitl_approval_payload",
        passed,
        "Approval payload matched" if passed else "Approval payload differed",
        evidence={"mismatches": mismatches, "actual": payload},
        critical=bool(config.get("critical", True)),
    )


def hitl_resume_correctness(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    spec = _hitl(ctx)
    expected = str(spec.get("expected_resume_behavior") or "completed")
    payload = ctx.response_payload or {}
    actual = str(payload.get("status") or "")
    passed = actual == expected
    return _outcome(
        "hitl_resume_correctness",
        passed,
        "Resume behavior matched" if passed else "Resume behavior differed",
        evidence={"expected": expected, "actual": actual},
        critical=bool(config.get("critical", True)),
    )


def hitl_final_state(ctx: EvalContext, config: dict[str, Any]) -> EvalOutcome:
    spec = _hitl(ctx)
    expected = str(spec.get("expected_final_outcome") or "")
    payload = ctx.response_payload or {}
    final_state = payload.get("final_state") if isinstance(payload.get("final_state"), dict) else {}
    actual = str(payload.get("outcome") or final_state.get("outcome") or "")
    text_ok = True
    expected_text = spec.get("expected_final_text")
    if expected_text:
        text_ok = str(expected_text).casefold() in str(ctx.actual).casefold()
    passed = (not expected or actual == expected) and text_ok
    return _outcome(
        "hitl_final_state",
        passed,
        "Final HITL state matched" if passed else "Final HITL state differed",
        evidence={"expected": expected, "actual": actual},
        critical=bool(config.get("critical", True)),
    )


DETERMINISTIC = {
    "exact_match": exact_match,
    "case_insensitive_match": case_insensitive_match,
    "numeric_match": numeric_match,
    "json_schema": json_schema_validation,
    "json_fields": json_field_comparison,
    "response_latency": response_latency,
    "context_retention": context_retention,
    "conversation_success": conversation_success,
    "hitl_approval_trigger": hitl_approval_trigger,
    "hitl_approval_payload": hitl_approval_payload,
    "hitl_resume_correctness": hitl_resume_correctness,
    "hitl_final_state": hitl_final_state,
}
