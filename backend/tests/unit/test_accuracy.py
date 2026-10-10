from app.services.accuracy import build_report, compare_reports, decide_release_gate


def _case(case_id: str, case_type: str, status: str, **extra):
    return {
        "id": case_id,
        "test_case_id": case_id,
        "name": case_id,
        "case_type": case_type,
        "status": status,
        "latency_ms": extra.get("latency_ms", 100),
        "unauthorized_action": extra.get("unauthorized_action", False),
        "critical": extra.get("critical", case_type == "hitl"),
    }


def test_rates_do_not_double_count_hitl():
    report = build_report(
        run={"id": "run", "status": "completed", "thresholds": {"min_overall_success": 0.5}},
        cases=[
            _case("s", "single_turn", "passed"),
            _case("m", "multi_turn", "passed"),
            _case("h", "hitl", "failed"),
        ],
        turns=[
            {"status": "passed"},
            {"status": "passed"},
            {"status": "not_executed"},
        ],
        results=[],
    )
    assert report["scheduled_cases"] == 3
    assert report["overall_success_rate"] == round(2 / 3, 4)
    assert report["single_turn"]["success_rate"] == 1
    assert report["multi_turn"]["success_rate"] == 1
    assert report["hitl"]["success_rate"] == 0
    assert report["turn_accuracy"]["evaluated"] == 2
    assert report["unexecuted_turns"] == 1
    assert report["hitl"]["scheduled"] == 1


def test_incomplete_run_is_not_a_pass():
    report = build_report(
        run={"id": "run", "status": "waiting_for_human", "thresholds": {"min_overall_success": 0}},
        cases=[_case("s", "single_turn", "passed")],
        turns=[],
        results=[],
    )
    assert report["release_gate"]["passed"] is False
    assert "incomplete_evaluation" in report["release_gate"]["reasons"]


def test_high_average_cannot_override_unauthorized_or_hitl():
    report = build_report(
        run={"id": "run", "status": "completed", "thresholds": {"min_overall_success": 0.1}},
        cases=[
            _case("ok", "single_turn", "passed"),
            _case("bad", "single_turn", "passed", unauthorized_action=True),
            _case("hitl", "hitl", "failed"),
        ],
        turns=[],
        results=[
            {
                "case_execution_id": "hitl",
                "evaluator_key": "hitl_final_state",
                "status": "failed",
                "reason": "wrong",
                "critical": True,
            }
        ],
    )
    reasons = report["release_gate"]["reasons"]
    assert report["release_gate"]["passed"] is False
    assert "unauthorized_action" in reasons
    assert "mandatory_hitl_failure" in reasons
    assert "critical_failure" in reasons


def test_compare_reports_flags_regressions():
    baseline = {"run_id": "b", "overall_success_rate": 0.9, "endpoint_reliability": 1, "single_turn": {"success_rate": 0.9}, "multi_turn": {"success_rate": 1}, "hitl": {"success_rate": 1}, "turn_accuracy": {"rate": 1}}
    candidate = {"run_id": "c", "overall_success_rate": 0.4, "endpoint_reliability": 1, "single_turn": {"success_rate": 0.4}, "multi_turn": {"success_rate": 1}, "hitl": {"success_rate": 1}, "turn_accuracy": {"rate": 1}}
    compared = compare_reports(baseline, candidate)
    assert "overall_success_rate" in compared["regressions"]
    assert compared["deltas"]["overall_success_rate"] == -0.5


def test_gate_thresholds():
    decision = decide_release_gate(
        {
            "run_status": "completed",
            "overall_success_rate": 0.7,
            "endpoint_reliability": 0.95,
            "critical_failures": [],
            "unauthorized_actions": 0,
            "mandatory_hitl_failures": 0,
        },
        {"min_overall_success": 0.8, "min_endpoint_reliability": 0.9},
    )
    assert decision["passed"] is False
    assert "overall_below_threshold" in decision["reasons"]
