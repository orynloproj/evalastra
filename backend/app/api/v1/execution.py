import csv
import io
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.adapters.rate_limit import allow
from app.api.deps import TeamContext, require_team
from app.core.config import get_settings
from app.core.db import apply_tenant
from app.core.errors import AppError
from app.models import (
    AgentVersion,
    Annotation,
    CaseExecution,
    DatasetVersion,
    EvaluationResult,
    EvaluationRun,
    HITLInteraction,
    Report,
    TestCase,
    TurnExecution,
)
from app.schemas.dto import (
    AnnotationIn,
    DecisionIn,
    EvalPlanCreate,
    EvaluationCreate,
    ExperimentCreate,
    FeedbackIn,
    PromoteTraceIn,
)
from app.services.accuracy import compare_reports
from app.services.execution.engine import (
    aggregate_report,
    execute_run,
    perform_resume,
    record_decision,
    retry_outbox,
    schedule_inline,
    score_case,
)
from app.services.manifest import build_run_manifest
from app.services.online_eval import poll_agent_version

router = APIRouter()


async def _start(ctx: TeamContext, run: EvaluationRun, cases: list[CaseExecution]) -> None:
    payload = {
        "user_id": str(ctx.user.id),
        "team_id": str(ctx.team_id),
        "run_id": str(run.id),
        "concurrency": run.concurrency,
        "cases": [
            {
                "user_id": str(ctx.user.id),
                "team_id": str(ctx.team_id),
                "run_id": str(run.id),
                "case_execution_id": str(case.id),
                "test_case_id": str(case.test_case_id),
                "workflow_id": f"case-{case.id}",
            }
            for case in cases
        ],
    }
    settings = get_settings()
    if settings.eval_executor == "temporal":
        from app.workflows.client import start_evaluation

        workflow_id = await start_evaluation(payload)
        run.workflow_id = workflow_id
        for case in cases:
            case.workflow_id = f"case-{case.id}"
    else:
        schedule_inline(payload)


@router.post("/teams/{team_id}/evaluations", status_code=201)
async def create_evaluation(
    body: EvaluationCreate,
    ctx: TeamContext = Depends(require_team("evaluations:run")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    if not allow(f"eval:{ctx.team_id}", get_settings().rate_limit_eval):
        raise AppError("rate_limited", "Too many evaluation requests", 429)
    if idempotency_key:
        existing = await ctx.session.scalar(
            select(EvaluationRun).where(
                EvaluationRun.team_id == ctx.team_id,
                EvaluationRun.idempotency_key == idempotency_key,
            )
        )
        if existing:
            return {"id": existing.id, "status": existing.status, "idempotent": True}
    version = await ctx.session.get(AgentVersion, body.agent_version_id)
    dataset_version = await ctx.session.get(DatasetVersion, body.dataset_version_id)
    if version is None or version.team_id != ctx.team_id or version.status != "active":
        raise AppError("invalid_agent", "An active agent version is required", 400)
    if dataset_version is None or dataset_version.team_id != ctx.team_id or dataset_version.status != "published":
        raise AppError("invalid_dataset", "A published dataset version is required", 400)
    if body.baseline_run_id:
        baseline = await ctx.session.get(EvaluationRun, body.baseline_run_id)
        if baseline is None or baseline.team_id != ctx.team_id:
            raise AppError("invalid_baseline", "Baseline run is not in this team", 400)
    if body.repetitions < 1 or body.repetitions > 5:
        raise AppError("invalid_repetitions", "Repetitions must be between 1 and 5", 400)
    if body.execution_mode not in {"live", "replay"}:
        raise AppError("invalid_mode", "execution_mode must be live or replay", 400)
    from app.models import DatasetSlice, EvalPlan

    scoring_plan = dict(body.scoring_plan or {})
    evaluator_keys = list(body.evaluator_keys)
    thresholds = dict(body.thresholds or {"min_overall_success": 0.8})
    if body.eval_plan_id:
        plan = await ctx.session.get(EvalPlan, body.eval_plan_id)
        if plan is None or plan.team_id != ctx.team_id:
            raise AppError("invalid_plan", "Eval plan not found", 400)
        evaluator_keys = list(plan.evaluator_keys or evaluator_keys)
        scoring_plan = dict(plan.scoring_plan or scoring_plan)
        thresholds = {**thresholds, **(plan.thresholds or {})}
    tag_filter: list[str] = []
    if body.slice_id:
        slice_row = await ctx.session.get(DatasetSlice, body.slice_id)
        if slice_row is None or slice_row.team_id != ctx.team_id:
            raise AppError("invalid_slice", "Dataset slice not found", 400)
        tag_filter = list(slice_row.tag_filter or [])
    from app.services.execution.engine import version_dict

    manifest = build_run_manifest(
        dataset_version={"id": str(dataset_version.id), "version": dataset_version.version},
        agent_version=version_dict(version),
        evaluator_keys=evaluator_keys,
        evaluator_configs={},
        judge_settings={},
        scoring_plan=scoring_plan,
        execution_mode=body.execution_mode,
        seed=body.seed,
    )
    run = EvaluationRun(
        team_id=ctx.team_id,
        name=body.name,
        agent_version_id=version.id,
        dataset_version_id=dataset_version.id,
        status="running",
        started_at=datetime.now(UTC),
        concurrency=max(1, min(body.concurrency, version.max_concurrency)),
        timeout_seconds=body.timeout_seconds,
        repetitions=body.repetitions,
        evaluator_keys=evaluator_keys,
        thresholds=thresholds,
        idempotency_key=idempotency_key,
        experiment_name=body.experiment_name,
        baseline_run_id=body.baseline_run_id,
        created_by=ctx.user.id,
        run_manifest=manifest,
        scoring_plan=scoring_plan,
        execution_mode=body.execution_mode,
    )
    ctx.session.add(run)
    await ctx.session.flush()
    test_cases = list(
        (
            await ctx.session.scalars(
                select(TestCase).where(TestCase.dataset_version_id == dataset_version.id)
            )
        ).all()
    )
    if tag_filter:
        test_cases = [
            case
            for case in test_cases
            if any(tag in (case.tags or []) for tag in tag_filter)
        ]
    if not test_cases:
        raise AppError("empty_dataset", "Dataset version has no cases", 400)
    run.run_manifest = {**manifest, "case_count": len(test_cases)}
    created_cases: list[CaseExecution] = []
    for case in test_cases:
        for index in range(body.repetitions):
            execution = CaseExecution(
                team_id=ctx.team_id,
                evaluation_run_id=run.id,
                test_case_id=case.id,
                repetition_index=index,
                status="pending",
                trace_id=uuid4().hex,
            )
            ctx.session.add(execution)
            created_cases.append(execution)
    await ctx.session.flush()
    await ctx.session.commit()
    await apply_tenant(ctx.session, ctx.user.id, ctx.team_id)
    await _start(ctx, run, created_cases)
    await ctx.session.commit()
    return {"id": run.id, "status": run.status, "cases": len(created_cases)}


@router.get("/teams/{team_id}/evaluations")
async def list_evaluations(
    limit: int = Query(20, le=100),
    offset: int = Query(0, ge=0),
    status: str | None = None,
    ctx: TeamContext = Depends(require_team("evaluations:read")),
) -> dict:
    stmt = select(EvaluationRun).where(EvaluationRun.team_id == ctx.team_id)
    if status:
        stmt = stmt.where(EvaluationRun.status == status)
    total = int(await ctx.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        (await ctx.session.scalars(stmt.order_by(EvaluationRun.created_at.desc()).limit(limit).offset(offset))).all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "name": row.name,
                "status": row.status,
                "experiment_name": row.experiment_name,
                "created_at": row.created_at,
                "finished_at": row.finished_at,
                "is_demo": row.is_demo,
                "langfuse_sync_status": row.langfuse_sync_status,
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/teams/{team_id}/evaluations/{run_id}")
async def get_evaluation(run_id: UUID, ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    run = await ctx.session.get(EvaluationRun, run_id)
    if run is None or run.team_id != ctx.team_id:
        raise AppError("not_found", "Evaluation not found", 404)
    total = int(
        await ctx.session.scalar(
            select(func.count()).select_from(CaseExecution).where(CaseExecution.evaluation_run_id == run.id)
        )
        or 0
    )
    done = int(
        await ctx.session.scalar(
            select(func.count())
            .select_from(CaseExecution)
            .where(
                CaseExecution.evaluation_run_id == run.id,
                CaseExecution.status.in_(["passed", "failed", "error", "cancelled", "unscored"]),
            )
        )
        or 0
    )
    return {
        "id": run.id,
        "name": run.name,
        "status": run.status,
        "concurrency": run.concurrency,
        "timeout_seconds": run.timeout_seconds,
        "repetitions": run.repetitions,
        "evaluator_keys": run.evaluator_keys,
        "agent_version_id": run.agent_version_id,
        "dataset_version_id": run.dataset_version_id,
        "experiment_name": run.experiment_name,
        "baseline_run_id": run.baseline_run_id,
        "progress": {"completed": done, "total": total},
        "langfuse_sync_status": run.langfuse_sync_status,
        "is_demo": run.is_demo,
        "created_at": run.created_at,
        "finished_at": run.finished_at,
    }


@router.get("/teams/{team_id}/evaluations/{run_id}/cases")
async def evaluation_cases(
    run_id: UUID,
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
    ctx: TeamContext = Depends(require_team("evaluations:read")),
) -> dict:
    stmt = select(CaseExecution).where(CaseExecution.evaluation_run_id == run_id)
    total = int(await ctx.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list((await ctx.session.scalars(stmt.limit(limit).offset(offset))).all())
    items = []
    for row in rows:
        case = await ctx.session.get(TestCase, row.test_case_id)
        items.append(
            {
                "id": row.id,
                "test_case_id": row.test_case_id,
                "name": case.name if case else "",
                "case_type": case.case_type if case else "",
                "status": row.status,
                "latency_ms": row.latency_ms,
                "trace_id": row.trace_id,
                "error_message": row.error_message,
                "unauthorized_action": row.unauthorized_action,
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("/teams/{team_id}/evaluations/{run_id}/cancel")
async def cancel_evaluation(run_id: UUID, ctx: TeamContext = Depends(require_team("evaluations:run"))) -> dict:
    run = await ctx.session.get(EvaluationRun, run_id)
    if run is None or run.team_id != ctx.team_id:
        raise AppError("not_found", "Evaluation not found", 404)
    if run.status in {"completed", "cancelled"}:
        return {"id": run.id, "status": run.status}
    run.status = "cancelled"
    cases = (
        await ctx.session.scalars(
            select(CaseExecution).where(
                CaseExecution.evaluation_run_id == run.id,
                CaseExecution.status.in_(["pending", "running", "waiting_for_human"]),
            )
        )
    ).all()
    for case in cases:
        case.status = "cancelled"
    if run.workflow_id and get_settings().eval_executor == "temporal":
        from app.workflows.client import cancel_workflow

        await cancel_workflow(run.workflow_id)
    return {"id": run.id, "status": run.status}


@router.get("/teams/{team_id}/hitl/pending")
async def pending_hitl(ctx: TeamContext = Depends(require_team("hitl:read"))) -> dict:
    rows = list(
        (
            await ctx.session.scalars(
                select(HITLInteraction).where(
                    HITLInteraction.team_id == ctx.team_id,
                    HITLInteraction.status == "pending",
                )
            )
        ).all()
    )
    items = []
    for row in rows:
        run = await ctx.session.get(EvaluationRun, row.evaluation_run_id)
        items.append(
            {
                "id": row.id,
                "team_id": row.team_id,
                "agent_id": row.agent_id,
                "evaluation_run_id": row.evaluation_run_id,
                "evaluation_name": run.name if run else "",
                "pending_action": row.pending_action,
                "approval_details": row.approval_details,
                "requested_at": row.requested_at,
                "status": row.status,
                "mode": row.mode,
            }
        )
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.post("/teams/{team_id}/hitl/{interaction_id}/decision")
async def decide(
    interaction_id: UUID,
    body: DecisionIn,
    ctx: TeamContext = Depends(require_team("hitl:decide")),
) -> dict:
    if body.decision not in {"approve", "reject", "modify", "timeout", "invalid"}:
        raise AppError("invalid_decision", "Unsupported HITL decision", 400)
    interaction = await ctx.session.get(HITLInteraction, interaction_id)
    if interaction is None or interaction.team_id != ctx.team_id:
        raise AppError("not_found", "HITL interaction not found", 404)
    payload = {
        "user_id": str(ctx.user.id),
        "team_id": str(ctx.team_id),
        "interaction_id": str(interaction.id),
        "reviewer_id": str(ctx.user.id),
        "decision": body.decision,
        "modified_payload": body.modified_payload,
        "comment": body.comment,
        "run_id": str(interaction.evaluation_run_id),
        "case_execution_id": str(interaction.case_execution_id),
    }
    await ctx.session.commit()
    recorded = await record_decision(payload)
    settings = get_settings()
    if settings.eval_executor == "temporal" and recorded.get("workflow_id"):
        from app.workflows.client import signal_hitl

        await signal_hitl(recorded["workflow_id"], payload)
        return {"status": "signaled", "interaction_id": interaction_id}
    await perform_resume(payload)
    await score_case(
        {
            "user_id": str(ctx.user.id),
            "team_id": str(ctx.team_id),
            "run_id": str(interaction.evaluation_run_id),
            "case_execution_id": str(interaction.case_execution_id),
        }
    )
    await aggregate_report(
        {
            "user_id": str(ctx.user.id),
            "team_id": str(ctx.team_id),
            "run_id": str(interaction.evaluation_run_id),
        }
    )
    return {"status": "resumed", "interaction_id": interaction_id}


@router.get("/teams/{team_id}/evaluations/{run_id}/report")
async def get_report(run_id: UUID, ctx: TeamContext = Depends(require_team("reports:read"))) -> dict:
    report = await ctx.session.scalar(select(Report).where(Report.evaluation_run_id == run_id))
    if report is None or report.team_id != ctx.team_id:
        raise AppError("not_found", "Report is not ready", 404)
    return report.payload


@router.get("/teams/{team_id}/evaluations/{run_id}/report.csv")
async def get_report_csv(run_id: UUID, ctx: TeamContext = Depends(require_team("reports:read"))) -> Response:
    report = await ctx.session.scalar(select(Report).where(Report.evaluation_run_id == run_id))
    if report is None or report.team_id != ctx.team_id:
        raise AppError("not_found", "Report is not ready", 404)
    cases = (
        await ctx.session.scalars(select(CaseExecution).where(CaseExecution.evaluation_run_id == run_id))
    ).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["case_name", "case_type", "status", "latency_ms", "error", "trace_id"])
    for case in cases:
        test_case = await ctx.session.get(TestCase, case.test_case_id)
        writer.writerow(
            [
                test_case.name if test_case else "",
                test_case.case_type if test_case else "",
                case.status,
                case.latency_ms or "",
                case.error_message or "",
                case.trace_id,
            ]
        )
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="report-{run_id}.csv"'},
    )


@router.get("/teams/{team_id}/reports")
async def list_reports(ctx: TeamContext = Depends(require_team("reports:read"))) -> dict:
    rows = list(
        (
            await ctx.session.scalars(
                select(Report).where(Report.team_id == ctx.team_id).order_by(Report.created_at.desc())
            )
        ).all()
    )
    items = []
    for row in rows:
        payload = row.payload or {}
        items.append(
            {
                "id": row.id,
                "evaluation_run_id": row.evaluation_run_id,
                "overall_success_rate": payload.get("overall_success_rate"),
                "release_gate": row.release_gate,
                "created_at": row.created_at,
                "name": payload.get("name"),
            }
        )
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.get("/teams/{team_id}/experiments")
async def experiments(ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    rows = list(
        (
            await ctx.session.scalars(
                select(EvaluationRun)
                .where(EvaluationRun.team_id == ctx.team_id, EvaluationRun.experiment_name.is_not(None))
                .order_by(EvaluationRun.created_at.desc())
            )
        ).all()
    )
    items = []
    for row in rows:
        report = await ctx.session.scalar(select(Report).where(Report.evaluation_run_id == row.id))
        items.append(
            {
                "id": row.id,
                "name": row.experiment_name,
                "run_name": row.name,
                "status": row.status,
                "baseline_run_id": row.baseline_run_id,
                "overall_success_rate": (report.payload or {}).get("overall_success_rate") if report else None,
                "langfuse_sync_status": row.langfuse_sync_status,
                "created_at": row.created_at,
            }
        )
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.get("/teams/{team_id}/experiments/compare")
async def compare(
    baseline_id: UUID,
    candidate_id: UUID,
    ctx: TeamContext = Depends(require_team("reports:read")),
) -> dict:
    baseline = await ctx.session.scalar(select(Report).where(Report.evaluation_run_id == baseline_id))
    candidate = await ctx.session.scalar(select(Report).where(Report.evaluation_run_id == candidate_id))
    if baseline is None or candidate is None or baseline.team_id != ctx.team_id or candidate.team_id != ctx.team_id:
        raise AppError("not_found", "Both reports must exist in this team", 404)
    return compare_reports(baseline.payload, candidate.payload)


@router.get("/teams/{team_id}/traces")
async def traces(
    limit: int = Query(20, le=100),
    offset: int = Query(0, ge=0),
    ctx: TeamContext = Depends(require_team("evaluations:read")),
) -> dict:
    stmt = select(CaseExecution).where(CaseExecution.team_id == ctx.team_id)
    total = int(await ctx.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        (
            await ctx.session.scalars(stmt.order_by(CaseExecution.created_at.desc()).limit(limit).offset(offset))
        ).all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "trace_id": row.trace_id,
                "status": row.status,
                "latency_ms": row.latency_ms,
                "evaluation_run_id": row.evaluation_run_id,
                "langfuse_sync_status": "local",
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/teams/{team_id}/traces/{case_execution_id}")
async def trace_detail(case_execution_id: UUID, ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    case = await ctx.session.get(CaseExecution, case_execution_id)
    if case is None or case.team_id != ctx.team_id:
        raise AppError("not_found", "Trace not found", 404)
    turns = list(
        (
            await ctx.session.scalars(
                select(TurnExecution).where(TurnExecution.case_execution_id == case.id).order_by(TurnExecution.turn_index)
            )
        ).all()
    )
    results = list(
        (
            await ctx.session.scalars(
                select(EvaluationResult).where(EvaluationResult.case_execution_id == case.id)
            )
        ).all()
    )
    source = "local"
    if case.external_trace:
        source = "local+agent_langfuse"
    return {
        "id": case.id,
        "trace_id": case.trace_id,
        "status": case.status,
        "session_id": case.session_id,
        "latency_ms": case.latency_ms,
        "source": source,
        "external_trace_id": case.external_trace_id,
        "langfuse_pull_status": case.langfuse_pull_status,
        "external_trace": case.external_trace,
        "trajectory": case.trajectory,
        "turns": [
            {
                "id": turn.id,
                "turn_index": turn.turn_index,
                "status": turn.status,
                "request": turn.request_payload,
                "response": turn.response_payload,
                "normalized_response": turn.normalized_response,
                "latency_ms": turn.latency_ms,
                "error_message": turn.error_message,
            }
            for turn in turns
        ],
        "scores": [
            {
                "evaluator_key": result.evaluator_key,
                "status": result.status,
                "score": result.score,
                "reason": result.reason,
                "evidence": result.evidence,
                "judge_model": result.judge_model,
            }
            for result in results
        ],
    }


@router.get("/teams/{team_id}/annotations")
async def list_annotations(ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    rows = list(
        (
            await ctx.session.scalars(
                select(Annotation).where(Annotation.team_id == ctx.team_id).order_by(Annotation.created_at.desc())
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "target_type": row.target_type,
                "target_id": row.target_id,
                "score": row.score,
                "label": row.label,
                "comment": row.comment,
                "sync_status": row.sync_status,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "total": len(rows),
        "limit": len(rows),
        "offset": 0,
    }


@router.post("/teams/{team_id}/annotations", status_code=201)
async def post_annotation(body: AnnotationIn, ctx: TeamContext = Depends(require_team("annotations:write"))) -> dict:
    row = Annotation(
        team_id=ctx.team_id,
        target_type=body.target_type,
        target_id=body.target_id,
        author_id=ctx.user.id,
        score=body.score,
        label=body.label,
        comment=body.comment,
        sync_status="local",
    )
    ctx.session.add(row)
    await ctx.session.flush()
    from app.adapters.langfuse_adapter import LangfuseAdapter, LangfuseSyncError
    from app.models import LangfuseTeamConfig, OutboxEvent

    config = await ctx.session.scalar(
        select(LangfuseTeamConfig).where(LangfuseTeamConfig.team_id == ctx.team_id)
    )
    adapter = LangfuseAdapter.from_row(config)
    if adapter.configured and body.score is not None:
        try:
            adapter.sync_trace(
                {
                    "trace_id": str(body.target_id).replace("-", ""),
                    "name": "annotation",
                    "input": {"target_type": body.target_type},
                    "output": {"comment": body.comment},
                    "scores": [{"name": body.label or "human", "value": body.score, "comment": body.comment}],
                }
            )
            row.sync_status = "synced"
        except LangfuseSyncError as exc:
            row.sync_status = "pending"
            ctx.session.add(
                OutboxEvent(
                    team_id=ctx.team_id,
                    event_type="langfuse.annotation",
                    payload={"annotation_id": str(row.id)},
                    status="pending",
                    last_error=str(exc),
                )
            )
    return {"id": row.id, "sync_status": row.sync_status}


@router.get("/teams/{team_id}/dashboard/summary")
async def dashboard_summary(ctx: TeamContext = Depends(require_team("team:read"))) -> dict:
    from app.models import Agent, AuditEvent, TestSuite

    agents = int(await ctx.session.scalar(select(func.count()).select_from(Agent).where(Agent.team_id == ctx.team_id)) or 0)
    suites = int(
        await ctx.session.scalar(select(func.count()).select_from(TestSuite).where(TestSuite.team_id == ctx.team_id))
        or 0
    )
    runs = list(
        (
            await ctx.session.scalars(
                select(EvaluationRun)
                .where(EvaluationRun.team_id == ctx.team_id)
                .order_by(EvaluationRun.created_at.desc())
                .limit(5)
            )
        ).all()
    )
    completed = (
        await ctx.session.scalars(
            select(Report).where(Report.team_id == ctx.team_id).order_by(Report.created_at.desc()).limit(1)
        )
    ).first()
    pending = int(
        await ctx.session.scalar(
            select(func.count())
            .select_from(HITLInteraction)
            .where(HITLInteraction.team_id == ctx.team_id, HITLInteraction.status == "pending")
        )
        or 0
    )
    failures = int(
        await ctx.session.scalar(
            select(func.count())
            .select_from(CaseExecution)
            .where(CaseExecution.team_id == ctx.team_id, CaseExecution.status.in_(["failed", "error"]))
        )
        or 0
    )
    activity = list(
        (
            await ctx.session.scalars(
                select(AuditEvent)
                .where(AuditEvent.team_id == ctx.team_id)
                .order_by(AuditEvent.created_at.desc())
                .limit(8)
            )
        ).all()
    )
    from datetime import timedelta
    from app.models import OnlineTraceEvaluation

    since = datetime.now(UTC) - timedelta(hours=24)
    online_rows = list(
        (
            await ctx.session.scalars(
                select(OnlineTraceEvaluation).where(
                    OnlineTraceEvaluation.team_id == ctx.team_id,
                    OnlineTraceEvaluation.created_at >= since,
                )
            )
        ).all()
    )
    online_fails = sum(1 for row in online_rows if row.safety_failed)
    return {
        "agents": agents,
        "test_suites": suites,
        "overall_accuracy": (completed.payload or {}).get("overall_success_rate") if completed else None,
        "hitl_pending": pending,
        "evaluation_failures": failures,
        "online_sampled_24h": len(online_rows),
        "online_safety_fails_24h": online_fails,
        "online_fail_rate": round(online_fails / len(online_rows), 4) if online_rows else None,
        "recent_evaluations": [
            {"id": run.id, "name": run.name, "status": run.status, "created_at": run.created_at} for run in runs
        ],
        "recent_activity": [
            {"id": event.id, "action": event.action, "resource_type": event.resource_type, "created_at": event.created_at}
            for event in activity
        ],
    }


@router.get("/teams/{team_id}/dashboard/trends")
async def dashboard_trends(ctx: TeamContext = Depends(require_team("team:read"))) -> dict:
    reports = list(
        (
            await ctx.session.scalars(
                select(Report).where(Report.team_id == ctx.team_id).order_by(Report.created_at.asc()).limit(30)
            )
        ).all()
    )
    return {
        "items": [
            {
                "at": row.created_at,
                "overall_success_rate": (row.payload or {}).get("overall_success_rate"),
                "run_id": row.evaluation_run_id,
                "name": (row.payload or {}).get("name"),
            }
            for row in reports
        ]
    }


@router.post("/internal/execute")
async def execute_now(body: dict) -> dict:
    """Test helper is not exposed. Real execution is started by the evaluations route."""
    raise AppError("not_found", "Not found", 404)


@router.get("/teams/{team_id}/online-evaluations")
async def list_online_evaluations(
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
    ctx: TeamContext = Depends(require_team("evaluations:read")),
) -> dict:
    from app.models import OnlineTraceEvaluation

    stmt = select(OnlineTraceEvaluation).where(OnlineTraceEvaluation.team_id == ctx.team_id)
    total = int(await ctx.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        (
            await ctx.session.scalars(
                stmt.order_by(OnlineTraceEvaluation.created_at.desc()).limit(limit).offset(offset)
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "agent_version_id": row.agent_version_id,
                "external_trace_id": row.external_trace_id,
                "status": row.status,
                "safety_failed": row.safety_failed,
                "experiment_id": row.experiment_id,
                "variant": row.variant,
                "scores": row.scores,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/teams/{team_id}/online-evaluations/poll")
async def poll_online(
    agent_version_id: UUID = Query(...),
    ctx: TeamContext = Depends(require_team("evaluations:run")),
) -> dict:
    return await poll_agent_version(ctx.team_id, agent_version_id, admin=False)


@router.post("/teams/{team_id}/feedback", status_code=201)
async def post_feedback(body: FeedbackIn, ctx: TeamContext = Depends(require_team("annotations:write"))) -> dict:
    from app.models import FeedbackEvent
    from uuid import uuid4

    row = FeedbackEvent(
        id=uuid4(),
        team_id=ctx.team_id,
        target_type=body.target_type,
        target_id=body.target_id,
        author_id=ctx.user.id,
        rating=body.rating,
        label=body.label,
        comment=body.comment,
    )
    ctx.session.add(row)
    await ctx.session.flush()
    return {"id": row.id}


@router.post("/teams/{team_id}/traces/{case_execution_id}/promote", status_code=201)
async def promote_trace(
    case_execution_id: UUID,
    body: PromoteTraceIn,
    ctx: TeamContext = Depends(require_team("suites:write")),
) -> dict:
    from app.models import DatasetVersion

    case = await ctx.session.get(CaseExecution, case_execution_id)
    if case is None or case.team_id != ctx.team_id:
        raise AppError("not_found", "Trace not found", 404)
    dataset_version = await ctx.session.get(DatasetVersion, body.dataset_version_id)
    if dataset_version is None or dataset_version.team_id != ctx.team_id or dataset_version.status != "draft":
        raise AppError("invalid_dataset", "Promote requires a draft dataset version", 400)
    turns = list(
        (
            await ctx.session.scalars(
                select(TurnExecution).where(TurnExecution.case_execution_id == case.id).order_by(TurnExecution.turn_index)
            )
        ).all()
    )
    first = turns[0] if turns else None
    input_text = ""
    expected = ""
    if first and isinstance(first.request_payload, dict):
        input_text = str(first.request_payload.get("message") or first.request_payload.get("input") or "")
    if first:
        expected = first.normalized_response or ""
    if case.trajectory:
        input_text = input_text or str(case.trajectory.get("input") or "")
        expected = expected or str(case.trajectory.get("output") or "")
    order = int(
        await ctx.session.scalar(
            select(func.coalesce(func.max(TestCase.order_index), -1)).where(
                TestCase.dataset_version_id == dataset_version.id
            )
        )
        or -1
    )
    test_case = TestCase(
        team_id=ctx.team_id,
        dataset_version_id=dataset_version.id,
        case_type="single_turn",
        name=body.name or f"Promoted {case.external_trace_id or case.trace_id}",
        input_text=input_text,
        expected_output=expected if isinstance(expected, str) else str(expected),
        tags=["promoted", "online"],
        evaluator_config={},
        order_index=order + 1,
    )
    ctx.session.add(test_case)
    await ctx.session.flush()
    return {"id": test_case.id, "dataset_version_id": dataset_version.id}


@router.get("/teams/{team_id}/experiments/managed")
async def list_managed_experiments(ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    from app.models import Experiment

    rows = list(
        (
            await ctx.session.scalars(
                select(Experiment).where(Experiment.team_id == ctx.team_id).order_by(Experiment.created_at.desc())
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "name": row.name,
                "description": row.description,
                "primary_metrics": row.primary_metrics,
                "baseline_agent_version_id": row.baseline_agent_version_id,
                "candidate_agent_version_id": row.candidate_agent_version_id,
                "status": row.status,
            }
            for row in rows
        ]
    }


@router.post("/teams/{team_id}/experiments/managed", status_code=201)
async def create_managed_experiment(
    body: ExperimentCreate,
    ctx: TeamContext = Depends(require_team("evaluations:run")),
) -> dict:
    from app.models import Experiment
    from uuid import uuid4

    row = Experiment(
        id=uuid4(),
        team_id=ctx.team_id,
        name=body.name,
        description=body.description,
        primary_metrics=body.primary_metrics,
        baseline_agent_version_id=body.baseline_agent_version_id,
        candidate_agent_version_id=body.candidate_agent_version_id,
        created_by=ctx.user.id,
    )
    ctx.session.add(row)
    await ctx.session.flush()
    return {"id": row.id, "name": row.name}


@router.get("/teams/{team_id}/eval-plans")
async def list_eval_plans(ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    from app.models import EvalPlan

    rows = list(
        (await ctx.session.scalars(select(EvalPlan).where(EvalPlan.team_id == ctx.team_id))).all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "name": row.name,
                "version": row.version,
                "dataset_version_id": row.dataset_version_id,
                "slice_id": row.slice_id,
                "agent_version_id": row.agent_version_id,
                "evaluator_keys": row.evaluator_keys,
                "scoring_plan": row.scoring_plan,
                "thresholds": row.thresholds,
                "online_sampling": row.online_sampling,
            }
            for row in rows
        ]
    }


@router.post("/teams/{team_id}/eval-plans", status_code=201)
async def create_eval_plan(body: EvalPlanCreate, ctx: TeamContext = Depends(require_team("evaluations:run"))) -> dict:
    from app.models import EvalPlan
    from uuid import uuid4

    row = EvalPlan(
        id=uuid4(),
        team_id=ctx.team_id,
        name=body.name,
        dataset_version_id=body.dataset_version_id,
        slice_id=body.slice_id,
        agent_version_id=body.agent_version_id,
        evaluator_keys=body.evaluator_keys,
        scoring_plan=body.scoring_plan,
        thresholds=body.thresholds,
        online_sampling=body.online_sampling,
        created_by=ctx.user.id,
    )
    ctx.session.add(row)
    await ctx.session.flush()
    return {"id": row.id, "name": row.name, "version": row.version}


@router.get("/teams/{team_id}/leaderboards")
async def leaderboards(ctx: TeamContext = Depends(require_team("evaluations:read"))) -> dict:
    reports = list(
        (
            await ctx.session.scalars(
                select(Report).where(Report.team_id == ctx.team_id).order_by(Report.created_at.desc()).limit(100)
            )
        ).all()
    )
    by_agent: dict[str, dict] = {}
    for report in reports:
        payload = report.payload or {}
        agent_id = str(payload.get("agent_version_id") or "unknown")
        bucket = by_agent.setdefault(
            agent_id,
            {"agent_version_id": agent_id, "runs": 0, "success_sum": 0.0, "latency_sum": 0.0, "latency_n": 0},
        )
        rate = payload.get("overall_success_rate")
        if rate is not None:
            bucket["runs"] += 1
            bucket["success_sum"] += float(rate)
        avg_lat = (payload.get("latency_ms") or {}).get("avg")
        if avg_lat is not None:
            bucket["latency_sum"] += float(avg_lat)
            bucket["latency_n"] += 1
    items = []
    for bucket in by_agent.values():
        items.append(
            {
                "agent_version_id": bucket["agent_version_id"],
                "runs": bucket["runs"],
                "avg_success_rate": round(bucket["success_sum"] / bucket["runs"], 4) if bucket["runs"] else None,
                "avg_latency_ms": round(bucket["latency_sum"] / bucket["latency_n"], 2) if bucket["latency_n"] else None,
            }
        )
    items.sort(key=lambda row: row["avg_success_rate"] or 0, reverse=True)
    return {"items": items}


@router.post("/teams/{team_id}/integrations/langfuse/retry-outbox")
async def retry_langfuse_outbox(ctx: TeamContext = Depends(require_team("integrations:write"))) -> dict:
    processed = await retry_outbox(limit=50)
    return {"processed": processed, "mode": "push_only"}


@router.get("/teams/{team_id}/dashboard/online")
async def dashboard_online(ctx: TeamContext = Depends(require_team("team:read"))) -> dict:
    from datetime import timedelta
    from app.models import OnlineTraceEvaluation

    since = datetime.now(UTC) - timedelta(hours=24)
    rows = list(
        (
            await ctx.session.scalars(
                select(OnlineTraceEvaluation).where(
                    OnlineTraceEvaluation.team_id == ctx.team_id,
                    OnlineTraceEvaluation.created_at >= since,
                )
            )
        ).all()
    )
    failed = sum(1 for row in rows if row.safety_failed)
    return {
        "sampled_24h": len(rows),
        "safety_fails_24h": failed,
        "fail_rate": round(failed / len(rows), 4) if rows else None,
    }


async def run_inline_for_tests(payload: dict) -> dict:
    return await execute_run(payload)
