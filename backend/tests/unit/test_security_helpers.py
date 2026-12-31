import pytest

from app.adapters.http_invoker import resolve_invoke_url
from app.adapters.mapping import build_request_body, extract_path, validate_mapping
from app.adapters.ssrf import validate_endpoint_url
from app.core.errors import AppError
from app.core.permissions import role_allows
from app.core.security import redact


def test_viewer_cannot_run_evaluations_or_decide_hitl():
    assert role_allows("viewer", "evaluations:read") is True
    assert role_allows("viewer", "evaluations:run") is False
    assert role_allows("viewer", "hitl:decide") is False
    assert role_allows("developer", "evaluations:run") is True
    assert role_allows("reviewer", "hitl:decide") is True
    assert role_allows("team_admin", "members:manage") is True


def test_mapping_rejects_code_and_unknown_placeholders():
    body = build_request_body({"body_template": {"message": "{{input}}"}}, {"input": "hello"})
    assert body == {"message": "hello"}
    assert extract_path({"answer": {"text": "Paris"}}, "$.answer.text") == "Paris"
    with pytest.raises(AppError):
        validate_mapping({"body_template": {"message": "{{__import__}}"}}, field_name="request_mapping")


def test_ssrf_blocks_metadata_and_unlisted_hosts():
    with pytest.raises(AppError) as metadata:
        validate_endpoint_url("http://169.254.169.254/latest")
    assert metadata.value.code == "ssrf_blocked"
    with pytest.raises(AppError) as unlisted:
        validate_endpoint_url("https://example.com/agent")
    assert unlisted.value.code == "host_not_allowlisted"
    validate_endpoint_url("http://localhost:8090/v1/qa")


def test_redaction():
    assert redact({"authorization": "secret", "message": "hi"})["authorization"] == "[redacted]"


def test_resolve_invoke_url_rewrites_local_mock_port(monkeypatch):
    from app.core import config

    monkeypatch.setenv("MOCK_AGENT_URL", "http://mock-agent:8090")
    monkeypatch.setenv("HOST_AGENT_URL", "http://192.168.5.2:8765")
    monkeypatch.setenv("ENVIRONMENT", "development")
    config.get_settings.cache_clear()
    assert resolve_invoke_url("http://localhost:8090/v1/qa") == "http://mock-agent:8090/v1/qa"
    assert resolve_invoke_url("http://127.0.0.1:8090/v1/qa") == "http://mock-agent:8090/v1/qa"
    assert resolve_invoke_url("http://127.0.0.1:8765/api/ask") == "http://192.168.5.2:8765/api/ask"
    config.get_settings.cache_clear()
