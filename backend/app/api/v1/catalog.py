from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import TeamContext, require_team
from app.core.errors import AppError
from app.models import (
    Agent,
    AgentVersion,
    CaseExecution,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Evaluator,
    SuiteDatasetLink,
    SuiteVersion,
    TeamEvaluatorConfig,
    TestCase,
    TestSuite,
    TestTurn,
)
from app.schemas.dto import (
    AgentCreate,
    AgentUpdate,
    CaseIn,
    DatasetCreate,
    EvaluatorConfigIn,
    ImportRequest,
    SuiteCreate,
    SuiteUpdate,
    ValidateRequest,
)
from app.services.catalog import (
    add_cases,
    add_version,
    case_filters,
    create_agent,
    create_dataset,
    create_suite,
    delete_suite,
    duplicate_suite,
    ensure_builtin_evaluators,
    parse_import,
    publish_dataset_version,
    update_agent,
    update_suite,
    validate_version,
)

router = APIRouter()


def _version_out(version: AgentVersion) -> dict:
    return {
        "id": version.id,
        "agent_id": version.agent_id,
        "version": version.version,
        "status": version.status,
        "endpoint_url": version.endpoint_url,
        "http_method": version.http_method,
        "auth_type": version.auth_type,
        "secret_configured": bool(version.secret_ciphertext),
        "secret_header_name": version.secret_header_name,
        "timeout_seconds": version.timeout_seconds,
        "max_concurrency": version.max_concurrency,
        "request_mapping": version.request_mapping,
        "response_mapping": version.response_mapping,
        "supports_single_turn": version.supports_single_turn,
        "supports_multi_turn": version.supports_multi_turn,
        "supports_hitl": version.supports_hitl,
        "session_strategy": version.session_strategy,
        "resume_endpoint_url": version.resume_endpoint_url,
        "resume_mapping": version.resume_mapping,
        "langfuse": {
            "enabled": bool(version.langfuse_enabled),
            "configured": bool(version.langfuse_enabled and version.langfuse_public_key and version.langfuse_secret_ciphertext),
            "host": version.langfuse_host or "",
            "project_name": version.langfuse_project_name or "",
            "trace_id_path": version.langfuse_trace_id_path,
        },
        "online_eval": {
            "enabled": bool(version.online_eval_enabled),
            "sample_rate": float(version.online_sample_rate or 0.1),
            "poll_interval_seconds": int(version.online_poll_interval_seconds or 60),
            "lookback_minutes": int(version.online_lookback_minutes or 30),
            "evaluator_keys": list(version.online_evaluator_keys or []),
            "max_traces_per_poll": int(version.online_max_traces_per_poll or 50),
        },
        "published_at": version.published_at,
        "last_validated_at": version.last_validated_at,
        "last_validation": version.last_validation,
        "created_at": version.created_at,
    }


@router.get("/teams/{team_id}/agents")
async def list_agents(
    q: str | None = None,
    limit: int = Query(20, le=100),
    offset: int = Query(0, ge=0),
    ctx: TeamContext = Depends(require_team("agents:read")),
) -> dict:
    stmt = select(Agent).where(Agent.team_id == ctx.team_id)
    if q:
        stmt = stmt.where(Agent.name.ilike(f"%{q}%"))
    total = int(await ctx.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    agents = list((await ctx.session.scalars(stmt.order_by(Agent.created_at.desc()).limit(limit).offset(offset))).all())
    items = []
    for agent in agents:
        version = await ctx.session.scalar(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent.id)
            .order_by(AgentVersion.created_at.desc())
        )
        items.append(
            {
                "id": agent.id,
                "name": agent.name,
                "description": agent.description,
                "is_demo": agent.is_demo,
                "updated_at": agent.updated_at,
                "latest_version": _version_out(version) if version else None,
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("/teams/{team_id}/agents", status_code=201)
async def post_agent(body: AgentCreate, ctx: TeamContext = Depends(require_team("agents:write"))) -> dict:
    agent, version = await create_agent(ctx.session, ctx.team_id, ctx.user.id, body)
    return {"id": agent.id, "name": agent.name, "version": _version_out(version)}


@router.get("/teams/{team_id}/agents/{agent_id}")
async def get_agent(agent_id: UUID, ctx: TeamContext = Depends(require_team("agents:read"))) -> dict:
    agent = await ctx.session.get(Agent, agent_id)
    if agent is None or agent.team_id != ctx.team_id:
        raise AppError("not_found", "Agent not found", 404)
    versions = list(
        (
            await ctx.session.scalars(
                select(AgentVersion).where(AgentVersion.agent_id == agent.id).order_by(AgentVersion.created_at.desc())
            )
        ).all()
    )
    version_ids = [version.id for version in versions]
    runs = []
    if version_ids:
        runs = list(
            (
                await ctx.session.scalars(
                    select(EvaluationRun)
                    .where(EvaluationRun.agent_version_id.in_(version_ids))
                    .order_by(EvaluationRun.created_at.desc())
                    .limit(10)
                )
            ).all()
        )
    return {
        "id": agent.id,
        "name": agent.name,
        "description": agent.description,
        "is_demo": agent.is_demo,
        "versions": [_version_out(version) for version in versions],
        "evaluations": [
            {"id": run.id, "name": run.name, "status": run.status, "created_at": run.created_at} for run in runs
        ],
    }


@router.patch("/teams/{team_id}/agents/{agent_id}")
async def patch_agent(
    agent_id: UUID,
    body: AgentUpdate,
    ctx: TeamContext = Depends(require_team("agents:write")),
) -> dict:
    agent = await update_agent(ctx.session, ctx.team_id, agent_id, body)
    await ctx.session.flush()
    return {"id": agent.id, "name": agent.name, "description": agent.description}


@router.post("/teams/{team_id}/agents/{agent_id}/versions", status_code=201)
async def post_version(
    agent_id: UUID,
    body: AgentCreate,
    ctx: TeamContext = Depends(require_team("agents:write")),
) -> dict:
    version = await add_version(ctx.session, ctx.team_id, agent_id, ctx.user.id, body)
    # Keep agent metadata in sync when editing via the version wizard.
    if body.description is not None:
        agent = await ctx.session.get(Agent, agent_id)
        if agent is not None and agent.team_id == ctx.team_id and not agent.is_demo:
            agent.description = body.description
            agent.updated_at = version.published_at or agent.updated_at
    await ctx.session.flush()
    return _version_out(version)


@router.post("/teams/{team_id}/agent-versions/{version_id}/validate")
async def post_validate(
    version_id: UUID,
    body: ValidateRequest,
    ctx: TeamContext = Depends(require_team("agents:write")),
) -> dict:
    return await validate_version(ctx.session, ctx.team_id, version_id, body.confirm, body.sample_input)


@router.get("/teams/{team_id}/datasets")
async def list_datasets(ctx: TeamContext = Depends(require_team("suites:read"))) -> dict:
    rows = list((await ctx.session.scalars(select(Dataset).where(Dataset.team_id == ctx.team_id))).all())
    items = []
    for row in rows:
        version = await ctx.session.scalar(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == row.id)
            .order_by(DatasetVersion.version.desc())
        )
        items.append(
            {
                "id": row.id,
                "name": row.name,
                "description": row.description,
                "is_demo": row.is_demo,
                "latest_version": None
                if version is None
                else {"id": version.id, "version": version.version, "status": version.status},
            }
        )
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.post("/teams/{team_id}/datasets", status_code=201)
async def post_dataset(body: DatasetCreate, ctx: TeamContext = Depends(require_team("suites:write"))) -> dict:
    dataset, version = await create_dataset(ctx.session, ctx.team_id, ctx.user.id, body.name, body.description)
    return {"id": dataset.id, "name": dataset.name, "version_id": version.id, "status": version.status}


@router.post("/teams/{team_id}/datasets/{dataset_id}/versions", status_code=201)
async def post_dataset_version(dataset_id: UUID, ctx: TeamContext = Depends(require_team("suites:write"))) -> dict:
    dataset = await ctx.session.get(Dataset, dataset_id)
    if dataset is None or dataset.team_id != ctx.team_id:
        raise AppError("not_found", "Dataset not found", 404)
    current = await ctx.session.scalar(
        select(func.max(DatasetVersion.version)).where(DatasetVersion.dataset_id == dataset.id)
    )
    version = DatasetVersion(
        team_id=ctx.team_id,
        dataset_id=dataset.id,
        version=int(current or 0) + 1,
        status="draft",
    )
    ctx.session.add(version)
    await ctx.session.flush()
    return {"id": version.id, "version": version.version, "status": version.status}


@router.post("/teams/{team_id}/dataset-versions/{version_id}/cases", status_code=201)
async def post_cases(
    version_id: UUID,
    body: list[CaseIn],
    ctx: TeamContext = Depends(require_team("suites:write")),
) -> dict:
    created = await add_cases(ctx.session, ctx.team_id, version_id, body)
    return {"created": len(created), "ids": [row.id for row in created]}


@router.post("/teams/{team_id}/dataset-versions/{version_id}/import")
async def import_cases(
    version_id: UUID,
    body: ImportRequest,
    ctx: TeamContext = Depends(require_team("suites:write")),
) -> dict:
    cases = parse_import(body.format, body.content)
    preview = [case.model_dump() for case in cases]
    if body.dry_run:
        return {"dry_run": True, "count": len(cases), "cases": preview}
    created = await add_cases(ctx.session, ctx.team_id, version_id, cases)
    return {"dry_run": False, "count": len(created), "ids": [row.id for row in created], "cases": preview}


@router.post("/teams/{team_id}/dataset-versions/{version_id}/publish")
async def publish_version(version_id: UUID, ctx: TeamContext = Depends(require_team("suites:write"))) -> dict:
    version = await publish_dataset_version(ctx.session, ctx.team_id, version_id)
    return {"id": version.id, "status": version.status, "version": version.version}


@router.get("/teams/{team_id}/datasets/{dataset_id}/cases")
async def list_cases(
    dataset_id: UUID,
    q: str | None = None,
    case_type: str | None = None,
    tag: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
    ctx: TeamContext = Depends(require_team("suites:read")),
) -> dict:
    dataset = await ctx.session.get(Dataset, dataset_id)
    if dataset is None or dataset.team_id != ctx.team_id:
        raise AppError("not_found", "Dataset not found", 404)
    version = await ctx.session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version.desc())
    )
    if version is None:
        return {"items": [], "total": 0, "limit": limit, "offset": offset}
    stmt = select(TestCase).where(TestCase.dataset_version_id == version.id)
    stmt = case_filters(stmt, q, case_type, tag)
    total = int(await ctx.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        (await ctx.session.scalars(stmt.order_by(TestCase.order_index).limit(limit).offset(offset))).all()
    )
    items = []
    for row in rows:
        turns = list(
            (
                await ctx.session.scalars(
                    select(TestTurn).where(TestTurn.test_case_id == row.id).order_by(TestTurn.turn_index)
                )
            ).all()
        )
        items.append(
            {
                "id": row.id,
                "name": row.name,
                "case_type": row.case_type,
                "input_text": row.input_text,
                "expected_output": row.expected_output,
                "tags": row.tags,
                "evaluator_config": row.evaluator_config,
                "hitl_spec": row.hitl_spec,
                "dataset_version_id": row.dataset_version_id,
                "version_status": version.status,
                "turns": [
                    {
                        "id": turn.id,
                        "turn_index": turn.turn_index,
                        "turn_key": turn.turn_key,
                        "user_message": turn.user_message,
                        "expected_response": turn.expected_response,
                    }
                    for turn in turns
                ],
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset, "dataset_version_id": version.id}


@router.get("/teams/{team_id}/suites")
async def list_suites(ctx: TeamContext = Depends(require_team("suites:read"))) -> dict:
    rows = list((await ctx.session.scalars(select(TestSuite).where(TestSuite.team_id == ctx.team_id))).all())
    items = []
    for row in rows:
        version = await ctx.session.scalar(
            select(SuiteVersion).where(SuiteVersion.suite_id == row.id).order_by(SuiteVersion.version.desc())
        )
        link = None
        if version:
            link = await ctx.session.scalar(
                select(SuiteDatasetLink).where(SuiteDatasetLink.suite_version_id == version.id)
            )
        items.append(
            {
                "id": row.id,
                "name": row.name,
                "description": row.description,
                "is_demo": row.is_demo,
                "status": version.status if version else "draft",
                "suite_version_id": version.id if version else None,
                "dataset_version_id": link.dataset_version_id if link else None,
            }
        )
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.post("/teams/{team_id}/suites", status_code=201)
async def post_suite(body: SuiteCreate, ctx: TeamContext = Depends(require_team("suites:write"))) -> dict:
    created = await create_suite(ctx.session, ctx.team_id, ctx.user.id, body.name, body.description)
    return {
        "id": created["suite"].id,
        "name": created["suite"].name,
        "suite_version_id": created["suite_version"].id,
        "dataset_id": created["dataset"].id,
        "dataset_version_id": created["dataset_version"].id,
    }


@router.patch("/teams/{team_id}/suites/{suite_id}")
async def patch_suite(
    suite_id: UUID,
    body: SuiteUpdate,
    ctx: TeamContext = Depends(require_team("suites:write")),
) -> dict:
    suite = await update_suite(ctx.session, ctx.team_id, suite_id, body)
    await ctx.session.flush()
    return {"id": suite.id, "name": suite.name, "description": suite.description}


@router.post("/teams/{team_id}/suites/{suite_id}/duplicate", status_code=201)
async def post_duplicate(suite_id: UUID, ctx: TeamContext = Depends(require_team("suites:write"))) -> dict:
    created = await duplicate_suite(ctx.session, ctx.team_id, ctx.user.id, suite_id)
    return {
        "id": created["suite"].id,
        "name": created["suite"].name,
        "dataset_version_id": created["dataset_version"].id,
    }


@router.delete("/teams/{team_id}/suites/{suite_id}", status_code=204)
async def remove_suite(suite_id: UUID, ctx: TeamContext = Depends(require_team("suites:write"))) -> None:
    await delete_suite(ctx.session, ctx.team_id, suite_id)


@router.get("/teams/{team_id}/evaluators")
async def list_evaluators(ctx: TeamContext = Depends(require_team("evaluators:read"))) -> dict:
    await ensure_builtin_evaluators(ctx.session, ctx.team_id)
    rows = list((await ctx.session.scalars(select(Evaluator).where(Evaluator.team_id == ctx.team_id))).all())
    configs = {
        row.evaluator_key: row.config
        for row in (
            await ctx.session.scalars(
                select(TeamEvaluatorConfig).where(TeamEvaluatorConfig.team_id == ctx.team_id)
            )
        ).all()
    }
    items = [
        {
            "id": row.id,
            "key": row.key,
            "name": row.name,
            "kind": row.kind,
            "description": row.description,
            "config": configs.get(row.key, {}),
        }
        for row in rows
    ]
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.put("/teams/{team_id}/evaluators/{evaluator_key}")
async def put_evaluator(
    evaluator_key: str,
    body: EvaluatorConfigIn,
    ctx: TeamContext = Depends(require_team("evaluators:write")),
) -> dict:
    await ensure_builtin_evaluators(ctx.session, ctx.team_id)
    row = await ctx.session.scalar(
        select(TeamEvaluatorConfig).where(
            TeamEvaluatorConfig.team_id == ctx.team_id,
            TeamEvaluatorConfig.evaluator_key == evaluator_key,
        )
    )
    if row is None:
        row = TeamEvaluatorConfig(team_id=ctx.team_id, evaluator_key=evaluator_key, config=body.config)
        ctx.session.add(row)
    else:
        row.config = body.config
    return {"evaluator_key": evaluator_key, "config": row.config}


@router.get("/teams/{team_id}/agents/{agent_id}/runs")
async def agent_runs(agent_id: UUID, ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    version_ids = list(
        (
            await ctx.session.scalars(select(AgentVersion.id).where(AgentVersion.agent_id == agent_id))
        ).all()
    )
    if not version_ids:
        return {"items": [], "total": 0, "limit": 0, "offset": 0}
    runs = list(
        (
            await ctx.session.scalars(
                select(EvaluationRun).where(EvaluationRun.agent_version_id.in_(version_ids))
            )
        ).all()
    )
    return {
        "items": [{"id": run.id, "name": run.name, "status": run.status} for run in runs],
        "total": len(runs),
        "limit": len(runs),
        "offset": 0,
    }


@router.get("/teams/{team_id}/case-executions/{case_execution_id}")
async def unused_placeholder(case_execution_id: UUID, ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    row = await ctx.session.get(CaseExecution, case_execution_id)
    if row is None:
        raise AppError("not_found", "Case execution not found", 404)
    return {"id": row.id, "status": row.status}
