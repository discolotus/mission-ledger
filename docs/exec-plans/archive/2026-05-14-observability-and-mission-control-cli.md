# Observability and Mission Control CLI Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Status:** archived
**Date:** 2026-05-14

## Archive status

Completed by PR #29 on 2026-05-14. Validation recorded in the implementation proof below: targeted observability/source-layout tests, full pytest suite, compile check, markdown local links, and diff hygiene all passed locally before merge. Remaining work moved to the tracker, merge-queue, artifact-delivery, and operator-control follow-up plans.

## Active status

Promoted after PR #28 landed serial mission-runner orchestration. This slice added read-only operator status surfaces for run history, mission summaries, behavior artifacts, changed-file conflicts, and a markdown operator report.

**Implementation status notes**

- Added `RunStore.list_runs()`, `get_run()`, and `latest_runs_by_issue()` query helpers so CLI surfaces do not duplicate SQL.
- Added `list-runs`, `show-run`, `show-artifacts`, `mission-summary`, `conflicts --json`, and `operator-report` read-only CLI surfaces.
- Added deterministic operator report markdown rendering under `src/agent_orchestrator/core/operator/`.
- Added focused regression coverage for run-store queries, run status CLI, mission summaries, conflict output, and operator report rendering.

**Implementation proof**

- Targeted observability/source-layout suite: `PYTHONPATH=src python -m pytest tests/test_run_store_queries.py tests/test_run_status_cli.py tests/test_mission_summary_cli.py tests/test_conflicts_cli.py tests/test_operator_report.py tests/test_source_layout.py -q` -> `14 passed` locally.
- Full suite: `PYTHONPATH=src python -m pytest -q` -> `234 passed` locally.
- Compile check: `PYTHONPATH=src python -m compileall src tests` -> passed locally.
- Markdown local links: ok.
- Diff hygiene: `git diff --check` → passed.

**Goal:** Add small, reliable CLI status commands that let an operator inspect runs, missions, validators, behavior artifacts, merge candidates, and blockers without opening raw JSON files.

**Architecture:** Build a read-only operator layer first. Commands read existing `RunStore`, run directories, mission directories, and merge artifacts. They print concise text by default and JSON with `--json`. No dashboard until the CLI proves the data model.

**Tech Stack:** Python CLI, existing SQLite run store, JSON artifact files, pytest snapshot/string assertions.

**Related debt:** [TD-010](../../TECHNICAL_DEBT.md#td-010--no-mission-control--status-surface), [TD-006](../../TECHNICAL_DEBT.md#td-006--no-shared-mission-state-or-broadcast-channel), [TD-013](../../TECHNICAL_DEBT.md#td-013--merge-queue-is-documented-more-deeply-than-implemented).
**Related specs:** [`specs/operator-control-system.md`](../../../specs/operator-control-system.md), [`specs/mission-state-system.md`, `specs/discovered-issue-system.md`](../../../specs/mission-state-system.md), [`specs/merge-queue-system.md`](../../../specs/merge-queue-system.md).

---

## Current baseline

- `run-local` prints a final JSON-ish result.
- Evidence exists on disk.
- Operators need to know paths and open raw files manually.

## Target behavior

Operators can run:

```bash
PYTHONPATH=src python3 -m agent_orchestrator.cli list-runs --runs-db /tmp/ao/runs.sqlite
PYTHONPATH=src python3 -m agent_orchestrator.cli show-run --run-id RUN-123 --runs-db /tmp/ao/runs.sqlite
PYTHONPATH=src python3 -m agent_orchestrator.cli mission-summary --mission-id export-csv-v1 --mission-root _missions
PYTHONPATH=src python3 -m agent_orchestrator.cli conflicts --runs-db /tmp/ao/runs.sqlite
```

and get compact, trustworthy status.

## Non-goals

- No web UI.
- No TUI.
- No write actions except explicit pause/resume/archive commands in the mission-state phase.
- No live log streaming unless a stable run log path exists.

## Task 1: Add run query APIs

**Objective:** Make status commands avoid duplicating SQL/file parsing.

**Files:**
- Modify: `src/agent_orchestrator/core/run_store.py`
- Test: `tests/test_run_store_queries.py`

**Steps:**
1. Add `list_runs(limit, status=None, issue_id=None)`.
2. Add `get_run(run_id)` returning structured metadata and artifact paths.
3. Add `latest_runs_by_issue(issue_id)` if not already present.
4. Test empty store, multiple statuses, and missing run ID.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_run_store_queries.py -q`.

## Task 2: Add `list-runs` and `show-run`

**Objective:** Inspect worker/validator/behavior status from CLI.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_run_status_cli.py`

**Steps:**
1. Add `list-runs --runs-db --limit --status --json`.
2. Add `show-run --run-id --runs-db --json`.
3. Text output should include issue ID, status, validator status, behavior status, evidence path, changed file count, and run directory.
4. JSON output should be stable for automation.
5. Test text and JSON modes.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_run_status_cli.py -q`.

## Task 3: Add artifact status command

**Objective:** Summarize behavior artifacts without opening manifest JSON.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_show_artifacts_cli.py`

**Steps:**
1. Add `show-artifacts --run-id/--run-dir [--json]`.
2. Read `behavior-artifacts.json` if present.
3. Print kind, label, size, checksum prefix, capture status, delivery status.
4. Return a clear `not available` status when no manifest exists.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_show_artifacts_cli.py -q`.

## Task 4: Add mission summary command

**Objective:** Inspect mission progress once mission artifacts exist.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Create/modify: `src/agent_orchestrator/core/mission/report.py`
- Test: `tests/test_mission_summary_cli.py`

**Steps:**
1. Add `mission-summary --mission-id --mission-root [--json]`.
2. If mission support is not implemented yet, command should fail clearly: `mission artifacts not found`.
3. When mission files exist, render goal, approval, milestones, runs, validators, repairs, blockers, and next action.
4. Test missing mission and fixture mission summary.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_summary_cli.py -q`.

## Task 5: Add conflict and merge status commands

**Objective:** Expose changed-file conflict groups and merge attempts.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/merge/queue.py`
- Test: `tests/test_conflicts_cli.py`

**Steps:**
1. Add `conflicts --runs-db [--json]`.
2. Show passed runs touching the same files and whether a merge attempt exists.
3. Include repair packet paths if present.
4. Test no conflicts, one conflict group, JSON output.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_conflicts_cli.py -q`.

## Task 6: Add operator report renderer

**Objective:** Produce a single markdown snapshot for human review.

**Files:**
- Create: `src/agent_orchestrator/core/operator/report.py`
- Test: `tests/test_operator_report.py`

**Steps:**
1. Render `operator-report.md` with runs, missions, conflicts, failed validators, failed behavior checks, and blocked tracker mutations.
2. Include paths to evidence files and next commands.
3. Keep it read-only and deterministic.
4. Test report content from fixture data.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_operator_report.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: operators can inspect current work with CLI commands and do not need to manually parse raw run JSON for common status questions.
