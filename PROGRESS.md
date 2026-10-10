# AgentEval progress

## Done

- Compose stack: Postgres 16, Temporal dev server, backend, evaluation worker, frontend, mock agent. Redis and Langfuse are optional profiles.
- Alembic initial schema, PostgreSQL RLS, Argon2id auth, rotating refresh tokens, team RBAC, and blue React shell with team switching.
- Agent registration, SSRF allowlist, encrypted secrets, dataset import (CSV, JSON, JSONL), immutable publish, and single-turn, multi-turn, and HITL editors.
- Inline executor for tests and Temporal workflows for Compose. Shared HTTP invoker. Uncertain agent timeouts are not retried.
- Manual and automated HITL, audit events, duplicate-resume rejection, and cross-team denial.
- Deterministic evaluators plus optional LLM judges. Missing judge configuration stores `UNSCORED`.
- Accuracy aggregation, dashboard, JSON and CSV reports, and release gates. Incomplete runs are not passes.
- Langfuse adapter. Sync failures keep the local report and queue `outbox_events`.
- CLI gate, sample GitHub workflow, CI workflow, Vitest, Pytest, and Playwright journey.

## Tests

- Backend: `pytest` — 22 passed (unit plus integration against Postgres on localhost:5433 and the mock agent on 8099).
- Frontend: `vitest run` — 2 passed. Playwright specs are excluded from Vitest.
- Playwright, with Node 20 against the Compose stack: 2 passed. The journey logs in, switches teams, registers an agent, publishes a suite, runs an evaluation, approves a HITL case, and checks that Risk cannot see Support QA.

## Remaining

- PDF export is deferred until JSON and CSV exports, which are implemented.
- The Langfuse Compose profile needs a `langfuse` database. `infrastructure/postgres/002-langfuse.sh` creates it on a new volume. An existing volume needs `CREATE DATABASE langfuse` once.
- Docker image builds in this environment needed `--trusted-host` for PyPI because the local TLS intercept breaks certificate verification inside the build.
