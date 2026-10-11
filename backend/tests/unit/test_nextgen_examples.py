from app.calibration import cohens_kappa
from app.examples.nextgen_cases import all_example_cases, calibration_pairs_example


def test_example_cases_have_required_fields() -> None:
    for case in all_example_cases():
        assert case["name"]
        assert case["case_type"] in {"single_turn", "multi_turn", "hitl"}


def test_calibration_example_kappa() -> None:
    result = cohens_kappa(calibration_pairs_example())
    assert result.n == 6
    assert -1.0 <= result.kappa <= 1.0
