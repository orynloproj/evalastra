import asyncio

from temporalio.client import Client
from temporalio.worker import Worker

from app.core.config import get_settings
from app.workflows.activities import (
    agent_invocation_activity,
    evaluation_activity,
    execute_case_activity,
    hitl_resume_activity,
    hitl_timeout_activity,
    mark_turns_not_executed_activity,
    report_aggregation_activity,
)
from app.workflows.evaluation import CaseExecutionWorkflow, EvaluationRunWorkflow


async def _connect() -> Client:
    settings = get_settings()
    last_error: Exception | None = None
    for _ in range(60):
        try:
            return await Client.connect(settings.temporal_address, namespace=settings.temporal_namespace)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            await asyncio.sleep(2)
    raise RuntimeError(f"Temporal did not become ready: {last_error}")


async def _background_loops() -> None:
    """Retry team Langfuse push outbox and poll online agent Langfuse pulls."""
    from app.services.execution.engine import retry_outbox
    from app.services.online_eval import poll_all_online_agents

    while True:
        try:
            await retry_outbox(limit=20)
        except Exception:  # noqa: BLE001
            pass
        try:
            await poll_all_online_agents()
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(60)


async def main() -> None:
    settings = get_settings()
    client = await _connect()
    asyncio.create_task(_background_loops())
    worker = Worker(
        client,
        task_queue=settings.temporal_task_queue,
        workflows=[EvaluationRunWorkflow, CaseExecutionWorkflow],
        activities=[
            agent_invocation_activity,
            execute_case_activity,
            evaluation_activity,
            hitl_resume_activity,
            hitl_timeout_activity,
            mark_turns_not_executed_activity,
            report_aggregation_activity,
        ],
    )
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
