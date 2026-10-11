from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(slots=True)
class CalibrationRecord:
    human: Any
    judge: Any
    score: float | None = None
    passed: bool | None = None
    model: str | None = None
    metadata: dict[str, Any] | None = None


class CalibrationStore(Protocol):
    def append(self, record: CalibrationRecord) -> None: ...

    def pairs(self) -> list[tuple[Any, Any]]: ...

    def scores(self) -> list[float]: ...


class InMemoryCalibrationStore:
    def __init__(self) -> None:
        self._records: list[CalibrationRecord] = []

    def append(self, record: CalibrationRecord) -> None:
        self._records.append(record)

    def pairs(self) -> list[tuple[Any, Any]]:
        return [(item.human, item.judge) for item in self._records]

    def scores(self) -> list[float]:
        values: list[float] = []
        for item in self._records:
            if item.score is not None:
                values.append(float(item.score))
            elif item.passed is not None:
                values.append(1.0 if item.passed else 0.0)
        return values


class JsonlCalibrationStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, record: CalibrationRecord) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(record), default=str) + "\n")

    def pairs(self) -> list[tuple[Any, Any]]:
        return [(item.human, item.judge) for item in self._read()]

    def scores(self) -> list[float]:
        values: list[float] = []
        for item in self._read():
            if item.score is not None:
                values.append(float(item.score))
            elif item.passed is not None:
                values.append(1.0 if item.passed else 0.0)
        return values

    def _read(self) -> list[CalibrationRecord]:
        if not self.path.exists():
            return []
        rows: list[CalibrationRecord] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw = json.loads(line)
            rows.append(
                CalibrationRecord(
                    human=raw.get("human"),
                    judge=raw.get("judge"),
                    score=raw.get("score"),
                    passed=raw.get("passed"),
                    model=raw.get("model"),
                    metadata=raw.get("metadata"),
                )
            )
        return rows
