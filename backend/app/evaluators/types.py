from dataclasses import dataclass, field
from typing import Any


@dataclass
class EvalContext:
    question: str
    expected: str
    actual: str
    history: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: int | None = None
    response_payload: dict[str, Any] | None = None
    hitl_spec: dict[str, Any] | None = None
    turn_results: list[dict[str, Any]] = field(default_factory=list)
    case_type: str = "single_turn"
    env_diff: dict[str, Any] | None = None
    topology_summary: dict[str, Any] | None = None
    persona_transcript: list[dict[str, Any]] = field(default_factory=list)
    trajectory: dict[str, Any] | None = None
    expected_tools: list[str] = field(default_factory=list)


@dataclass
class EvalOutcome:
    evaluator_key: str
    version: str
    status: str
    score: float | None
    passed: bool | None
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)
    judge_model: str | None = None
    rubric_version: str | None = None
    critical: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "evaluator_key": self.evaluator_key,
            "version": self.version,
            "status": self.status,
            "score": self.score,
            "passed": self.passed,
            "reason": self.reason,
            "evidence": self.evidence,
            "judge_model": self.judge_model,
            "rubric_version": self.rubric_version,
            "critical": self.critical,
        }
