"""AgentInvoker protocol: HTTP live invoke and Replay from stored trajectories."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.adapters.http_invoker import InvokeResult, invoke_agent


@dataclass
class InvokerCapabilities:
    tools: bool = False
    streaming: bool = False
    hitl: bool = False
    multi_agent: bool = False
    replay: bool = False


class AgentInvoker(Protocol):
    capabilities: InvokerCapabilities

    async def invoke(self, version: dict[str, Any], values: dict[str, Any], **kwargs: Any) -> InvokeResult: ...


class HttpAgentInvoker:
    capabilities = InvokerCapabilities(hitl=True)

    async def invoke(self, version: dict[str, Any], values: dict[str, Any], **kwargs: Any) -> InvokeResult:
        return await invoke_agent(version, values, url=kwargs.get("url"), mapping=kwargs.get("mapping"))


class ReplayAgentInvoker:
    """Replays normalized responses from a stored trajectory without calling the agent."""

    capabilities = InvokerCapabilities(replay=True)

    def __init__(self, trajectory: dict[str, Any] | None = None) -> None:
        self.trajectory = trajectory or {}
        self._index = 0

    async def invoke(self, version: dict[str, Any], values: dict[str, Any], **kwargs: Any) -> InvokeResult:
        steps = [
            step
            for step in (self.trajectory.get("steps") or [])
            if step.get("type") in {"message", "generation"} or step.get("output") is not None
        ]
        step = steps[self._index] if self._index < len(steps) else None
        self._index += 1
        if step is None:
            return InvokeResult(
                status_code=0,
                payload={},
                text="",
                latency_ms=0,
                request_body=values,
                error="replay_exhausted",
            )
        output = step.get("output")
        if isinstance(output, dict):
            payload = output
            text = str(output.get("answer") or output.get("text") or output.get("content") or "")
        else:
            text = str(output or "")
            payload = {"answer": text, "status": "OK"}
        return InvokeResult(
            status_code=200,
            payload=payload,
            text=text,
            latency_ms=int(step.get("latency_ms") or 0),
            request_body=values,
            error=None,
        )


def get_invoker(mode: str = "live", trajectory: dict[str, Any] | None = None) -> AgentInvoker:
    if mode == "replay":
        return ReplayAgentInvoker(trajectory)
    return HttpAgentInvoker()
