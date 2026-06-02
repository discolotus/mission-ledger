# Milestone Runner and Repair Orchestration Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Status:** archived
**Date:** 2026-05-14

**Archive status:** Completed by PR #28 on 2026-05-14. Validation recorded in the implementation proof below: targeted runner/source-layout suite `45 passed`, full suite `222 passed`, compile check passed, markdown links ok, and `git diff --check` passed locally. Remaining work moved to later tracker, merge-queue, artifact-delivery, and mission-control slices.

## Active status

Promoted after PR #26 landed the deterministic mission planner/contract compiler. This slice consumes approved mission artifacts and adds bounded serial runner/repair coordination without introducing autonomous merge behavior.

**Implementation status notes**

- Added `run-mission` dry-run/write CLI for approved mission artifacts, with unapproved write attempts refused before any worker run starts.
- Added serial mission runner primitives under `src/agent_orchestrator/core/mission/` and removed flat `core/mission_*.py` / `core/missions.py` shims to keep source organization clean before initial setup milestones.
- Added mission-linked run refs on `RunConfig`, `RunResult`, `run.json`, and `RunStore` SQLite rows.
- Added mission/milestone transition helpers, milestone verdict aggregation, bounded repair task rendering, timeline/status report updates, strict approval metadata validation, and focused regression tests.
- Remaining gaps for later slices: full discovered-issue normalization during runner boundaries, richer validator/behavior artifact aggregation into milestone state, tracker-backed publication, and merge-queue landing.

**Implementation proof**

- Targeted runner/source-layout suite: `PYTHONPATH=src python3 -m pytest tests/test_source_layout.py tests/test_mission_state_transitions.py tests/test_mission_run_refs.py tests/test_milestone_validation.py tests/test_mission_repair_tasks.py tests/test_mission_runner.py tests/test_run_mission_cli.py tests/test_mission_artifacts.py tests/test_mission_approval.py -q` → `45 passed` locally.
- Full suite: `PYTHONPATH=src python3 -m pytest -q` → `222 passed` locally.
- Compile check: `PYTHONPATH=src python3 -m compileall src tests` → passed locally.
- Markdown local links: ok.
- Diff hygiene: `git diff --check` → passed.

**Goal:** Execute approved mission plans milestone-by-milestone using the existing worker, validator, behavior QA, and bounded repair primitives.

**Architecture:** Keep `run-local` as the unit executor. Add a mission runner that reads approved `_missions/<mission_id>/` artifacts, dispatches feature tasks serially by default, records run references on milestones, validates milestone completion, and creates precise repair tasks from validator findings. The mission runner is a coordinator, not a new agent.

**Tech Stack:** Python dataclasses, JSON mission files, existing `LocalRunner`, existing validator/repair path, pytest.

**Related debt:** [TD-001](../../TECHNICAL_DEBT.md#td-001--no-mission-level-planner-or-orchestrator), [TD-005](../../TECHNICAL_DEBT.md#td-005--no-milestone-boundary-or-repair-loop), [TD-006](../../TECHNICAL_DEBT.md#td-006--no-shared-mission-state-or-broadcast-channel).
**Related specs:** [`specs/mission-system.md`](../../../specs/mission-system.md), [`specs/mission-state-system.md`, `specs/discovered-issue-system.md`](../../../specs/mission-state-system.md), [`specs/validator-system.md`](../../../specs/validator-system.md).

---

## Current baseline

- Single worker runs can be validated and repaired once.
- Mission plans are planned future artifacts.
- No command runs multiple feature tasks as one mission.

## Target behavior

```bash
PYTHONPATH=src python3 -m agent_orchestrator.cli run-mission \
  --mission-id export-csv-v1 \
  --mission-root _missions \
  --config examples/sample-project/orchestrator.yaml \
  --max-feature-runs 3
```

The command:

1. refuses unapproved missions;
2. picks the next planned milestone;
3. runs feature task files serially;
4. records worker/validator/repair run IDs;
5. updates `mission_state.json` and `timeline.md` after each boundary;
6. marks milestone `passed`, `needs_repair`, or `blocked`.

## Non-goals

- No parallel scheduling in the first implementation.
- No automatic PR merge.
- No web UI.
- No unbounded repair loops.

## Task 1: Add mission state transitions

**Objective:** Define legal mission and milestone states.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/mission/artifacts.py`
- Test: `tests/test_mission_state_transitions.py`

**Steps:**
1. Add statuses: `planned`, `approved`, `running`, `validating`, `needs_repair`, `passed`, `blocked`, `archived`.
2. Implement `transition_mission_state(current, event)` and `transition_milestone_state(current, event)`.
3. Reject illegal transitions with structured errors.
4. Test happy paths and illegal jumps.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_state_transitions.py -q`.

## Task 2: Link existing run results to mission tasks

**Objective:** Make each worker/validator/repair run addressable from mission state.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/core/run_store.py`
- Test: `tests/test_mission_run_refs.py`

**Steps:**
1. Add `mission_id`, `milestone_id`, `feature_task_id`, and `run_role` to `RunConfig` / `RunResult` as optional fields.
2. Persist those fields in SQLite and `run.json`.
3. Add CLI flags to `run-local` for manual linking.
4. Test linked and unlinked runs.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_run_refs.py -q`.

## Task 3: Create mission runner coordinator

**Objective:** Dispatch feature task files through existing runner code.

**Files:**
- Create: `src/agent_orchestrator/core/mission/runner.py`
- Test: `tests/test_mission_runner.py`

**Steps:**
1. Load approved `mission.json` and feature task files.
2. Choose next incomplete milestone and first runnable feature.
3. Build `RunConfig` using config/default role resolution.
4. Call the local runner for exactly one feature task at a time.
5. Update mission state after each run.
6. Test with noop worker and temp git repo.
7. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_runner.py -q`.

## Task 4: Add `run-mission` CLI

**Objective:** Expose safe serial mission execution.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_run_mission_cli.py`

**Steps:**
1. Add `run-mission --mission-id --mission-root --config --max-feature-runs --dry-run`.
2. Default to dry-run if mission has no approval.
3. Print next selected feature task and expected command in dry-run mode.
4. In write mode, run no more than `--max-feature-runs` per invocation.
5. Test refusal for unapproved mission and one-feature execution for approved mission.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_run_mission_cli.py -q`.

## Task 5: Add milestone validator aggregation

**Objective:** Decide milestone status from feature run evidence.

**Files:**
- Create/modify: `src/agent_orchestrator/core/mission/validation.py`
- Test: `tests/test_milestone_validation.py`

**Steps:**
1. Aggregate required assertion verdicts across feature runs.
2. Treat failed required assertions as `needs_repair`.
3. Treat unknown required assertions as `blocked` when strict mode is enabled; warning otherwise.
4. Produce `milestone-verdict.json` under the mission directory.
5. Test pass/fail/unknown aggregation.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_milestone_validation.py -q`.

## Task 6: Generate mission repair tasks

**Objective:** Convert milestone findings into precise repair work.

**Files:**
- Create: `src/agent_orchestrator/core/mission/repair.py`
- Test: `tests/test_mission_repair_tasks.py`

**Steps:**
1. Render `repair-tasks/R001-<feature>.md` from validator findings and failed assertions.
2. Include original feature task, changed files, behavior artifacts, validator summary, and acceptance criteria.
3. Cap repair attempts per feature and per milestone.
4. Test repair task content and cap behavior.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_repair_tasks.py -q`.

## Task 7: Render mission status report

**Objective:** Give the operator a readable mission control artifact.

**Files:**
- Create/modify: `src/agent_orchestrator/core/mission/report.py`
- Test: `tests/test_mission_report.py`

**Steps:**
1. Render `status.md` with goal, current milestone, feature status, run IDs, validator verdicts, behavior artifacts, blockers, and next actions.
2. Write report after every mission runner invocation.
3. Include links/paths to run evidence files.
4. Test markdown contains key sections and links.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_report.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: `run-mission` can advance an approved mission by one or more feature tasks, update mission state, and render operator-readable status without any hidden background work.
