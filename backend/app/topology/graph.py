from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from app.topology.events import AgentNode, HandoffEvent, InvokeEvent


def payload_hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


@dataclass
class TopologyTrace:
    nodes: dict[str, AgentNode] = field(default_factory=dict)
    handoffs: list[HandoffEvent] = field(default_factory=list)
    invokes: list[InvokeEvent] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": {
                node_id: {
                    "id": node.id,
                    "role": node.role,
                    "agent_version_id": node.agent_version_id,
                    "endpoint": node.endpoint,
                    "metadata": node.metadata,
                }
                for node_id, node in self.nodes.items()
            },
            "handoffs": [
                {
                    "from_id": event.from_id,
                    "to_id": event.to_id,
                    "payload_hash": event.payload_hash,
                    "reason": event.reason,
                    "progress_token": event.progress_token,
                    "ts": event.ts.isoformat(),
                    "metadata": event.metadata,
                }
                for event in self.handoffs
            ],
            "invokes": [
                {
                    "agent_id": event.agent_id,
                    "turn_id": event.turn_id,
                    "error": event.error,
                    "ts": event.ts.isoformat(),
                    "metadata": event.metadata,
                }
                for event in self.invokes
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TopologyTrace:
        nodes = {
            key: AgentNode(
                id=str(value.get("id") or key),
                role=str(value.get("role") or "agent"),
                agent_version_id=value.get("agent_version_id"),
                endpoint=value.get("endpoint"),
                metadata=dict(value.get("metadata") or {}),
            )
            for key, value in dict(data.get("nodes") or {}).items()
        }
        handoffs = [
            HandoffEvent(
                from_id=str(item["from_id"]),
                to_id=str(item["to_id"]),
                payload_hash=str(item.get("payload_hash") or ""),
                reason=str(item.get("reason") or ""),
                progress_token=item.get("progress_token"),
                metadata=dict(item.get("metadata") or {}),
            )
            for item in list(data.get("handoffs") or [])
        ]
        invokes = [
            InvokeEvent(
                agent_id=str(item["agent_id"]),
                turn_id=item.get("turn_id"),
                error=item.get("error"),
                metadata=dict(item.get("metadata") or {}),
            )
            for item in list(data.get("invokes") or [])
        ]
        return cls(nodes=nodes, handoffs=handoffs, invokes=invokes)


class TopologyTracker:
    def __init__(self) -> None:
        self.trace = TopologyTrace()

    def ensure_node(
        self,
        node_id: str,
        *,
        role: str = "agent",
        agent_version_id: str | None = None,
        endpoint: str | None = None,
    ) -> AgentNode:
        if node_id not in self.trace.nodes:
            self.trace.nodes[node_id] = AgentNode(
                id=node_id,
                role=role,
                agent_version_id=agent_version_id,
                endpoint=endpoint,
            )
        return self.trace.nodes[node_id]

    def record_invoke(
        self,
        agent_id: str,
        *,
        turn_id: str | None = None,
        error: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.ensure_node(agent_id)
        self.trace.invokes.append(
            InvokeEvent(agent_id=agent_id, turn_id=turn_id, error=error, metadata=dict(metadata or {}))
        )

    def record_handoff(
        self,
        from_id: str,
        to_id: str,
        *,
        payload: Any = None,
        payload_hash_value: str | None = None,
        reason: str = "",
        progress_token: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.ensure_node(from_id)
        self.ensure_node(to_id)
        digest = payload_hash_value or payload_hash(payload)
        self.trace.handoffs.append(
            HandoffEvent(
                from_id=from_id,
                to_id=to_id,
                payload_hash=digest,
                reason=reason,
                progress_token=progress_token,
                metadata=dict(metadata or {}),
            )
        )

    def ingest_simulated(self, handoffs: list[dict[str, Any]]) -> None:
        for item in handoffs:
            self.record_handoff(
                str(item["from_id"]),
                str(item["to_id"]),
                payload=item.get("payload"),
                payload_hash_value=item.get("payload_hash"),
                reason=str(item.get("reason") or ""),
                progress_token=item.get("progress_token"),
                metadata=dict(item.get("metadata") or {}),
            )

    def ingest_delegations(self, parent_id: str, delegations: list[dict[str, Any]]) -> None:
        for item in delegations:
            target = str(item.get("to_id") or item.get("agent_id") or "")
            if not target:
                continue
            self.record_handoff(
                parent_id,
                target,
                payload=item.get("payload"),
                reason=str(item.get("reason") or "delegation"),
                progress_token=item.get("progress_token"),
            )

    def to_dict(self) -> dict[str, Any]:
        return self.trace.to_dict()
