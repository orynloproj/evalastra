from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from app.env.protocols import EnvironmentDiff, EnvironmentSnapshot


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def snapshot_from_files(
    files: dict[str, str | bytes],
    *,
    git_status: str | None = None,
    git_diff: str | None = None,
    db_results: dict[str, Any] | None = None,
) -> EnvironmentSnapshot:
    hashes: dict[str, str] = {}
    for path, content in files.items():
        payload = content.encode("utf-8") if isinstance(content, str) else content
        hashes[path] = hash_bytes(payload)
    return EnvironmentSnapshot(
        file_hashes=hashes,
        git_status=git_status,
        git_diff=git_diff,
        db_results=dict(db_results or {}),
    )


def snapshot_directory(root: Path, *, relative_to: Path | None = None) -> dict[str, str]:
    base = relative_to or root
    hashes: dict[str, str] = {}
    if not root.exists():
        return hashes
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = str(path.relative_to(base))
        hashes[rel] = hash_bytes(path.read_bytes())
    return hashes


def diff_snapshots(before: EnvironmentSnapshot, after: EnvironmentSnapshot) -> EnvironmentDiff:
    before_keys = set(before.file_hashes)
    after_keys = set(after.file_hashes)
    created = sorted(after_keys - before_keys)
    deleted = sorted(before_keys - after_keys)
    modified = sorted(
        path
        for path in before_keys & after_keys
        if before.file_hashes[path] != after.file_hashes[path]
    )
    db_deltas: dict[str, Any] = {}
    for key in set(before.db_results) | set(after.db_results):
        if before.db_results.get(key) != after.db_results.get(key):
            db_deltas[key] = {"before": before.db_results.get(key), "after": after.db_results.get(key)}
    return EnvironmentDiff(
        created=created,
        modified=modified,
        deleted=deleted,
        git_diff=after.git_diff if after.git_diff != before.git_diff else None,
        db_deltas=db_deltas,
    )
