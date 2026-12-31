"""Online evaluation: poll agent Langfuse, sample, score, store."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select

from app.adapters.langfuse_adapter import LangfusePullAdapter, LangfusePullError
from app.core.db import session_scope
from app.evaluators.registry import run_evaluator
from app.evaluators.types import EvalContext
from app.models import AgentVersion, OnlineEvalCursor, OnlineTraceEvaluation, Team, TeamEvaluatorConfig
from app.services.execution.engine import _judge_settings


def _now() -> datetime:
    return datetime.now(UTC)


def _should_sample(rate: float, trajectory: dict[str, Any]) -> bool:
    meta = trajectory.get("metadata") or {}
    tags = meta.get("tags") or []
    if meta.get("error") or "error" in tags or meta.get("hitl") or "hitl" in tags:
        return True
    return random.random() < max(0.0, min(1.0, rate))


async def poll_agent_version(team_id: UUID, agent_version_id: UUID, *, admin: bool = True) -> dict[str, Any]:
    async with session_scope(admin=admin) as session:
        version = await session.get(AgentVersion, agent_version_id)
        if version is None or version.team_id != team_id:
            return {"status": "missing"}
        if not version.langfuse_enabled or not version.online_eval_enabled:
            return {"status": "disabled"}
        cursor = await session.scalar(
            select(OnlineEvalCursor).where(OnlineEvalCursor.agent_version_id == version.id)
        )
        if cursor is None:
            cursor = OnlineEvalCursor(id=uuid4(), team_id=team_id, agent_version_id=version.id)
            session.add(cursor)
            await session.flush()
        lookback = timedelta(minutes=int(version.online_lookback_minutes or 30))
        from_ts = cursor.last_fetched_at or (_now() - lookback)
        adapter = LangfusePullAdapter.from_agent_version(version)
        if not adapter.configured:
            cursor.last_error = "agent_langfuse_not_configured"
            return {"status": "not_configured"}
        try:
            traces = adapter.list_traces(
                from_timestamp=from_ts,
                limit=int(version.online_max_traces_per_poll or 50),
            )
        except LangfusePullError as exc:
            cursor.last_error = str(exc)
            return {"status": "pull_failed", "error": str(exc)}

        team = await session.get(Team, team_id)
        judge = _judge_settings(team.settings if team else {})
        configs = {
            row.evaluator_key: row.config
            for row in (
                await session.scalars(select(TeamEvaluatorConfig).where(TeamEvaluatorConfig.team_id == team_id))
            ).all()
        }
        keys = list(version.online_evaluator_keys or ["safety_latency_slo", "safety_unauthorized_tool", "step_budget"])
        sampled = 0
        scored = 0
        for trace in traces:
            if not _should_sample(float(version.online_sample_rate or 0.1), trace):
                continue
            sampled += 1
            external_id = str(trace.get("trace_id") or "")
            if not external_id:
                continue
            existing = await session.scalar(
                select(OnlineTraceEvaluation).where(
                    OnlineTraceEvaluation.team_id == team_id,
                    OnlineTraceEvaluation.external_trace_id == external_id,
                )
            )
            if existing:
                continue
            output = trace.get("output")
            actual = output if isinstance(output, str) else str((output or {}).get("answer") or output or "")
            ctx = EvalContext(
                question=str(trace.get("input") or ""),
                expected="",
                actual=actual,
                response_payload=output if isinstance(output, dict) else {"answer": actual},
                trajectory=trace,
                case_type="single_turn",
            )
            outcomes = []
            safety_failed = False
            for key in keys:
                outcome = await run_evaluator(key, ctx, dict(configs.get(key) or {}), judge_settings=judge)
                if outcome is None:
                    continue
                outcomes.append(outcome.as_dict())
                if outcome.critical and outcome.status == "failed":
                    safety_failed = True
            meta = trace.get("metadata") or {}
            session.add(
                OnlineTraceEvaluation(
                    id=uuid4(),
                    team_id=team_id,
                    agent_version_id=version.id,
                    external_trace_id=external_id,
                    session_id=trace.get("session_id"),
                    status="scored",
                    trajectory=trace,
                    scores=outcomes,
                    safety_failed=safety_failed,
                    experiment_id=str(meta.get("experiment_id") or meta.get("experimentId") or "") or None,
                    variant=str(meta.get("variant") or "") or None,
                    metadata_json=meta,
                )
            )
            scored += 1
            cursor.last_trace_id = external_id
        cursor.last_fetched_at = _now()
        cursor.last_error = None
        return {"status": "ok", "fetched": len(traces), "sampled": sampled, "scored": scored}


async def poll_all_online_agents() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    async with session_scope(admin=True) as session:
        versions = list(
            (
                await session.scalars(
                    select(AgentVersion).where(
                        AgentVersion.langfuse_enabled.is_(True),
                        AgentVersion.online_eval_enabled.is_(True),
                        AgentVersion.status == "active",
                    )
                )
            ).all()
        )
        targets = [(version.team_id, version.id) for version in versions]
    for team_id, version_id in targets:
        results.append(await poll_agent_version(team_id, version_id, admin=True))
    return results
