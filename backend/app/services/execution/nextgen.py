from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.env.protocols import SandboxNotConfigured
from app.env.session import SandboxSession, runtime_from_config, spec_from_config
from app.personas import PersonaEngine, get_persona
from app.topology.graph import TopologyTracker


def persona_name_from_case(test_case: Any) -> str | None:
    hitl_spec = getattr(test_case, "hitl_spec", None) or {}
    evaluator_config = getattr(test_case, "evaluator_config", None) or {}
    name = hitl_spec.get("persona") or evaluator_config.get("persona")
    return str(name) if name else None


def expand_turns_with_persona(
    turns_payload: list[dict[str, Any]],
    *,
    case_goal: str,
    persona_name: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep scripted turn 0; append persona-generated follow-ups when configured."""
    if not persona_name:
        return turns_payload, []
    try:
        persona = get_persona(persona_name)
    except KeyError:
        return turns_payload, []
    engine = PersonaEngine()
    transcript: list[dict[str, Any]] = []
    expanded = list(turns_payload)
    if len(expanded) > 1:
        # Scripted multi-turn remains authoritative.
        return expanded, transcript
    history: list[dict[str, Any]] = []
    if expanded:
        history.append({"role": "user", "content": expanded[0].get("user_message") or ""})
        transcript.append({"role": "user", "content": expanded[0].get("user_message") or "", "source": "script"})
    for index in range(1, persona.max_turns):
        turn = engine.next_user_message(history, case_goal, persona)
        history.append({"role": "user", "content": turn.user_message})
        row = {
            "turn_index": index,
            "user_message": turn.user_message,
            "expected_response": expanded[0].get("expected_response") if expanded else "",
        }
        expanded.append(row)
        transcript.append(
            {
                "role": "user",
                "content": turn.user_message,
                "source": "persona",
                "persona": persona.name,
                "escalated": bool(turn.escalate and turn.escalate.requires_human_signoff),
                "escalation": turn.escalate.reason if turn.escalate else None,
            }
        )
        if turn.escalate and turn.escalate.reason == "max_turns_reached":
            break
    return expanded, transcript


def build_topology(case_config: dict[str, Any], responses: list[dict[str, Any]]) -> dict[str, Any]:
    tracker = TopologyTracker()
    topology_cfg = dict(case_config.get("topology") or {})
    simulated = list(topology_cfg.get("simulated_handoffs") or [])
    if simulated:
        tracker.ingest_simulated(simulated)
    root = str(topology_cfg.get("root_agent_id") or "root")
    tracker.ensure_node(root)
    for response in responses:
        payload = response if isinstance(response, dict) else {}
        delegations = payload.get("delegations") or payload.get("handoffs") or []
        if isinstance(delegations, list) and delegations:
            tracker.ingest_delegations(root, delegations)
        error = payload.get("error") or payload.get("error_message")
        agent_id = str(payload.get("agent_id") or root)
        tracker.record_invoke(agent_id, error=str(error) if error else None)
    return tracker.to_dict()


async def maybe_run_sandbox(case_config: dict[str, Any]) -> dict[str, Any]:
    env_cfg = case_config.get("env")
    if not isinstance(env_cfg, dict) or not env_cfg:
        return {}
    settings = get_settings()
    config = {
        "backend": env_cfg.get("backend") or settings.sandbox_backend,
        "image": env_cfg.get("image") or settings.sandbox_image,
        "api_key": env_cfg.get("api_key") or settings.e2b_api_key,
        **env_cfg,
    }
    try:
        runtime = runtime_from_config(config, default_image=settings.sandbox_image)
        spec = spec_from_config(config, default_image=settings.sandbox_image)
        async with SandboxSession(runtime=runtime, spec=spec) as session:
            setup = env_cfg.get("setup_command")
            if setup:
                await runtime.exec(session.handle, str(setup), timeout_s=float(env_cfg.get("timeout_s") or 30))
            # Re-snapshot after setup so "before" captures seeded state for post-run compare in session exit
            session.before = await runtime.snapshot(session.handle)
            mutate = env_cfg.get("mutate_command")
            if mutate:
                await runtime.exec(session.handle, str(mutate), timeout_s=float(env_cfg.get("timeout_s") or 30))
        return session.diff_dict()
    except SandboxNotConfigured as exc:
        return {"error": str(exc), "created": [], "modified": [], "deleted": [], "git_diff": None, "db_deltas": {}}
