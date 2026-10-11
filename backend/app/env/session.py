from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.env.protocols import EnvironmentDiff, EnvironmentSpec, SandboxRuntime
from app.env.snapshot import diff_snapshots


@dataclass
class SandboxSession:
    runtime: SandboxRuntime
    spec: EnvironmentSpec
    handle: Any = None
    before: Any = None
    after: Any = None
    diff: EnvironmentDiff | None = None

    async def __aenter__(self) -> SandboxSession:
        self.handle = await self.runtime.start(self.spec)
        self.before = await self.runtime.snapshot(self.handle)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        try:
            if self.handle is not None:
                self.after = await self.runtime.snapshot(self.handle)
                if self.before is not None and self.after is not None:
                    self.diff = diff_snapshots(self.before, self.after)
        finally:
            if self.handle is not None:
                await self.runtime.stop(self.handle)

    def diff_dict(self) -> dict[str, Any]:
        return self.diff.to_dict() if self.diff else {}


def runtime_from_config(config: dict[str, Any], *, default_image: str) -> SandboxRuntime:
    backend = str(config.get("backend") or "docker").lower()
    if backend == "e2b":
        from app.env.e2b_runtime import E2BSandboxRuntime

        return E2BSandboxRuntime(api_key=config.get("api_key"))
    from app.env.docker_runtime import DockerSandboxRuntime

    return DockerSandboxRuntime(default_image=str(config.get("image") or default_image))


def spec_from_config(config: dict[str, Any], *, default_image: str) -> EnvironmentSpec:
    return EnvironmentSpec(
        image=str(config.get("image") or default_image),
        workspace_path=str(config.get("workspace_path") or "/workspace"),
        env_vars=dict(config.get("env_vars") or {}),
        seed_files=dict(config.get("seed_files") or {}),
        memory_mb=int(config.get("memory_mb") or 512),
        cpus=float(config.get("cpus") or 1.0),
        network_enabled=bool(config.get("network_enabled") or False),
        reuse_session=bool(config.get("reuse_session") or False),
        db_probes=list(config.get("db_probes") or []),
    )
