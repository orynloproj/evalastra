from app.env.assertions import evaluate_env_assertions
from app.env.snapshot import diff_snapshots, snapshot_from_files


def test_diff_snapshots_detects_created_modified_deleted() -> None:
    before = snapshot_from_files({"a.txt": "one", "b.txt": "two"})
    after = snapshot_from_files({"b.txt": "TWO", "c.txt": "three"})
    diff = diff_snapshots(before, after)
    assert diff.created == ["c.txt"]
    assert diff.deleted == ["a.txt"]
    assert diff.modified == ["b.txt"]


def test_env_assertions_file_and_git() -> None:
    before = snapshot_from_files({"keep.txt": "x"})
    after = snapshot_from_files({"keep.txt": "x", "out/report.csv": "a,b"}, git_diff="+created table")
    diff = diff_snapshots(before, after)
    passed, evidence = evaluate_env_assertions(
        diff,
        [
            {"type": "file_exists", "path": "out/report.csv"},
            {"type": "git_diff_contains", "substring": "+created table"},
            {"type": "db_query", "key": "orders", "equals": 1, "observed": 1},
        ],
    )
    assert passed is True
    assert all(row["passed"] for row in evidence)


def test_env_assertions_fail_missing_file() -> None:
    diff = diff_snapshots(snapshot_from_files({}), snapshot_from_files({}))
    passed, evidence = evaluate_env_assertions(diff, [{"type": "file_exists", "path": "missing.txt"}])
    assert passed is False
    assert evidence[0]["passed"] is False
