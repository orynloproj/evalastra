# Floorplan (system map)

Evalastra has a **Floorplan** map: an interactive board of the product’s parts, files, and HTTP routes, with plain-language names. Use it to orient before changing code, to see how a run flows, and to ask questions against the map.

The generated map lives under `floorplan/` at the repo root. That folder is **gitignored** (the map ignores itself). What you commit is this doc and, optionally, your own notes—not `index.html` / `graph.json`.

## View the map

If a map was already built on this machine:

```bash
# From the repo root — starts (or reuses) the local map server
node floorplan/serve.mjs
```

Open **http://127.0.0.1:4378** (or the next free port printed by the server).

Useful UI:

- **Start here** — short tour of the system
- **Flows** — “Run an evaluation” and “Human approval for a refund”
- **Screens** — pages in the web app and what they call
- **Health** — automatic findings (demo secrets, open demo write surfaces, large files)
- **Recent work** — highlights from the last floorplan update
- **Ask** — questions answered via Claude Code or Codex CLI when installed

Stop the server:

```bash
node floorplan/serve.mjs --stop
```

The server also stops a couple of hours after the last tab closes.

## Shape of the system

Top-level parts on the board:

| Part | Role |
| --- | --- |
| **Web app** | Sign-in, team switcher, agents, suites, runs, HITL review, reports, online evals, plans, leaderboards (`frontend/src`) |
| **Main server** | Team access, catalog, run APIs, scoring engines, adapters (`backend/app`, except worker/workflows) |
| **Evaluation worker** | Temporal workflows/activities that invoke agents and score cases |
| **Demo agent** | Local mock HTTP agent for demos and tests (`mock-agent`) |
| **Run and release setup** | Compose, Dockerfiles, CI, install samples |
| **Automated tests** | Backend pytest, Vitest, Playwright |
| **Externals** | Postgres, Temporal, optional Langfuse, optional LLM judge provider, optional Redis |

Main server children worth knowing:

- **People and access** — auth, teams, RLS
- **Agents and suites** — registration, import, publish
- **Runs and reviews** — launch runs, HITL, online sampling, plans, CLI gate
- **Scoring engines** — deterministic checks, LLM judges, trajectory/safety, sandbox, topology, personas, calibration
- **Outbound adapters** — HTTP invoke, Langfuse pull/push
- **Data models** — tables, schemas, Alembic

```mermaid
flowchart LR
  Web[Web app] -->|HTTP| API[Main server]
  API --> PG[(Postgres)]
  API -->|start run| Temporal[Temporal]
  Worker[Evaluation worker] --> Temporal
  Worker --> API
  API -->|invoke| Mock[Demo agent]
  API -.->|optional| LF[Langfuse]
  API -.->|optional judges| LLM[LLM provider]
```

## First-time build (no `floorplan/` yet)

Floorplan is produced by the Floorplan skill/scripts (Cursor / Claude Code plugin). Typical first run from the repo root:

1. Scan the codebase  
2. Write `floorplan/architecture.json` (parts, globs, flows, tour)  
3. Build → `floorplan/index.html` + `graph.json`  
4. Describe files/routes into `floorplan/descriptions/*.json`  
5. Mark recent work in `floorplan/recent-work.json`  
6. Open with `serve.mjs` / `open.mjs`

In Cursor or Claude Code, ask to **create a floorplan** or run `/floorplan` (or `$floorplan` in Codex). Prefer the skill’s scripts over hand-editing `graph.json` / `index.html`.

## Update after code changes

Do **not** rebuild from scratch for every edit. Refresh:

```text
Ask the agent: “update the floorplan”
```

Or run the skill’s `refresh.mjs` against this repo root. Refresh re-scans, carries descriptions across renames, flags changed exports/routes for review, and rebuilds. Then fill only new/flagged description worksheets and rebuild again.

After a large feature (new evaluator pack, new pages), also:

1. Adjust globs in `floorplan/architecture.json` if new directories landed in **Unassigned**
2. Re-run describe for new modules
3. Rewrite `floorplan/recent-work.json` for what you just shipped
4. Rebuild and reopen the map

## Editable vs generated

| Path | Commit? | Edit? |
| --- | --- | --- |
| `docs/development/floorplan.md` | Yes | Yes — this guide |
| `floorplan/architecture.json` | No (local) | Yes — source of board structure |
| `floorplan/descriptions/*.json` | No | Yes — names/descriptions for files and routes |
| `floorplan/recent-work.json` | No | Yes — last-session highlights |
| `floorplan/graph.json`, `index.html`, `serve.mjs`, … | No | No — regenerated / provided by build |

Because `floorplan/` is fully ignored, each developer (or agent session) builds the map locally. Sharing: use the map’s **Export** button for a portable HTML copy without Ask/editor hooks, or regenerate on another machine from the same `architecture.json` if you copy that file out of band.

## Product rules the map should reflect

When you change summaries or flows, keep these true:

- Scores are **never invented**. Deterministic checks always run; LLM judges stay **UNSCORED** without a provider key.
- Team data is isolated (RLS + roles).
- HITL pauses are audited; the same pause cannot be decided twice.
- Incomplete runs are not counted as passes in the release gate.

## Related docs

- Product overview and local stack: [README.md](../../README.md)
- Next-gen scoring modules (sandbox, topology, personas, calibration): [docs/nextgen/README.md](../nextgen/README.md)
- Sample eval plan: [sample/eval.yaml](../../sample/eval.yaml)
