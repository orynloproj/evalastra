from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class SandboxNotConfigured(RuntimeError):
    """Raised when a sandbox backend is requested but not available."""


@dataclass(slots=True)
class EnvironmentSpec:
    image: str
    workspace_path: str = "/workspace"
    env_vars: dict[str, str] = field(default_factory=dict)
    seed_files: dict[str, str] = field(default_factory=dict)
    memory_mb: int = 512
    cpus: float = 1.0
    network_enabled: bool = False
    reuse_session: bool = False
    db_probes: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class SandboxHandle:
    id: str
    workspace_path: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str


@dataclass(slots=True)
class EnvironmentSnapshot:
    file_hashes: dict[str, str] = field(default_factory=dict)
    git_status: str | None = None
    git_diff: str | None = None
    db_results: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EnvironmentDiff:
    created: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    git_diff: str | None = None
    db_deltas: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "created": list(self.created),
            "modified": list(self.modified),
            "deleted": list(self.deleted),
            "git_diff": self.git_diff,
            "db_deltas": dict(self.db_deltas),
        }


class SandboxRuntime(Protocol):
    async def start(self, spec: EnvironmentSpec) -> SandboxHandle: ...

    async def exec(self, handle: SandboxHandle, command: str, *, timeout_s: float = 30.0) -> ExecResult: ...

    async def snapshot(self, handle: SandboxHandle) -> EnvironmentSnapshot: ...

    async def stop(self, handle: SandboxHandle) -> None: ...
