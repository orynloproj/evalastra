"""Langfuse integration: agent pull vs team push-only."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.security import decrypt_secret
from app.trajectory.model import normalize_langfuse_trace


class LangfuseSyncError(Exception):
    pass


class LangfusePullError(Exception):
    pass


class LangfuseAdapter:
    """Team push client. Must not expose fetch/list (push-only)."""

    def __init__(self, config: dict[str, Any] | None) -> None:
        self.config = config or {}
        self.client: Any = None
        enabled = bool(self.config.get("enabled"))
        public_key = self.config.get("public_key") or ""
        secret = self.config.get("secret")
        host = self.config.get("host") or None
        if enabled and public_key and secret:
            from langfuse import Langfuse

            self.client = Langfuse(public_key=public_key, secret_key=secret, host=host)

    @classmethod
    def from_row(cls, row: Any) -> "LangfuseAdapter":
        return cls.from_team_row(row)

    @classmethod
    def from_team_row(cls, row: Any) -> "LangfuseAdapter":
        if row is None or not row.enabled:
            return cls({"enabled": False})
        secret = decrypt_secret(row.secret_ciphertext) if row.secret_ciphertext else None
        return cls(
            {
                "enabled": True,
                "public_key": row.public_key,
                "secret": secret,
                "host": row.host or None,
                "project_name": row.project_name,
            }
        )

    @property
    def configured(self) -> bool:
        return self.client is not None

    def sync_trace(self, trace: dict[str, Any]) -> str:
        if self.client is None:
            raise LangfuseSyncError("Langfuse is not configured")
        try:
            created = self.client.trace(
                id=trace["trace_id"],
                name=trace.get("name") or "agent-evaluation",
                input=trace.get("input"),
                output=trace.get("output"),
                metadata=trace.get("metadata") or {},
                session_id=trace.get("session_id"),
                tags=trace.get("tags") or ["evalastra"],
            )
            for score in trace.get("scores") or []:
                created.score(
                    name=score["name"],
                    value=score["value"],
                    comment=score.get("comment"),
                )
            self.client.flush()
            return str(getattr(created, "id", trace["trace_id"]))
        except Exception as exc:  # noqa: BLE001
            raise LangfuseSyncError(str(exc)) from exc

    def sync_dataset_item(self, dataset_name: str, item: dict[str, Any]) -> None:
        if self.client is None:
            raise LangfuseSyncError("Langfuse is not configured")
        try:
            self.client.create_dataset(name=dataset_name)
        except Exception:
            pass
        try:
            self.client.create_dataset_item(
                dataset_name=dataset_name,
                input=item.get("input"),
                expected_output=item.get("expected_output"),
                metadata=item.get("metadata") or {},
            )
            self.client.flush()
        except Exception as exc:  # noqa: BLE001
            raise LangfuseSyncError(str(exc)) from exc


class LangfusePullAdapter:
    """Agent Langfuse pull client — fetch traces only; never used for team export."""

    def __init__(self, config: dict[str, Any] | None) -> None:
        self.config = config or {}
        self.client: Any = None
        enabled = bool(self.config.get("enabled"))
        public_key = self.config.get("public_key") or ""
        secret = self.config.get("secret")
        host = self.config.get("host") or None
        if enabled and public_key and secret:
            from langfuse import Langfuse

            self.client = Langfuse(public_key=public_key, secret_key=secret, host=host)

    @classmethod
    def from_agent_version(cls, version: Any) -> "LangfusePullAdapter":
        if version is None or not getattr(version, "langfuse_enabled", False):
            return cls({"enabled": False})
        secret = None
        if getattr(version, "langfuse_secret_ciphertext", None):
            secret = decrypt_secret(version.langfuse_secret_ciphertext)
        return cls(
            {
                "enabled": True,
                "public_key": version.langfuse_public_key or "",
                "secret": secret,
                "host": version.langfuse_host or None,
                "project_name": version.langfuse_project_name or "",
                "trace_id_path": version.langfuse_trace_id_path,
            }
        )

    @classmethod
    def from_version_dict(cls, version: dict[str, Any]) -> "LangfusePullAdapter":
        if not version.get("langfuse_enabled"):
            return cls({"enabled": False})
        secret = version.get("langfuse_secret_plaintext")
        if secret is None and version.get("langfuse_secret_ciphertext"):
            secret = decrypt_secret(version["langfuse_secret_ciphertext"])
        return cls(
            {
                "enabled": True,
                "public_key": version.get("langfuse_public_key") or "",
                "secret": secret,
                "host": version.get("langfuse_host") or None,
                "project_name": version.get("langfuse_project_name") or "",
                "trace_id_path": version.get("langfuse_trace_id_path"),
            }
        )

    @property
    def configured(self) -> bool:
        return self.client is not None

    def auth_check(self) -> bool:
        if self.client is None:
            return False
        try:
            if hasattr(self.client, "auth_check"):
                return bool(self.client.auth_check())
            return True
        except Exception as exc:  # noqa: BLE001
            raise LangfusePullError(str(exc)) from exc

    def get_trace(self, trace_id: str) -> dict[str, Any]:
        if self.client is None:
            raise LangfusePullError("Agent Langfuse is not configured")
        try:
            if hasattr(self.client, "fetch_trace"):
                result = self.client.fetch_trace(trace_id)
                data = getattr(result, "data", result)
            else:
                data = self.client.get_trace(trace_id)
            return normalize_langfuse_trace(data)
        except Exception as exc:  # noqa: BLE001
            raise LangfusePullError(str(exc)) from exc

    def list_traces(
        self,
        *,
        session_id: str | None = None,
        from_timestamp: datetime | None = None,
        to_timestamp: datetime | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        if self.client is None:
            raise LangfusePullError("Agent Langfuse is not configured")
        try:
            kwargs: dict[str, Any] = {"limit": limit}
            if session_id:
                kwargs["session_id"] = session_id
            if from_timestamp:
                kwargs["from_timestamp"] = from_timestamp
            if to_timestamp:
                kwargs["to_timestamp"] = to_timestamp
            if hasattr(self.client, "fetch_traces"):
                result = self.client.fetch_traces(**kwargs)
                rows = getattr(result, "data", result) or []
            else:
                rows = self.client.get_traces(**kwargs) or []
            return [normalize_langfuse_trace(row) for row in rows]
        except Exception as exc:  # noqa: BLE001
            raise LangfusePullError(str(exc)) from exc
