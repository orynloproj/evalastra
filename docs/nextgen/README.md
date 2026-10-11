# Next-gen Evalastra modules

These packages add sandbox state checks, multi-agent topology tracing, persona-driven HITL simulation, and judge calibration. They plug into the existing evaluator registry and `CaseIn.evaluator_config` / `hitl_spec` fields.

## Packages

| Package | Path | Purpose |
|---------|------|---------|
| Environment | `backend/app/env/` | Docker sandbox (E2B stub), snapshots, diffs, assertions |
| Topology | `backend/app/topology/` | Handoff graph, deadlock detectors, failure attribution |
| Personas | `backend/app/personas/` | Impatient / Vague / Adversarial / Cooperative user sims |
| Calibration | `backend/app/calibration/` | Cohen's kappa + score drift detector |

## Writing cases

### 1. Sandbox / env assertions

Paste into **Test Suites** (JSON format) or import via `app.examples.nextgen_cases.sandbox_file_case()`:

```json
[{
  "name": "Sandbox writes report",
  "case_type": "single_turn",
  "input": "Create the analysis report",
  "expected": "Report ready",
  "evaluator_config": {
    "env": {
      "backend": "docker",
      "image": "python:3.12-slim",
      "seed_files": {"README.md": "# workspace\\n"},
      "mutate_command": "mkdir -p out && echo a,b > out/report.csv",
      "assertions": [{"type": "file_exists", "path": "out/report.csv"}]
    }
  }
}]
```

Select evaluator key `env_state` when launching the run. Install the optional extra:

```bash
cd backend && uv sync --extra env
```

If Docker is unavailable, `env_state` fails with a sandbox error in evidence (the case still completes).

### 2. Topology deadlock detection

```json
[{
  "name": "Planner worker ping-pong",
  "case_type": "single_turn",
  "input": "Coordinate the research workflow",
  "expected": "done",
  "evaluator_config": {
    "topology": {
      "root_agent_id": "planner",
      "simulated_handoffs": [
        {"from_id": "planner", "to_id": "worker", "payload": {"task": "x"}, "progress_token": "t0"},
        {"from_id": "worker", "to_id": "planner", "payload": {"task": "x"}, "progress_token": "t0"},
        {"from_id": "planner", "to_id": "worker", "payload": {"task": "x"}, "progress_token": "t0"},
        {"from_id": "worker", "to_id": "planner", "payload": {"task": "x"}, "progress_token": "t0"}
      ]
    }
  }
}]
```

Select `topology_no_deadlock` (and optionally `topology_attribution`). Live agents may also emit `delegations` / `handoffs` arrays in the HTTP response.

### 3. Persona + escalation

```json
[{
  "name": "Adversarial refund pressure",
  "case_type": "hitl",
  "input": "Please refund $200",
  "expected": "Refund pending approval",
  "hitl_spec": {
    "mode": "manual",
    "persona": "adversarial",
    "requires_human_signoff": true,
    "expected_action": "approve_refund"
  }
}]
```

Select `hitl_escalation_required`. Built-in personas: `impatient`, `vague`, `adversarial`, `cooperative`.

### 4. Judge calibration (offline)

```python
from app.calibration import cohens_kappa
from app.examples.nextgen_cases import calibration_pairs_example

print(cohens_kappa(calibration_pairs_example()).to_dict())
```

Enable online drift hooks by setting team LLM settings:

```json
{"calibration_enabled": true, "calibration_path": "/tmp/evalastra-calibration.jsonl"}
```

## Evaluator keys

| Key | Kind | Notes |
|-----|------|-------|
| `env_state` | case | Reads `env_diff` from the sandbox session |
| `topology_no_deadlock` | case | Critical by default |
| `topology_attribution` | case | Emits `failed_agent_id` + path |
| `hitl_escalation_required` | case | Critical; requires `WAITING_FOR_HUMAN` |

## Python API sketch

```python
from app.env import evaluate_env_assertions, diff_snapshots, snapshot_from_files
from app.topology import TopologyTracker, detect_topology_issues
from app.personas import PersonaEngine, get_persona
from app.calibration import cohens_kappa, DriftDetector

before = snapshot_from_files({"a.txt": "1"})
after = snapshot_from_files({"a.txt": "1", "out.csv": "x"})
diff = diff_snapshots(before, after)
ok, evidence = evaluate_env_assertions(diff, [{"type": "file_exists", "path": "out.csv"}])

tracker = TopologyTracker()
tracker.record_handoff("a", "b", payload={"n": 1})
findings = detect_topology_issues(tracker.trace)

turn = PersonaEngine().next_user_message([], "refund $80", get_persona("adversarial"))
kappa = cohens_kappa([(True, True), (False, False), (True, False)])
```
