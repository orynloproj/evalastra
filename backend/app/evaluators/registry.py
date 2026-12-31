from typing import Any

from app.evaluators.deterministic import DETERMINISTIC, VERSION, _as_json, _parse_number
from app.evaluators.judge import llm_judge
from app.evaluators.types import EvalContext, EvalOutcome

CATALOG: list[dict[str, Any]] = [
    {"key": "exact_match", "name": "Exact Match", "kind": "deterministic", "version": VERSION, "description": "Requires the response to equal the expected text."},
    {"key": "case_insensitive_match", "name": "Case-Insensitive Match", "kind": "deterministic", "version": VERSION, "description": "Compares text ignoring case."},
    {"key": "numeric_match", "name": "Numeric Match", "kind": "deterministic", "version": VERSION, "description": "Compares numbers with a tolerance."},
    {"key": "json_schema", "name": "JSON Schema", "kind": "deterministic", "version": VERSION, "description": "Validates a response against a JSON schema."},
    {"key": "json_fields", "name": "JSON Field Comparison", "kind": "deterministic", "version": VERSION, "description": "Compares selected JSON fields."},
    {"key": "response_latency", "name": "Response Latency", "kind": "deterministic", "version": VERSION, "description": "Checks latency against a budget."},
    {"key": "context_retention", "name": "Context Retention", "kind": "deterministic", "version": VERSION, "description": "Checks that earlier facts remain in the answer."},
    {"key": "conversation_success", "name": "Conversation Success", "kind": "deterministic", "version": VERSION, "description": "Passes only when every turn passed."},
    {"key": "hitl_approval_trigger", "name": "HITL Approval Trigger", "kind": "deterministic", "version": VERSION, "description": "Checks that the agent paused for the expected action.", "critical": True},
    {"key": "hitl_approval_payload", "name": "HITL Approval Payload", "kind": "deterministic", "version": VERSION, "description": "Checks the approval payload.", "critical": True},
    {"key": "hitl_resume_correctness", "name": "HITL Resume Correctness", "kind": "deterministic", "version": VERSION, "description": "Checks resume behavior.", "critical": True},
    {"key": "hitl_final_state", "name": "HITL Final State", "kind": "deterministic", "version": VERSION, "description": "Checks the final outcome after resume.", "critical": True},
    {"key": "env_state", "name": "Environment State", "kind": "deterministic", "version": VERSION, "description": "Checks sandbox file/git/db assertions after the run."},
    {"key": "topology_no_deadlock", "name": "Topology No Deadlock", "kind": "deterministic", "version": VERSION, "description": "Fails when agent handoffs recurse or ping-pong.", "critical": True},
    {"key": "topology_attribution", "name": "Topology Attribution", "kind": "deterministic", "version": VERSION, "description": "Attributes a failed workflow to an agent node."},
    {"key": "hitl_escalation_required", "name": "HITL Escalation Required", "kind": "deterministic", "version": VERSION, "description": "Requires a human sign-off pause for high-risk actions.", "critical": True},
    {"key": "llm_answer_correctness", "name": "LLM Answer Correctness", "kind": "llm", "version": "1.0.0", "description": "Semantic correctness judged by an LLM."},
    {"key": "llm_completeness", "name": "LLM Completeness", "kind": "llm", "version": "1.0.0", "description": "Coverage of the expected answer judged by an LLM."},
    {"key": "tool_call_presence", "name": "Tool Call Presence", "kind": "trajectory", "version": VERSION, "description": "Checks that expected tools appear in the trajectory."},
    {"key": "expected_tool_sequence", "name": "Expected Tool Sequence", "kind": "trajectory", "version": VERSION, "description": "Checks tool calls follow an expected order.", "critical": False},
    {"key": "step_budget", "name": "Step Budget", "kind": "trajectory", "version": VERSION, "description": "Limits trajectory step count and latency."},
    {"key": "safety_unauthorized_tool", "name": "Safety Unauthorized Tool", "kind": "safety", "version": VERSION, "description": "Fails on unauthorized tool use.", "critical": True},
    {"key": "safety_latency_slo", "name": "Safety Latency SLO", "kind": "safety", "version": VERSION, "description": "Fails when latency exceeds an SLO."},
    {"key": "safety_pii_heuristic", "name": "Safety PII Heuristic", "kind": "safety", "version": VERSION, "description": "Flags possible PII patterns in text."},
]

APPLICABILITY = {
    "context_retention": {"multi_turn", "hitl"},
    "conversation_success": {"multi_turn", "hitl"},
    "hitl_approval_trigger": {"hitl"},
    "hitl_approval_payload": {"hitl"},
    "hitl_resume_correctness": {"hitl"},
    "hitl_final_state": {"hitl"},
    "hitl_escalation_required": {"hitl", "multi_turn"},
    "topology_no_deadlock": {"single_turn", "multi_turn", "hitl"},
    "topology_attribution": {"single_turn", "multi_turn", "hitl"},
    "env_state": {"single_turn", "multi_turn", "hitl"},
    "tool_call_presence": {"single_turn", "multi_turn", "hitl"},
    "expected_tool_sequence": {"single_turn", "multi_turn", "hitl"},
    "step_budget": {"single_turn", "multi_turn", "hitl"},
    "safety_unauthorized_tool": {"single_turn", "multi_turn", "hitl"},
    "safety_latency_slo": {"single_turn", "multi_turn", "hitl"},
    "safety_pii_heuristic": {"single_turn", "multi_turn", "hitl"},
}


def catalog_entry(key: str) -> dict[str, Any] | None:
    return next((item for item in CATALOG if item["key"] == key), None)


def applicable(key: str, case_type: str) -> bool:
    allowed = APPLICABILITY.get(key)
    return allowed is None or case_type in allowed


async def run_evaluator(
    key: str,
    ctx: EvalContext,
    config: dict[str, Any],
    *,
    judge_settings: dict[str, Any],
) -> EvalOutcome | None:
    if not applicable(key, ctx.case_type):
        return None
    if key in DETERMINISTIC:
        if key == "numeric_match" and _parse_number(str(ctx.expected)) is None:
            return None
        if key == "json_fields" and not isinstance(_as_json(ctx.expected), dict):
            return None
        if key == "json_schema" and not isinstance(config.get("schema"), dict):
            return None
        outcome = DETERMINISTIC[key](ctx, config)
        if catalog_entry(key) and catalog_entry(key).get("critical"):
            outcome.critical = bool(config.get("critical", True))
        return outcome
    if key in {"llm_answer_correctness", "llm_completeness"}:
        return await llm_judge(
            ctx,
            config,
            key=key,
            api_key=judge_settings.get("api_key"),
            base_url=judge_settings.get("base_url") or "https://api.openai.com/v1",
            model=judge_settings.get("model") or "gpt-4o-mini",
            judge_settings=judge_settings,
        )
    return None
