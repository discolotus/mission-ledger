# Mission State Ledger and Discovered Issue Persistence Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

## Archive status

Completed and merged via PR #25 (`f7923aa`). Mission-state ledger, discovered issue persistence, nested mission/issues modules, focused tests, full tests, compile check, and markdown link validation all passed before merge.

**Goal:** Add the durable state substrate for missions: milestone/feature indexes, lifecycle events, discovered issue records, and derived status updates that future `plan-mission` and `run-mission` commands can rely on.

**Status:** archived

**Architecture:** Implement this as a detached persistence/core-model slice before full mission execution. The planner can write initial mission/milestone/feature records; workers and validators can later append lifecycle events and discovered issues. Host code owns transitions and derived status. JSON files under `_missions/<mission_id>/` are canonical portable artifacts; SQLite may mirror later but is not required for this slice.

**Tech Stack:** Python dataclasses, stdlib `json`, atomic file writes, pytest with temp mission directories.

**Related debt:** [TD-001](../../TECHNICAL_DEBT.md#td-001--no-mission-level-planner-or-orchestrator), [TD-005](../../TECHNICAL_DEBT.md#td-005--no-milestone-boundary-or-repair-loop), [TD-006](../../TECHNICAL_DEBT.md#td-006--no-shared-mission-state-or-broadcast-channel).
**Related specs:** [`specs/mission-system.md`](../../../specs/mission-system.md), [`specs/mission-state-system.md`](../../../specs/mission-state-system.md), [`specs/discovered-issue-system.md`](../../../specs/discovered-issue-system.md), [`specs/validator-system.md`](../../../specs/validator-system.md).

---

## Why this is its own slice

Milestones, feature tasks, and discovered issues are the bookkeeping spine of the mission system. They are detached enough to implement before the full runner:

- they do not require planner LLM calls;
- they do not require worker execution;
- they can be tested against temp JSON fixtures;
- they give future `plan-mission`, `run-mission`, validator, behavior QA, and merge queue code one shared vocabulary.

Without this slice, later commands will each invent their own ad hoc status fields. That way lies soup.

## Current baseline

- Run-level evidence and validator/behavior artifacts exist.
- Mission specs describe high-level goals.
- No first-class mission state files, lifecycle event model, discovered issue ledger, or derived status rules exist in code.

## Target behavior

Given a mission directory:

```text
_missions/export-csv-v1/
  mission.json
  milestones.json
  feature-tasks.json
  validation_contract.json
  discovered-issues.json
  timeline.md
```

host code can:

1. load and validate the indexes;
2. append lifecycle events;
3. create discovered issues from worker/validator/behavior/merge sources;
4. transition discovered issues through triage/repair/resolution;
5. derive feature, milestone, and mission status from assertions and blocking discovered issues;
6. regenerate `mission_state.json`, `status.md`, and `discovered-issues.md`.

## Non-goals

- No planner agent.
- No worker execution.
- No merge queue integration.
- No external tracker mutation.
- No UI beyond generated markdown summaries.
- No parallel scheduling.

## Task 1: Add lifecycle and mission item models

**Objective:** Define stable typed records for milestones, feature tasks, repair tasks, and lifecycle events.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Test: `tests/test_mission_state_models.py`

**Steps:**
1. Add `LifecycleEvent` with event id, timestamp, actor, event type, affected ids, previous/new status, evidence refs, summary, and source path.
2. Add `MilestoneRecord` with id, title, objective, status, feature task ids, validation assertion ids, run refs, discovered issue ids, repair attempt counts, evidence refs, timestamps, and history.
3. Add `FeatureTaskRecord` with id, milestone id, scope/non-goals, dependencies, validation assertion ids, latest run refs, discovered issue ids, repair task ids, tracker refs, and status history.
4. Add `RepairTaskRecord` with id, source discovered issue ids, target feature/milestone ids, status, attempt number, evidence refs, and history.
5. Implement `to_json()` / `from_json()` helpers matching existing model style.
6. Test serialization, required fields, and stable id preservation.
7. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_state_models.py -q`.

## Task 2: Add discovered issue model and lifecycle transitions

**Objective:** Make worker/validator/behavior/merge findings first-class records.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Create: `src/agent_orchestrator/core/issues/discovered.py`
- Test: `tests/test_discovered_issue_model.py`

**Steps:**
1. Add `DiscoveredIssue` with the fields required by `specs/discovered-issue-system.md`.
2. Define allowed statuses: `new`, `triaged`, `accepted`, `repair_planned`, `repair_running`, `resolved_pending_validation`, `resolved`, `waived`, `deferred`, `duplicate`, `blocked`.
3. Implement `transition_discovered_issue(issue, new_status, actor, reason, evidence_refs=())`.
4. Reject illegal transitions and require actor/reason for `waived` and `deferred`.
5. Test legal transitions, illegal transitions, waiver metadata, duplicate linkage, and history append.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_discovered_issue_model.py -q`.

## Task 3: Add mission state store

**Objective:** Read/write canonical mission JSON indexes safely.

**Files:**
- Create: `src/agent_orchestrator/core/mission/state.py`
- Test: `tests/test_mission_state_store.py`

**Steps:**
1. Implement `MissionStateStore(root: Path, mission_id: str)`.
2. Load and save `mission.json`, `mission_state.json`, `milestones.json`, `feature-tasks.json`, `validation_contract.json`, and `discovered-issues.json`.
3. Use atomic writes: write temp file then replace.
4. Validate schema version and required ids on load.
5. Add `append_event(event)` that updates `timeline.md` and keeps machine-readable event history where practical.
6. Test create/load/update, corrupt JSON failure, duplicate id failure, and atomic write behavior.
7. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_state_store.py -q`.

## Task 4: Normalize findings into discovered issues

**Objective:** Convert existing run artifacts into a shared issue ledger shape.

**Files:**
- Modify: `src/agent_orchestrator/core/issues/discovered.py`
- Test: `tests/test_discovered_issue_normalization.py`

**Steps:**
1. Implement `from_handoff(handoff, mission_refs)` for `not_completed`, `risks`, `followups`, and failed/unknown acceptance criteria claims.
2. Implement `from_validator_run(validator_run, mission_refs)` for failed/unknown assertion verdicts and repair recommendations.
3. Implement `from_behavior_results(behavior_results, manifest, mission_refs)` for failed checks and missing artifacts.
4. Implement `from_merge_conflict(packet, mission_refs)` for merge conflicts.
5. Preserve source refs and evidence paths in every generated issue.
6. Test each source type and id generation.
7. Run: `PYTHONPATH=src python3 -m pytest tests/test_discovered_issue_normalization.py -q`.

## Task 5: Add derived status evaluator

**Objective:** Compute feature, milestone, and mission status from underlying records.

**Files:**
- Create: `src/agent_orchestrator/core/mission/status.py`
- Test: `tests/test_mission_status_derivation.py`

**Steps:**
1. Implement `derive_feature_status(feature, assertions, discovered_issues, strict_unknown=False)`.
2. Implement `derive_milestone_status(milestone, features, assertions, discovered_issues, strict_unknown=False)`.
3. Implement `derive_mission_status(mission, milestones, assertions, discovered_issues, merge_policy=None)`.
4. Treat unresolved blocking discovered issues as `needs_repair` or `blocked` depending on status and repairability.
5. Require all required assertions to pass or be waived before `passed`.
6. Test pass, needs repair, blocked, waived, deferred, duplicate, and strict unknown cases.
7. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_status_derivation.py -q`.

## Task 6: Render mission and discovered issue summaries

**Objective:** Give operators readable status without opening raw JSON.

**Files:**
- Create: `src/agent_orchestrator/core/mission/report.py`
- Test: `tests/test_mission_state_reports.py`

**Steps:**
1. Render `status.md` with mission goal, current milestone, feature statuses, blocking issues, validator/behavior evidence, and next recommended action.
2. Render `discovered-issues.md` with blocking first, then accepted, new, deferred, waived, duplicate, and resolved groups.
3. Include ids, statuses, severity, source refs, evidence paths, linked assertions, and repair task ids.
4. Ensure summaries are regenerated from indexes, not maintained manually.
5. Test markdown sections and ordering.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_state_reports.py -q`.

## Task 7: Wire docs and fixture smoke

**Objective:** Prove the state substrate matches the specs and is ready for planner/runner integration.

**Files:**
- Create: `tests/fixtures/mission_state/export_csv_v1/` or generate fixture in tests
- Modify: `specs/mission-state-system.md` if implementation decisions differ
- Modify: `specs/discovered-issue-system.md` if implementation decisions differ

**Steps:**
1. Add a fixture mission with one milestone, two feature tasks, three assertions, and two discovered issues.
2. Load it through `MissionStateStore`.
3. Derive statuses.
4. Render `status.md` and `discovered-issues.md`.
5. Assert no source evidence/path/id is lost.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_state_reports.py tests/test_mission_status_derivation.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: mission state records can be created, loaded, updated, rendered, and status-derived without running any worker or planner. Future planner and runner plans can depend on this substrate instead of inventing persistence ad hoc.

## Implementation status notes

- Added lifecycle/mission item/discovered issue dataclasses in `src/agent_orchestrator/core/models.py` with JSON round-trips.
- Added discovered issue lifecycle transitions and normalization helpers in `src/agent_orchestrator/core/issues/discovered.py`.
- Added JSON-backed `MissionStateStore` in `src/agent_orchestrator/core/mission/state.py` with atomic writes, schema checks, duplicate-id validation, and timeline/event append support.
- Added derived status helpers in `src/agent_orchestrator/core/mission/status.py`.
- Added regenerated markdown renderers in `src/agent_orchestrator/core/mission/report.py`.
- Added focused tests for models, discovered issue lifecycle/normalization, store behavior, status derivation, and markdown reports.
- Updated mission-state and discovered-issue specs to match implemented behavior.
- Review fixes added safe mission id validation, fail-fast enum/boolean parsing for mission-state JSON, feature-only milestone pass semantics, no-contract feature `planned` semantics, explicit current milestone reporting, severity-priority sorting, non-object JSON rejection, and issue lifecycle docs.

## Implementation proof

- Targeted mission-state suite: `PYTHONPATH=src python3 -m pytest tests/test_mission_state_models.py tests/test_discovered_issue_model.py tests/test_mission_state_store.py tests/test_discovered_issue_normalization.py tests/test_mission_status_derivation.py tests/test_mission_state_reports.py -q` → `35 passed`.
- Full suite: `PYTHONPATH=src python3 -m pytest -q` → `159 passed`.
- Compile check: `PYTHONPATH=src python3 -m compileall src tests` → success.
- Markdown local links: ok.
