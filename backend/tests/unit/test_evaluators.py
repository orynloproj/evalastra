import json

import pytest

from app.evaluators.deterministic import (
    case_insensitive_match,
    exact_match,
    json_field_comparison,
    json_schema_validation,
    numeric_match,
)
from app.evaluators.judge import parse_judge_payload, unscored
from app.evaluators.registry import run_evaluator
from app.evaluators.types import EvalContext


def test_exact_and_case_insensitive():
    ctx = EvalContext(question="q", expected="Paris", actual="paris")
    assert exact_match(ctx, {}).passed is False
    assert case_insensitive_match(ctx, {}).passed is True


def test_numeric_tolerance():
    ctx = EvalContext(question="q", expected="10", actual="10.2")
    assert numeric_match(ctx, {"tolerance": 0.1}).passed is False
    assert numeric_match(ctx, {"tolerance": 0.3}).passed is True
    assert numeric_match(EvalContext("q", "n/a", "1"), {}).status == "error"


def test_json_fields_and_schema():
    ctx = EvalContext(
        question="q",
        expected='{"window_days": 30}',
        actual="",
        response_payload={"answer": {"window_days": 30, "method": "original_payment"}},
    )
    assert json_field_comparison(ctx, {}).passed is True
    schema_ctx = EvalContext(
        question="q",
        expected="",
        actual="",
        response_payload={"window_days": 30},
    )
    outcome = json_schema_validation(schema_ctx, {"schema": {"type": "object", "required": ["window_days"]}})
    assert outcome.passed is True


def test_judge_payload_validation():
    parsed = parse_judge_payload(
        {"score": 0.8, "passed": True, "reason": "covers the fact", "evidence": {"quote": "Paris"}},
        key="llm_answer_correctness",
        model="gpt-4o-mini",
        rubric_version="v1",
    )
    assert parsed.passed is True
    with pytest.raises(ValueError):
        parse_judge_payload({"score": 2, "passed": True, "reason": "x", "evidence": {}}, key="llm", model="m", rubric_version="v1")
    assert unscored("llm_answer_correctness", "No LLM provider is configured").status == "unscored"


@pytest.mark.asyncio
async def test_llm_evaluator_is_unscored_without_provider():
    outcome = await run_evaluator(
        "llm_answer_correctness",
        EvalContext("q", "Paris", "Paris"),
        {},
        judge_settings={"api_key": None, "base_url": "http://localhost", "model": "none"},
    )
    assert outcome is not None
    assert outcome.status == "unscored"
    assert json.loads(json.dumps(outcome.as_dict()))["score"] is None


@pytest.mark.asyncio
async def test_numeric_evaluator_skips_text():
    outcome = await run_evaluator(
        "numeric_match",
        EvalContext("q", "Paris", "Paris"),
        {},
        judge_settings={},
    )
    assert outcome is None
