from typing import Any

from app.core.security import decrypt_secret


class LangfuseSyncError(Exception):
    pass


class LangfuseAdapter:
    """Uses documented Langfuse Python SDK 2.x trace, score, and dataset methods."""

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
            # Dataset may already exist. Item creation is the required write.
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
