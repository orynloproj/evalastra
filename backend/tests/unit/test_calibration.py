from app.calibration import (
    DriftDetector,
    InMemoryCalibrationStore,
    cohens_kappa,
    percent_agreement,
)
from app.calibration.store import CalibrationRecord


def test_perfect_kappa() -> None:
    pairs = [(True, True), (False, False), (True, True), (False, False)]
    result = cohens_kappa(pairs)
    assert result.n == 4
    assert result.agreement == 1.0
    assert result.kappa == 1.0
    assert result.interpretation == "almost_perfect"


def test_chance_level_kappa() -> None:
    pairs = [(True, True), (True, False), (False, True), (False, False)]
    result = cohens_kappa(pairs)
    assert abs(result.kappa) < 1e-9
    assert percent_agreement(pairs) == 0.5


def test_drift_detector_alerts_on_shift() -> None:
    detector = DriftDetector(baseline_size=20, window_size=20, z_threshold=1.0, psi_threshold=0.05)
    for _ in range(20):
        assert detector.update(0.9, passed=True) is None
    alert = None
    for _ in range(20):
        alert = detector.update(0.1, passed=False) or alert
    assert alert is not None
    assert alert.kind == "judge_score_drift"


def test_in_memory_store_pairs() -> None:
    store = InMemoryCalibrationStore()
    store.append(CalibrationRecord(human=True, judge=True, score=0.9, passed=True))
    store.append(CalibrationRecord(human=False, judge=True, score=0.2, passed=False))
    assert store.pairs() == [(True, True), (False, True)]
    assert store.scores() == [0.9, 0.2]
