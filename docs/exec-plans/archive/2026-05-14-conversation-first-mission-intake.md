# Conversation-First Mission Intake Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Status:** Completed in PR #34, PR #35, and this tracker-import reconciliation PR. Archived after Task 5 added explicit GitHub/Linear tracker-import-to-discussion-draft adapters, `plan-mission --github-issue owner/repo#number`, `plan-mission --linear-issue IDENTIFIER`, and `needs_clarification` draft behavior for thin tracker imports. Local mission artifacts remain canonical and imported tracker issues do not auto-run workers.

**Goal:** Make human/orchestrator goal discussion the primary mission entrypoint, then mirror approved milestone/feature-task/validation-contract structure to trackers when configured.

**Architecture:** Add a mission intake packet and approval flow ahead of planner execution. Keep local `_missions/<mission_id>/` artifacts canonical. Add tracker mirror commands/services after approval, while retaining explicit tracker import for tactical and future compatibility paths.

**Tech Stack:** Existing `core/mission/` artifact/state package, CLI, tracker lifecycle adapters, pytest, markdown evidence/status files.

**Related debt:** [TD-016](../../TECHNICAL_DEBT.md#td-016--mission-intake-direction-is-inverted-toward-tracker-ingestion), [TD-001](../../TECHNICAL_DEBT.md#td-001--no-mission-level-planner-or-orchestrator), [TD-012](../../TECHNICAL_DEBT.md#td-012--linear-support-is-skeletal).
**Related specs:** [`specs/mission-intake-system.md`](../../../specs/mission-intake-system.md), [`specs/planning-system.md`](../../../specs/planning-system.md), [`specs/tracker-integration-system.md`](../../../specs/tracker-integration-system.md), [`specs/operator-control-system.md`](../../../specs/operator-control-system.md).

---

## Current baseline

- `plan-mission --goal-file` can create deterministic draft mission artifacts.
- Tracker paths can run tactical single issues and publish proof-gated evidence.
- Mission-control status surfaces exist, but no first-class discussion packet or mission-to-tracker mirror path exists.

## Target behavior

- A mission starts from a compact discussion/goal packet produced by chat/TUI/CLI mission control.
- Planner turns that packet into milestones, feature tasks, and validation assertions.
- Human approval gates execution and optional tracker publication.
- GitHub/Linear issues mirror approved local mission records; they do not become canonical unless an explicit import/reconciliation path says so.

## Task 1: Add mission discussion packet model

**Objective:** Persist human/orchestrator goal discussion as structured mission input.

**Files:**
- Modify: `src/agent_orchestrator/core/mission/models.py`
- Modify: `src/agent_orchestrator/core/mission/artifacts.py`
- Test: `tests/test_mission_intake.py`

**Steps:**
1. Add `MissionDiscussionPacket` with goal, context summary, constraints, non-goals, acceptance criteria candidates, open questions, assumptions, publication intent, and provenance.
2. Serialize it as `_missions/<mission_id>/discussion.json` and `discussion.md`.
3. Test round-trip serialization and markdown rendering.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_intake.py -q`.

## Task 2: Add conversation-authored planning input

**Objective:** Let `plan-mission` consume a discussion packet as the first-class input.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/core/mission/artifacts.py`
- Test: `tests/test_plan_mission_cli.py`

**Steps:**
1. Add `plan-mission --discussion-file <path>` while preserving `--goal-file`.
2. Mark tracker/goal-file sources with provenance so later status can distinguish discussion, import, and tactical inputs.
3. Ensure ambiguous packets can create `needs_clarification` drafts without worker execution.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_plan_mission_cli.py -q`.

## Task 3: Add tracker mirror planning records

**Objective:** Represent external publication intent before mutating trackers.

**Files:**
- Modify: `src/agent_orchestrator/core/mission/models.py`
- Modify: `src/agent_orchestrator/core/mission/status.py`
- Test: `tests/test_mission_tracker_mirror_models.py`

**Steps:**
1. Add mirror target records for GitHub/Linear/local/noop.
2. Store desired parent/milestone/feature publication mode.
3. Render pending/success/failed mirror status in mission summaries.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_mirror_models.py -q`.

## Task 4: Add `publish-mission-trackers` dry-run command

**Objective:** Show what tracker issues would be created/updated from approved mission records.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Create/modify: `src/agent_orchestrator/issue_sources/mission_mirror.py`
- Test: `tests/test_publish_mission_trackers_cli.py`

**Steps:**
1. Load approved mission artifacts.
2. Build parent/milestone/feature issue payloads from local records.
3. Include validation assertion ids in bodies.
4. Default to `--dry-run`; require explicit target mutation flags for real publication.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_publish_mission_trackers_cli.py -q`.

## Task 5: Reconcile imported tracker issues as drafts

**Objective:** Preserve future tracker-originated missions without making them default.

**Files:**
- Modify: `src/agent_orchestrator/issue_sources/github.py`
- Modify: `src/agent_orchestrator/issue_sources/linear.py`
- Test: `tests/test_tracker_import_to_mission_draft.py`

**Steps:**
1. Convert imported tracker content into a discussion packet with provenance `github_import` or `linear_import`.
2. If mission-level context is thin, set draft state `needs_clarification`.
3. Test that imports do not auto-run workers without approval.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_import_to_mission_draft.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest -q
PYTHONPATH=src python3 -m compileall src tests
```

Expected: conversation-authored mission intake is the default documented path, local mission artifacts remain canonical, and tracker publication is an explicit mirror step.
