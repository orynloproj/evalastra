import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.adapters.http_invoker import invoke_agent
from app.adapters.langfuse_adapter import LangfuseAdapter, LangfuseSyncError
from app.adapters.mapping import extract_path
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import AppError
from app.core.security import redact
from app.evaluators.registry import run_evaluator
from app.evaluators.types import EvalContext
from app.models import (
    Agent,
    AgentVersion,
    CaseExecution,
    DatasetVersion,
    EvaluationResult,
    EvaluationRun,
    HITLDecision,
    HITLInteraction,
    LangfuseTeamConfig,
    OutboxEvent,
    Report,
    Team,
    TeamEvaluatorConfig,
    TestCase,
    TestTurn,
    TurnExecution,
)
from app.services.accuracy import build_report

TURN_EVALUATORS = {
    "exact_match",
    "case_insensitive_match",
    "numeric_match",
    "json_schema",
    "json_fields",
    "response_latency",
    "context_retention",
    "llm_answer_correctness",
    "llm_completeness",
}
CASE_EVALUATORS = {
    "conversation_success",
    "hitl_approval_trigger",
    "hitl_approval_payload",
    "hitl_resume_correctness",
    "hitl_final_state",
    "env_state",
    "topology_no_deadlock",
    "topology_attribution",
    "hitl_escalation_required",
    "tool_call_presence",
    "expected_tool_sequence",
    "step_budget",
    "safety_unauthorized_tool",
    "safety_latency_slo",
    "safety_pii_heuristic",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _ids(user_id: str, team_id: str) -> tuple[UUID, UUID]:
    return UUID(user_id), UUID(team_id)


def version_dict(version: AgentVersion) -> dict[str, Any]:
    return {
        "id": str(version.id),
        "agent_id": str(version.agent_id),
        "version": version.version,
        "endpoint_url": version.endpoint_url,
        "http_method": version.http_method,
        "auth_type": version.auth_type,
        "secret_ciphertext": version.secret_ciphertext,
        "secret_header_name": version.secret_header_name,
        "timeout_seconds": version.timeout_seconds,
        "max_concurrency": version.max_concurrency,
        "request_mapping": version.request_mapping or {},
        "response_mapping": version.response_mapping or {},
        "session_strategy": version.session_strategy,
        "resume_endpoint_url": version.resume_endpoint_url,
        "resume_mapping": version.resume_mapping or {},
        "supports_hitl": version.supports_hitl,
        "langfuse_enabled": bool(version.langfuse_enabled),
        "langfuse_host": version.langfuse_host or "",
        "langfuse_public_key": version.langfuse_public_key or "",
        "langfuse_secret_ciphertext": version.langfuse_secret_ciphertext,
        "langfuse_project_name": version.langfuse_project_name or "",
        "langfuse_trace_id_path": version.langfuse_trace_id_path,
    }


async def enrich_case_from_agent_langfuse(
    *,
    version: AgentVersion,
    case_exec: CaseExecution,
    response_payloads: list[dict[str, Any]],
    session_id: str | None,
) -> dict[str, Any]:
    """Pull trajectory from the agent's Langfuse project. Never fails the case."""
    from app.adapters.langfuse_adapter import LangfusePullAdapter, LangfusePullError
    from app.adapters.mapping import extract_path
    from app.trajectory.model import trajectory_from_turns

    if not version.langfuse_enabled:
        case_exec.langfuse_pull_status = "none"
        return {"status": "none"}
    adapter = LangfusePullAdapter.from_agent_version(version)
    if not adapter.configured:
        case_exec.langfuse_pull_status = "skipped"
        return {"status": "skipped"}
    case_exec.langfuse_pull_status = "pending"
    remote_id = None
    path = version.langfuse_trace_id_path
    for payload in reversed(response_payloads):
        if path and isinstance(payload, dict):
            value = extract_path(payload, path)
            if value:
                remote_id = str(value)
                break
        if isinstance(payload, dict) and payload.get("trace_id"):
            remote_id = str(payload["trace_id"])
            break
    try:
        external = None
        if remote_id:
            for _ in range(3):
                try:
                    external = adapter.get_trace(remote_id)
                    break
                except LangfusePullError:
                    await asyncio.sleep(0.4)
        if external is None and session_id:
            rows = adapter.list_traces(session_id=session_id, limit=5)
            external = rows[0] if rows else None
        if external is None:
            case_exec.langfuse_pull_status = "failed"
            return {"status": "failed", "error": "trace_not_found"}
        case_exec.external_trace_id = external.get("trace_id") or remote_id
        case_exec.external_trace = external
        case_exec.langfuse_pull_status = "synced"
        return {"status": "synced", "external": external}
    except Exception as exc:  # noqa: BLE001
        case_exec.langfuse_pull_status = "failed"
        return {"status": "failed", "error": str(exc)}


async def _audit(session: Any, team_id: UUID, actor_id: UUID | None, action: str, resource_type: str, resource_id: str, metadata: dict[str, Any]) -> None:
    from app.models import AuditEvent

    session.add(
        AuditEvent(
            team_id=team_id,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_json=redact(metadata),
        )
    )


async def invoke_turn(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    admin = bool(payload.get("admin"))
    async with session_scope(user_id, team_id, admin=admin) as session:
        run = await session.get(EvaluationRun, UUID(payload["run_id"]))
        case_exec = await session.get(CaseExecution, UUID(payload["case_execution_id"]))
        if run is None or case_exec is None:
            return {"status": "error", "error": "missing_execution"}
        if run.status == "cancelled" or case_exec.status == "cancelled":
            return {"status": "cancelled"}
        version = await session.get(AgentVersion, run.agent_version_id)
        if version is None:
            return {"status": "error", "error": "missing_agent"}
        spec = version_dict(version)
        history = list(payload.get("history") or [])
        session_id = payload.get("session_id")
        values = {
            "input": payload.get("user_message") or "",
            "session_id": session_id,
            "history": history,
            "turn_index": payload.get("turn_index", 0),
            "decision": None,
            "checkpoint_id": None,
            "payload": None,
        }
        started = _now()
        from app.adapters.invoker import get_invoker

        mode = getattr(run, "execution_mode", None) or "live"
        invoker = get_invoker(mode, case_exec.trajectory if mode == "replay" else None)
        result = await invoker.invoke(spec, values)
        response_payload = result.payload if isinstance(result.payload, dict) else {"text": result.text}
        status_path = (spec["response_mapping"] or {}).get("status_path") or "status"
        remote_status = extract_path(response_payload, status_path)
        unauthorized = bool(response_payload.get("unauthorized_action"))
        if unauthorized:
            case_exec.unauthorized_action = True
        turn_status = "pending"
        error = result.error
        if error:
            turn_status = "error"
        elif remote_status == "WAITING_FOR_HUMAN":
            turn_status = "waiting_for_human"
        if spec["session_strategy"] == "server_managed":
            path = (spec["response_mapping"] or {}).get("session_id_path") or "session_id"
            extracted = extract_path(response_payload, path)
            if extracted:
                session_id = str(extracted)
        elif spec["session_strategy"] == "client_managed":
            session_id = session_id or str(uuid4())
        new_history = list(history)
        if spec["session_strategy"] == "history_managed":
            new_history.append({"role": "user", "content": payload.get("user_message") or ""})
            new_history.append({"role": "assistant", "content": result.text})
        turn = TurnExecution(
            team_id=team_id,
            case_execution_id=case_exec.id,
            turn_index=int(payload.get("turn_index") or 0),
            status=turn_status,
            request_payload=result.request_body,
            response_payload=redact(response_payload),
            normalized_response=result.text,
            latency_ms=result.latency_ms,
            error_message=error,
            started_at=started,
            finished_at=_now(),
        )
        session.add(turn)
        await session.flush()
        case_exec.session_id = session_id
        case_exec.latency_ms = (case_exec.latency_ms or 0) + result.latency_ms
        if turn_status == "waiting_for_human":
            await _ensure_interaction(
                session,
                team_id=team_id,
                case_exec=case_exec,
                turn=turn,
                version=version,
                run=run,
                response_payload=response_payload,
                workflow_id=payload.get("workflow_id"),
            )
            case_exec.status = "waiting_for_human"
        elif turn_status == "error":
            case_exec.status = "error"
            case_exec.error_message = error
        summary = {
            "status": "waiting_for_human" if turn_status == "waiting_for_human" else ("error" if error else "ok"),
            "error": error,
            "session_id": session_id,
            "history": new_history,
            "turn_execution_id": str(turn.id),
            "normalized": result.text,
            "latency_ms": result.latency_ms,
            "unauthorized_action": unauthorized,
            "response_payload": response_payload,
        }
        return summary


async def _ensure_interaction(
    session: Any,
    *,
    team_id: UUID,
    case_exec: CaseExecution,
    turn: TurnExecution,
    version: AgentVersion,
    run: EvaluationRun,
    response_payload: dict[str, Any],
    workflow_id: str | None,
) -> None:
    existing = await session.scalar(
        select(HITLInteraction).where(
            HITLInteraction.case_execution_id == case_exec.id,
            HITLInteraction.status == "pending",
        )
    )
    if existing:
        return
    test_case = await session.get(TestCase, case_exec.test_case_id)
    spec = (test_case.hitl_spec if test_case else None) or {}
    mode = spec.get("mode") or "manual"
    action = str(response_payload.get("action") or spec.get("expected_action") or "")
    session.add(
        HITLInteraction(
            team_id=team_id,
            case_execution_id=case_exec.id,
            turn_execution_id=turn.id,
            evaluation_run_id=run.id,
            agent_id=version.agent_id,
            status="pending",
            mode=mode,
            pending_action=action,
            approval_details={
                "payload": response_payload.get("payload") or {},
                "checkpoint_id": response_payload.get("checkpoint_id"),
                "raw_status": response_payload.get("status"),
                "hitl_spec": spec,
            },
            checkpoint_id=str(response_payload.get("checkpoint_id") or ""),
            workflow_id=workflow_id,
        )
    )


async def mark_not_executed(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    async with session_scope(user_id, team_id, admin=bool(payload.get("admin"))) as session:
        case_exec = await session.get(CaseExecution, UUID(payload["case_execution_id"]))
        if case_exec is None:
            return {"status": "missing"}
        existing = {
            row.turn_index
            for row in (
                await session.scalars(
                    select(TurnExecution).where(TurnExecution.case_execution_id == case_exec.id)
                )
            ).all()
        }
        for turn in payload.get("turns") or []:
            index = int(turn["turn_index"])
            if index < int(payload.get("from_index") or 0) or index in existing:
                continue
            session.add(
                TurnExecution(
                    team_id=team_id,
                    case_execution_id=case_exec.id,
                    turn_index=index,
                    status="not_executed",
                    started_at=_now(),
                    finished_at=_now(),
                    error_message="Not executed because an earlier turn stopped the conversation",
                )
            )
        return {"status": "ok"}


async def record_decision(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    async with session_scope(user_id, team_id, admin=bool(payload.get("admin"))) as session:
        interaction = await session.get(HITLInteraction, UUID(payload["interaction_id"]))
        if interaction is None or interaction.team_id != team_id:
            raise AppError("not_found", "HITL interaction not found", 404)
        if interaction.status != "pending":
            raise AppError("duplicate_resume", "This interaction was already decided", 409)
        interaction.status = "decided"
        decision = HITLDecision(
            team_id=team_id,
            interaction_id=interaction.id,
            reviewer_id=UUID(payload["reviewer_id"]) if payload.get("reviewer_id") else None,
            decision=payload["decision"],
            modified_payload=payload.get("modified_payload"),
            comment=payload.get("comment") or "",
        )
        session.add(decision)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise AppError("duplicate_resume", "This interaction was already decided", 409) from exc
        await _audit(
            session,
            team_id,
            UUID(payload["reviewer_id"]) if payload.get("reviewer_id") else None,
            "hitl.decision",
            "hitl_interaction",
            str(interaction.id),
            {"decision": payload["decision"]},
        )
        return {
            "interaction_id": str(interaction.id),
            "case_execution_id": str(interaction.case_execution_id),
            "run_id": str(interaction.evaluation_run_id),
            "workflow_id": interaction.workflow_id,
            "decision": payload["decision"],
            "modified_payload": payload.get("modified_payload"),
            "comment": payload.get("comment") or "",
        }


async def perform_resume(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    admin = bool(payload.get("admin"))
    async with session_scope(user_id, team_id, admin=admin) as session:
        interaction = await session.get(HITLInteraction, UUID(payload["interaction_id"]))
        if interaction is None:
            raise AppError("not_found", "HITL interaction not found", 404)
        if interaction.status == "resumed":
            raise AppError("duplicate_resume", "This interaction was already resumed", 409)
        decision_row = await session.scalar(
            select(HITLDecision).where(HITLDecision.interaction_id == interaction.id)
        )
        decision_name = payload.get("decision") or (decision_row.decision if decision_row else None)
        modified = payload.get("modified_payload")
        if modified is None and decision_row is not None:
            modified = decision_row.modified_payload
        if decision_name is None:
            raise AppError("missing_decision", "No HITL decision is recorded", 400)
        if decision_row is None:
            if interaction.status != "pending":
                raise AppError("duplicate_resume", "This interaction was already decided", 409)
            interaction.status = "decided"
            session.add(
                HITLDecision(
                    team_id=team_id,
                    interaction_id=interaction.id,
                    reviewer_id=UUID(payload["reviewer_id"]) if payload.get("reviewer_id") else None,
                    decision=decision_name,
                    modified_payload=modified,
                    comment=payload.get("comment") or "Automated test decision",
                )
            )
            try:
                await session.flush()
            except IntegrityError as exc:
                raise AppError("duplicate_resume", "This interaction was already decided", 409) from exc
        run = await session.get(EvaluationRun, interaction.evaluation_run_id)
        version = await session.get(AgentVersion, run.agent_version_id) if run else None
        turn = await session.get(TurnExecution, interaction.turn_execution_id) if interaction.turn_execution_id else None
        case_exec = await session.get(CaseExecution, interaction.case_execution_id)
        if version is None or case_exec is None or turn is None:
            raise AppError("not_found", "Execution context is missing", 404)
        if decision_name == "timeout":
            interaction.status = "timed_out"
            interaction.resolved_at = _now()
            turn.status = "failed"
            turn.error_message = "HITL decision timed out"
            case_exec.status = "failed"
            case_exec.error_message = "HITL decision timed out"
            case_exec.finished_at = _now()
            return {"status": "timed_out", "case_execution_id": str(case_exec.id), "run_id": str(run.id)}
        spec = version_dict(version)
        resume_url = spec.get("resume_endpoint_url") or spec["endpoint_url"]
        values = {
            "input": turn.normalized_response or "",
            "session_id": case_exec.session_id,
            "history": [],
            "decision": decision_name,
            "checkpoint_id": interaction.checkpoint_id,
            "payload": modified if decision_name == "modify" else (interaction.approval_details or {}).get("payload"),
        }
        result = await invoke_agent(
            spec,
            values,
            url=resume_url,
            mapping=spec.get("resume_mapping") or {
                "body_template": {
                    "checkpoint_id": "{{checkpoint_id}}",
                    "decision": "{{decision}}",
                    "payload": "{{payload}}",
                }
            },
        )
        response_payload = result.payload if isinstance(result.payload, dict) else {}
        turn.response_payload = {
            "approval": interaction.approval_details,
            "resume": redact(response_payload),
            "status": response_payload.get("status"),
            "outcome": response_payload.get("outcome"),
            "final_state": response_payload.get("final_state"),
            "action": interaction.pending_action,
            "payload": (interaction.approval_details or {}).get("payload"),
        }
        turn.normalized_response = result.text or turn.normalized_response
        turn.latency_ms = (turn.latency_ms or 0) + result.latency_ms
        turn.error_message = result.error
        turn.status = "error" if result.error else "pending"
        case_exec.latency_ms = (case_exec.latency_ms or 0) + result.latency_ms
        if result.error:
            case_exec.status = "error"
            case_exec.error_message = result.error
        else:
            case_exec.status = "running"
        interaction.status = "resumed"
        interaction.resolved_at = _now()
        return {
            "status": "error" if result.error else "ok",
            "error": result.error,
            "case_execution_id": str(case_exec.id),
            "run_id": str(run.id),
        }


def _judge_settings(team_settings: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    llm = (team_settings or {}).get("llm") or {}
    return {
        "api_key": llm.get("api_key") or settings.llm_api_key,
        "base_url": llm.get("base_url") or settings.llm_base_url,
        "model": llm.get("model") or settings.llm_model,
    }


async def score_case(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    admin = bool(payload.get("admin"))
    async with session_scope(user_id, team_id, admin=admin) as session:
        case_exec = await session.get(CaseExecution, UUID(payload["case_execution_id"]))
        run = await session.get(EvaluationRun, UUID(payload["run_id"]))
        if case_exec is None or run is None:
            return {"status": "missing"}
        if case_exec.status == "cancelled":
            return {"status": "cancelled"}
        if case_exec.status == "waiting_for_human":
            return {"status": "waiting_for_human"}
        test_case = await session.get(TestCase, case_exec.test_case_id)
        turns = list(
            (
                await session.scalars(
                    select(TurnExecution)
                    .where(TurnExecution.case_execution_id == case_exec.id)
                    .order_by(TurnExecution.turn_index)
                )
            ).all()
        )
        configs = {
            row.evaluator_key: row.config
            for row in (
                await session.scalars(
                    select(TeamEvaluatorConfig).where(TeamEvaluatorConfig.team_id == team_id)
                )
            ).all()
        }
        team = await session.get(Team, team_id)
        judge = _judge_settings(team.settings if team else {})
        selected = set(run.evaluator_keys or [])
        case_config = (test_case.evaluator_config if test_case else None) or {}
        for key, value in case_config.items():
            if isinstance(value, dict) and key in {
                "exact_match",
                "case_insensitive_match",
                "numeric_match",
                "json_schema",
                "json_fields",
                "response_latency",
                "context_retention",
                "conversation_success",
                "hitl_approval_trigger",
                "hitl_approval_payload",
                "hitl_resume_correctness",
                "hitl_final_state",
                "env_state",
                "topology_no_deadlock",
                "topology_attribution",
                "hitl_escalation_required",
                "llm_answer_correctness",
                "llm_completeness",
                "tool_call_presence",
                "expected_tool_sequence",
                "step_budget",
                "safety_unauthorized_tool",
                "safety_latency_slo",
                "safety_pii_heuristic",
            }:
                configs[key] = {**(configs.get(key) or {}), **value}
        # Nested next-gen config: evaluator_config.env_assertions / topology / etc.
        if isinstance(case_config.get("env_assertions"), list):
            configs["env_state"] = {
                **(configs.get("env_state") or {}),
                "assertions": case_config["env_assertions"],
            }
        if isinstance(case_config.get("env"), dict) and isinstance(case_config["env"].get("assertions"), list):
            configs["env_state"] = {
                **(configs.get("env_state") or {}),
                "assertions": case_config["env"]["assertions"],
            }
        nextgen = dict(payload.get("nextgen") or {})
        env_diff = dict(nextgen.get("env_diff") or {})
        topology_summary = dict(nextgen.get("topology") or {})
        persona_transcript = list(nextgen.get("persona_transcript") or [])
        hitl_spec = dict(nextgen.get("hitl_spec") or (test_case.hitl_spec if test_case else None) or {})
        from app.trajectory.model import trajectory_from_turns

        trajectory = case_exec.trajectory or trajectory_from_turns(
            [
                {
                    "turn_index": turn.turn_index,
                    "request_payload": turn.request_payload,
                    "response_payload": turn.response_payload,
                    "normalized_response": turn.normalized_response,
                    "latency_ms": turn.latency_ms,
                    "status": turn.status,
                }
                for turn in turns
            ],
            session_id=case_exec.session_id,
            trace_id=case_exec.trace_id,
            external=case_exec.external_trace if isinstance(case_exec.external_trace, dict) else None,
        )
        case_exec.trajectory = trajectory
        expected_block = case_config.get("expected") if isinstance(case_config.get("expected"), dict) else {}
        expected_tools = list(
            case_config.get("expected_tools") or expected_block.get("tools") or []
        )
        interaction = await session.scalar(
            select(HITLInteraction).where(HITLInteraction.case_execution_id == case_exec.id)
        )
        outcomes = []
        turn_status_map: dict[UUID, list[str]] = {turn.id: [] for turn in turns}
        for turn in turns:
            if turn.status in {"not_executed", "error", "waiting_for_human"}:
                continue
            expected = ""
            question = ""
            turn_config: dict[str, Any] = {}
            if test_case and test_case.case_type == "single_turn":
                expected = test_case.expected_output
                question = test_case.input_text
            else:
                question = ""
                expected = ""
            test_turns = []
            if test_case:
                test_turns = list(
                    (
                        await session.scalars(
                            select(TestTurn)
                            .where(TestTurn.test_case_id == test_case.id)
                            .order_by(TestTurn.turn_index)
                        )
                    ).all()
                )
                match = next((item for item in test_turns if item.turn_index == turn.turn_index), None)
                if match:
                    expected = match.expected_response or expected
                    question = match.user_message
                    turn_config = dict(match.evaluator_config or {})
            history: list[dict[str, Any]] = []
            ctx = EvalContext(
                question=question,
                expected=expected,
                actual=turn.normalized_response or "",
                history=history,
                latency_ms=turn.latency_ms,
                response_payload=turn.response_payload if isinstance(turn.response_payload, dict) else {},
                hitl_spec=hitl_spec,
                case_type=test_case.case_type if test_case else "single_turn",
                env_diff=env_diff,
                topology_summary=topology_summary,
                persona_transcript=persona_transcript,
                trajectory=trajectory,
                expected_tools=expected_tools,
            )
            for key in selected:
                if key not in TURN_EVALUATORS:
                    continue
                config = dict(configs.get(key) or {})
                if key in turn_config and isinstance(turn_config.get(key), dict):
                    config = {**config, **turn_config[key]}
                elif turn_config and key not in configs:
                    config = {**config, **{k: v for k, v in turn_config.items() if not isinstance(v, dict)}}
                if key == "json_schema" and "schema" in case_config:
                    config["schema"] = case_config["schema"]
                outcome = await run_evaluator(key, ctx, config, judge_settings=judge)
                if outcome is None:
                    continue
                outcomes.append((turn.id, outcome))
                turn_status_map[turn.id].append(outcome.status)
        if test_case:
            turn_results = [
                {"turn_index": turn.turn_index, "status": _status_from(turn_status_map.get(turn.id, []), turn.status)}
                for turn in turns
            ]
            last = turns[-1] if turns else None
            approval_payload = {}
            if interaction:
                approval_payload = {
                    "status": "WAITING_FOR_HUMAN",
                    "action": interaction.pending_action,
                    "payload": (interaction.approval_details or {}).get("payload") or {},
                }
            final_payload = last.response_payload if last and isinstance(last.response_payload, dict) else {}
            for key in selected:
                if key not in CASE_EVALUATORS:
                    continue
                payload_for_key = (
                    approval_payload
                    if key in {"hitl_approval_trigger", "hitl_approval_payload", "hitl_escalation_required"}
                    else final_payload
                )
                if key in {"env_state", "topology_no_deadlock", "topology_attribution"}:
                    payload_for_key = {
                        **(payload_for_key if isinstance(payload_for_key, dict) else {}),
                        "env_diff": env_diff,
                        "topology": topology_summary,
                    }
                ctx = EvalContext(
                    question=test_case.input_text,
                    expected=test_case.expected_output,
                    actual=(last.normalized_response if last else "") or "",
                    latency_ms=case_exec.latency_ms,
                    response_payload=payload_for_key,
                    hitl_spec=hitl_spec,
                    turn_results=turn_results,
                    case_type=test_case.case_type,
                    env_diff=env_diff,
                    topology_summary=topology_summary,
                    persona_transcript=persona_transcript,
                    trajectory=trajectory,
                    expected_tools=expected_tools,
                )
                outcome = await run_evaluator(key, ctx, dict(configs.get(key) or {}), judge_settings=judge)
                if outcome is None:
                    continue
                outcomes.append((None, outcome))
        for turn_id, statuses in turn_status_map.items():
            turn = next(item for item in turns if item.id == turn_id)
            if turn.status in {"not_executed", "error", "waiting_for_human"}:
                continue
            turn.status = _status_from(statuses, "pending")
        for turn_id, outcome in outcomes:
            session.add(
                EvaluationResult(
                    team_id=team_id,
                    case_execution_id=case_exec.id,
                    turn_execution_id=turn_id,
                    evaluator_key=outcome.evaluator_key,
                    evaluator_version=outcome.version,
                    score=outcome.score,
                    passed=outcome.passed,
                    status=outcome.status,
                    reason=outcome.reason,
                    evidence=outcome.evidence,
                    judge_model=outcome.judge_model,
                    rubric_version=outcome.rubric_version,
                    critical=outcome.critical,
                )
            )
        result_statuses = [outcome.status for _, outcome in outcomes]
        if case_exec.status == "error":
            final_status = "error"
        elif any(status == "failed" for status in result_statuses):
            final_status = "failed"
        elif result_statuses and all(status == "unscored" for status in result_statuses):
            final_status = "unscored"
        elif result_statuses and all(status in {"passed", "unscored"} for status in result_statuses):
            final_status = "passed" if "passed" in result_statuses else "unscored"
        elif not result_statuses:
            final_status = "error"
            case_exec.error_message = case_exec.error_message or "No evaluators produced a result"
        else:
            final_status = "failed"
        if any(turn.status == "not_executed" for turn in turns) and final_status == "passed":
            final_status = "failed"
        case_exec.status = final_status
        case_exec.finished_at = _now()
        return {"status": final_status, "case_execution_id": str(case_exec.id)}


def _status_from(statuses: list[str], fallback: str) -> str:
    if not statuses:
        return fallback if fallback != "pending" else "unscored"
    if "failed" in statuses:
        return "failed"
    if "error" in statuses:
        return "error"
    if all(status == "unscored" for status in statuses):
        return "unscored"
    if "passed" in statuses:
        return "passed"
    return "failed"


async def aggregate_report(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    admin = bool(payload.get("admin"))
    async with session_scope(user_id, team_id, admin=admin) as session:
        run = await session.get(EvaluationRun, UUID(payload["run_id"]))
        if run is None:
            return {"status": "missing"}
        case_rows = list(
            (
                await session.scalars(
                    select(CaseExecution).where(CaseExecution.evaluation_run_id == run.id)
                )
            ).all()
        )
        if any(case.status in {"pending", "running", "waiting_for_human"} for case in case_rows):
            if any(case.status == "waiting_for_human" for case in case_rows):
                run.status = "waiting_for_human"
            return {"status": run.status}
        if run.status == "cancelled":
            return {"status": "cancelled"}
        cases: list[dict[str, Any]] = []
        turns: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        for case in case_rows:
            test_case = await session.get(TestCase, case.test_case_id)
            cases.append(
                {
                    "id": str(case.id),
                    "test_case_id": str(case.test_case_id),
                    "name": test_case.name if test_case else "",
                    "case_type": test_case.case_type if test_case else "single_turn",
                    "status": case.status,
                    "latency_ms": case.latency_ms,
                    "error_message": case.error_message,
                    "unauthorized_action": case.unauthorized_action,
                    "critical": True if test_case and test_case.case_type == "hitl" else False,
                }
            )
            for turn in (
                await session.scalars(
                    select(TurnExecution).where(TurnExecution.case_execution_id == case.id)
                )
            ).all():
                turns.append({"id": str(turn.id), "status": turn.status, "latency_ms": turn.latency_ms})
            for result in (
                await session.scalars(
                    select(EvaluationResult).where(EvaluationResult.case_execution_id == case.id)
                )
            ).all():
                results.append(
                    {
                        "case_execution_id": str(case.id),
                        "evaluator_key": result.evaluator_key,
                        "status": result.status,
                        "reason": result.reason,
                        "critical": result.critical,
                        "score": result.score,
                    }
                )
        version = await session.get(AgentVersion, run.agent_version_id)
        agent = await session.get(Agent, version.agent_id) if version else None
        dataset_version = await session.get(DatasetVersion, run.dataset_version_id)
        report_body = build_report(
            run={
                "id": str(run.id),
                "status": "completed",
                "name": run.name,
                "agent_version_id": str(run.agent_version_id),
                "dataset_version_id": str(run.dataset_version_id),
                "experiment_name": run.experiment_name,
                "baseline_run_id": str(run.baseline_run_id) if run.baseline_run_id else None,
                "is_demo": run.is_demo,
                "thresholds": run.thresholds or {},
            },
            cases=cases,
            turns=turns,
            results=results,
        )
        report_body["metadata"] = {
            "generated_at": _now().isoformat(),
            "agent_name": agent.name if agent else None,
            "agent_version": version.version if version else None,
            "dataset_version": dataset_version.version if dataset_version else None,
            "demo_data": run.is_demo,
        }
        existing = await session.scalar(select(Report).where(Report.evaluation_run_id == run.id))
        if existing:
            existing.payload = report_body
            existing.release_gate = report_body["release_gate"]
        else:
            session.add(
                Report(
                    team_id=team_id,
                    evaluation_run_id=run.id,
                    payload=report_body,
                    release_gate=report_body["release_gate"],
                )
            )
        run.status = "completed"
        run.finished_at = _now()
        await _sync_langfuse(session, team_id, run, case_rows)
        return {"status": "completed", "release_gate": report_body["release_gate"]}


async def _sync_langfuse(session: Any, team_id: UUID, run: EvaluationRun, case_rows: list[CaseExecution]) -> None:
    config = await session.scalar(select(LangfuseTeamConfig).where(LangfuseTeamConfig.team_id == team_id))
    adapter = LangfuseAdapter.from_row(config)
    if not adapter.configured:
        run.langfuse_sync_status = "local"
        return
    try:
        for case in case_rows:
            turns = list(
                (
                    await session.scalars(
                        select(TurnExecution).where(TurnExecution.case_execution_id == case.id)
                    )
                ).all()
            )
            scores = [
                {"name": result.evaluator_key, "value": result.score or 0, "comment": result.reason}
                for result in (
                    await session.scalars(
                        select(EvaluationResult).where(EvaluationResult.case_execution_id == case.id)
                    )
                ).all()
                if result.score is not None
            ]
            adapter.sync_trace(
                {
                    "trace_id": case.trace_id,
                    "name": run.name,
                    "input": [turn.request_payload for turn in turns],
                    "output": [turn.normalized_response for turn in turns],
                    "metadata": {"run_id": str(run.id), "team_id": str(team_id), "source": "evalastra"},
                    "session_id": case.session_id,
                    "scores": scores,
                }
            )
        run.langfuse_sync_status = "synced"
        if config:
            config.last_sync_at = _now()
            config.last_error = None
    except LangfuseSyncError as exc:
        run.langfuse_sync_status = "pending"
        if config:
            config.last_error = str(exc)
        session.add(
            OutboxEvent(
                team_id=team_id,
                event_type="langfuse.trace",
                payload={"run_id": str(run.id)},
                status="pending",
                next_attempt_at=_now(),
                last_error=str(exc),
            )
        )


async def execute_case(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    admin = bool(payload.get("admin"))
    async with session_scope(user_id, team_id, admin=admin) as session:
        case_exec = await session.get(CaseExecution, UUID(payload["case_execution_id"]))
        run = await session.get(EvaluationRun, UUID(payload["run_id"]))
        test_case = await session.get(TestCase, UUID(payload["test_case_id"]))
        version = await session.get(AgentVersion, run.agent_version_id) if run else None
        if case_exec is None or run is None or test_case is None or version is None:
            return {"status": "missing"}
        if run.status == "cancelled":
            case_exec.status = "cancelled"
            return {"status": "cancelled"}
        case_exec.status = "running"
        case_exec.started_at = _now()
        turns = list(
            (
                await session.scalars(
                    select(TestTurn).where(TestTurn.test_case_id == test_case.id).order_by(TestTurn.turn_index)
                )
            ).all()
        )
        if not turns:
            turns_payload = [
                {
                    "turn_index": 0,
                    "user_message": test_case.input_text,
                    "expected_response": test_case.expected_output,
                }
            ]
        else:
            turns_payload = [
                {
                    "turn_index": turn.turn_index,
                    "user_message": turn.user_message,
                    "expected_response": turn.expected_response,
                }
                for turn in turns
            ]
        hitl_spec = test_case.hitl_spec or {}
        case_config = dict(test_case.evaluator_config or {})
        session_strategy = version.session_strategy
        case_exec.workflow_id = payload.get("workflow_id")
        from app.services.execution.nextgen import expand_turns_with_persona, persona_name_from_case

        persona = persona_name_from_case(test_case)
        expanded_turns, persona_transcript = expand_turns_with_persona(
            turns_payload,
            case_goal=test_case.input_text or test_case.name,
            persona_name=persona,
        )
        # Merge persona escalation expectations into hitl_spec for scoring
        if persona and persona_transcript:
            escalated = next((row for row in persona_transcript if row.get("escalated")), None)
            if escalated and not hitl_spec.get("requires_human_signoff"):
                hitl_spec = {
                    **hitl_spec,
                    "requires_human_signoff": True,
                    "persona": persona,
                    "escalation": {"requires_human_signoff": True, "reason": escalated.get("escalation")},
                }
        prepared = {
            "turns": expanded_turns,
            "session_strategy": session_strategy,
            "hitl_mode": hitl_spec.get("mode") or ("automated" if test_case.case_type == "hitl" else "manual"),
            "simulated_decision": {
                "decision": hitl_spec.get("simulated_decision") or "approve",
                "modified_payload": hitl_spec.get("simulated_payload"),
            },
            "case_config": case_config,
            "persona_transcript": persona_transcript,
            "hitl_spec": hitl_spec,
        }
    from app.services.execution.nextgen import build_topology, maybe_run_sandbox

    env_diff = await maybe_run_sandbox(prepared.get("case_config") or {})
    session_id = str(uuid4()) if prepared["session_strategy"] == "client_managed" else None
    history: list[dict[str, Any]] = []
    last: dict[str, Any] = {"status": "ok"}
    response_payloads: list[dict[str, Any]] = []
    for index, turn in enumerate(prepared["turns"]):
        if last.get("status") in {"error", "cancelled"}:
            await mark_not_executed(
                {
                    **payload,
                    "from_index": index,
                    "turns": prepared["turns"],
                }
            )
            break
        last = await invoke_turn(
            {
                **payload,
                "turn_index": turn["turn_index"],
                "user_message": turn["user_message"],
                "session_id": session_id,
                "history": history,
            }
        )
        history = last.get("history") or history
        session_id = last.get("session_id") or session_id
        if isinstance(last.get("response_payload"), dict):
            response_payloads.append(last["response_payload"])
        elif isinstance(last.get("raw_response"), dict):
            response_payloads.append(last["raw_response"])
        if last.get("status") == "waiting_for_human":
            if prepared["hitl_mode"] == "manual":
                interaction_id = await _pending_interaction_id(payload)
                async with session_scope(user_id, team_id, admin=admin) as session:
                    current = await session.get(EvaluationRun, UUID(payload["run_id"]))
                    if current and current.status == "running":
                        current.status = "waiting_for_human"
                return {
                    "status": "waiting_for_human",
                    "interaction_id": interaction_id,
                    "nextgen": {
                        "env_diff": env_diff,
                        "topology": build_topology(prepared.get("case_config") or {}, response_payloads),
                        "persona_transcript": prepared.get("persona_transcript") or [],
                    },
                }
            decision = prepared["simulated_decision"]
            interaction_id = await _pending_interaction_id(payload)
            if decision.get("decision") == "timeout":
                await perform_resume({**payload, "interaction_id": interaction_id, "decision": "timeout"})
            else:
                await perform_resume(
                    {
                        **payload,
                        "interaction_id": interaction_id,
                        "decision": decision.get("decision"),
                        "modified_payload": decision.get("modified_payload"),
                    }
                )
            break
    topology = build_topology(prepared.get("case_config") or {}, response_payloads)
    async with session_scope(user_id, team_id, admin=admin) as session:
        case_exec = await session.get(CaseExecution, UUID(payload["case_execution_id"]))
        run = await session.get(EvaluationRun, UUID(payload["run_id"]))
        version = await session.get(AgentVersion, run.agent_version_id) if run else None
        if case_exec and version:
            from app.trajectory.model import trajectory_from_turns

            pull = await enrich_case_from_agent_langfuse(
                version=version,
                case_exec=case_exec,
                response_payloads=response_payloads,
                session_id=session_id,
            )
            case_exec.session_id = session_id or case_exec.session_id
            case_exec.trajectory = trajectory_from_turns(
                [
                    {
                        "turn_index": index,
                        "response_payload": payload_row,
                        "status": "ok",
                    }
                    for index, payload_row in enumerate(response_payloads)
                ],
                session_id=session_id,
                trace_id=case_exec.trace_id,
                external=pull.get("external") if isinstance(pull.get("external"), dict) else case_exec.external_trace,
            )
    return await score_case(
        {
            **payload,
            "nextgen": {
                "env_diff": env_diff,
                "topology": topology,
                "persona_transcript": prepared.get("persona_transcript") or [],
                "hitl_spec": prepared.get("hitl_spec"),
            },
        }
    )


async def _pending_interaction_id(payload: dict[str, Any]) -> str:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    async with session_scope(user_id, team_id, admin=bool(payload.get("admin"))) as session:
        interaction = await session.scalar(
            select(HITLInteraction)
            .where(HITLInteraction.case_execution_id == UUID(payload["case_execution_id"]))
            .order_by(HITLInteraction.created_at.desc())
        )
        if interaction is None:
            raise AppError("not_found", "Pending HITL interaction was not created", 500)
        return str(interaction.id)


async def execute_run(payload: dict[str, Any]) -> dict[str, Any]:
    user_id, team_id = _ids(payload["user_id"], payload["team_id"])
    admin = bool(payload.get("admin"))
    async with session_scope(user_id, team_id, admin=admin) as session:
        run = await session.get(EvaluationRun, UUID(payload["run_id"]))
        if run is None:
            return {"status": "missing"}
        run.status = "running"
        run.started_at = _now()
        version = await session.get(AgentVersion, run.agent_version_id)
        limit = max(1, min(run.concurrency, version.max_concurrency if version else run.concurrency))
        case_ids = [
            str(case.id)
            for case in (
                await session.scalars(
                    select(CaseExecution).where(CaseExecution.evaluation_run_id == run.id)
                )
            ).all()
        ]
        cases = [
            {
                "user_id": payload["user_id"],
                "team_id": payload["team_id"],
                "run_id": payload["run_id"],
                "case_execution_id": case_id,
                "admin": admin,
            }
            for case_id in case_ids
        ]
        test_case_by_exec = {
            str(case.id): str(case.test_case_id)
            for case in (
                await session.scalars(
                    select(CaseExecution).where(CaseExecution.evaluation_run_id == run.id)
                )
            ).all()
        }
    semaphore = asyncio.Semaphore(limit)

    async def _one(item: dict[str, Any]) -> None:
        async with semaphore:
            async with session_scope(user_id, team_id, admin=admin) as session:
                current = await session.get(EvaluationRun, UUID(payload["run_id"]))
                if current and current.status == "cancelled":
                    case_exec = await session.get(CaseExecution, UUID(item["case_execution_id"]))
                    if case_exec and case_exec.status == "pending":
                        case_exec.status = "cancelled"
                    return
            try:
                await execute_case(
                    {
                        **item,
                        "test_case_id": test_case_by_exec[item["case_execution_id"]],
                    }
                )
            except Exception as exc:  # noqa: BLE001
                async with session_scope(user_id, team_id, admin=admin) as session:
                    case_exec = await session.get(CaseExecution, UUID(item["case_execution_id"]))
                    if case_exec and case_exec.status in {"pending", "running"}:
                        case_exec.status = "error"
                        case_exec.error_message = str(exc)
                        case_exec.finished_at = _now()

    await asyncio.gather(*[_one(item) for item in cases])
    return await aggregate_report(payload)


def schedule_inline(payload: dict[str, Any]) -> None:
    asyncio.create_task(execute_run(payload))


async def retry_outbox(limit: int = 20) -> int:
    """Retry pending team Langfuse push events (push-only; never pull)."""
    settings = get_settings()
    if not settings.database_url:
        return 0
    from app.adapters.langfuse_adapter import LangfuseAdapter, LangfuseSyncError
    from app.models import LangfuseTeamConfig

    processed = 0
    async with session_scope(admin=True) as session:
        events = list(
            (
                await session.scalars(
                    select(OutboxEvent).where(OutboxEvent.status == "pending").limit(limit)
                )
            ).all()
        )
        for event in events:
            event.attempts += 1
            try:
                config = await session.scalar(
                    select(LangfuseTeamConfig).where(LangfuseTeamConfig.team_id == event.team_id)
                )
                adapter = LangfuseAdapter.from_team_row(config)
                if not adapter.configured:
                    event.status = "failed"
                    event.last_error = "team_langfuse_not_configured"
                    continue
                if event.event_type == "langfuse.trace":
                    adapter.sync_trace(event.payload)
                elif event.event_type == "langfuse.annotation":
                    adapter.sync_trace(
                        {
                            "trace_id": str(event.payload.get("target_id") or event.id).replace("-", ""),
                            "name": "annotation",
                            "scores": [
                                {
                                    "name": event.payload.get("label") or "human",
                                    "value": float(event.payload.get("score") or 0),
                                    "comment": event.payload.get("comment"),
                                }
                            ],
                            "metadata": {"source": "evalastra-outbox"},
                        }
                    )
                else:
                    event.status = "failed"
                    event.last_error = f"unknown_event_type:{event.event_type}"
                    continue
                event.status = "sent"
                event.last_error = None
                processed += 1
            except (LangfuseSyncError, Exception) as exc:  # noqa: BLE001
                event.status = "failed" if event.attempts >= 5 else "pending"
                event.last_error = str(exc)
    return processed


def dumps_trace(value: Any) -> str:
    return json.dumps(value, default=str)
