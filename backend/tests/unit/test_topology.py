from app.topology.attribution import attribute_failure
from app.topology.detectors import detect_topology_issues
from app.topology.graph import TopologyTracker


def test_recursion_detector() -> None:
    tracker = TopologyTracker()
    for _ in range(4):
        tracker.record_handoff("planner", "worker", payload={"task": "x"}, progress_token="same")
    findings = detect_topology_issues(tracker.trace, max_repeats=3)
    assert any(item.kind == "recursion" for item in findings)


def test_ping_pong_detector() -> None:
    tracker = TopologyTracker()
    tracker.record_handoff("a", "b", payload={"n": 1}, progress_token="t0")
    tracker.record_handoff("b", "a", payload={"n": 2}, progress_token="t0")
    findings = detect_topology_issues(tracker.trace)
    assert any(item.kind == "ping_pong" for item in findings)


def test_attribution_prefers_last_error_on_path() -> None:
    tracker = TopologyTracker()
    tracker.record_handoff("router", "researcher", payload={})
    tracker.record_handoff("researcher", "writer", payload={})
    tracker.record_invoke("writer", error="timeout")
    result = attribute_failure(tracker.trace, case_status="failed")
    assert result["failed_agent_id"] == "writer"
    assert result["path"][0] == "router"
