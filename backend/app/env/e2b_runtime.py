from __future__ import annotations

from app.env.protocols import (
    EnvironmentSnapshot,
    EnvironmentSpec,
    ExecResult,
    SandboxHandle,
    SandboxNotConfigured,
)


class E2BSandboxRuntime:
    """Stub for E2B microVM sandboxing. Implement when e2b extra is configured."""

    def __init__(self, *, api_key: str | None = None) -> None:
        self.api_key = api_key

    async def start(self, spec: EnvironmentSpec) -> SandboxHandle:
        raise SandboxNotConfigured(
            "E2B runtime is not configured. Set E2B_API_KEY and install the e2b extra."
        )

    async def exec(self, handle: SandboxHandle, command: str, *, timeout_s: float = 30.0) -> ExecResult:
        raise SandboxNotConfigured("E2B runtime is not configured.")

    async def snapshot(self, handle: SandboxHandle) -> EnvironmentSnapshot:
        raise SandboxNotConfigured("E2B runtime is not configured.")

    async def stop(self, handle: SandboxHandle) -> None:
        raise SandboxNotConfigured("E2B runtime is not configured.")
