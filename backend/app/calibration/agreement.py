from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Hashable, Iterable, Sequence


Label = Hashable
Pair = tuple[Label, Label]


@dataclass(slots=True)
class KappaResult:
    kappa: float
    agreement: float
    n: int
    interpretation: str
    labels: list[str]

    def to_dict(self) -> dict:
        return {
            "kappa": self.kappa,
            "agreement": self.agreement,
            "n": self.n,
            "interpretation": self.interpretation,
            "labels": list(self.labels),
        }


def percent_agreement(pairs: Sequence[Pair]) -> float:
    if not pairs:
        return 0.0
    matches = sum(1 for human, judge in pairs if human == judge)
    return matches / len(pairs)


def cohens_kappa(pairs: Iterable[Pair]) -> KappaResult:
    """Unweighted Cohen's kappa for categorical labels (binary or multi-class)."""
    items = list(pairs)
    n = len(items)
    if n == 0:
        return KappaResult(kappa=0.0, agreement=0.0, n=0, interpretation="no_data", labels=[])
    labels = sorted({label for pair in items for label in pair}, key=lambda value: str(value))
    observed = percent_agreement(items)
    human_counts: Counter[Label] = Counter(human for human, _ in items)
    judge_counts: Counter[Label] = Counter(judge for _, judge in items)
    expected = sum((human_counts[label] / n) * (judge_counts[label] / n) for label in labels)
    if expected >= 1.0:
        kappa = 1.0 if observed >= 1.0 else 0.0
    else:
        kappa = (observed - expected) / (1.0 - expected)
    return KappaResult(
        kappa=round(kappa, 6),
        agreement=round(observed, 6),
        n=n,
        interpretation=_interpret(kappa),
        labels=[str(label) for label in labels],
    )


def _interpret(kappa: float) -> str:
    if kappa < 0:
        return "poor"
    if kappa < 0.2:
        return "slight"
    if kappa < 0.4:
        return "fair"
    if kappa < 0.6:
        return "moderate"
    if kappa < 0.8:
        return "substantial"
    return "almost_perfect"
