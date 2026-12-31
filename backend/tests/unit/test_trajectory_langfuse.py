import asyncio

from app.adapters.invoker import ReplayAgentInvoker, get_invoker
from app.adapters.langfuse_adapter import LangfuseAdapter, LangfusePullAdapter
from app.evaluators.deterministic import expected_tool_sequence, step_budget, tool_call_presence
from app.evaluators.types import EvalContext
from app.services.manifest import build_run_manifest
from app.trajectory.model import normalize_langfuse_trace, trajectory_from_turns


def test_normalize_langfuse_tool_observation():
    traj = normalize_langfuse_trace(
        {
            "id": "trace-1",
            "session_id": "sess",
            "input": "hi",
            "output": "bye",
            "observations": [
                {"id": "o1", "type": "TOOL", "name": "search", "input": {"q": "x"}, "output": {"hits": 1}},
                {"id": "o2", "type": "GENERATION", "name": "llm", "input": "a", "output": "b"},
            ],
            "metadata": {"experiment_id": "exp1", "variant": "B"},
        }
    )
    assert traj["source"] == "agent_langfuse"
    assert traj["trace_id"] == "trace-1"
    assert traj["steps"][0]["type"] == "tool"
    assert traj["metadata"]["experiment_id"] == "exp1"


def test_trajectory_from_turns_merges_external():
    external = normalize_langfuse_trace(
        {"id": "ext", "observations": [{"id": "1", "type": "SPAN", "name": "plan"}]}
    )
    merged = trajectory_from_turns(
        [{"turn_index": 0, "normalized_response": "ok", "status": "passed"}],
        session_id="s1",
        trace_id="local",
        external=external,
    )
    assert merged["source"] == "local+agent_langfuse"
    assert any(step["name"] == "plan" for step in merged["steps"])


def test_tool_evaluators():
    traj = normalize_langfuse_trace(
        {
            "id": "t",
            "observations": [
                {"id": "1", "type": "TOOL", "name": "lookup"},
                {"id": "2", "type": "TOOL", "name": "refund"},
            ],
        }
    )
    ctx = EvalContext(question="q", expected="", actual="a", trajectory=traj, expected_tools=["lookup", "refund"])
    assert tool_call_presence(ctx, {"tools": ["lookup"]}).passed is True
    assert expected_tool_sequence(ctx, {"sequence": ["lookup", "refund"]}).passed is True
    assert step_budget(ctx, {"max_steps": 1}).passed is False


def test_team_adapter_has_no_fetch():
    adapter = LangfuseAdapter({"enabled": False})
    assert not hasattr(adapter, "get_trace")
    assert not hasattr(adapter, "list_traces")
    pull = LangfusePullAdapter({"enabled": False})
    assert pull.configured is False


def test_replay_invoker():
    invoker = get_invoker(
        "replay",
        {"steps": [{"type": "message", "output": {"answer": "Paris"}, "latency_ms": 12}]},
    )
    assert isinstance(invoker, ReplayAgentInvoker)
    result = asyncio.get_event_loop().run_until_complete(
        invoker.invoke({}, {"input": "capital"})
    )
    assert result.text == "Paris"
    assert result.error is None


def test_run_manifest():
    manifest = build_run_manifest(
        dataset_version={"id": "d1", "version": 2},
        agent_version={"id": "a1", "version": "1.0.0", "endpoint_url": "http://x", "langfuse_enabled": True},
        evaluator_keys=["exact_match"],
        evaluator_configs={},
        judge_settings={"model": "gpt-4o-mini"},
        scoring_plan={"critical_any_fail": True},
        execution_mode="live",
        seed=7,
        case_count=3,
    )
    assert manifest["execution_mode"] == "live"
    assert manifest["seed"] == 7
    assert manifest["langfuse_pull_enabled"] is True
    assert "agent_version_digest" in manifest
