from temporalio.client import Client

from app.core.config import get_settings
from app.core.errors import AppError
from app.workflows.evaluation import EvaluationRunWorkflow


async def _client() -> Client:
    settings = get_settings()
    try:
        return await Client.connect(settings.temporal_address, namespace=settings.temporal_namespace)
    except Exception as exc:  # noqa: BLE001
        raise AppError("executor_unavailable", "Temporal is unavailable", 503) from exc


async def start_evaluation(payload: dict) -> str:
    settings = get_settings()
    client = await _client()
    workflow_id = f"eval-{payload['run_id']}"
    await client.start_workflow(
        EvaluationRunWorkflow.run,
        payload,
        id=workflow_id,
        task_queue=settings.temporal_task_queue,
    )
    return workflow_id


async def signal_hitl(workflow_id: str, decision: dict) -> None:
    client = await _client()
    handle = client.get_workflow_handle(workflow_id)
    await handle.signal("hitl_decision", decision)


async def cancel_workflow(workflow_id: str) -> None:
    client = await _client()
    handle = client.get_workflow_handle(workflow_id)
    await handle.cancel()
