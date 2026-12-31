"""Build reproducibility RunManifest for evaluation runs."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def _digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_run_manifest(
    *,
    dataset_version: dict[str, Any],
    agent_version: dict[str, Any],
    evaluator_keys: list[str],
    evaluator_configs: dict[str, Any],
    judge_settings: dict[str, Any],
    scoring_plan: dict[str, Any] | None,
    execution_mode: str,
    seed: int | None = None,
    case_count: int = 0,
) -> dict[str, Any]:
    agent_digest = _digest(
        {
            "id": agent_version.get("id"),
            "version": agent_version.get("version"),
            "endpoint_url": agent_version.get("endpoint_url"),
            "request_mapping": agent_version.get("request_mapping"),
            "response_mapping": agent_version.get("response_mapping"),
        }
    )
    dataset_digest = _digest(
        {
            "id": dataset_version.get("id"),
            "version": dataset_version.get("version"),
            "case_count": case_count,
        }
    )
    judge = {
        "model": judge_settings.get("model"),
        "base_url": judge_settings.get("base_url"),
        "configured": bool(judge_settings.get("api_key")),
    }
    return {
        "dataset_version_id": dataset_version.get("id"),
        "dataset_content_hash": dataset_digest,
        "agent_version_id": agent_version.get("id"),
        "agent_version_digest": agent_digest,
        "evaluator_keys": list(evaluator_keys),
        "evaluator_config_hash": _digest(evaluator_configs),
        "judge": judge,
        "judge_prompt_hash": _digest({"model": judge.get("model"), "keys": evaluator_keys}),
        "scoring_plan": scoring_plan or {},
        "execution_mode": execution_mode,
        "seed": seed,
        "langfuse_pull_enabled": bool(agent_version.get("langfuse_enabled")),
    }
