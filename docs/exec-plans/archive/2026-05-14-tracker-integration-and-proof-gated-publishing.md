# Tracker Integration and Proof-Gated Publishing Implementation Plan

## Archive status

Completed on main after the tracker proof-gated lifecycle stack landed. Remaining Linear/tracker gaps are tracked in `docs/TECHNICAL_DEBT.md` under TD-012/TD-002/TD-014.


**Status:** Archived — completed on main.

**Implementation notes/proof:**
- Added shared tracker lifecycle protocol/results and local/Linear lifecycle adapters.
- Added proof gates for evidence publication, review, and done transitions, including required validator verdict checks and close-done evidence-publication enforcement.
- Added tracker mutation output in run JSON/evidence and artifact delivery rendering.
- Added Linear validation-contract extraction and validator-agent CLI wiring.
- Targeted proof: `PYTHONPATH=src python3 -m pytest tests/test_tracker_lifecycle_models.py tests/test_proof_gates.py tests/test_run_linear_cli.py tests/test_local_tracker_lifecycle.py tests/test_tracker_artifact_delivery_evidence.py tests/test_tracker_lifecycle_evidence.py -q` → 16 passed locally.
- Full suite: `PYTHONPATH=src python3 -m pytest -q` → 251 passed locally.
- Compile/link/diff checks: compileall passed, markdown local links ok, `git diff --check` passed.

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Make GitHub, Linear, local files, and future trackers share one proof-gated lifecycle for claim, evidence publication, review transition, and completion.

**Architecture:** Extract tracker lifecycle semantics into a common interface. Keep tracker mutation host-owned and proof-gated. GitHub remains the reference implementation; Linear becomes first-class enough for run/publish/review flows. Local files get a no-network lifecycle useful for tests and dogfooding.

**Tech Stack:** Existing issue source adapters, publisher interfaces, Python dataclasses/protocols, pytest with fake clients.

**Related debt:** [TD-012](../../TECHNICAL_DEBT.md#td-012--linear-support-is-skeletal), [TD-010](../../TECHNICAL_DEBT.md#td-010--no-mission-control--status-surface), [TD-014](../../TECHNICAL_DEBT.md#td-014--behavior-artifacts-are-local-only-and-not-user-deliverable).
**Related specs:** [`specs/tracker-integration-system.md`](../../../specs/tracker-integration-system.md), [`specs/evidence-and-handoff-system.md`](../../../specs/evidence-and-handoff-system.md), [`specs/behavior-artifact-system.md`](../../../specs/behavior-artifact-system.md).

---

## Current baseline

- GitHub issue fetch/comment/close path exists.
- Linear client can fetch and comment, but no full CLI lifecycle.
- Publishers can write markdown and fake artifact delivery exists.
- Tracker proof gates are not expressed as one reusable policy.

## Target behavior

Tracker mutation requires proof:

- claim only if configured filters match;
- publish evidence after run artifacts exist;
- move to review only if required validation passes;
- close/done only after evidence publication succeeds and proof gates pass;
- attach/link behavior artifacts where supported.

## Non-goals

- No broad polling daemon in this slice.
- No automatic closing for failed/unknown validator results.
- No secrets in repo config.
- No permanent external artifact store.

## Task 1: Define tracker lifecycle interface

**Objective:** Normalize claim/publish/review/done behavior across trackers.

**Files:**
- Create: `src/agent_orchestrator/issue_sources/lifecycle.py`
- Test: `tests/test_tracker_lifecycle_models.py`

**Steps:**
1. Define `TrackerLifecycle` protocol or abstract base with `fetch`, `claim`, `publish_evidence`, `move_to_review`, `close_done`.
2. Add `TrackerMutationResult` with `status`, `external_url`, `message`, `errors`.
3. Define statuses: `skipped`, `success`, `failed`, `blocked_by_policy`.
4. Test serialization and fake implementation.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_lifecycle_models.py -q`.

## Task 2: Extract proof gate policy

**Objective:** Centralize rules for when tracker mutation is allowed.

**Files:**
- Create: `src/agent_orchestrator/core/proof_gates.py`
- Test: `tests/test_proof_gates.py`

**Steps:**
1. Implement `can_publish_evidence(run_result)`, `can_mark_review(run_result)`, and `can_close_done(run_result)`.
2. Require run status pass, required validator verdicts pass, behavior checks pass when configured, and evidence path exists.
3. Treat publisher delivery failure as configurable: block close by default for required targets, warn for optional targets.
4. Test pass/fail/unknown/missing-evidence cases.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_proof_gates.py -q`.

## Task 3: Add `run-linear` CLI

**Objective:** Bring Linear to parity with GitHub's run path.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/issue_sources/linear.py`
- Test: `tests/test_run_linear_cli.py`

**Steps:**
1. Add `run-linear --issue-id --config/flags --publish-evidence --move-to-review`.
2. Fetch Linear issue, normalize validation contract, and call existing runner.
3. Publish evidence comment after proof gates pass or publish failure evidence when configured.
4. Move state to review/done only through proof gate policy.
5. Use fake Linear client in tests.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_run_linear_cli.py -q`.

## Task 4: Add local tracker lifecycle

**Objective:** Support no-network lifecycle tests and local dogfooding.

**Files:**
- Modify: `src/agent_orchestrator/issue_sources/local_files.py`
- Test: `tests/test_local_tracker_lifecycle.py`

**Steps:**
1. For local task files, write lifecycle updates next to the task or under `_runs/<run_id>/tracker/`.
2. Record claimed/review/done timestamps and evidence path.
3. Ensure local lifecycle never mutates the source task unless `--write-local-tracker-state` is explicit.
4. Test default dry behavior and explicit write behavior.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_local_tracker_lifecycle.py -q`.

## Task 5: Integrate artifact delivery records

**Objective:** Let tracker evidence mention delivered media safely.

**Files:**
- Modify: `src/agent_orchestrator/publishers/base.py`
- Modify: `src/agent_orchestrator/publishers/markdown.py`
- Modify: `src/agent_orchestrator/core/evidence.py`
- Test: `tests/test_tracker_artifact_delivery_evidence.py`

**Steps:**
1. Pass `BehaviorArtifactManifest` into publisher calls when available.
2. Render delivery status per artifact: `uploaded`, `linked`, `skipped`, `failed`.
3. Ensure local canonical path remains present even when upload succeeds.
4. Test markdown output with fake delivery records.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_artifact_delivery_evidence.py -q`.

## Task 6: Add tracker lifecycle status output

**Objective:** Make proof-gated mutations auditable.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/evidence.py`
- Test: `tests/test_tracker_lifecycle_evidence.py`

**Steps:**
1. Add tracker mutation results to `RunResult` JSON.
2. Render a `Tracker lifecycle` section in evidence.
3. Include skipped actions and policy reasons.
4. Test blocked close and successful review transition rendering.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_lifecycle_evidence.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: GitHub behavior is preserved, Linear has a testable run path, and all tracker state transitions are proof-gated through shared policy.
