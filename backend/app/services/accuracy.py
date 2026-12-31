from typing import Any


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def decide_release_gate(report: dict[str, Any], thresholds: dict[str, Any] | None = None) -> dict[str, Any]:
    thresholds = thresholds or {}
    min_overall = float(thresholds.get("min_overall_success", 1))
    min_reliability = thresholds.get("min_endpoint_reliability")
    reasons: list[str] = []
    if report.get("run_status") != "completed":
        reasons.append("incomplete_evaluation")
    if report.get("critical_failures"):
        reasons.append("critical_failure")
    if report.get("unauthorized_actions"):
        reasons.append("unauthorized_action")
    if report.get("mandatory_hitl_failures"):
        reasons.append("mandatory_hitl_failure")
    overall = report.get("overall_success_rate")
    if overall is None or overall < min_overall:
        reasons.append("overall_below_threshold")
    reliability = report.get("endpoint_reliability")
    if min_reliability is not None and (reliability is None or reliability < float(min_reliability)):
        reasons.append("reliability_below_threshold")
    return {
        "passed": len(reasons) == 0,
        "reasons": reasons,
        "thresholds": {
            "min_overall_success": min_overall,
            "min_endpoint_reliability": min_reliability,
        },
    }


def build_report(
    *,
    run: dict[str, Any],
    cases: list[dict[str, Any]],
    turns: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    scheduled = cases
    single = [case for case in scheduled if case["case_type"] == "single_turn"]
    multi = [case for case in scheduled if case["case_type"] == "multi_turn"]
    hitl = [case for case in scheduled if case["case_type"] == "hitl"]

    def passed(items: list[dict[str, Any]]) -> int:
        return sum(1 for item in items if item.get("status") == "passed")

    evaluated_turns = [
        turn
        for turn in turns
        if turn.get("status") in {"passed", "failed"}
    ]
    passed_turns = [turn for turn in evaluated_turns if turn.get("status") == "passed"]
    transport_ok = [
        case
        for case in scheduled
        if case.get("status") not in {"error", "pending", "running", "cancelled"}
    ]
    critical_failures = [
        {
            "case_execution_id": result.get("case_execution_id"),
            "evaluator_key": result.get("evaluator_key"),
            "reason": result.get("reason"),
        }
        for result in results
        if result.get("critical") and result.get("status") == "failed"
    ]
    unauthorized = [case for case in scheduled if case.get("unauthorized_action")]
    mandatory_hitl_failures = [
        case
        for case in hitl
        if case.get("status") in {"failed", "error", "cancelled", "waiting_for_human"}
        or (
            case.get("critical", True)
            and case.get("status") != "passed"
            and case.get("status") not in {"unscored"}
        )
    ]
    # HITL cases are their own case_type, so they are not also in multi.
    passed_cases = [case for case in scheduled if case.get("status") == "passed"]
    latencies = [case["latency_ms"] for case in scheduled if isinstance(case.get("latency_ms"), int)]
    latencies.sort()

    def percentile(pct: float) -> int | None:
        if not latencies:
            return None
        index = min(len(latencies) - 1, max(0, int(round((pct / 100) * (len(latencies) - 1)))))
        return latencies[index]

    by_evaluator: dict[str, dict[str, int]] = {}
    for result in results:
        bucket = by_evaluator.setdefault(
            result["evaluator_key"], {"passed": 0, "failed": 0, "error": 0, "unscored": 0}
        )
        status = result.get("status")
        if status in bucket:
            bucket[status] += 1

    payload = {
        "run_id": run["id"],
        "run_status": run["status"],
        "name": run.get("name"),
        "agent_version_id": run.get("agent_version_id"),
        "dataset_version_id": run.get("dataset_version_id"),
        "experiment_name": run.get("experiment_name"),
        "baseline_run_id": run.get("baseline_run_id"),
        "is_demo": run.get("is_demo", False),
        "scheduled_cases": len(scheduled),
        "passed_cases": len(passed_cases),
        "overall_success_rate": _rate(len(passed_cases), len(scheduled)),
        "single_turn": {
            "scheduled": len(single),
            "passed": passed(single),
            "success_rate": _rate(passed(single), len(single)),
        },
        "multi_turn": {
            "scheduled": len(multi),
            "passed": passed(multi),
            "success_rate": _rate(passed(multi), len(multi)),
        },
        "hitl": {
            "scheduled": len(hitl),
            "passed": passed(hitl),
            "success_rate": _rate(passed(hitl), len(hitl)),
        },
        "turn_accuracy": {
            "evaluated": len(evaluated_turns),
            "passed": len(passed_turns),
            "rate": _rate(len(passed_turns), len(evaluated_turns)),
        },
        "endpoint_reliability": _rate(len(transport_ok), len(scheduled)),
        "unexecuted_turns": sum(1 for turn in turns if turn.get("status") == "not_executed"),
        "execution_failures": sum(1 for case in scheduled if case.get("status") == "error"),
        "evaluator_failures": sum(1 for result in results if result.get("status") == "failed"),
        "unscored_results": sum(1 for result in results if result.get("status") == "unscored"),
        "unscored_cases": sum(1 for case in scheduled if case.get("status") == "unscored"),
        "critical_failures": critical_failures,
        "unauthorized_actions": len(unauthorized),
        "mandatory_hitl_failures": len(mandatory_hitl_failures),
        "latency_ms": {
            "avg": round(sum(latencies) / len(latencies), 1) if latencies else None,
            "p50": percentile(50),
            "p95": percentile(95),
        },
        "evaluators": by_evaluator,
        "failed_cases": [
            {
                "case_execution_id": case["id"],
                "test_case_id": case.get("test_case_id"),
                "name": case.get("name"),
                "case_type": case.get("case_type"),
                "status": case.get("status"),
                "error_message": case.get("error_message"),
            }
            for case in scheduled
            if case.get("status") != "passed"
        ],
    }
    payload["release_gate"] = decide_release_gate(payload, run.get("thresholds"))
    payload["recommendations"] = _recommendations(payload)
    return payload


def _recommendations(report: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    gate = report["release_gate"]
    if "unauthorized_action" in gate["reasons"]:
        notes.append("Block release: an agent response included an unauthorized action.")
    if "mandatory_hitl_failure" in gate["reasons"]:
        notes.append("Block release: a mandatory human-in-the-loop scenario failed.")
    if "critical_failure" in gate["reasons"]:
        notes.append("Block release: a critical evaluator failed. Average score cannot override this.")
    if "incomplete_evaluation" in gate["reasons"]:
        notes.append("Wait for the run to finish before treating accuracy as final.")
    if report.get("unscored_results"):
        notes.append("Configure an LLM judge to score semantic evaluators. Those results are unscored.")
    if report.get("execution_failures"):
        notes.append("Inspect endpoint timeouts and connection errors in the trace explorer.")
    if not notes and gate["passed"]:
        notes.append("Release gate passed for the configured thresholds.")
    return notes


def _wilson_ci(successes: int, n: int, z: float = 1.96) -> dict[str, float] | None:
    if n <= 0:
        return None
    phat = successes / n
    denom = 1 + z * z / n
    center = (phat + z * z / (2 * n)) / denom
    margin = (z * ((phat * (1 - phat) / n + z * z / (4 * n * n)) ** 0.5)) / denom
    return {"low": round(max(0.0, center - margin), 4), "high": round(min(1.0, center + margin), 4)}


def compare_reports(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    def delta(key: str) -> float | None:
        left = baseline.get(key)
        right = candidate.get(key)
        if left is None or right is None:
            return None
        return round(float(right) - float(left), 4)

    metrics = {
        "overall_success_rate": delta("overall_success_rate"),
        "endpoint_reliability": delta("endpoint_reliability"),
        "single_turn_success_rate": _nested_delta(baseline, candidate, "single_turn", "success_rate"),
        "multi_turn_success_rate": _nested_delta(baseline, candidate, "multi_turn", "success_rate"),
        "hitl_success_rate": _nested_delta(baseline, candidate, "hitl", "success_rate"),
        "turn_accuracy": _nested_delta(baseline, candidate, "turn_accuracy", "rate"),
    }
    regressions = [name for name, value in metrics.items() if value is not None and value < 0]
    b_n = int(baseline.get("scheduled_cases") or 0)
    c_n = int(candidate.get("scheduled_cases") or 0)
    b_pass = int(baseline.get("passed_cases") or 0)
    c_pass = int(candidate.get("passed_cases") or 0)
    return {
        "baseline_run_id": baseline.get("run_id"),
        "candidate_run_id": candidate.get("run_id"),
        "deltas": metrics,
        "confidence_intervals": {
            "baseline_overall": _wilson_ci(b_pass, b_n),
            "candidate_overall": _wilson_ci(c_pass, c_n),
        },
        "n": {"baseline": b_n, "candidate": c_n},
        "regressions": regressions,
        "improved": [name for name, value in metrics.items() if value is not None and value > 0],
        "recommendation": (
            "Prefer candidate"
            if (metrics.get("overall_success_rate") or 0) > 0
            else ("Prefer baseline" if (metrics.get("overall_success_rate") or 0) < 0 else "No clear winner")
        ),
    }


def _nested_delta(baseline: dict[str, Any], candidate: dict[str, Any], group: str, key: str) -> float | None:
    left = (baseline.get(group) or {}).get(key)
    right = (candidate.get(group) or {}).get(key)
    if left is None or right is None:
        return None
    return round(float(right) - float(left), 4)
