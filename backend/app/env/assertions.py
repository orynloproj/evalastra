from __future__ import annotations

from typing import Any

from app.env.protocols import EnvironmentDiff


def evaluate_env_assertions(
    diff: EnvironmentDiff | dict[str, Any],
    assertions: list[dict[str, Any]],
) -> tuple[bool, list[dict[str, Any]]]:
    """Evaluate deterministic environment assertions against a diff.

    Returns (all_passed, evidence_rows).
    """
    payload = diff.to_dict() if isinstance(diff, EnvironmentDiff) else dict(diff or {})
    created = set(payload.get("created") or [])
    modified = set(payload.get("modified") or [])
    deleted = set(payload.get("deleted") or [])
    existing_after = created | modified
    git_diff = str(payload.get("git_diff") or "")
    db_deltas = dict(payload.get("db_deltas") or {})
    evidence: list[dict[str, Any]] = []
    all_passed = True
    for assertion in assertions:
        kind = str(assertion.get("type") or "")
        passed = False
        detail: dict[str, Any] = {"type": kind}
        if kind == "file_exists":
            path = str(assertion.get("path") or "")
            passed = path in existing_after or path in created
            detail["path"] = path
        elif kind == "file_absent":
            path = str(assertion.get("path") or "")
            passed = path in deleted or path not in existing_after
            detail["path"] = path
        elif kind == "git_diff_contains":
            substring = str(assertion.get("substring") or "")
            passed = substring in git_diff
            detail["substring"] = substring
        elif kind == "db_query":
            key = str(assertion.get("key") or assertion.get("sql") or "query")
            expected = assertion.get("equals")
            after_value = (db_deltas.get(key) or {}).get("after")
            if after_value is None and key not in db_deltas:
                after_value = assertion.get("observed")
            passed = after_value == expected
            detail.update({"key": key, "expected": expected, "actual": after_value})
        else:
            passed = False
            detail["error"] = f"unknown assertion type: {kind}"
        detail["passed"] = passed
        evidence.append(detail)
        all_passed = all_passed and passed
    return all_passed, evidence
