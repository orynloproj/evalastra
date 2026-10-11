from __future__ import annotations

from typing import Any

from app.topology.graph import TopologyTrace


def attribute_failure(
    trace: TopologyTrace | dict[str, Any],
    *,
    case_status: str | None = None,
    node_errors: dict[str, str] | None = None,
) -> dict[str, Any]:
    if isinstance(trace, dict):
        from app.topology.graph import TopologyTrace as TT

        trace = TT.from_dict(trace)
    errors = dict(node_errors or {})
    for invoke in reversed(trace.invokes):
        if invoke.error:
            errors.setdefault(invoke.agent_id, invoke.error)
    path = _handoff_path(trace)
    if errors:
        for node_id in reversed(path):
            if node_id in errors:
                return {
                    "failed_agent_id": node_id,
                    "path": path,
                    "error": errors[node_id],
                    "case_status": case_status,
                    "strategy": "last_error_on_path",
                }
        failed = next(iter(errors))
        return {
            "failed_agent_id": failed,
            "path": path,
            "error": errors[failed],
            "case_status": case_status,
            "strategy": "any_error",
        }
    if path:
        return {
            "failed_agent_id": path[-1],
            "path": path,
            "error": None,
            "case_status": case_status,
            "strategy": "last_handoff_target",
        }
    return {
        "failed_agent_id": None,
        "path": [],
        "error": None,
        "case_status": case_status,
        "strategy": "unknown",
    }


def _handoff_path(trace: TopologyTrace) -> list[str]:
    if not trace.handoffs:
        return list(trace.nodes)
    path = [trace.handoffs[0].from_id]
    for event in trace.handoffs:
        if path[-1] != event.from_id:
            path.append(event.from_id)
        path.append(event.to_id)
    # preserve order, drop consecutive duplicates
    deduped: list[str] = []
    for node in path:
        if not deduped or deduped[-1] != node:
            deduped.append(node)
    return deduped
