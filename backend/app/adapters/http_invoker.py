import time
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx

from app.adapters.mapping import build_request_body, extract_path
from app.adapters.ssrf import validate_endpoint_url
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import decrypt_secret, redact

MAX_RESPONSE_BYTES = 1_000_000


def resolve_invoke_url(url: str) -> str:
    """In development Compose, rewrite host-local URLs to reachable service/host addresses."""
    settings = get_settings()
    if settings.environment != "development":
        return url
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in {"localhost", "127.0.0.1"}:
        return url
    request_port = parsed.port or (443 if parsed.scheme == "https" else 80)

    mock = urlparse(settings.mock_agent_url)
    mock_port = mock.port or (443 if mock.scheme == "https" else 80)
    if request_port == mock_port:
        mock_host = mock.hostname or "mock-agent"
        netloc = f"{mock_host}:{mock_port}" if mock.port else mock_host
        return urlunparse(parsed._replace(scheme=mock.scheme or parsed.scheme, netloc=netloc))

    if settings.host_agent_url:
        host_base = urlparse(settings.host_agent_url)
        host_port = host_base.port or (443 if host_base.scheme == "https" else 80)
        if request_port == host_port and host_base.hostname:
            netloc = f"{host_base.hostname}:{host_port}" if host_base.port else host_base.hostname
            return urlunparse(
                parsed._replace(scheme=host_base.scheme or parsed.scheme, netloc=netloc)
            )
    return url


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
    configured = url or version["endpoint_url"]
    target = resolve_invoke_url(configured)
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
            error=f"timeout calling {target}",
        )
    except httpx.HTTPError as exc:
        latency = int((time.perf_counter() - started) * 1000)
        hint = ""
        host = (urlparse(target).hostname or "").lower()
        if host in {"localhost", "127.0.0.1"}:
            hint = f" — from Docker use {get_settings().mock_agent_url.rstrip('/')}/v1/qa for the Compose mock agent"
        return InvokeResult(
            status_code=0,
            payload={},
            text="",
            latency_ms=latency,
            request_body=redact(body),
            error=f"connection_error: {exc.__class__.__name__} calling {target}{hint}",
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
