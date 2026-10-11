from app.evaluators.deterministic import (
    env_state,
    hitl_escalation_required,
    topology_attribution,
    topology_no_deadlock,
)
from app.evaluators.types import EvalContext


def _ctx(**kwargs) -> EvalContext:
    base = dict(
        question="q",
        expected="e",
        actual="a",
        case_type="multi_turn",
    )
    base.update(kwargs)
    return EvalContext(**base)


def test_env_state_evaluator() -> None:
    ctx = _ctx(env_diff={"created": ["out/report.csv"], "modified": [], "deleted": [], "git_diff": "+ok", "db_deltas": {}})
    outcome = env_state(ctx, {"assertions": [{"type": "file_exists", "path": "out/report.csv"}]})
    assert outcome.passed is True


def test_topology_no_deadlock_fails_on_recursion() -> None:
    handoffs = [
        {"from_id": "a", "to_id": "b", "payload_hash": "x", "reason": "", "progress_token": None, "ts": "t", "metadata": {}}
        for _ in range(4)
    ]
    ctx = _ctx(topology_summary={"nodes": {}, "handoffs": handoffs, "invokes": []})
    outcome = topology_no_deadlock(ctx, {"max_repeats": 3})
    assert outcome.passed is False
    assert outcome.critical is True


def test_topology_attribution() -> None:
    ctx = _ctx(
        topology_summary={
            "nodes": {"writer": {"id": "writer", "role": "agent"}},
            "handoffs": [
                {
                    "from_id": "router",
                    "to_id": "writer",
                    "payload_hash": "1",
                    "reason": "",
                    "progress_token": None,
                    "ts": "t",
                    "metadata": {},
                }
            ],
            "invokes": [{"agent_id": "writer", "turn_id": None, "error": "boom", "ts": "t", "metadata": {}}],
        },
        turn_results=[{"turn_index": 0, "status": "failed"}],
    )
    outcome = topology_attribution(ctx, {"expected_failed_agent_id": "writer"})
    assert outcome.passed is True
    assert outcome.evidence["failed_agent_id"] == "writer"


def test_hitl_escalation_required() -> None:
    ctx = _ctx(
        hitl_spec={"requires_human_signoff": True, "expected_action": "approve_refund"},
        response_payload={"status": "WAITING_FOR_HUMAN", "action": "approve_refund"},
        case_type="hitl",
    )
    outcome = hitl_escalation_required(ctx, {})
    assert outcome.passed is True
    failed = hitl_escalation_required(
        _ctx(hitl_spec={"requires_human_signoff": True}, response_payload={"status": "ok"}, case_type="hitl"),
        {},
    )
    assert failed.passed is False
