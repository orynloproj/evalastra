import csv
import io
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.http_invoker import invoke_agent
from app.adapters.mapping import validate_mapping
from app.adapters.ssrf import validate_endpoint_url
from app.core.errors import AppError
from app.core.security import encrypt_secret
from app.evaluators.registry import CATALOG
from app.models import (
    Agent,
    AgentVersion,
    AuditEvent,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Evaluator,
    EvaluatorVersion,
    SuiteDatasetLink,
    SuiteVersion,
    TeamEvaluatorConfig,
    TestCase,
    TestSuite,
    TestTurn,
)
from app.schemas.dto import AgentCreate, AgentUpdate, CaseIn, SuiteUpdate


def _now() -> datetime:
    return datetime.now(UTC)


async def create_agent(session: AsyncSession, team_id: UUID, user_id: UUID, body: AgentCreate) -> tuple[Agent, AgentVersion]:
    _validate_agent_body(body)
    agent = Agent(
        team_id=team_id,
        name=body.name,
        description=body.description,
        created_by=user_id,
        updated_at=_now(),
    )
    session.add(agent)
    await session.flush()
    version = _version_from_body(team_id, agent.id, user_id, body, status="active")
    version.published_at = _now()
    session.add(version)
    await session.flush()
    session.add(
        AuditEvent(
            team_id=team_id,
            actor_id=user_id,
            action="agent.create",
            resource_type="agent",
            resource_id=str(agent.id),
            metadata_json={"version": body.version},
        )
    )
    return agent, version


def _validate_agent_body(body: AgentCreate) -> None:
    validate_endpoint_url(body.endpoint_url)
    if body.resume_endpoint_url:
        validate_endpoint_url(body.resume_endpoint_url)
    validate_mapping(body.request_mapping, field_name="request_mapping")
    validate_mapping(body.response_mapping, field_name="response_mapping")
    if body.resume_mapping:
        validate_mapping(body.resume_mapping, field_name="resume_mapping")
    if body.auth_type not in {"none", "bearer", "api_key", "basic"}:
        raise AppError("invalid_auth", "Unsupported authentication type", 400)
    if body.session_strategy not in {"none", "server_managed", "client_managed", "history_managed"}:
        raise AppError("invalid_session", "Unsupported session strategy", 400)


def _version_from_body(
    team_id: UUID,
    agent_id: UUID,
    user_id: UUID,
    body: AgentCreate,
    status: str,
) -> AgentVersion:
    secret = encrypt_secret(body.secret) if body.secret else None
    langfuse = body.langfuse
    online = body.online_eval
    langfuse_secret = None
    if langfuse and langfuse.secret_key:
        langfuse_secret = encrypt_secret(langfuse.secret_key)
    return AgentVersion(
        team_id=team_id,
        agent_id=agent_id,
        version=body.version,
        status=status,
        endpoint_url=body.endpoint_url,
        http_method=body.http_method.upper(),
        auth_type=body.auth_type,
        secret_ciphertext=secret,
        secret_header_name=body.secret_header_name,
        timeout_seconds=body.timeout_seconds,
        max_concurrency=body.max_concurrency,
        request_mapping=body.request_mapping,
        response_mapping=body.response_mapping,
        supports_single_turn=body.supports_single_turn,
        supports_multi_turn=body.supports_multi_turn,
        supports_hitl=body.supports_hitl,
        session_strategy=body.session_strategy,
        resume_endpoint_url=body.resume_endpoint_url,
        resume_mapping=body.resume_mapping,
        langfuse_host=(langfuse.host if langfuse else "") or "",
        langfuse_public_key=(langfuse.public_key if langfuse else "") or "",
        langfuse_secret_ciphertext=langfuse_secret,
        langfuse_project_name=(langfuse.project_name if langfuse else "") or "",
        langfuse_enabled=bool(langfuse.enabled) if langfuse else False,
        langfuse_trace_id_path=langfuse.trace_id_path if langfuse else None,
        online_eval_enabled=bool(online.enabled) if online else False,
        online_sample_rate=float(online.sample_rate) if online else 0.1,
        online_poll_interval_seconds=int(online.poll_interval_seconds) if online else 60,
        online_lookback_minutes=int(online.lookback_minutes) if online else 30,
        online_evaluator_keys=list(online.evaluator_keys) if online else [],
        online_max_traces_per_poll=int(online.max_traces_per_poll) if online else 50,
        created_by=user_id,
    )


async def update_agent(session: AsyncSession, team_id: UUID, agent_id: UUID, body: AgentUpdate) -> Agent:
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.team_id != team_id:
        raise AppError("not_found", "Agent not found", 404)
    if agent.is_demo:
        raise AppError("demo_immutable", "Demo agents cannot be edited", 400)
    if body.name is not None:
        agent.name = body.name
    if body.description is not None:
        agent.description = body.description
    agent.updated_at = _now()
    return agent


async def update_suite(session: AsyncSession, team_id: UUID, suite_id: UUID, body: SuiteUpdate) -> TestSuite:
    suite = await session.get(TestSuite, suite_id)
    if suite is None or suite.team_id != team_id:
        raise AppError("not_found", "Suite not found", 404)
    if suite.is_demo:
        raise AppError("demo_immutable", "Demo suites cannot be edited", 400)
    if body.name is not None:
        suite.name = body.name
    if body.description is not None:
        suite.description = body.description
    return suite


async def add_version(session: AsyncSession, team_id: UUID, agent_id: UUID, user_id: UUID, body: AgentCreate) -> AgentVersion:
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.team_id != team_id:
        raise AppError("not_found", "Agent not found", 404)
    _validate_agent_body(body)
    previous = await session.scalar(
        select(AgentVersion).where(AgentVersion.agent_id == agent_id).order_by(AgentVersion.created_at.desc())
    )
    version = _version_from_body(team_id, agent_id, user_id, body, status="active")
    # Inherit secrets / keys when the UI leaves them blank on "new version".
    if previous is not None:
        if not body.secret and previous.secret_ciphertext:
            version.secret_ciphertext = previous.secret_ciphertext
            version.secret_header_name = version.secret_header_name or previous.secret_header_name
        langfuse = body.langfuse
        if langfuse and langfuse.enabled:
            if not langfuse.secret_key and previous.langfuse_secret_ciphertext:
                version.langfuse_secret_ciphertext = previous.langfuse_secret_ciphertext
            if not (langfuse.public_key or "").strip() and previous.langfuse_public_key:
                version.langfuse_public_key = previous.langfuse_public_key
            if not (langfuse.host or "").strip() and previous.langfuse_host:
                version.langfuse_host = previous.langfuse_host
    version.published_at = _now()
    session.add(version)
    agent.updated_at = _now()
    return version


async def validate_version(session: AsyncSession, team_id: UUID, version_id: UUID, confirm: bool, sample_input: str) -> dict[str, Any]:
    version = await session.get(AgentVersion, version_id)
    if version is None or version.team_id != team_id:
        raise AppError("not_found", "Agent version not found", 404)
    validate_endpoint_url(version.endpoint_url)
    if not confirm:
        return {
            "validated": False,
            "confirmation_required": True,
            "message": "Confirm to send a live request to this endpoint.",
            "endpoint_url": version.endpoint_url,
        }
    from app.services.execution.engine import version_dict

    result = await invoke_agent(version_dict(version), {"input": sample_input, "history": [], "session_id": None})
    summary = {
        "validated": result.error is None,
        "status_code": result.status_code,
        "latency_ms": result.latency_ms,
        "normalized_response": result.text,
        "error": result.error,
        "confirmation_required": False,
    }
    version.last_validated_at = _now()
    version.last_validation = summary
    return summary


async def create_dataset(session: AsyncSession, team_id: UUID, user_id: UUID, name: str, description: str) -> tuple[Dataset, DatasetVersion]:
    dataset = Dataset(team_id=team_id, name=name, description=description, created_by=user_id)
    session.add(dataset)
    await session.flush()
    version = DatasetVersion(team_id=team_id, dataset_id=dataset.id, version=1, status="draft")
    session.add(version)
    await session.flush()
    return dataset, version


async def create_suite(session: AsyncSession, team_id: UUID, user_id: UUID, name: str, description: str) -> dict[str, Any]:
    suite = TestSuite(team_id=team_id, name=name, description=description, created_by=user_id)
    session.add(suite)
    dataset, dataset_version = await create_dataset(session, team_id, user_id, f"{name} cases", description)
    await session.flush()
    suite_version = SuiteVersion(team_id=team_id, suite_id=suite.id, version=1, status="draft")
    session.add(suite_version)
    await session.flush()
    session.add(
        SuiteDatasetLink(
            team_id=team_id,
            suite_version_id=suite_version.id,
            dataset_version_id=dataset_version.id,
        )
    )
    return {
        "suite": suite,
        "suite_version": suite_version,
        "dataset": dataset,
        "dataset_version": dataset_version,
    }


def parse_import(fmt: str, content: str) -> list[CaseIn]:
    fmt = fmt.lower()
    if fmt == "json":
        try:
            raw = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AppError(
                "invalid_import",
                f"Invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})",
                400,
            ) from exc
        if isinstance(raw, dict):
            raw = raw.get("cases", [])
        if not isinstance(raw, list):
            raise AppError("invalid_import", "JSON import must be a list", 400)
        return [_case_from_mapping(item) for item in raw]
    if fmt == "jsonl":
        rows = []
        for line_no, line in enumerate(content.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                rows.append(_case_from_mapping(json.loads(line)))
            except json.JSONDecodeError as exc:
                raise AppError(
                    "invalid_import",
                    f"Invalid JSONL on line {line_no}: {exc.msg}",
                    400,
                ) from exc
        return rows
    if fmt == "csv":
        reader = csv.DictReader(io.StringIO(content))
        cases = []
        for row_no, row in enumerate(reader, start=2):
            try:
                turns = json.loads(row["turns_json"]) if row.get("turns_json") else []
                hitl = json.loads(row["hitl_json"]) if row.get("hitl_json") else None
            except json.JSONDecodeError as exc:
                raise AppError(
                    "invalid_import",
                    f"Invalid JSON in CSV row {row_no}: {exc.msg}",
                    400,
                ) from exc
            tags = [tag.strip() for tag in (row.get("tags") or "").split(",") if tag.strip()]
            cases.append(
                CaseIn(
                    name=row.get("name") or "case",
                    case_type=row.get("case_type") or "single_turn",
                    input_text=row.get("input") or "",
                    expected_output=row.get("expected") or "",
                    tags=tags,
                    turns=turns,
                    hitl_spec=hitl,
                )
            )
        return cases
    raise AppError("invalid_import", "Format must be csv, json, or jsonl", 400)


def _case_from_mapping(item: dict[str, Any]) -> CaseIn:
    return CaseIn(
        name=item.get("name") or "case",
        case_type=item.get("case_type") or item.get("type") or "single_turn",
        input_text=item.get("input_text") or item.get("input") or "",
        expected_output=item.get("expected_output") or item.get("expected") or "",
        tags=item.get("tags") or [],
        evaluator_config=item.get("evaluator_config") or {},
        hitl_spec=item.get("hitl_spec"),
        turns=item.get("turns") or [],
    )


async def add_cases(
    session: AsyncSession,
    team_id: UUID,
    dataset_version_id: UUID,
    cases: list[CaseIn],
) -> list[TestCase]:
    version = await session.get(DatasetVersion, dataset_version_id)
    if version is None or version.team_id != team_id:
        raise AppError("not_found", "Dataset version not found", 404)
    if version.status != "draft":
        raise AppError("immutable_version", "Published dataset versions cannot be edited", 409)
    start = int(
        await session.scalar(
            select(func.coalesce(func.max(TestCase.order_index), -1)).where(
                TestCase.dataset_version_id == version.id
            )
        )
        or -1
    )
    created: list[TestCase] = []
    for offset, case in enumerate(cases, start=1):
        if case.case_type not in {"single_turn", "multi_turn", "hitl"}:
            raise AppError("invalid_case", "Unknown case type", 400)
        row = TestCase(
            team_id=team_id,
            dataset_version_id=version.id,
            case_type=case.case_type,
            name=case.name,
            input_text=case.input_text,
            expected_output=case.expected_output,
            tags=case.tags,
            evaluator_config=case.evaluator_config,
            hitl_spec=case.hitl_spec,
            order_index=start + offset,
        )
        session.add(row)
        await session.flush()
        for index, turn in enumerate(case.turns):
            session.add(
                TestTurn(
                    team_id=team_id,
                    test_case_id=row.id,
                    turn_index=int(turn.get("turn_index", index)),
                    turn_key=str(turn.get("turn_key") or f"t{index}"),
                    user_message=str(turn.get("user_message") or ""),
                    expected_response=str(turn.get("expected_response") or ""),
                    evaluator_config=turn.get("evaluator_config") or {},
                )
            )
        created.append(row)
    return created


async def publish_dataset_version(session: AsyncSession, team_id: UUID, version_id: UUID) -> DatasetVersion:
    version = await session.get(DatasetVersion, version_id)
    if version is None or version.team_id != team_id:
        raise AppError("not_found", "Dataset version not found", 404)
    count = await session.scalar(
        select(func.count()).select_from(TestCase).where(TestCase.dataset_version_id == version.id)
    )
    if not count:
        raise AppError("empty_dataset", "Add at least one test case before publishing", 400)
    version.status = "published"
    version.published_at = _now()
    links = (
        await session.scalars(
            select(SuiteDatasetLink).where(SuiteDatasetLink.dataset_version_id == version.id)
        )
    ).all()
    for link in links:
        suite_version = await session.get(SuiteVersion, link.suite_version_id)
        if suite_version and suite_version.status == "draft":
            suite_version.status = "published"
    return version


async def duplicate_suite(session: AsyncSession, team_id: UUID, user_id: UUID, suite_id: UUID) -> dict[str, Any]:
    suite = await session.get(TestSuite, suite_id)
    if suite is None or suite.team_id != team_id:
        raise AppError("not_found", "Suite not found", 404)
    created = await create_suite(session, team_id, user_id, f"{suite.name} copy", suite.description)
    source_link = await session.scalar(
        select(SuiteDatasetLink)
        .join(SuiteVersion, SuiteVersion.id == SuiteDatasetLink.suite_version_id)
        .where(SuiteVersion.suite_id == suite.id)
        .order_by(SuiteVersion.version.desc())
    )
    if source_link:
        cases = (
            await session.scalars(
                select(TestCase)
                .where(TestCase.dataset_version_id == source_link.dataset_version_id)
                .order_by(TestCase.order_index)
            )
        ).all()
        payloads = []
        for case in cases:
            turns = (
                await session.scalars(
                    select(TestTurn).where(TestTurn.test_case_id == case.id).order_by(TestTurn.turn_index)
                )
            ).all()
            payloads.append(
                CaseIn(
                    name=case.name,
                    case_type=case.case_type,
                    input_text=case.input_text,
                    expected_output=case.expected_output,
                    tags=list(case.tags or []),
                    evaluator_config=case.evaluator_config or {},
                    hitl_spec=case.hitl_spec,
                    turns=[
                        {
                            "turn_index": turn.turn_index,
                            "turn_key": turn.turn_key,
                            "user_message": turn.user_message,
                            "expected_response": turn.expected_response,
                            "evaluator_config": turn.evaluator_config,
                        }
                        for turn in turns
                    ],
                )
            )
        await add_cases(session, team_id, created["dataset_version"].id, payloads)
    return created


async def delete_suite(session: AsyncSession, team_id: UUID, suite_id: UUID) -> None:
    suite = await session.get(TestSuite, suite_id)
    if suite is None or suite.team_id != team_id:
        raise AppError("not_found", "Suite not found", 404)
    if suite.is_demo:
        raise AppError("demo_protected", "Demo suites cannot be deleted", 409)

    suite_version_ids = list(
        (
            await session.scalars(
                select(SuiteVersion.id).where(SuiteVersion.suite_id == suite.id, SuiteVersion.team_id == team_id)
            )
        ).all()
    )
    dataset_version_ids = list(
        dict.fromkeys(
            (
                await session.scalars(
                    select(SuiteDatasetLink.dataset_version_id).where(
                        SuiteDatasetLink.suite_version_id.in_(suite_version_ids)
                    )
                )
            ).all()
        )
    ) if suite_version_ids else []

    if dataset_version_ids:
        used = await session.scalar(
            select(EvaluationRun.id)
            .where(
                EvaluationRun.team_id == team_id,
                EvaluationRun.dataset_version_id.in_(dataset_version_ids),
            )
            .limit(1)
        )
        if used is not None:
            raise AppError(
                "suite_in_use",
                "Cannot delete a suite that has evaluation runs. Keep it for history or duplicate a fresh draft.",
                409,
            )

    if suite_version_ids:
        await session.execute(
            delete(SuiteDatasetLink).where(SuiteDatasetLink.suite_version_id.in_(suite_version_ids))
        )
        await session.execute(delete(SuiteVersion).where(SuiteVersion.id.in_(suite_version_ids)))

    deletable_version_ids: list[UUID] = []
    dataset_ids: set[UUID] = set()
    for dataset_version_id in dataset_version_ids:
        other_link = await session.scalar(
            select(SuiteDatasetLink.id)
            .where(SuiteDatasetLink.dataset_version_id == dataset_version_id)
            .limit(1)
        )
        if other_link is not None:
            continue
        version = await session.get(DatasetVersion, dataset_version_id)
        if version is None or version.team_id != team_id:
            continue
        deletable_version_ids.append(version.id)
        dataset_ids.add(version.dataset_id)

    if deletable_version_ids:
        case_ids = list(
            (
                await session.scalars(
                    select(TestCase.id).where(TestCase.dataset_version_id.in_(deletable_version_ids))
                )
            ).all()
        )
        if case_ids:
            await session.execute(delete(TestTurn).where(TestTurn.test_case_id.in_(case_ids)))
            await session.flush()
            await session.execute(delete(TestCase).where(TestCase.id.in_(case_ids)))
        await session.execute(delete(DatasetVersion).where(DatasetVersion.id.in_(deletable_version_ids)))

    for dataset_id in dataset_ids:
        remaining = await session.scalar(
            select(DatasetVersion.id).where(DatasetVersion.dataset_id == dataset_id).limit(1)
        )
        if remaining is None:
            await session.execute(
                delete(Dataset).where(
                    Dataset.id == dataset_id,
                    Dataset.team_id == team_id,
                    Dataset.is_demo.is_(False),
                )
            )

    await session.execute(delete(TestSuite).where(TestSuite.id == suite.id, TestSuite.team_id == team_id))
    await session.flush()


async def ensure_builtin_evaluators(session: AsyncSession, team_id: UUID) -> None:
    existing = set(
        (
            await session.scalars(select(Evaluator.key).where(Evaluator.team_id == team_id))
        ).all()
    )
    for item in CATALOG:
        if item["key"] in existing:
            continue
        row = Evaluator(
            team_id=team_id,
            key=item["key"],
            name=item["name"],
            kind=item["kind"],
            description=item["description"],
            input_schema={"type": "object"},
            config_schema={"type": "object"},
            is_builtin=True,
        )
        session.add(row)
        await session.flush()
        session.add(
            EvaluatorVersion(
                team_id=team_id,
                evaluator_id=row.id,
                version=item["version"],
                definition={"key": item["key"]},
                status="active",
            )
        )
        if item["key"] not in existing:
            session.add(
                TeamEvaluatorConfig(
                    team_id=team_id,
                    evaluator_key=item["key"],
                    config={"critical": True} if item.get("critical") else {"threshold": 0.7} if item["kind"] == "llm" else {},
                )
            )


def case_filters(stmt: Any, q: str | None, case_type: str | None, tag: str | None) -> Any:
    if case_type:
        stmt = stmt.where(TestCase.case_type == case_type)
    if q:
        stmt = stmt.where(or_(TestCase.name.ilike(f"%{q}%"), TestCase.input_text.ilike(f"%{q}%")))
    if tag:
        stmt = stmt.where(TestCase.tags.contains([tag]))
    return stmt
