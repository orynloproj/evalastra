"""Sandbox and stateful environment engine."""

from app.env.assertions import evaluate_env_assertions
from app.env.e2b_runtime import E2BSandboxRuntime
from app.env.protocols import (
    EnvironmentDiff,
    EnvironmentSnapshot,
    EnvironmentSpec,
    ExecResult,
    SandboxHandle,
    SandboxNotConfigured,
    SandboxRuntime,
)
from app.env.session import SandboxSession, runtime_from_config, spec_from_config
from app.env.snapshot import diff_snapshots, snapshot_from_files

__all__ = [
    "E2BSandboxRuntime",
    "EnvironmentDiff",
    "EnvironmentSnapshot",
    "EnvironmentSpec",
    "ExecResult",
    "SandboxHandle",
    "SandboxNotConfigured",
    "SandboxRuntime",
    "SandboxSession",
    "diff_snapshots",
    "evaluate_env_assertions",
    "runtime_from_config",
    "snapshot_from_files",
    "spec_from_config",
]
