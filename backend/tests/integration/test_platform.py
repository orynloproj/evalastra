import importlib.util
import threading
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.adapters.langfuse_adapter import LangfuseAdapter, LangfuseSyncError
from app.core.db import session_scope
from app.core.security import hash_password
from app.main import app
from app.models import Organization, OrganizationMembership, OutboxEvent, Team, TeamMembership, User

ROOT = Path(__file__).resolve().parents[3]
MOCK_PORT = 8099


def _load_mock():
    spec = importlib.util.spec_from_file_location("mock_agent_app", ROOT / "mock-agent" / "app.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mock_agent():
    module = _load_mock()
    config = uvicorn.Config(module.app, host="127.0.0.1", port=MOCK_PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        if server.started:
            break
        thread.join(0.1)
    yield module
    server.should_exit = True


@pytest.fixture
async def client(admin_engine, mock_agent):
    async with session_scope(admin=True) as session:
        org = Organization(name="Acme", slug=f"acme-{uuid4().hex[:8]}", is_demo=True)
        other = Organization(name="Other", slug=f"other-{uuid4().hex[:8]}", is_demo=True)
        session.add_all([org, other])
        await session.flush()
        password = hash_password("DemoPass123!")
        alice = User(email=f"alice-{uuid4().hex[:6]}@demo.agenteval", full_name="Alice", password_hash=password, is_demo=True)
        bob = User(email=f"bob-{uuid4().hex[:6]}@demo.agenteval", full_name="Bob", password_hash=password, is_demo=True)
        charlie = User(email=f"charlie-{uuid4().hex[:6]}@demo.agenteval", full_name="Charlie", password_hash=password, is_demo=True)
        dana = User(email=f"dana-{uuid4().hex[:6]}@demo.agenteval", full_name="Dana", password_hash=password, is_demo=True)
        session.add_all([alice, bob, charlie, dana])
        await session.flush()
        team_a = Team(organization_id=org.id, name="Support", slug=f"support-{uuid4().hex[:6]}", is_demo=True)
        team_b = Team(organization_id=org.id, name="Risk", slug=f"risk-{uuid4().hex[:6]}", is_demo=True)
        team_c = Team(organization_id=other.id, name="Ops", slug=f"ops-{uuid4().hex[:6]}", is_demo=True)
        session.add_all([team_a, team_b, team_c])
        await session.flush()
        session.add_all(
            [
                TeamMembership(team_id=team_a.id, user_id=alice.id, role="team_admin"),
                TeamMembership(team_id=team_b.id, user_id=alice.id, role="viewer"),
                TeamMembership(team_id=team_a.id, user_id=bob.id, role="developer"),
                TeamMembership(team_id=team_b.id, user_id=charlie.id, role="reviewer"),
                OrganizationMembership(organization_id=org.id, user_id=dana.id, role="organization_admin"),
            ]
        )
        ids = {
            "alice": alice.email,
            "bob": bob.email,
            "charlie": charlie.email,
            "dana": dana.email,
            "org": str(org.id),
            "team_a": str(team_a.id),
            "team_b": str(team_b.id),
            "team_c": str(team_c.id),
            "alice_id": str(alice.id),
        }
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http, ids


async def _login(http: AsyncClient, email: str) -> str:
    response = await http.post("/api/v1/auth/login", json={"email": email, "password": "DemoPass123!"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert "password" not in body
    refreshed = await http.post("/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    return refreshed.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_memberships_roles_and_cross_team_denial(client):
    http, ids = client
    alice = await _login(http, ids["alice"])
    bob = await _login(http, ids["bob"])
    dana = await _login(http, ids["dana"])
    me = await http.get("/api/v1/me", headers=_auth(alice))
    roles = {item["team_id"]: item["role"] for item in me.json()["memberships"]}
    assert roles[ids["team_a"]] == "team_admin"
    assert roles[ids["team_b"]] == "viewer"
    created = await http.post(
        "/api/v1/teams",
        headers=_auth(dana),
        json={"name": "Growth", "organization_id": ids["org"]},
    )
    assert created.status_code == 201, created.text
    forbidden = await http.post(
        "/api/v1/teams",
        headers=_auth(alice),
        json={"name": "Nope", "organization_id": ids["org"]},
    )
    assert forbidden.status_code == 403
    hidden = await http.get(f"/api/v1/teams/{ids['team_b']}/agents", headers=_auth(bob))
    assert hidden.status_code == 403
    visible = await http.get(f"/api/v1/teams/{ids['team_b']}/agents", headers=_auth(alice))
    assert visible.status_code == 200
    other = await http.get(f"/api/v1/teams/{ids['team_c']}/agents", headers=_auth(alice))
    assert other.status_code == 403


@pytest.mark.asyncio
async def test_rls_hides_other_team_rows(client, admin_engine):
    http, ids = client
    alice = await _login(http, ids["alice"])
    created = await http.post(
        f"/api/v1/teams/{ids['team_a']}/agents",
        headers=_auth(alice),
        json={"name": "QA", "version": "1.0.0", "endpoint_url": f"http://127.0.0.1:{MOCK_PORT}/v1/qa"},
    )
    assert created.status_code == 201, created.text
    async with admin_engine.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE agenteval_app"))
        await conn.execute(text("SELECT set_config('app.user_id', :uid, true)"), {"uid": ids["alice_id"]})
        await conn.execute(text("SELECT set_config('app.team_id', :tid, true)"), {"tid": ids["team_b"]})
        result = await conn.execute(text("SELECT count(*) FROM agents"))
        assert result.scalar_one() == 0


@pytest.mark.asyncio
async def test_evaluation_hitl_and_report(client):
    http, ids = client
    alice = await _login(http, ids["alice"])
    bob = await _login(http, ids["bob"])
    charlie = await _login(http, ids["charlie"])
    headers = _auth(alice)
    agent = await http.post(
        f"/api/v1/teams/{ids['team_a']}/agents",
        headers=headers,
        json={
            "name": "Refund Desk",
            "version": "1.0.0",
            "endpoint_url": f"http://127.0.0.1:{MOCK_PORT}/v1/hitl/act",
            "supports_single_turn": False,
            "supports_hitl": True,
            "resume_endpoint_url": f"http://127.0.0.1:{MOCK_PORT}/v1/hitl/resume",
            "response_mapping": {"text_path": "answer", "status_path": "status"},
        },
    )
    assert agent.status_code == 201, agent.text
    version_id = agent.json()["version"]["id"]
    blocked = await http.post(
        f"/api/v1/teams/{ids['team_a']}/agents",
        headers=headers,
        json={"name": "Bad", "version": "1", "endpoint_url": "http://169.254.169.254/latest"},
    )
    assert blocked.status_code == 400
    suite = await http.post(
        f"/api/v1/teams/{ids['team_a']}/suites",
        headers=headers,
        json={"name": "Refunds", "description": "demo"},
    )
    assert suite.status_code == 201, suite.text
    dataset_version_id = suite.json()["dataset_version_id"]
    dataset_id = suite.json()["dataset_id"]
    imported = await http.post(
        f"/api/v1/teams/{ids['team_a']}/dataset-versions/{dataset_version_id}/import",
        headers=headers,
        json={
            "format": "json",
            "dry_run": False,
            "content": """
            [{
              "name": "Manual refund",
              "case_type": "hitl",
              "input": "Please refund $40",
              "expected": "Refund of 40.0 approved",
              "hitl_spec": {
                "mode": "manual",
                "expected_action": "approve_refund",
                "expected_payload": {"amount": 40.0, "currency": "USD"},
                "expected_resume_behavior": "completed",
                "expected_final_outcome": "refund_approved",
                "expected_final_text": "Refund of 40.0 approved"
              },
              "turns": [{"turn_index": 0, "turn_key": "ask", "user_message": "Please refund $40", "expected_response": "Refund of 40.0 approved"}]
            }]
            """,
        },
    )
    assert imported.status_code == 200, imported.text
    published = await http.post(
        f"/api/v1/teams/{ids['team_a']}/dataset-versions/{dataset_version_id}/publish",
        headers=headers,
    )
    assert published.status_code == 200, published.text
    viewer_blocked = await http.post(
        f"/api/v1/teams/{ids['team_b']}/evaluations",
        headers=headers,
        json={
            "name": "nope",
            "agent_version_id": version_id,
            "dataset_version_id": dataset_version_id,
            "evaluator_keys": ["exact_match"],
        },
    )
    assert viewer_blocked.status_code == 403
    run = await http.post(
        f"/api/v1/teams/{ids['team_a']}/evaluations",
        headers={**headers, "Idempotency-Key": "refund-1"},
        json={
            "name": "Manual refund run",
            "agent_version_id": version_id,
            "dataset_version_id": dataset_version_id,
            "evaluator_keys": ["exact_match", "hitl_approval_trigger", "hitl_final_state"],
            "concurrency": 1,
            "thresholds": {"min_overall_success": 1},
        },
    )
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    pending = None
    for _ in range(40):
        listed = await http.get(f"/api/v1/teams/{ids['team_a']}/hitl/pending", headers=headers)
        assert listed.status_code == 200
        if listed.json()["items"]:
            pending = listed.json()["items"][0]
            break
        await asyncio_sleep()
    assert pending is not None
    cross = await http.post(
        f"/api/v1/teams/{ids['team_b']}/hitl/{pending['id']}/decision",
        headers=_auth(charlie),
        json={"decision": "approve"},
    )
    assert cross.status_code == 404
    bob_denied = await http.post(
        f"/api/v1/teams/{ids['team_a']}/hitl/{pending['id']}/decision",
        headers=_auth(bob),
        json={"decision": "approve"},
    )
    assert bob_denied.status_code == 403
    decided = await http.post(
        f"/api/v1/teams/{ids['team_a']}/hitl/{pending['id']}/decision",
        headers=headers,
        json={"decision": "approve", "comment": "ok"},
    )
    assert decided.status_code == 200, decided.text
    duplicate = await http.post(
        f"/api/v1/teams/{ids['team_a']}/hitl/{pending['id']}/decision",
        headers=headers,
        json={"decision": "approve"},
    )
    assert duplicate.status_code == 409
    report = None
    for _ in range(20):
        response = await http.get(f"/api/v1/teams/{ids['team_a']}/evaluations/{run_id}/report", headers=headers)
        if response.status_code == 200:
            report = response.json()
            break
        await asyncio_sleep()
    assert report is not None
    assert report["run_status"] == "completed"
    assert report["hitl"]["scheduled"] == 1
    csv_response = await http.get(f"/api/v1/teams/{ids['team_a']}/evaluations/{run_id}/report.csv", headers=headers)
    assert csv_response.status_code == 200
    assert "case_name" in csv_response.text
    cases = await http.get(f"/api/v1/teams/{ids['team_a']}/datasets/{dataset_id}/cases", headers=headers)
    assert cases.status_code == 200
    assert cases.json()["total"] == 1


async def asyncio_sleep() -> None:
    import asyncio

    await asyncio.sleep(0.2)


@pytest.mark.asyncio
async def test_single_turn_and_multiturn_against_mock(client):
    http, ids = client
    token = await _login(http, ids["alice"])
    headers = _auth(token)
    qa = await http.post(
        f"/api/v1/teams/{ids['team_a']}/agents",
        headers=headers,
        json={"name": "QA", "version": "1.0.0", "endpoint_url": f"http://127.0.0.1:{MOCK_PORT}/v1/qa"},
    )
    memory = await http.post(
        f"/api/v1/teams/{ids['team_a']}/agents",
        headers=headers,
        json={
            "name": "Memory",
            "version": "1.0.0",
            "endpoint_url": f"http://127.0.0.1:{MOCK_PORT}/v1/conversation",
            "supports_multi_turn": True,
            "session_strategy": "server_managed",
            "request_mapping": {"body_template": {"message": "{{input}}", "session_id": "{{session_id}}"}},
            "response_mapping": {"text_path": "answer", "session_id_path": "session_id"},
        },
    )
    assert qa.status_code == 201 and memory.status_code == 201
    dataset = await http.post(
        f"/api/v1/teams/{ids['team_a']}/datasets",
        headers=headers,
        json={"name": "Core", "description": ""},
    )
    version_id = dataset.json()["version_id"]
    await http.post(
        f"/api/v1/teams/{ids['team_a']}/dataset-versions/{version_id}/cases",
        headers=headers,
        json=[
            {"name": "Capital", "case_type": "single_turn", "input_text": "What is the capital of France?", "expected_output": "Paris"},
            {"name": "Sum", "case_type": "single_turn", "input_text": "What is 2+2?", "expected_output": "4"},
            {
                "name": "Policy",
                "case_type": "single_turn",
                "input_text": "What is the refund policy?",
                "expected_output": '{"method": "original_payment", "window_days": 30}',
            },
        ],
    )
    await http.post(f"/api/v1/teams/{ids['team_a']}/dataset-versions/{version_id}/publish", headers=headers)
    run = await http.post(
        f"/api/v1/teams/{ids['team_a']}/evaluations",
        headers=headers,
        json={
            "name": "Core",
            "agent_version_id": qa.json()["version"]["id"],
            "dataset_version_id": version_id,
            "evaluator_keys": ["exact_match", "numeric_match", "json_fields", "response_latency"],
            "thresholds": {"min_overall_success": 1},
        },
    )
    assert run.status_code == 201, run.text
    report = await _wait_report(http, ids["team_a"], run.json()["id"], headers)
    assert report["overall_success_rate"] == 1
    assert report["release_gate"]["passed"] is True
    memory_set = await http.post(
        f"/api/v1/teams/{ids['team_a']}/datasets",
        headers=headers,
        json={"name": "Memory", "description": ""},
    )
    memory_version = memory_set.json()["version_id"]
    await http.post(
        f"/api/v1/teams/{ids['team_a']}/dataset-versions/{memory_version}/cases",
        headers=headers,
        json=[
            {
                "name": "Remember Ada",
                "case_type": "multi_turn",
                "turns": [
                    {"turn_index": 0, "turn_key": "n", "user_message": "My name is Ada", "expected_response": "Thanks, I noted that."},
                    {"turn_index": 1, "turn_key": "q", "user_message": "What is my name?", "expected_response": "Your name is Ada"},
                ],
            }
        ],
    )
    await http.post(f"/api/v1/teams/{ids['team_a']}/dataset-versions/{memory_version}/publish", headers=headers)
    memory_run = await http.post(
        f"/api/v1/teams/{ids['team_a']}/evaluations",
        headers=headers,
        json={
            "name": "Memory",
            "agent_version_id": memory.json()["version"]["id"],
            "dataset_version_id": memory_version,
            "evaluator_keys": ["exact_match", "context_retention", "conversation_success"],
            "thresholds": {"min_overall_success": 1},
        },
    )
    memory_report = await _wait_report(http, ids["team_a"], memory_run.json()["id"], headers)
    assert memory_report["multi_turn"]["success_rate"] == 1
    assert memory_report["turn_accuracy"]["rate"] == 1


async def _wait_report(http, team_id, run_id, headers):
    for _ in range(40):
        response = await http.get(f"/api/v1/teams/{team_id}/evaluations/{run_id}/report", headers=headers)
        if response.status_code == 200:
            return response.json()
        await asyncio_sleep()
    raise AssertionError("report was not produced")


@pytest.mark.asyncio
async def test_dashboard_reads_real_report(client):
    http, ids = client
    token = await _login(http, ids["alice"])
    summary = await http.get(f"/api/v1/teams/{ids['team_a']}/dashboard/summary", headers=_auth(token))
    assert summary.status_code == 200
    assert "agents" in summary.json()


@pytest.mark.asyncio
async def test_invitation_accepts_without_prior_team_context(client):
    http, ids = client
    token = await _login(http, ids["alice"])
    invited = await http.post(
        f"/api/v1/teams/{ids['team_a']}/invitations",
        headers=_auth(token),
        json={"email": "newcomer@demo.agenteval", "role": "viewer"},
    )
    assert invited.status_code == 201, invited.text
    accepted = await http.post(
        "/api/v1/invitations/accept",
        json={"token": invited.json()["token"], "full_name": "Newcomer", "password": "DemoPass123!"},
    )
    assert accepted.status_code == 200, accepted.text
    logged_in = await _login(http, "newcomer@demo.agenteval")
    me = await http.get("/api/v1/me", headers=_auth(logged_in))
    assert me.status_code == 200
    assert ids["team_a"] in {item["team_id"] for item in me.json()["memberships"]}


@pytest.mark.asyncio
async def test_langfuse_failure_keeps_local_report(client, monkeypatch):
    class Broken:
        configured = True

        def sync_trace(self, trace):
            raise LangfuseSyncError("langfuse down")

    monkeypatch.setattr(LangfuseAdapter, "from_row", classmethod(lambda cls, row: Broken()))
    http, ids = client
    token = await _login(http, ids["alice"])
    headers = _auth(token)
    agent = await http.post(
        f"/api/v1/teams/{ids['team_a']}/agents",
        headers=headers,
        json={"name": "QA sync", "version": "1.0.0", "endpoint_url": f"http://127.0.0.1:{MOCK_PORT}/v1/qa"},
    )
    dataset = await http.post(
        f"/api/v1/teams/{ids['team_a']}/datasets",
        headers=headers,
        json={"name": "Sync", "description": ""},
    )
    version_id = dataset.json()["version_id"]
    await http.post(
        f"/api/v1/teams/{ids['team_a']}/dataset-versions/{version_id}/cases",
        headers=headers,
        json=[{"name": "Capital", "case_type": "single_turn", "input_text": "What is the capital of France?", "expected_output": "Paris"}],
    )
    await http.post(f"/api/v1/teams/{ids['team_a']}/dataset-versions/{version_id}/publish", headers=headers)
    run = await http.post(
        f"/api/v1/teams/{ids['team_a']}/evaluations",
        headers=headers,
        json={
            "name": "Sync",
            "agent_version_id": agent.json()["version"]["id"],
            "dataset_version_id": version_id,
            "evaluator_keys": ["exact_match"],
        },
    )
    assert run.status_code == 201, run.text
    report = await _wait_report(http, ids["team_a"], run.json()["id"], headers)
    assert report["overall_success_rate"] == 1
    async with session_scope(admin=True) as session:
        queued = await session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "langfuse.trace"))
    assert queued is not None
    assert queued.status == "pending"
