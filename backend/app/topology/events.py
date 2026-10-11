from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class AgentNode:
    id: str
    role: str = "agent"
    agent_version_id: str | None = None
    endpoint: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class HandoffEvent:
    from_id: str
    to_id: str
    payload_hash: str
    reason: str = ""
    progress_token: str | None = None
    ts: datetime = field(default_factory=_now)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class InvokeEvent:
    agent_id: str
    turn_id: str | None = None
    error: str | None = None
    ts: datetime = field(default_factory=_now)
    metadata: dict[str, Any] = field(default_factory=dict)
