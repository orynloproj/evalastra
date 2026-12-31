import pytest

from app.core.errors import AppError
from app.services.catalog import parse_import


def test_parse_json_list():
    cases = parse_import(
        "json",
        '[{"name":"Capital","case_type":"single_turn","input":"hi","expected":"Paris"}]',
    )
    assert len(cases) == 1
    assert cases[0].name == "Capital"
    assert cases[0].input_text == "hi"
    assert cases[0].expected_output == "Paris"


def test_parse_json_invalid_raises_app_error():
    with pytest.raises(AppError) as exc:
        parse_import("json", '[{"name":"A"}]\nextra')
    assert exc.value.status_code == 400
    assert exc.value.code == "invalid_import"
    assert "Invalid JSON" in exc.value.message


def test_parse_jsonl_invalid_line():
    with pytest.raises(AppError) as exc:
        parse_import("jsonl", '{"name":"ok","input":"a"}\n{bad')
    assert exc.value.status_code == 400
    assert "line 2" in exc.value.message
