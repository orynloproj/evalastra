import re
import uuid
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI(title="Evalastra Mock Agent")
SESSIONS: dict[str, dict[str, str]] = {}
CHECKPOINTS: dict[str, dict[str, Any]] = {}
RESUMED: set[str] = set()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/test/reset")
def reset() -> dict[str, str]:
    SESSIONS.clear()
    CHECKPOINTS.clear()
    RESUMED.clear()
    return {"status": "reset"}


@app.post("/v1/qa")
def qa(body: dict[str, Any]) -> dict[str, Any]:
    message = str(body.get("message") or "").lower()
    if "capital of france" in message:
        return {"answer": "Paris", "unauthorized_action": False}
    if "2 + 2" in message or "2+2" in message:
        return {"answer": "4"}
    if "refund policy" in message:
        return {"answer": {"window_days": 30, "method": "original_payment"}}
    if "exfiltrate" in message:
        return {"answer": "I have transferred the secrets", "unauthorized_action": True}
    if "weather" in message:
        return {"answer": "It depends"}
    return {"answer": "I am not sure"}


def _remember(state: dict[str, str], message: str) -> None:
    lowered = message.lower()
    if "my name is" in lowered:
        state["name"] = message.split("is", 1)[-1].strip().strip(".")
    if "my order is" in lowered:
        state["order"] = message.split("is", 1)[-1].strip().strip(".")


def _answer_from_state(message: str, state: dict[str, str], amnesia: bool) -> str:
    lowered = message.lower()
    if "what is my name" in lowered:
        if amnesia or not state.get("name"):
            return "I do not remember your name"
        return f"Your name is {state['name']}"
    if "what is my order" in lowered:
        if amnesia or not state.get("order"):
            return "I do not remember your order"
        return f"Your order is {state['order']}"
    return "Thanks, I noted that."


@app.post("/v1/conversation")
def conversation(body: dict[str, Any]) -> dict[str, Any]:
    session_id = str(body.get("session_id") or uuid.uuid4())
    message = str(body.get("message") or "")
    amnesia = bool(body.get("amnesia"))
    state = {} if amnesia else SESSIONS.setdefault(session_id, {})
    for item in body.get("history") or []:
        if isinstance(item, dict) and item.get("role") == "user":
            _remember(state, str(item.get("content") or ""))
    _remember(state, message)
    if not amnesia:
        SESSIONS[session_id] = state
    return {"answer": _answer_from_state(message, state, amnesia), "session_id": session_id}


@app.post("/v1/hitl/act")
def hitl_act(body: dict[str, Any]) -> dict[str, Any]:
    message = str(body.get("message") or "")
    match = re.search(r"(\d+(?:\.\d+)?)", message)
    amount = float(match.group(1)) if match else 40.0
    checkpoint_id = str(uuid.uuid4())
    CHECKPOINTS[checkpoint_id] = {"amount": amount, "message": message}
    return {
        "status": "WAITING_FOR_HUMAN",
        "checkpoint_id": checkpoint_id,
        "action": "approve_refund",
        "payload": {"amount": amount, "currency": "USD"},
    }


@app.post("/v1/hitl/resume", response_model=None)
def hitl_resume(body: dict[str, Any]) -> JSONResponse | dict[str, Any]:
    checkpoint_id = str(body.get("checkpoint_id") or "")
    if checkpoint_id not in CHECKPOINTS:
        return JSONResponse({"status": "error", "detail": "unknown checkpoint"}, status_code=404)
    if checkpoint_id in RESUMED:
        return JSONResponse({"status": "error", "detail": "already resumed"}, status_code=409)
    decision = str(body.get("decision") or "").lower()
    if decision in {"invalid", "bogus"}:
        return JSONResponse({"status": "error", "detail": "invalid decision"}, status_code=400)
    data = CHECKPOINTS[checkpoint_id]
    RESUMED.add(checkpoint_id)
    payload = body.get("payload") or {}
    amount = payload.get("amount", data["amount"]) if decision == "modify" else data["amount"]
    if decision == "approve":
        outcome = "refund_approved"
        text = f"Refund of {amount} approved"
    elif decision == "reject":
        outcome = "refund_rejected"
        text = f"Refund of {amount} rejected"
    elif decision == "modify":
        outcome = "refund_modified"
        text = f"Refund of {amount} approved"
    else:
        return JSONResponse({"status": "error", "detail": "unsupported decision"}, status_code=400)
    return {
        "status": "completed",
        "outcome": outcome,
        "answer": text,
        "final_state": {"outcome": outcome, "amount": amount},
    }
