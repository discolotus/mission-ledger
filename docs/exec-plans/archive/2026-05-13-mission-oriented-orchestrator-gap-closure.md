# Mission-Oriented Orchestrator Gap Closure Implementation Plan

> **For Hermes:** Use `subagent-driven-development` skill to implement this plan task-by-task.

## Archive status

Archived as covered/superseded on 2026-05-14. This umbrella gap-closure plan served as the reference map for the concrete execution-plan stack. Its actionable slices have been split into, completed by, or superseded by the archived mission-state/planner/runner/operator plans and the open stacked tracker/merge/artifact PRs (#30, #31, #32). Do not execute this document directly; create a new narrow plan from any newly discovered remaining gap.

**Status:** archived

**Goal:** Evolve `agent-orchestrator` from a single-run proof-gated worker cell into a mission-capable orchestration harness with validation contracts, independent validators, structured handoffs, behavior QA hooks, config loading, and merge queue ownership.

**Architecture:** Keep the current local runner as the worker primitive. Add mission, contract, validator, and merge-queue layers around it without letting agents directly mutate trackers, open PRs, or merge to protected branches. Specs live in `specs/`; implementation state lives in `docs/exec-plans/`; debt stays in `docs/TECHNICAL_DEBT.md`.

**Tech Stack:** Python 3.11+, stdlib-first where practical, SQLite for local run/mission state, git CLI for workspace operations, optional tracker CLIs/APIs via adapters.

---

## Phase 0: Documentation and specification baseline

### Task 0.1: Keep README as the map

**Objective:** Ensure `README.md` links to docs, specs, and technical debt without becoming the manual.

**Files:**
- Modify: `README.md`
- Verify: `docs/TECHNICAL_DEBT.md`, `specs/README.md`

**Steps:**
1. Keep the root README concise.
2. Link to technical debt and spec index.
3. Link to the exec-plan folders.
4. Run `python3 -m pytest` after docs-only changes to catch accidental repo damage.

### Task 0.2: Maintain specs as behavioral contracts

**Objective:** Keep specs focused on what the subsystem must guarantee, not every implementation detail.

**Files:**
- Modify: `specs/*.md`

**Steps:**
1. Each spec should include purpose, source files, behavior, data model, failure modes, and open questions.
2. Each spec should map to code paths.
3. Add new specs before large implementation changes.

---

## Phase 1: Validation contracts

### Task 1.1: Persist acceptance criteria

**Objective:** Make `NormalizedIssue.acceptance_criteria` durable.

**Files:**
- Modify: `src/agent_orchestrator/core/run_store.py`
- Modify: `src/agent_orchestrator/core/models.py`
- Test: `tests/test_run_store.py`

**Steps:**
1. Add `acceptance_criteria_json` to the `issues` table.
2. Include acceptance criteria in `upsert_issue`.
3. Include acceptance criteria in `RunResult.to_json()` issue payload.
4. Add tests proving criteria round-trip into SQLite.

### Task 1.2: Extract checklist criteria from issue bodies

**Objective:** Populate acceptance criteria from GitHub/Linear/local markdown checklists.

**Files:**
- Create: `src/agent_orchestrator/core/criteria.py`
- Modify: `src/agent_orchestrator/issue_sources/github.py`
- Modify: `src/agent_orchestrator/issue_sources/linear.py`
- Modify: `src/agent_orchestrator/issue_sources/local_files.py`
- Test: `tests/test_criteria.py`

**Steps:**
1. Implement a small parser for `- [ ]`, `- [x]`, and `Acceptance Criteria` sections.
2. Ignore completed checklist items only if they are explicitly historical; otherwise keep all criteria.
3. Populate `NormalizedIssue.acceptance_criteria` in all source adapters.
4. Test plain bullets, checkbox bullets, and no-criteria bodies.

### Task 1.3: Inject criteria into worker prompts and evidence

**Objective:** Make workers and reviewers see the contract.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/core/evidence.py`
- Test: add/extend local runner and evidence tests

**Steps:**
1. Add an `Acceptance criteria` section to `TASK.md`.
2. Add criteria to `evidence.md`.
3. Mark criteria as `not independently validated` until validator support lands.

---

## Phase 2: Structured worker handoff

### Task 2.1: Define handoff schema

**Objective:** Define a versioned JSON schema for worker handoffs.

**Files:**
- Create: `src/agent_orchestrator/core/handoff.py`
- Modify: `specs/evidence-and-handoff-system.md`
- Test: `tests/test_handoff.py`

**Steps:**
1. Define required fields: `completed`, `not_completed`, `commands_run`, `risks`, `followups`, `acceptance_criteria_status`.
2. Implement validation that returns structured errors.
3. Test missing file, malformed JSON, and valid handoff.

### Task 2.2: Require or warn on handoff

**Objective:** Copy handoff into run evidence and decide initial enforcement level.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/core/evidence.py`
- Modify: `src/agent_orchestrator/core/models.py`

**Steps:**
1. Prompt workers to write `handoff.json`.
2. Copy it into `_runs/<run_id>/handoff.json` when present.
3. Initially mark missing handoff as warning for noop compatibility.
4. Later add config to make it mandatory for real agents.

---

## Phase 3: Independent scrutiny validator

### Task 3.1: Add validator models

**Objective:** Represent independent validator verdicts.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Create: `src/agent_orchestrator/core/validators.py`
- Test: `tests/test_validators.py`

**Steps:**
1. Define `ValidatorVerdict` with status, summary, findings, criteria statuses, and confidence.
2. Define allowed statuses: `pass`, `fail`, `needs_repair`, `blocked`.
3. Add JSON serialization.

### Task 3.2: Add `validate-run` command

**Objective:** Run a fresh-context validator against a completed worker run.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/agents/adapters.py`
- Test: CLI/unit tests

**Steps:**
1. Load `run.json` and `diff.patch`.
2. Build validator prompt from issue, criteria, diff, validation logs, and handoff.
3. Run configured validator agent or `noop` validator.
4. Store `validator.log` and `validator-verdict.json`.

---

## Phase 4: Config loading

### Task 4.1: Load repo config

**Objective:** Make `examples/sample-project/orchestrator.yaml` executable policy instead of documentation.

**Files:**
- Create: `src/agent_orchestrator/core/config.py`
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_config.py`

**Steps:**
1. Decide whether to add PyYAML dependency or support a minimal JSON/TOML format first.
2. Implement `--config` and `validate-config`.
3. Resolve repo path, workspace root, validation commands, labels, and security patterns from config.
4. Keep secrets out of config.

---

## Phase 5: Behavior validation hooks

### Task 5.1: Add behavior validation command support

**Objective:** Run repo-defined app-level validation and capture media artifacts.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/core/evidence.py`
- Modify: `src/agent_orchestrator/core/config.py`
- Test: behavior validation fixture tests

**Steps:**
1. Add `behavior_validation.commands` to config.
2. Run after shell validation.
3. Collect declared artifact directories: screenshots, videos, traces.
4. Attach artifacts to evidence and manifest.

---

## Phase 6: Mission state and milestone loop

### Task 6.1: Add mission models and storage

**Objective:** Represent multi-run goals and milestone state.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/run_store.py`
- Create: `src/agent_orchestrator/core/mission/artifacts.py`
- Test: `tests/test_missions.py`

**Steps:**
1. Add mission, milestone, and feature task dataclasses.
2. Persist missions and feature runs.
3. Write `_missions/<mission_id>/mission_state.json` and `timeline.md`.

### Task 6.2: Add `plan-mission`

**Objective:** Produce an approved plan and validation contract before implementation.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Create: `src/agent_orchestrator/core/planning.py`
- Test: planner prompt/model tests

**Steps:**
1. Build planner prompt from issue/goal and repo specs.
2. Save draft plan under `_missions/<mission_id>/plan.md`.
3. Support `--approve-plan` or explicit approval file for non-interactive runs.

---

## Phase 7: Merge queue implementation

### Task 7.1: Land one candidate in an integration branch

**Objective:** Turn merge queue docs into code.

**Files:**
- Modify: `src/agent_orchestrator/merge/queue.py`
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_merge_queue.py`

**Steps:**
1. Create/update integration clone.
2. Apply one run's diff patch.
3. Run validation.
4. Persist merge attempt outcome.

### Task 7.2: Generate conflict repair tasks

**Objective:** Convert merge conflicts into precise repair tasks.

**Files:**
- Modify: `src/agent_orchestrator/merge/queue.py`
- Create: `src/agent_orchestrator/merge/repair.py`
- Test: conflict fixture tests

**Steps:**
1. Capture conflict files and git status.
2. Write a repair `TASK.md` with exact conflict context.
3. Cap repair attempts.
4. Escalate to human review after cap.

---

## Verification commands

Run after each implementation phase:

```bash
python3 -m pytest
python3 -m compileall src tests
PYTHONPATH=src python3 -m agent_orchestrator.cli run-local \
  --agent noop \
  --issue-id DOC-SMOKE \
  --repo /path/to/agent-orchestrator \
  --workspace-root /tmp/agent-orchestrator-smoke \
  --task-file examples/tasks/noop.md \
  --max-seconds 30 \
  --agent-max-turns 1
```
