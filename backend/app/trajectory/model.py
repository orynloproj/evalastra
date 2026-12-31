"""Unified trajectory model for offline turns and agent Langfuse observations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class TrajectoryStep:
    id: str
    type: str  # message | tool | generation | span | event | handoff
    name: str
    input: Any = None
    output: Any = None
    start_time: str | None = None
    end_time: str | None = None
    latency_ms: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Trajectory:
    source: str
    trace_id: str | None = None
    session_id: str | None = None
    input: Any = None
    output: Any = None
    steps: list[TrajectoryStep] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "trace_id": self.trace_id,
            "session_id": self.session_id,
            "input": self.input,
            "output": self.output,
            "steps": [step.as_dict() for step in self.steps],
            "metadata": self.metadata,
        }


def _obs_type(raw: str | None) -> str:
    value = (raw or "SPAN").upper()
    mapping = {
        "GENERATION": "generation",
        "SPAN": "span",
        "EVENT": "event",
        "TOOL": "tool",
        "AGENT": "span",
        "CHAIN": "span",
        "RETRIEVER": "tool",
    }
    return mapping.get(value, value.lower())


def normalize_langfuse_trace(raw: Any) -> dict[str, Any]:
    """Normalize Langfuse SDK trace / dict into unified Trajectory dict."""
    if raw is None:
        return Trajectory(source="agent_langfuse").as_dict()
    if hasattr(raw, "dict"):
        data = raw.dict()
    elif hasattr(raw, "model_dump"):
        data = raw.model_dump()
    elif isinstance(raw, dict):
        data = raw
    else:
        data = {
            "id": getattr(raw, "id", None),
            "session_id": getattr(raw, "sessionId", None) or getattr(raw, "session_id", None),
            "input": getattr(raw, "input", None),
            "output": getattr(raw, "output", None),
            "metadata": getattr(raw, "metadata", None) or {},
            "observations": getattr(raw, "observations", None) or [],
        }

    observations = data.get("observations") or data.get("observationsList") or []
    steps: list[TrajectoryStep] = []
    for index, obs in enumerate(observations):
        if hasattr(obs, "dict"):
            item = obs.dict()
        elif hasattr(obs, "model_dump"):
            item = obs.model_dump()
        elif isinstance(obs, dict):
            item = obs
        else:
            item = {
                "id": getattr(obs, "id", str(index)),
                "type": getattr(obs, "type", "SPAN"),
                "name": getattr(obs, "name", ""),
                "input": getattr(obs, "input", None),
                "output": getattr(obs, "output", None),
                "startTime": getattr(obs, "start_time", None) or getattr(obs, "startTime", None),
                "endTime": getattr(obs, "end_time", None) or getattr(obs, "endTime", None),
                "metadata": getattr(obs, "metadata", None) or {},
            }
        name = str(item.get("name") or item.get("type") or f"step-{index}")
        step_type = _obs_type(str(item.get("type") or "SPAN"))
        if "tool" in name.lower() or step_type == "tool":
            step_type = "tool"
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        steps.append(
            TrajectoryStep(
                id=str(item.get("id") or index),
                type=step_type,
                name=name,
                input=item.get("input"),
                output=item.get("output"),
                start_time=str(item.get("startTime") or item.get("start_time") or "") or None,
                end_time=str(item.get("endTime") or item.get("end_time") or "") or None,
                metadata=meta or {},
            )
        )

    tags = data.get("tags") or []
    metadata = dict(data.get("metadata") or {})
    if tags:
        metadata["tags"] = tags
    for key in ("experiment_id", "variant", "experimentId"):
        if key in metadata:
            metadata[key] = metadata[key]

    return Trajectory(
        source="agent_langfuse",
        trace_id=str(data.get("id") or data.get("trace_id") or "") or None,
        session_id=str(data.get("session_id") or data.get("sessionId") or "") or None,
        input=data.get("input"),
        output=data.get("output"),
        steps=steps,
        metadata=metadata,
    ).as_dict()


def trajectory_from_turns(
    turns: list[dict[str, Any]],
    *,
    session_id: str | None = None,
    trace_id: str | None = None,
    external: dict[str, Any] | None = None,
) -> dict[str, Any]:
    steps: list[TrajectoryStep] = []
    for turn in turns:
        steps.append(
            TrajectoryStep(
                id=f"turn-{turn.get('turn_index', len(steps))}",
                type="message",
                name=f"turn_{turn.get('turn_index', 0)}",
                input=turn.get("request") or turn.get("request_payload"),
                output=turn.get("response") or turn.get("response_payload") or turn.get("normalized_response"),
                latency_ms=turn.get("latency_ms"),
                metadata={"status": turn.get("status")},
            )
        )
    if external and external.get("steps"):
        for item in external["steps"]:
            steps.append(
                TrajectoryStep(
                    id=str(item.get("id") or len(steps)),
                    type=str(item.get("type") or "span"),
                    name=str(item.get("name") or "step"),
                    input=item.get("input"),
                    output=item.get("output"),
                    start_time=item.get("start_time"),
                    end_time=item.get("end_time"),
                    latency_ms=item.get("latency_ms"),
                    metadata=item.get("metadata") or {},
                )
            )
    return Trajectory(
        source="local+agent_langfuse" if external else "local",
        trace_id=trace_id or (external or {}).get("trace_id"),
        session_id=session_id or (external or {}).get("session_id"),
        input=(external or {}).get("input"),
        output=(external or {}).get("output"),
        steps=steps,
        metadata=(external or {}).get("metadata") or {},
    ).as_dict()


def tool_names(trajectory: dict[str, Any] | None) -> list[str]:
    if not trajectory:
        return []
    names: list[str] = []
    for step in trajectory.get("steps") or []:
        if step.get("type") == "tool" or "tool" in str(step.get("name") or "").lower():
            names.append(str(step.get("name")))
    return names
