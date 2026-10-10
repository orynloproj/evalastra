import time
from typing import Any

import httpx

from app.adapters.mapping import build_request_body, extract_path
from app.adapters.ssrf import validate_endpoint_url
from app.core.errors import AppError
from app.core.security import decrypt_secret, redact

MAX_RESPONSE_BYTES = 1_000_000


class InvokeResult:
    def __init__(
        self,
        *,
        status_code: int,
        payload: Any,
        text: str,
        latency_ms: int,
        request_body: dict[str, Any],
        error: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.payload = payload
        self.text = text
        self.latency_ms = latency_ms
        self.request_body = request_body
        self.error = error


def auth_headers(version: dict[str, Any]) -> dict[str, str]:
    auth_type = version.get("auth_type") or "none"
    if auth_type == "none":
        return {}
    secret = version.get("secret_plaintext")
    if secret is None and version.get("secret_ciphertext"):
        secret = decrypt_secret(version["secret_ciphertext"])
    if not secret:
        raise AppError("missing_secret", "Agent authentication secret is not configured", 400)
    if auth_type == "bearer":
        return {"Authorization": f"Bearer {secret}"}
    if auth_type == "api_key":
        header = version.get("secret_header_name") or "X-API-Key"
        return {header: secret}
    if auth_type == "basic":
        return {"Authorization": f"Basic {secret}"}
    raise AppError("invalid_auth", "Unsupported authentication type", 400)


def normalize_response(payload: Any, mapping: dict[str, Any]) -> str:
    path = (mapping or {}).get("text_path") or "answer"
    value = extract_path(payload, path) if isinstance(payload, dict) else payload
    if value is None and isinstance(payload, dict):
        value = payload.get("answer") or payload.get("message") or payload
    if isinstance(value, (dict, list)):
        import json

        return json.dumps(value, sort_keys=True)
    return "" if value is None else str(value)


async def invoke_agent(
    version: dict[str, Any],
    values: dict[str, Any],
    *,
    url: str | None = None,
    mapping: dict[str, Any] | None = None,
    client: httpx.AsyncClient | None = None,
) -> InvokeResult:
    target = url or version["endpoint_url"]
    validate_endpoint_url(target)
    body = build_request_body(mapping if mapping is not None else version.get("request_mapping") or {}, values)
    headers = {"Content-Type": "application/json", **auth_headers(version)}
    timeout = float(version.get("timeout_seconds") or 30)
    method = (version.get("http_method") or "POST").upper()
    started = time.perf_counter()

    async def _send(http: httpx.AsyncClient) -> httpx.Response:
        return await http.request(method, target, json=body, headers=headers)

    try:
        if client is not None:
            response = await _send(client)
        else:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as http:
                response = await _send(http)
    except httpx.TimeoutException:
        latency = int((time.perf_counter() - started) * 1000)
        return InvokeResult(
            status_code=0,
            payload={},
            text="",
            latency_ms=latency,
            request_body=redact(body),
            error="timeout",
        )
    except httpx.HTTPError as exc:
        latency = int((time.perf_counter() - started) * 1000)
        return InvokeResult(
            status_code=0,
            payload={},
            text="",
            latency_ms=latency,
            request_body=redact(body),
            error=f"connection_error: {exc.__class__.__name__}",
        )
    latency = int((time.perf_counter() - started) * 1000)
    raw = response.content
    if len(raw) > MAX_RESPONSE_BYTES:
        return InvokeResult(
            status_code=response.status_code,
            payload={},
            text="",
            latency_ms=latency,
            request_body=redact(body),
            error="response_too_large",
        )
    if response.is_redirect:
        return InvokeResult(
            status_code=response.status_code,
            payload={},
            text="",
            latency_ms=latency,
            request_body=redact(body),
            error="redirect_blocked",
        )
    try:
        payload = response.json()
    except Exception:  # noqa: BLE001
        payload = {"text": response.text[:4000]}
    if response.status_code >= 400:
        return InvokeResult(
            status_code=response.status_code,
            payload=payload if isinstance(payload, dict) else {"text": payload},
            text=normalize_response(payload, version.get("response_mapping") or {}),
            latency_ms=latency,
            request_body=redact(body),
            error=f"http_{response.status_code}",
        )
    as_dict = payload if isinstance(payload, dict) else {"text": payload}
    return InvokeResult(
        status_code=response.status_code,
        payload=as_dict,
        text=normalize_response(as_dict, version.get("response_mapping") or {}),
        latency_ms=latency,
        request_body=redact(body),
    )
