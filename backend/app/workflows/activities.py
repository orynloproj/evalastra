from temporalio import activity

from app.services.execution.engine import (
    aggregate_report,
    execute_case,
    invoke_turn,
    mark_not_executed,
    perform_resume,
    score_case,
)


@activity.defn(name="agent_invocation_activity")
async def agent_invocation_activity(payload: dict) -> dict:
    return await invoke_turn(payload)


@activity.defn(name="execute_case_activity")
async def execute_case_activity(payload: dict) -> dict:
    return await execute_case(payload)


@activity.defn(name="evaluation_activity")
async def evaluation_activity(payload: dict) -> dict:
    return await score_case(payload)


@activity.defn(name="hitl_resume_activity")
async def hitl_resume_activity(payload: dict) -> dict:
    return await perform_resume(payload)


@activity.defn(name="hitl_timeout_activity")
async def hitl_timeout_activity(payload: dict) -> dict:
    payload = {**payload, "decision": "timeout"}
    return await perform_resume(payload)


@activity.defn(name="mark_turns_not_executed_activity")
async def mark_turns_not_executed_activity(payload: dict) -> dict:
    return await mark_not_executed(payload)


@activity.defn(name="report_aggregation_activity")
async def report_aggregation_activity(payload: dict) -> dict:
    return await aggregate_report(payload)
