from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from app.topology.graph import TopologyTrace


@dataclass(slots=True)
class DetectionResult:
    kind: str
    nodes: list[str]
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "nodes": list(self.nodes), "evidence": dict(self.evidence)}


def detect_topology_issues(
    trace: TopologyTrace | dict[str, Any],
    *,
    max_repeats: int = 3,
    max_depth: int = 12,
    ping_pong_window: int = 6,
) -> list[DetectionResult]:
    if isinstance(trace, dict):
        from app.topology.graph import TopologyTrace as TT

        trace = TT.from_dict(trace)
    findings: list[DetectionResult] = []
    edge_counts: Counter[tuple[str, str, str]] = Counter()
    for event in trace.handoffs:
        key = (event.from_id, event.to_id, event.payload_hash)
        edge_counts[key] += 1
        if edge_counts[key] > max_repeats:
            findings.append(
                DetectionResult(
                    kind="recursion",
                    nodes=[event.from_id, event.to_id],
                    evidence={"count": edge_counts[key], "payload_hash": event.payload_hash, "max_repeats": max_repeats},
                )
            )

    window = list(trace.handoffs[-ping_pong_window:])
    for index in range(len(window) - 1):
        a, b = window[index], window[index + 1]
        if a.from_id == b.to_id and a.to_id == b.from_id:
            if (a.progress_token or "") == (b.progress_token or ""):
                findings.append(
                    DetectionResult(
                        kind="ping_pong",
                        nodes=[a.from_id, a.to_id],
                        evidence={"progress_token": a.progress_token},
                    )
                )

    adjacency: dict[str, list[str]] = defaultdict(list)
    for event in trace.handoffs:
        adjacency[event.from_id].append(event.to_id)
    for start in list(adjacency):
        depth = _longest_path(adjacency, start)
        if depth > max_depth:
            findings.append(
                DetectionResult(
                    kind="depth",
                    nodes=[start],
                    evidence={"depth": depth, "max_depth": max_depth},
                )
            )
    return findings


def _longest_path(adjacency: dict[str, list[str]], start: str) -> int:
    best = 0
    queue: deque[tuple[str, int, frozenset[str]]] = deque([(start, 0, frozenset({start}))])
    while queue:
        node, depth, seen = queue.popleft()
        best = max(best, depth)
        for nxt in adjacency.get(node, []):
            if nxt in seen:
                continue
            queue.append((nxt, depth + 1, seen | {nxt}))
    return best
