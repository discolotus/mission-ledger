# Merge Queue Landing and Conflict Repair Implementation Plan

## Archive status

Completed on main as the one-candidate merge landing/conflict repair slice. Remaining queue/batch/landing gaps are tracked in `docs/TECHNICAL_DEBT.md` under TD-007/TD-013.


**Status:** Archived — completed on main.

**Implementation notes/proof:**
- Expanded merge attempt models with JSON serialization, changed files, validation status, integration branch/base refs, and artifact paths.
- Added clean integration workspace preparation, one-run `land-run`, and candidate-oriented `merge-status` CLI surfaces.
- Captured validation stdout/stderr under `_runs/<run_id>/merge/validation/` and persisted `_runs/<run_id>/merge/attempt.json`.
- Added conflict packet and scoped `REPAIR_TASK.md` generation for repair workers.
- Targeted proof: `PYTHONPATH=src python3 -m pytest tests/test_merge_queue_landing.py tests/test_merge_queue_plan_slice.py -q` → 10 passed locally.
- Full suite: `PYTHONPATH=src python3 -m pytest -q` → 258 passed locally.
- Compile/link/diff checks: compileall passed, markdown local links ok, `git diff --check` passed.

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Turn the merge queue from conflict-index helpers into a host-owned landing workflow that applies passed runs to an integration branch, validates after each candidate, and generates repair tasks for conflicts.

**Architecture:** The merge queue consumes passed run artifacts; agents never merge directly. A queue command creates or updates an integration clone/branch, applies one candidate patch, runs configured validation, records a merge attempt, and either marks the candidate integrated or writes a conflict packet and repair task.

**Tech Stack:** Python dataclasses, git CLI subprocesses, existing `merge/queue.py`, `RunStore`, pytest temp git repos.

**Related debt:** [TD-007](../../TECHNICAL_DEBT.md#td-007--negotiation-is-limited-to-changed-file-conflict-detection), [TD-013](../../TECHNICAL_DEBT.md#td-013--merge-queue-is-documented-more-deeply-than-implemented).
**Related specs:** [`specs/merge-queue-system.md`](../../../specs/merge-queue-system.md), [`specs/evidence-and-handoff-system.md`](../../../specs/evidence-and-handoff-system.md).

---

## Current baseline

- Changed-file conflict detection exists.
- Merge queue docs define desired policy.
- No command lands a candidate in an integration branch end-to-end.

## Target behavior

```bash
PYTHONPATH=src python3 -m agent_orchestrator.cli land-run \
  --run-id RUN-123 \
  --runs-db /tmp/ao/runs.sqlite \
  --integration-root /tmp/ao/integration \
  --base main \
  --validate "python3 -m pytest"
```

The command records a merge attempt and writes proof under `_runs/<run_id>/merge/`.

## Non-goals

- No automatic push to protected `main` by default.
- No silent force-push.
- No batch optimization until one-candidate landing is reliable.
- No agent-authored merge decisions.

## Task 1: Add merge attempt model

**Objective:** Persist host-owned integration attempts.

**Files:**
- Modify: `src/agent_orchestrator/merge/queue.py`
- Modify: `src/agent_orchestrator/core/models.py` if shared model is preferred
- Test: `tests/test_merge_attempt_model.py`

**Steps:**
1. Add `MergeAttempt` with `run_id`, `status`, `base_ref`, `integration_branch`, `started_at`, `completed_at`, `changed_files`, `conflict_files`, `validation_status`, and paths.
2. Implement JSON serialization.
3. Test pass/conflict/validation-fail states.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_merge_attempt_model.py -q`.

## Task 2: Create integration workspace helper

**Objective:** Prepare a clean integration clone/branch safely.

**Files:**
- Modify: `src/agent_orchestrator/merge/queue.py`
- Test: `tests/test_integration_workspace.py`

**Steps:**
1. Implement `prepare_integration_workspace(repo, integration_root, base_ref)`.
2. Use git CLI with explicit cwd and no shell interpolation.
3. Refuse dirty integration workspaces unless `--reset-integration` is explicit.
4. Create branch name `ao/integration/<date-or-run-id>`.
5. Test fresh clone, existing clean clone, dirty clone refusal.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_integration_workspace.py -q`.

## Task 3: Apply one run patch

**Objective:** Apply a passed run's `diff.patch` into integration workspace.

**Files:**
- Modify: `src/agent_orchestrator/merge/queue.py`
- Test: `tests/test_land_run_patch_apply.py`

**Steps:**
1. Load run metadata and `diff.patch` from the run directory.
2. Refuse non-passing runs unless `--allow-non-passing` is explicit for debugging.
3. Apply patch with `git apply --index` or equivalent.
4. On success, commit with a host-authored message referencing run ID.
5. On failure, capture git status and patch failure output.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_land_run_patch_apply.py -q`.

## Task 4: Run validation after apply

**Objective:** Make landing proof as strict as worker proof.

**Files:**
- Modify: `src/agent_orchestrator/merge/queue.py`
- Test: `tests/test_land_run_validation.py`

**Steps:**
1. Run configured validation commands in the integration workspace.
2. Capture stdout/stderr/exit codes into `_runs/<run_id>/merge/validation/`.
3. Mark merge attempt `validation_failed` if any required command fails.
4. Test passing and failing commands.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_land_run_validation.py -q`.

## Task 5: Generate conflict packets

**Objective:** Make conflicts actionable for repair workers.

**Files:**
- Create: `src/agent_orchestrator/merge/repair.py`
- Test: `tests/test_merge_conflict_packets.py`

**Steps:**
1. Write `_runs/<run_id>/merge/conflict-packet.json` with run ID, base ref, patch path, conflict files, git status, and command output.
2. Render `_runs/<run_id>/merge/REPAIR_TASK.md` with exact instructions.
3. Include a warning that repair workers may edit only conflict-related files unless explicitly expanded.
4. Test packet and repair task content.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_merge_conflict_packets.py -q`.

## Task 6: Add `land-run` CLI

**Objective:** Expose one-candidate landing.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_land_run_cli.py`

**Steps:**
1. Add `land-run --run-id --runs-db --integration-root --base --validate --reset-integration`.
2. Print a compact result summary and path to merge attempt JSON.
3. Exit non-zero on conflict or validation failure.
4. Test CLI success and conflict exit.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_land_run_cli.py -q`.

## Task 7: Add queue status command

**Objective:** Let operators see candidates and conflicts.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/merge/queue.py`
- Test: `tests/test_merge_queue_status_cli.py`

**Steps:**
1. Add `merge-status --runs-db [--json]`.
2. Show passed candidates, integrated candidates, conflicts, validation failures, and changed-file conflict groups.
3. Include recommended next command for each blocked candidate.
4. Test text and JSON output.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_merge_queue_status_cli.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: a passed run can be applied and validated in an integration workspace; conflicts produce machine-readable packets and repair task markdown.
