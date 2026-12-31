# Evalastra

Evalastra is a multi-tenant workspace for evaluating HTTP agents. A team registers an agent endpoint, publishes a test suite, runs the cases, and reads accuracy from reports that the server computes and stores. The same product covers single-turn questions, multi-turn conversations, and human-in-the-loop reviews.

Scores are never invented. Deterministic checks always run. If an LLM judge or Langfuse is not configured, those results stay `UNSCORED` or `local`, and the rest of the evaluation is still saved.

![Evalastra dashboard for Alice on the Risk team](docs/images/dashboard.png)

The picture is Alice Chen’s first screen after sign-in: the **Risk** team, where she is a viewer. That workspace has no agents or runs, so accuracy stays empty and the counts are zero. Switch to **Support · team admin** to see the seeded demo agents, suites, and evaluations.

## What you can do

- Register an HTTP agent, keep secrets encrypted, and validate the endpoint with an explicit confirmation before any live call.
- Optionally attach **agent Langfuse** credentials so Evalastra can **pull** full trajectories (tools/spans) after each case and for online sampling.
- Build test suites from the editor or from a CSV, JSON, or JSONL upload. Publishing a version freezes it.
- Run single-turn, multi-turn, and human-in-the-loop cases against that agent (live invoke or replay).
- Pause a case for a reviewer, then approve, reject, or modify the pending action. Each decision is audited, and the same pause cannot be resumed twice.
- Open a report with overall success, turn accuracy, conversation success, HITL success, and endpoint reliability. Export it as JSON or CSV.
- Compare two runs (with confidence intervals), inspect traces/trajectories, leave feedback, and promote traces into draft suites.
- Run **online evaluations** by sampling production traces from each agent’s Langfuse project.
- Use **Eval Plans** and **Leaderboards**; team **Integrations → Langfuse** remains **export-only (push)**.
- Switch teams. Data from one team is not visible in another, including for a person who belongs to both.

## Get started

You need Docker. From the repository root:

```bash
cp .env.example .env
docker compose up --build
```

The first start migrates the database and loads demo data. Seeded agents, suites, and historical runs are labeled demo. A run you start yourself calls the mock agent and stores that execution.

Postgres is published on host port **5433** so it does not collide with a Postgres already listening on 5432. Containers still talk to `postgres:5432` on the Compose network.

| What | URL |
| --- | --- |
| Web app | http://localhost:3000 |
| API reference | http://localhost:8000/docs |
| API health | http://localhost:8000/health |
| Mock agent | http://localhost:8090/health |
| Temporal UI | http://localhost:8233 |

Stop the stack with `docker compose down`. Add `-v` only when you intend to delete the database volume and start from an empty demo again.

### Optional services

Leave these off unless you want them. The app starts without Redis, Langfuse, or an LLM key.

```bash
docker compose --profile extras up --build      # Redis for login and evaluation rate limits
docker compose --profile langfuse up --build    # Langfuse UI at http://localhost:3001
```

A new database volume creates the `langfuse` database automatically. On a volume created before that script existed, create it once:

```bash
docker compose exec postgres psql -U evalastra_migrator -d postgres -c "CREATE DATABASE langfuse OWNER evalastra_migrator"
```

To turn on the LLM judge, set `LLM_API_KEY` in `.env` and restart the backend and worker. Judge checks use an OpenAI-compatible chat completion. Without a key they are stored as `UNSCORED`.

## Sign in

Open http://localhost:3000. Every demo password is `DemoPass123!`. These accounts and that password are for local development only. Replace `JWT_SECRET` and `SECRET_ENCRYPTION_KEY` before any shared deployment.

| Person | Email | What they can do |
| --- | --- | --- |
| Alice Chen | alice@demo.evalastra | Admin of **Support**. Viewer of **Risk**. Use the team switcher to see the difference. |
| Bob Patel | bob@demo.evalastra | Developer on Support. Can edit suites and start runs. Cannot manage members. |
| Charlie Nguyen | charlie@demo.evalastra | Reviewer on Risk. Can decide HITL cases and annotate. |
| Dana Brooks | dana@demo.evalastra | Organization admin for Acme Analytics. Can create teams and open Organization Settings. |
| Priya Shah | priya@demo.evalastra | Platform admin across organizations. |

The login page can fill a demo email for you. It does not submit the form until you choose **Sign in**.

After login, the header shows the active team and role. Alice’s first view may be Risk, which is a viewer seat and does not contain Support’s agents. Switch to **Support · team admin** to see the seeded agents, suites, and runs.

Access tokens last 15 minutes. Refresh tokens rotate. The app keeps the new refresh token and drops the previous one.

## A first session

1. Sign in as Alice and select **Support · team admin**.
2. On **Dashboard**, read workspace accuracy, pending reviews, and recent runs. Accuracy comes from stored reports. An unfinished run is not counted as a pass.
3. Open **Agents**. The demo includes Support QA, Memory Guide, Amnesia Guide, and Refund Desk. Each one points at the local mock agent.
4. Open **Test Suites**. Demo suites are already published. To add your own, choose **Create suite**, paste cases into the editor, save them, then **Publish**. A published version cannot be edited; duplicate the suite to change it.
5. Open **Evaluations** and choose **Launch evaluation**. Pick an agent version, a published dataset, and the evaluators you want. The run page polls until every case finishes.
6. For a refund case that waits on a person, open **HITL Review**, then approve, reject, or modify. The decision is written to the audit log. A second decision on the same pause is rejected.
7. Open **Reports** for the finished run. Download JSON from the report page, or use the CSV link on the evaluation.

The mock agent answers known questions, remembers a name across turns on Memory Guide, forgets it on Amnesia Guide, and pauses Refund Desk until a decision is applied.

## How the workspace is organized

```text
Platform
  └── Organization          Acme Analytics, Northwind Labs
        └── Team            Support, Risk, Operations
              └── Agents, suites, runs, reports, traces
```

A person can belong to more than one team, with a different role in each. The server enforces the role. Hiding a button in the UI is only a convenience.

| Role | Typical work |
| --- | --- |
| Platform admin | Every organization and team |
| Organization admin | Teams and settings inside one organization |
| Team admin | Members, agents, suites, runs, and team settings |
| Agent owner | Agents, versions, validation, runs, and reports |
| Developer | Suites, cases, runs, and reports |
| Reviewer | HITL decisions, annotations, and read-only runs |
| Viewer | Read-only |

**Organization Settings** appears for organization admins and the platform admin.

## Pages

| Page | Use it to |
| --- | --- |
| Dashboard | See accuracy, pending HITL, failures, the trend, and recent runs for the active team |
| Agents | Register an agent in seven steps: basics, endpoint, auth, session, HITL, a confirmed live test, and review |
| Test Suites | Create, import, edit, publish, and duplicate suites |
| Evaluators | See built-in checks and set a team threshold |
| Evaluations | Launch a run and watch progress |
| HITL Review | Approve, reject, or modify a paused case |
| Experiments | Group runs and compare a baseline with a candidate. Deltas come from stored reports |
| Traces | Read the request and response timeline for a case |
| Annotations | Comment on a result |
| Reports | Read accuracy and the release gate; export JSON or CSV |
| Comparisons | Same comparison view as Experiments: pick a baseline run and a candidate run |
| Team Members | Invite someone and change a role |
| Team Settings | Retention and team preferences |
| Integrations | Team Langfuse **export (push only)**. Agent Langfuse pull is configured on each agent. |
| Online Evaluations | Sampled production traces pulled from agent Langfuse and scored |
| Eval Plans | Reusable offline/online evaluation configurations |
| Leaderboards | Agent versions ranked by report success |

Search in the header looks up agents in the active team.

## Scores and the release gate

Every metric is computed on the server from scheduled cases. An incomplete run is excluded from the pass rate.

| Metric | Meaning |
| --- | --- |
| Overall success | Passed cases divided by every scheduled case. A HITL case counts once. |
| Single-turn success | Passed single-turn cases divided by scheduled single-turn cases |
| Turn accuracy | Passed evaluated turns divided by evaluated turns |
| Conversation success | Passed conversations divided by scheduled conversations |
| HITL success | Passed HITL cases divided by scheduled HITL cases |
| Endpoint reliability | Calls that completed without a transport failure, divided by scheduled cases |

Built-in checks include exact and case-insensitive match, numeric tolerance, JSON schema, JSON fields, latency, context retention, conversation success, and four HITL checks. Answer correctness and completeness are the optional LLM judges.

The release gate fails when a threshold is missed, a critical evaluator fails, an unauthorized tool action is detected, a mandatory HITL check fails, or the run did not finish. A high average does not override those failures.

## CI gate

`backend/app/cli.py` waits for a run, prints the gate, and exits non-zero when the gate fails or overall success is below `--min-success`.

```bash
python -m app.cli gate \
  --base-url http://localhost:8000 \
  --token "$ACCESS_TOKEN" \
  --team-id "$TEAM_ID" \
  --run-id "$RUN_ID" \
  --min-success 0.9
```

`.github/workflows/eval-gate.yml` is a sample job that calls the same command. `.github/workflows/ci.yml` runs the test suite.

## Local tests

Backend tests expect Postgres from Compose on port 5433.

```bash
cd backend && uv sync --extra dev && .venv/bin/pytest
cd frontend && npm test
```

Playwright needs Node 20 or newer and the stack already running:

```bash
cd frontend && npx playwright install chromium && npx playwright test
```

The journey signs in as Alice, switches teams, registers an agent, publishes a suite, runs an evaluation, approves a HITL case, and checks that Risk cannot see Support’s agents.
