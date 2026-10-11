from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class DriftAlert:
    kind: str
    message: str
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "message": self.message, "metrics": dict(self.metrics)}


class DriftDetector:
    """Tracks judge score / pass-rate drift against a baseline window."""

    def __init__(
        self,
        *,
        baseline_size: int = 50,
        window_size: int = 50,
        z_threshold: float = 2.5,
        psi_threshold: float = 0.2,
    ) -> None:
        self.baseline_size = baseline_size
        self.window_size = window_size
        self.z_threshold = z_threshold
        self.psi_threshold = psi_threshold
        self._baseline: list[float] = []
        self._window: deque[float] = deque(maxlen=window_size)
        self._baseline_locked = False

    def update(self, score: float | None, *, passed: bool | None = None) -> DriftAlert | None:
        value = float(score) if score is not None else (1.0 if passed else 0.0 if passed is not None else None)
        if value is None:
            return None
        if not self._baseline_locked:
            self._baseline.append(value)
            if len(self._baseline) >= self.baseline_size:
                self._baseline_locked = True
            return None
        self._window.append(value)
        if len(self._window) < max(10, self.window_size // 5):
            return None
        baseline_rate = sum(1 for item in self._baseline if item >= 0.5) / len(self._baseline)
        window_rate = sum(1 for item in self._window if item >= 0.5) / len(self._window)
        baseline_mean = sum(self._baseline) / len(self._baseline)
        baseline_var = sum((item - baseline_mean) ** 2 for item in self._baseline) / len(self._baseline)
        baseline_std = math.sqrt(baseline_var) or 1e-9
        window_mean = sum(self._window) / len(self._window)
        z = abs(window_mean - baseline_mean) / baseline_std
        psi = _psi_binary(baseline_rate, window_rate)
        if z >= self.z_threshold or psi >= self.psi_threshold:
            return DriftAlert(
                kind="judge_score_drift",
                message="Judge scoring distribution shifted versus baseline",
                metrics={
                    "z_score": round(z, 4),
                    "psi": round(psi, 4),
                    "baseline_pass_rate": round(baseline_rate, 4),
                    "window_pass_rate": round(window_rate, 4),
                    "baseline_mean": round(baseline_mean, 4),
                    "window_mean": round(window_mean, 4),
                },
            )
        return None


def _psi_binary(expected: float, actual: float) -> float:
    eps = 1e-6
    e0, e1 = max(eps, 1.0 - expected), max(eps, expected)
    a0, a1 = max(eps, 1.0 - actual), max(eps, actual)
    return (a0 - e0) * math.log(a0 / e0) + (a1 - e1) * math.log(a1 / e1)
