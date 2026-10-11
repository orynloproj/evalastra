from __future__ import annotations

import asyncio
import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.env.protocols import (
    EnvironmentSnapshot,
    EnvironmentSpec,
    ExecResult,
    SandboxHandle,
    SandboxNotConfigured,
)
from app.env.snapshot import snapshot_directory


class DockerSandboxRuntime:
    """Docker Engine-backed sandbox. Requires optional dependency `docker`."""

    def __init__(self, *, default_image: str = "python:3.12-slim") -> None:
        self.default_image = default_image
        self._handles: dict[str, dict[str, Any]] = {}

    def _client(self) -> Any:
        try:
            import docker  # type: ignore[import-untyped]
        except ImportError as exc:  # pragma: no cover - exercised when extra missing
            raise SandboxNotConfigured(
                "Docker SDK is not installed. Install with: pip install 'evalastra-backend[env]'"
            ) from exc
        try:
            return docker.from_env()
        except Exception as exc:  # noqa: BLE001
            raise SandboxNotConfigured(f"Docker engine is unavailable: {exc}") from exc

    async def start(self, spec: EnvironmentSpec) -> SandboxHandle:
        return await asyncio.to_thread(self._start_sync, spec)

    def _start_sync(self, spec: EnvironmentSpec) -> SandboxHandle:
        client = self._client()
        workdir = Path(tempfile.mkdtemp(prefix="evalastra-sandbox-"))
        for rel, content in spec.seed_files.items():
            target = workdir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        image = spec.image or self.default_image
        container = client.containers.run(
            image=image,
            command=["sleep", "infinity"],
            detach=True,
            remove=False,
            network_mode="none" if not spec.network_enabled else "bridge",
            environment=spec.env_vars,
            volumes={str(workdir): {"bind": spec.workspace_path, "mode": "rw"}},
            working_dir=spec.workspace_path,
            mem_limit=f"{spec.memory_mb}m",
            nano_cpus=int(spec.cpus * 1e9),
        )
        handle = SandboxHandle(id=str(uuid.uuid4()), workspace_path=spec.workspace_path)
        self._handles[handle.id] = {
            "container": container,
            "workdir": workdir,
            "spec": spec,
        }
        return handle

    async def exec(self, handle: SandboxHandle, command: str, *, timeout_s: float = 30.0) -> ExecResult:
        return await asyncio.to_thread(self._exec_sync, handle, command, timeout_s)

    def _exec_sync(self, handle: SandboxHandle, command: str, timeout_s: float) -> ExecResult:
        state = self._require(handle)
        container = state["container"]
        result = container.exec_run(["/bin/sh", "-lc", command], demux=True)
        stdout_b, stderr_b = result.output if isinstance(result.output, tuple) else (result.output, b"")
        stdout = (stdout_b or b"").decode("utf-8", errors="replace")
        stderr = (stderr_b or b"").decode("utf-8", errors="replace")
        # docker SDK has no per-exec timeout; callers should keep commands short
        _ = timeout_s
        return ExecResult(exit_code=int(result.exit_code), stdout=stdout, stderr=stderr)

    async def snapshot(self, handle: SandboxHandle) -> EnvironmentSnapshot:
        return await asyncio.to_thread(self._snapshot_sync, handle)

    def _snapshot_sync(self, handle: SandboxHandle) -> EnvironmentSnapshot:
        state = self._require(handle)
        workdir: Path = state["workdir"]
        spec: EnvironmentSpec = state["spec"]
        hashes = snapshot_directory(workdir)
        git_status = None
        git_diff = None
        status = self._exec_sync(handle, "git status --porcelain", 10.0)
        if status.exit_code == 0:
            git_status = status.stdout
            diff = self._exec_sync(handle, "git diff", 10.0)
            if diff.exit_code == 0:
                git_diff = diff.stdout
        db_results: dict[str, Any] = {}
        for probe in spec.db_probes:
            key = str(probe.get("key") or probe.get("sql") or "query")
            command = str(probe.get("command") or "")
            if not command:
                continue
            result = self._exec_sync(handle, command, 15.0)
            db_results[key] = result.stdout.strip() if result.exit_code == 0 else None
        return EnvironmentSnapshot(
            file_hashes=hashes,
            git_status=git_status,
            git_diff=git_diff,
            db_results=db_results,
        )

    async def stop(self, handle: SandboxHandle) -> None:
        await asyncio.to_thread(self._stop_sync, handle)

    def _stop_sync(self, handle: SandboxHandle) -> None:
        state = self._handles.pop(handle.id, None)
        if state is None:
            return
        container = state["container"]
        try:
            container.kill()
        except Exception:  # noqa: BLE001
            pass
        try:
            container.remove(force=True)
        except Exception:  # noqa: BLE001
            pass
        workdir: Path = state["workdir"]
        for path in sorted(workdir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink(missing_ok=True)
            elif path.is_dir():
                path.rmdir()
        workdir.rmdir()

    def _require(self, handle: SandboxHandle) -> dict[str, Any]:
        state = self._handles.get(handle.id)
        if state is None:
            raise SandboxNotConfigured(f"Unknown sandbox handle: {handle.id}")
        return state
