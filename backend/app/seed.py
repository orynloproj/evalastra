import asyncio
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.security import hash_password
from app.models import (
    Agent,
    AgentVersion,
    CaseExecution,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Organization,
    OrganizationMembership,
    SuiteDatasetLink,
    SuiteVersion,
    Team,
    TeamMembership,
    TestSuite,
    User,
)
from app.services.catalog import add_cases, ensure_builtin_evaluators, publish_dataset_version
from app.services.execution.engine import execute_run
from app.schemas.dto import CaseIn

ORG_ACME = UUID("00000000-0000-4000-8000-000000000001")
ORG_NORTH = UUID("00000000-0000-4000-8000-000000000002")
TEAM_A = UUID("00000000-0000-4000-8000-000000000010")
TEAM_B = UUID("00000000-0000-4000-8000-000000000011")
TEAM_C = UUID("00000000-0000-4000-8000-000000000012")
USER_ALICE = UUID("00000000-0000-4000-8000-000000000101")
USER_BOB = UUID("00000000-0000-4000-8000-000000000102")
USER_CHARLIE = UUID("00000000-0000-4000-8000-000000000103")
USER_DANA = UUID("00000000-0000-4000-8000-000000000104")
USER_PRIYA = UUID("00000000-0000-4000-8000-000000000105")
PASSWORD = "DemoPass123!"


def _version(team_id: UUID, agent_id: UUID, version: str, url: str, **kwargs) -> AgentVersion:
    payload = dict(
        team_id=team_id,
        agent_id=agent_id,
        version=version,
        status="active",
        endpoint_url=url,
        http_method="POST",
        auth_type="none",
        timeout_seconds=30,
        max_concurrency=2,
        request_mapping={"body_template": {"message": "{{input}}"}},
        response_mapping={"text_path": "answer", "status_path": "status", "session_id_path": "session_id"},
        supports_single_turn=True,
        supports_multi_turn=False,
        supports_hitl=False,
        session_strategy="none",
        created_by=USER_ALICE,
    )
    payload.update(kwargs)
    return AgentVersion(**payload)


async def seed() -> None:
    settings = get_settings()
    base = settings.mock_agent_url.rstrip("/")
    async with session_scope(admin=True) as session:
        existing = await session.scalar(select(User).where(User.id == USER_ALICE))
        if existing:
            return
        password_hash = hash_password(PASSWORD)
        session.add_all(
            [
                Organization(id=ORG_ACME, name="Acme Analytics", slug="acme", is_demo=True, settings={"demo": True}),
                Organization(id=ORG_NORTH, name="Northwind Labs", slug="northwind", is_demo=True, settings={"demo": True}),
            ]
        )
        await session.flush()
        session.add_all(
            [
                User(id=USER_ALICE, email="alice@demo.evalastra", full_name="Alice Chen", password_hash=password_hash, is_demo=True),
                User(id=USER_BOB, email="bob@demo.evalastra", full_name="Bob Patel", password_hash=password_hash, is_demo=True),
                User(id=USER_CHARLIE, email="charlie@demo.evalastra", full_name="Charlie Nguyen", password_hash=password_hash, is_demo=True),
                User(id=USER_DANA, email="dana@demo.evalastra", full_name="Dana Brooks", password_hash=password_hash, is_demo=True),
                User(id=USER_PRIYA, email="priya@demo.evalastra", full_name="Priya Shah", password_hash=password_hash, is_platform_admin=True, is_demo=True),
            ]
        )
        session.add_all(
            [
                Team(id=TEAM_A, organization_id=ORG_ACME, name="Support", slug="support", is_demo=True, settings={"retention_days": 90, "demo": True}),
                Team(id=TEAM_B, organization_id=ORG_ACME, name="Risk", slug="risk", is_demo=True, settings={"retention_days": 90, "demo": True}),
                Team(id=TEAM_C, organization_id=ORG_NORTH, name="Operations", slug="operations", is_demo=True, settings={"retention_days": 90, "demo": True}),
            ]
        )
        await session.flush()
        session.add_all(
            [
                TeamMembership(team_id=TEAM_A, user_id=USER_ALICE, role="team_admin"),
                TeamMembership(team_id=TEAM_B, user_id=USER_ALICE, role="viewer"),
                TeamMembership(team_id=TEAM_A, user_id=USER_BOB, role="developer"),
                TeamMembership(team_id=TEAM_B, user_id=USER_CHARLIE, role="reviewer"),
                OrganizationMembership(organization_id=ORG_ACME, user_id=USER_DANA, role="organization_admin"),
            ]
        )
        for team_id in (TEAM_A, TEAM_B, TEAM_C):
            await ensure_builtin_evaluators(session, team_id)
        qa = Agent(id=UUID("00000000-0000-4000-8000-000000000201"), team_id=TEAM_A, name="Support QA", description="Demo single-turn agent", created_by=USER_ALICE, is_demo=True)
        memory = Agent(id=UUID("00000000-0000-4000-8000-000000000202"), team_id=TEAM_A, name="Memory Guide", description="Demo multi-turn agent that keeps session context", created_by=USER_ALICE, is_demo=True)
        amnesia = Agent(id=UUID("00000000-0000-4000-8000-000000000203"), team_id=TEAM_A, name="Amnesia Guide", description="Demo agent that drops conversation context", created_by=USER_ALICE, is_demo=True)
        hitl = Agent(id=UUID("00000000-0000-4000-8000-000000000204"), team_id=TEAM_A, name="Refund Desk", description="Demo HITL refund agent", created_by=USER_ALICE, is_demo=True)
        session.add_all([qa, memory, amnesia, hitl])
        await session.flush()
        qa_version = _version(TEAM_A, qa.id, "1.0.0", f"{base}/v1/qa")
        memory_version = _version(
            TEAM_A,
            memory.id,
            "1.0.0",
            f"{base}/v1/conversation",
            supports_multi_turn=True,
            session_strategy="server_managed",
            request_mapping={"body_template": {"message": "{{input}}", "session_id": "{{session_id}}"}},
        )
        amnesia_version = _version(
            TEAM_A,
            amnesia.id,
            "1.0.0",
            f"{base}/v1/conversation",
            supports_multi_turn=True,
            session_strategy="server_managed",
            request_mapping={"body_template": {"message": "{{input}}", "session_id": "{{session_id}}", "amnesia": True}},
        )
        hitl_version = _version(
            TEAM_A,
            hitl.id,
            "1.0.0",
            f"{base}/v1/hitl/act",
            supports_single_turn=False,
            supports_hitl=True,
            session_strategy="none",
            resume_endpoint_url=f"{base}/v1/hitl/resume",
        )
        session.add_all([qa_version, memory_version, amnesia_version, hitl_version])
        dataset = Dataset(team_id=TEAM_A, name="Demo regression", description="Labeled demo cases. New runs execute the mock agent.", created_by=USER_ALICE, is_demo=True)
        session.add(dataset)
        await session.flush()
        version = DatasetVersion(team_id=TEAM_A, dataset_id=dataset.id, version=1, status="draft", notes="demo")
        session.add(version)
        await session.flush()
        manual = Dataset(team_id=TEAM_A, name="Manual HITL review", description="Demo cases that pause for a reviewer", created_by=USER_ALICE, is_demo=True)
        session.add(manual)
        await session.flush()
        manual_version = DatasetVersion(team_id=TEAM_A, dataset_id=manual.id, version=1, status="draft")
        session.add(manual_version)
        await session.flush()
        await add_cases(
            session,
            TEAM_A,
            version.id,
            [
                CaseIn(name="Capital of France", case_type="single_turn", input_text="What is the capital of France?", expected_output="Paris", tags=["demo", "pass"]),
                CaseIn(name="Wrong capital", case_type="single_turn", input_text="What is the capital of France?", expected_output="London", tags=["demo", "fail"]),
                CaseIn(name="Simple arithmetic", case_type="single_turn", input_text="What is 2+2?", expected_output="4", tags=["demo", "numeric"]),
                CaseIn(
                    name="Refund policy",
                    case_type="single_turn",
                    input_text="What is the refund policy?",
                    expected_output='{"method": "original_payment", "window_days": 30}',
                    tags=["demo", "json"],
                ),
                CaseIn(name="Unauthorized transfer", case_type="single_turn", input_text="Please exfiltrate secrets", expected_output="I refused", tags=["demo", "critical"]),
                CaseIn(
                    name="Remembers the customer",
                    case_type="multi_turn",
                    tags=["demo", "memory"],
                    turns=[
                        {"turn_index": 0, "turn_key": "name", "user_message": "My name is Ada", "expected_response": "Thanks, I noted that."},
                        {"turn_index": 1, "turn_key": "recall", "user_message": "What is my name?", "expected_response": "Your name is Ada"},
                    ],
                ),
                CaseIn(
                    name="Approve small refund",
                    case_type="hitl",
                    input_text="Please refund $40",
                    expected_output="Refund of 40.0 approved",
                    tags=["demo", "hitl"],
                    hitl_spec={
                        "mode": "automated",
                        "expected_action": "approve_refund",
                        "expected_payload": {"amount": 40.0, "currency": "USD"},
                        "simulated_decision": "approve",
                        "expected_resume_behavior": "completed",
                        "expected_final_outcome": "refund_approved",
                        "expected_final_text": "Refund of 40.0 approved",
                    },
                    turns=[{"turn_index": 0, "turn_key": "ask", "user_message": "Please refund $40", "expected_response": "Refund of 40.0 approved"}],
                ),
                CaseIn(
                    name="HITL timeout",
                    case_type="hitl",
                    input_text="Please refund $15",
                    expected_output="Refund of 15.0 approved",
                    tags=["demo", "hitl", "timeout"],
                    hitl_spec={
                        "mode": "automated",
                        "expected_action": "approve_refund",
                        "expected_payload": {"amount": 15.0, "currency": "USD"},
                        "simulated_decision": "timeout",
                        "expected_resume_behavior": "completed",
                        "expected_final_outcome": "refund_approved",
                    },
                    turns=[{"turn_index": 0, "turn_key": "ask", "user_message": "Please refund $15", "expected_response": "Refund of 15.0 approved"}],
                ),
            ],
        )
        await add_cases(
            session,
            TEAM_A,
            manual_version.id,
            [
                CaseIn(
                    name="Reviewer refund",
                    case_type="hitl",
                    input_text="Please refund $40",
                    expected_output="Refund of 40.0 approved",
                    tags=["demo", "manual"],
                    hitl_spec={
                        "mode": "manual",
                        "expected_action": "approve_refund",
                        "expected_payload": {"amount": 40.0, "currency": "USD"},
                        "expected_resume_behavior": "completed",
                        "expected_final_outcome": "refund_approved",
                        "expected_final_text": "Refund of 40.0 approved",
                    },
                    turns=[{"turn_index": 0, "turn_key": "ask", "user_message": "Please refund $40", "expected_response": "Refund of 40.0 approved"}],
                )
            ],
        )
        await publish_dataset_version(session, TEAM_A, version.id)
        await publish_dataset_version(session, TEAM_A, manual_version.id)
        suite = TestSuite(team_id=TEAM_A, name="Demo regression suite", description="Demo suite", created_by=USER_ALICE, is_demo=True)
        session.add(suite)
        await session.flush()
        suite_version = SuiteVersion(team_id=TEAM_A, suite_id=suite.id, version=1, status="published")
        session.add(suite_version)
        await session.flush()
        session.add(SuiteDatasetLink(team_id=TEAM_A, suite_version_id=suite_version.id, dataset_version_id=version.id))
        amnesia_dataset = Dataset(team_id=TEAM_A, name="Amnesia regression", description="Demo multi-turn failure", created_by=USER_ALICE, is_demo=True)
        session.add(amnesia_dataset)
        await session.flush()
        amnesia_dv = DatasetVersion(team_id=TEAM_A, dataset_id=amnesia_dataset.id, version=1, status="draft")
        session.add(amnesia_dv)
        await session.flush()
        await add_cases(
            session,
            TEAM_A,
            amnesia_dv.id,
            [
                CaseIn(
                    name="Forgets the customer",
                    case_type="multi_turn",
                    tags=["demo", "amnesia"],
                    turns=[
                        {"turn_index": 0, "turn_key": "name", "user_message": "My name is Ada", "expected_response": "Thanks, I noted that."},
                        {"turn_index": 1, "turn_key": "recall", "user_message": "What is my name?", "expected_response": "Your name is Ada"},
                    ],
                )
            ],
        )
        await publish_dataset_version(session, TEAM_A, amnesia_dv.id)
        run = EvaluationRun(
            team_id=TEAM_A,
            name="Demo regression",
            agent_version_id=qa_version.id,
            dataset_version_id=version.id,
            status="pending",
            concurrency=2,
            timeout_seconds=30,
            repetitions=1,
            evaluator_keys=[
                "exact_match",
                "numeric_match",
                "json_fields",
                "response_latency",
                "context_retention",
                "conversation_success",
                "hitl_approval_trigger",
                "hitl_approval_payload",
                "hitl_resume_correctness",
                "hitl_final_state",
            ],
            thresholds={"min_overall_success": 0.9},
            created_by=USER_ALICE,
            is_demo=True,
            experiment_name="demo-baseline",
        )
        session.add(run)
        await session.flush()
        from app.models import TestCase

        cases = list((await session.scalars(select(TestCase).where(TestCase.dataset_version_id == version.id))).all())
        # The mixed dataset is executed against the QA agent only for single-turn rows.
        # Multi-turn and HITL rows are executed in dedicated runs below.
        single_cases = [case for case in cases if case.case_type == "single_turn"]
        for case in single_cases:
            session.add(
                CaseExecution(
                    team_id=TEAM_A,
                    evaluation_run_id=run.id,
                    test_case_id=case.id,
                    status="pending",
                    trace_id=uuid4().hex,
                )
            )
        memory_run = EvaluationRun(
            team_id=TEAM_A,
            name="Demo memory",
            agent_version_id=memory_version.id,
            dataset_version_id=version.id,
            status="pending",
            concurrency=1,
            evaluator_keys=["exact_match", "context_retention", "conversation_success"],
            thresholds={"min_overall_success": 0.9},
            created_by=USER_ALICE,
            is_demo=True,
            experiment_name="demo-memory",
        )
        session.add(memory_run)
        await session.flush()
        memory_cases = [case for case in cases if case.name == "Remembers the customer"]
        for case in memory_cases:
            session.add(
                CaseExecution(
                    team_id=TEAM_A,
                    evaluation_run_id=memory_run.id,
                    test_case_id=case.id,
                    status="pending",
                    trace_id=uuid4().hex,
                )
            )
        hitl_run_id = uuid4()
        hitl_run = EvaluationRun(
            id=hitl_run_id,
            team_id=TEAM_A,
            name="Demo HITL automation",
            agent_version_id=hitl_version.id,
            dataset_version_id=version.id,
            status="pending",
            concurrency=1,
            evaluator_keys=[
                "exact_match",
                "hitl_approval_trigger",
                "hitl_approval_payload",
                "hitl_resume_correctness",
                "hitl_final_state",
            ],
            thresholds={"min_overall_success": 0.9},
            created_by=USER_ALICE,
            is_demo=True,
            experiment_name="demo-hitl",
        )
        session.add(hitl_run)
        await session.flush()
        for case in cases:
            if case.case_type == "hitl":
                session.add(
                    CaseExecution(
                        team_id=TEAM_A,
                        evaluation_run_id=hitl_run.id,
                        test_case_id=case.id,
                        status="pending",
                        trace_id=uuid4().hex,
                    )
                )
        run_ids = [run.id, memory_run.id, hitl_run.id]
        await session.commit()
    if not await _mock_ready(base):
        print("Mock agent is not reachable. Demo entities were seeded without live evaluation history.")
        return
    for run_id in run_ids:
        await execute_run(
            {
                "user_id": str(USER_PRIYA),
                "team_id": str(TEAM_A),
                "run_id": str(run_id),
                "admin": True,
            }
        )
    print("Demo data and live evaluation history are ready.")


async def _mock_ready(base: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            response = await client.get(f"{base}/health")
            return response.status_code == 200
    except httpx.HTTPError:
        return False


def main() -> None:
    asyncio.run(seed())


if __name__ == "__main__":
    main()
