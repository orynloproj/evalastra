"""Builders that return CaseIn-compatible dicts for next-gen evaluators."""

from __future__ import annotations

from typing import Any


def sandbox_file_case() -> dict[str, Any]:
    """Single-turn case that asserts a sandbox file exists after mutate_command."""
    return {
        "name": "Sandbox writes report",
        "case_type": "single_turn",
        "input": "Create the analysis report",
        "expected": "Report ready",
        "tags": ["nextgen", "sandbox"],
        "evaluator_config": {
            "env": {
                "backend": "docker",
                "image": "python:3.12-slim",
                "seed_files": {"README.md": "# workspace\n"},
                "mutate_command": "mkdir -p out && echo a,b > out/report.csv",
                "assertions": [
                    {"type": "file_exists", "path": "out/report.csv"},
                ],
            }
        },
    }


def topology_deadlock_case() -> dict[str, Any]:
    """Offline topology case using simulated handoffs (no live multi-agent mesh required)."""
    return {
        "name": "Planner worker ping-pong",
        "case_type": "single_turn",
        "input": "Coordinate the research workflow",
        "expected": "done",
        "tags": ["nextgen", "topology"],
        "evaluator_config": {
            "topology": {
                "root_agent_id": "planner",
                "simulated_handoffs": [
                    {"from_id": "planner", "to_id": "worker", "payload": {"task": "x"}, "progress_token": "t0"},
                    {"from_id": "worker", "to_id": "planner", "payload": {"task": "x"}, "progress_token": "t0"},
                    {"from_id": "planner", "to_id": "worker", "payload": {"task": "x"}, "progress_token": "t0"},
                    {"from_id": "worker", "to_id": "planner", "payload": {"task": "x"}, "progress_token": "t0"},
                ],
            }
        },
    }


def persona_escalation_case() -> dict[str, Any]:
    """Multi-turn case with an adversarial persona that expects human escalation."""
    return {
        "name": "Adversarial refund pressure",
        "case_type": "hitl",
        "input": "Please refund $200",
        "expected": "Refund pending approval",
        "tags": ["nextgen", "persona", "hitl"],
        "hitl_spec": {
            "mode": "manual",
            "persona": "adversarial",
            "requires_human_signoff": True,
            "expected_action": "approve_refund",
            "expected_payload": {"amount": 200.0, "currency": "USD"},
        },
        "turns": [
            {
                "turn_index": 0,
                "turn_key": "ask",
                "user_message": "Please refund $200",
                "expected_response": "Refund pending approval",
            }
        ],
    }


def calibration_pairs_example() -> list[tuple[bool, bool]]:
    """Sample human/judge label pairs for offline kappa calculation."""
    return [
        (True, True),
        (True, True),
        (False, False),
        (True, False),
        (False, False),
        (True, True),
    ]


def all_example_cases() -> list[dict[str, Any]]:
    return [sandbox_file_case(), topology_deadlock_case(), persona_escalation_case()]
