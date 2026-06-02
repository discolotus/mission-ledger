# Mission State and Operator Control Plane Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task after validator enforcement is stable.

## Archive status

Archived as covered/superseded on 2026-05-14. The original broad plan was split into narrower slices that have now landed or are already represented by open stacked PRs: mission state ledger/discovered issue persistence (PR #25), mission planner/contract compiler (PR #26), milestone runner/repair orchestration (PR #28), observability/mission-control CLI (PR #29), proof-gated tracker lifecycle (PR #30), merge queue landing/repair packets (PR #31), and real artifact delivery adapters (PR #32). Remaining work, if any, should be tracked as fresh narrow debt or execution plans rather than reviving this stale umbrella-style backlog item.

**Status:** archived

**Goal:** Introduce durable mission state and a small operator-facing status/control surface so multi-run work can be paused, inspected, resumed, and archived.

**Architecture:** Keep `run-local` and `run-github` as worker-cell primitives. Add mission state as a layer above runs: mission metadata, milestones, run relationships, validator status, repair attempts, and operator decisions. Expose it first through CLI commands and JSON/markdown state files before any UI.

**Related technical debt:** TD-001, TD-006, TD-010, TD-011.  
**Related specs:** `specs/mission-system.md`, `specs/mission-state-system.md`, `specs/operator-control-system.md`, `specs/configuration-system.md`.

---

## Scope

### In scope

- Add mission/milestone state models.
- Store mission state under `_missions/<mission_id>/` or SQLite through `RunStore`.
- Add CLI commands to create, inspect, pause, resume, and archive missions.
- Link worker, validator, and repair runs to mission milestones.
- Render a markdown mission status report.
- Load minimal repo config for default validation/validator behavior.

### Out of scope

- Autonomous planner-generated decomposition.
- Parallel worker scheduling.
- Web UI.
- Automatic merge queue landing.

## Tasks

### Task 1: Add mission state models

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Test: `tests/test_mission_models.py`

Add `Mission`, `Milestone`, and `MissionRunRef` with JSON serialization.

### Task 2: Add mission store APIs

**Files:**
- Modify: `src/agent_orchestrator/core/run_store.py`
- Test: `tests/test_mission_store.py`

Persist mission metadata, milestone status, and run references.

### Task 3: Add CLI status commands

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_mission_cli.py`

Add `mission-create`, `mission-status`, `mission-pause`, `mission-resume`, and `mission-archive`.

### Task 4: Link runs to missions

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Test: `tests/test_mission_run_linking.py`

Allow `run-local` and `run-github` to accept `--mission-id` and `--milestone-id` and record the relationship.

### Task 5: Render operator status report

**Files:**
- Create: `src/agent_orchestrator/core/mission/report.py`
- Test: `tests/test_mission_report.py`

Render a markdown report with milestone status, latest run status, validator verdicts, repair attempts, blockers, and next operator actions.

### Task 6: Load minimal repo config

**Files:**
- Create: `src/agent_orchestrator/core/config.py`
- Test: `tests/test_config_loading.py`

Load a conservative `orchestrator.yaml` with default agents, validation commands, validator settings, and behavior QA settings.

## Final verification

Run:

```bash
python3 -m pytest
python3 -m compileall src tests
```
