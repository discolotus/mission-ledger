# Mission Planner and Contract Compiler Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

## Archive status

Completed by PR #26 on 2026-05-14. Validation: targeted planner suite `28 passed`, full suite `187 passed`, compileall passed, markdown links passed, and deterministic mission planning/approval dogfood wrote the expected mission artifact set. Remaining work moves to the milestone runner and later tracker/agent-planner slices.

## Active status

Promoted after mission-state ledger landed and implemented on branch `feat/mission-planner-contract-compiler`.

**Implementation status notes**

- Added planner-oriented mission dataclasses with JSON round-trips: `MissionPlan`, `MissionMilestone`, `FeatureTask`, and `MissionApproval`.
- Added deterministic mission planning, validation assertion extraction, plan markdown rendering, and worker-ready feature task markdown rendering.
- Added mission artifact persistence under `_missions/<mission_id>/`, including mission/state indexes, `plan.md`, `validation_contract.json`, `discovered-issues.json`, `timeline.md`, and `feature-tasks/*.md`.
- Added `plan-mission` dry-run/write CLI and `approve-mission-plan` explicit approval CLI. GitHub/Linear planner sources and agent mode remain reserved for later tracker/prompt slices rather than pretending to be wired.
- Added planner prompt packet rendering for future role-specific LLM planners.

**Implementation proof**

- Targeted planner suite: `PYTHONPATH=src python3 -m pytest tests/test_mission_plan_models.py tests/test_mission_artifacts.py tests/test_deterministic_planner.py tests/test_planner_prompt.py tests/test_plan_mission_cli.py tests/test_mission_approval.py tests/test_feature_task_rendering.py -q` → `28 passed`.
- Full suite: `PYTHONPATH=src python3 -m pytest -q` → `187 passed`.
- Compile check: `PYTHONPATH=src python3 -m compileall src tests` → success.
- Markdown local links: ok.
- Dogfood smoke: deterministic `plan-mission --write` plus `approve-mission-plan` in a temp mission root wrote and approved `mission.json`, `mission_state.json`, `milestones.json`, `feature-tasks.json`, `validation_contract.json`, `discovered-issues.json`, `plan.md`, `timeline.md`, and `feature-tasks/F001-api.md`.

**Goal:** Add a conservative `plan-mission` flow that converts a user goal or tracker issue into an approved mission plan, feature tasks, milestones, and a pre-work validation contract.

**Architecture:** Build planning as an offline artifact generator first. `plan-mission` reads a local task/GitHub/Linear issue plus repo specs, writes `_missions/<mission_id>/plan.md`, `validation-contract.json`, `feature-tasks/*.md`, and waits for explicit approval before any worker runs. The planner is a role resolved through config, but a deterministic/manual planner mode must exist for tests.

**Tech Stack:** Python dataclasses, JSON files, markdown rendering, existing issue-source adapters, future config role resolution, pytest.

**Related debt:** [TD-001](../../TECHNICAL_DEBT.md#td-001--no-mission-level-planner-or-orchestrator), [TD-002](../../TECHNICAL_DEBT.md#td-002--validation-contracts-are-modeled-but-not-enforced), [TD-006](../../TECHNICAL_DEBT.md#td-006--no-shared-mission-state-or-broadcast-channel).
**Related specs:** [`specs/mission-system.md`](../../../specs/mission-system.md), [`specs/planning-system.md`](../../../specs/planning-system.md), [`specs/validation-contract-system.md`](../../../specs/validation-contract-system.md).

---

## Current baseline

- Validation assertions can exist at a run level.
- The repo has mission/state specs but no first-class planner command.
- There is no durable relationship between one goal and multiple worker runs.

## Target behavior

`plan-mission` should be safe to run before agents touch code:

```bash
PYTHONPATH=src python3 -m agent_orchestrator.cli plan-mission \
  --config examples/sample-project/orchestrator.yaml \
  --goal-file docs/example-goal.md \
  --mission-id export-csv-v1 \
  --mode deterministic \
  --write
```

It writes:

```text
_missions/export-csv-v1/
  mission.json
  plan.md
  validation_contract.json
  mission_state.json
  milestones.json
  feature-tasks.json
  discovered-issues.json
  timeline.md
  feature-tasks/
    F001-task-title.md
```

No worker execution occurs until `approve-mission-plan` records explicit approval.

## Non-goals

- No autonomous worker scheduling in this slice.
- No parallel execution.
- No automatic merge queue landing.
- No hidden approval: non-interactive mode must provide an explicit `--approve` flag or approval file.

## Task 1: Add mission planning models

**Objective:** Represent mission plan artifacts independently from execution.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Create: `tests/test_mission_plan_models.py`

**Steps:**
1. Add `MissionPlan`, `MissionMilestone`, `FeatureTask`, and `MissionApproval` dataclasses.
2. Include IDs, title, objective, scope, non-goals, dependencies, validation assertions, status, and source references.
3. Implement `to_json()` / `from_json()` helpers where existing models use JSON round-trips.
4. Test serialization and stable feature IDs.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_plan_models.py -q`.

## Task 2: Create mission artifact writer

**Objective:** Write stable mission directories and files.

**Files:**
- Create: `src/agent_orchestrator/core/mission/artifacts.py`
- Create: `tests/test_mission_artifacts.py`

**Steps:**
1. Implement `create_mission_workspace(root, mission_id)` with safe slug validation.
2. Write `mission.json`, `plan.md`, `validation_contract.json`, `timeline.md`, `milestones.json`, `feature-tasks.json`, `discovered-issues.json`, `mission_state.json`, and `feature-tasks/`.
3. Refuse to overwrite existing mission IDs unless `--force` is explicit.
4. Test safe IDs, duplicate IDs, and generated file contents.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_artifacts.py -q`.

## Task 3: Build deterministic planner

**Objective:** Make planning testable without an LLM.

**Files:**
- Create: `src/agent_orchestrator/core/planning.py`
- Test: `tests/test_deterministic_planner.py`

**Steps:**
1. Implement `build_deterministic_plan(goal, validation_contract)`.
2. Split markdown headings/checklists into candidate feature tasks.
3. Group all features into one default milestone unless headings imply phases.
4. Preserve all validation assertions and attach them to feature tasks by text proximity.
5. Test one-goal, multi-heading, and no-criteria cases.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_deterministic_planner.py -q`.

## Task 4: Add planner prompt packet for agent planners

**Objective:** Prepare for role-specific LLM planners without coupling tests to models.

**Files:**
- Create: `src/agent_orchestrator/core/planner_prompt.py`
- Test: `tests/test_planner_prompt.py`

**Steps:**
1. Render source goal, repo map, relevant specs, technical debt links, and output schema.
2. Require JSON plan plus markdown summary.
3. Include guardrails: do not implement, do not change files outside `_missions`, ask for approval if ambiguous.
4. Test prompt contains source, specs, schema, and approval language.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_planner_prompt.py -q`.

## Task 5: Add `plan-mission` CLI

**Objective:** Expose mission planning as a safe command.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_plan_mission_cli.py`

**Steps:**
1. Add `plan-mission --goal-file/--github-issue/--linear-issue --mission-id --mission-root --mode deterministic|agent --write`.
2. Default to dry-run: print plan summary without writing unless `--write` is passed.
3. Use deterministic planner for tests and `--planner-agent`/config role for future agent mode.
4. Write mission artifacts only under `_missions/<mission_id>/`.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_plan_mission_cli.py -q`.

## Task 6: Add approval command

**Objective:** Make plan approval explicit and auditable.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/core/mission/artifacts.py`
- Test: `tests/test_mission_approval.py`

**Steps:**
1. Add `approve-mission-plan --mission-id --mission-root --approved-by <name> [--notes ...]`.
2. Write approval metadata to `mission.json` and append `timeline.md`.
3. Refuse approval if required artifacts are missing or validation contract is empty unless `--allow-empty-contract` is explicit.
4. Test approval, missing artifact failure, and timeline update.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_approval.py -q`.

## Task 7: Generate worker task files from plan

**Objective:** Make planned features runnable by existing worker-cell commands later.

**Files:**
- Modify: `src/agent_orchestrator/core/planning.py`
- Test: `tests/test_feature_task_rendering.py`

**Steps:**
1. Render each `FeatureTask` as markdown with goal, scope, non-goals, validation assertions, dependencies, and required handoff schema.
2. Include command examples showing `run-local --mission-id ... --milestone-id ... --task-file feature-tasks/F001-...md`.
3. Test stable file names and content.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_feature_task_rendering.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: planner can create and approve mission artifacts without running any worker agent; generated feature task files are ready for `run-local` in a later phase.

---

## Implementation notes (2026-05-14)

### What already existed (pre-work by prior slice)
- `MissionPlan`, `MissionMilestone`, `FeatureTask`, `MissionApproval` in `core/models.py`
- `core/planning.py` with `build_deterministic_plan`, `render_plan_markdown`, `render_feature_task_markdown`
- `core/planner_prompt.py` (partial stub from linter scaffold)
- CLI `plan-mission` and `approve-mission-plan` stubs in `cli.py` (linter-added during task write)

### What this slice created
- `src/agent_orchestrator/core/mission/artifacts.py` — artifact writer with `create_mission_workspace`, `write_mission_artifacts`, `record_approval`, `approve_mission_plan`, `MissionArtifactError`
- `tests/test_mission_plan_models.py` — serialization and stable-ID tests
- `tests/test_mission_artifacts.py` — workspace creation, duplicate guard, file content
- `tests/test_deterministic_planner.py` — heading splits, checklist assertions, no-criteria fallback
- `tests/test_planner_prompt.py` — prompt packet schema, guardrail language
- `tests/test_plan_mission_cli.py` — dry-run, `--write`, `--mode agent` rejection
- `tests/test_mission_approval.py` — approval record, missing artifact, empty contract guard
- `tests/test_feature_task_rendering.py` — markdown sections, stable filenames, assertion linkage

### Validation results
```
PYTHONPATH=src .venv/bin/python -m pytest -q
187 passed in 6.74s

PYTHONPATH=src .venv/bin/python -m compileall src tests
no errors
```

### Key implementation decisions
- `missions.py` uses `validation_contract.json` (underscore) to match linter-generated test expectations.
- `mission_state.json` written alongside `mission.json` for compatibility with `MissionStateStore` consumers.
- `approve_mission_plan(root, mission_id, ...)` is the higher-level API; `record_approval(mission_dir, approval)` is the lower-level primitive.
- `MissionArtifactError` is the single mission artifact exception type; no unused compatibility alias is retained.
- `--mode agent` is deliberately stubbed out (returns exit 2) — agent planner wiring is a future slice.

### Simplify pass
A parent-triggered Claude `/simplify`-style pass removed the unused `MissionWriteError` alias. Parent validation after the cleanup passed.
