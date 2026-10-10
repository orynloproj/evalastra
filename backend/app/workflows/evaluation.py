import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

NO_RETRY = RetryPolicy(maximum_attempts=1)
SAFE_RETRY = RetryPolicy(maximum_attempts=3)


@workflow.defn
class CaseExecutionWorkflow:
    def __init__(self) -> None:
        self._decision: dict | None = None

    @workflow.signal
    def hitl_decision(self, decision: dict) -> None:
        self._decision = decision

    @workflow.run
    async def run(self, payload: dict) -> dict:
        result = await workflow.execute_activity(
            "execute_case_activity",
            payload,
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=NO_RETRY,
        )
        if result.get("status") != "waiting_for_human":
            return result
        try:
            await workflow.wait_condition(lambda: self._decision is not None, timeout=timedelta(hours=24))
        except TimeoutError:
            await workflow.execute_activity(
                "hitl_timeout_activity",
                {**payload, "interaction_id": result.get("interaction_id"), "decision": "timeout"},
                start_to_close_timeout=timedelta(seconds=60),
                retry_policy=NO_RETRY,
            )
        else:
            decision = self._decision or {}
            await workflow.execute_activity(
                "hitl_resume_activity",
                {
                    **payload,
                    "interaction_id": result.get("interaction_id"),
                    "decision": decision.get("decision"),
                    "modified_payload": decision.get("modified_payload"),
                    "reviewer_id": decision.get("reviewer_id"),
                    "comment": decision.get("comment") or "",
                },
                start_to_close_timeout=timedelta(minutes=2),
                retry_policy=NO_RETRY,
            )
        return await workflow.execute_activity(
            "evaluation_activity",
            payload,
            start_to_close_timeout=timedelta(minutes=2),
            retry_policy=SAFE_RETRY,
        )


@workflow.defn
class EvaluationRunWorkflow:
    @workflow.run
    async def run(self, payload: dict) -> dict:
        concurrency = max(1, int(payload.get("concurrency") or 1))
        inflight: list = []
        for case in payload.get("cases") or []:
            inflight.append(
                workflow.execute_child_workflow(
                    CaseExecutionWorkflow.run,
                    case,
                    id=case.get("workflow_id") or f"case-{case['case_execution_id']}",
                )
            )
            if len(inflight) >= concurrency:
                await asyncio.gather(*inflight)
                inflight = []
        if inflight:
            await asyncio.gather(*inflight)
        await workflow.execute_activity(
            "report_aggregation_activity",
            {
                "user_id": payload["user_id"],
                "team_id": payload["team_id"],
                "run_id": payload["run_id"],
            },
            start_to_close_timeout=timedelta(minutes=2),
            retry_policy=SAFE_RETRY,
        )
        return {"run_id": payload["run_id"], "status": "completed"}
