# Tracker Mirror Domain Model Execution Plan

**Status:** Completed on 2026-05-21. Implemented locally/dry-run only; no live tracker mutation.

**Goal:** Upgrade local mission mirror planning records so Agent Orchestrator can represent the agreed Linear/GitHub mission shapes before any live tracker mutation.

**Architecture:** Keep `_missions/<mission_id>/` as canonical. Extend mission/tracker models to represent AO types, assertion issues, discovered issue mirrors, AO identity metadata, validation links, mirror health, and tracker-specific desired relationships. The first slice should be dry-run/local-record only.

**Related docs:** [`CONTEXT.md`](../../../CONTEXT.md), [`docs/adr/0001-tracker-mirror-representation.md`](../../adr/0001-tracker-mirror-representation.md), [`specs/tracker-integration-system.md`](../../../specs/tracker-integration-system.md), [`specs/mission-system.md`](../../../specs/mission-system.md).

## Completion notes

- Expanded `MissionTrackerMirror` with AO item types for validation assertions and discovered issues, local identity, desired parent/child refs, related refs, AO identity payload, mirror health, relationship failures, comment cursor, required flag, and target metadata.
- Updated dry-run mirror planning to emit first-class validation assertion records, preserve unlinked assertions, link feature tasks to assertion records, include accepted blocking discovered issues, and describe Linear/GitHub desired structures.
- Added Linear `Assertions` bucket planning and GitHub issue/sub-issue/link metadata without network mutation.
- Rendered per-target mirror status and health counts in mission status output, with required/optional failures separate from mission proof state.
- Proof: `PYTHONPATH=src uv run pytest tests/test_mission_tracker_mirror_models.py tests/test_publish_mission_trackers_cli.py -q` passed with 7 tests.
- Proof: `PYTHONPATH=src uv run python -m compileall -q src tests` passed.
- Proof: `uv run pytest -q` passed with 435 tests.
- Proof: `git diff --check` passed.

---

## Current baseline

- `MissionTrackerMirror` stores target, item type, title/body, status, external id, and URL.
- `build_mission_tracker_mirrors` emits mission, milestone, and feature-task records.
- Validation assertions are rendered into bodies, not represented as first-class mirror items.
- No model exists for AO type, validation links, assertion bucket, GitHub issue tree, mirror health, comment cursors, or idempotency identity.

## Target behavior

- Dry-run publication emits a complete mirror plan for:
  - Linear Project, execution Project Milestones, `Assertions` Project Milestone, feature-task issues, validation-assertion issues, validation links, and accepted blocking discovered issue issues.
  - GitHub mission issue, milestone sub-issues, feature-task sub-issues, separate validation-assertion issues, and validation links/references.
- Every mirror item has stable AO identity metadata.
- Assertions are first-class mirror records even when unlinked.
- Mirror health is represented per item and rendered in mission status.

## Non-goals

- No live Linear/GitHub mutation.
- No tracker comment polling.
- No status enforcement against real trackers.
- No full scheduler integration.

## Task 1: Expand mirror model vocabulary

**Objective:** Represent AO item types and relationships in local models.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/mission/models.py`
- Test: `tests/test_mission_tracker_mirror_models.py`

**Steps:**
1. Add AO item types: mission, milestone, feature task, validation assertion, discovered issue.
2. Add mirror fields for local identity, external identity, desired parent/child refs, related item refs, AO identity block payload, mirror health/status, and optional tracker comment cursor.
3. Keep backward-compatible `MissionTrackerMirror.from_json` defaults for existing saved records.
4. Test round-tripping new fields and old minimal records.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_mirror_models.py -q`.

## Task 2: Build assertion and validation-link mirror records

**Objective:** Publish validation assertions as first-class planned tracker items.

**Files:**
- Modify: `src/agent_orchestrator/issue_sources/mission_mirror.py`
- Test: `tests/test_publish_mission_trackers_cli.py`

**Steps:**
1. Emit validation assertion mirror records for every local assertion.
2. Link feature-task mirror records to related assertion mirror records by validation assertion ids.
3. Keep unlinked assertions visible and mark them as required blockers when applicable.
4. Update dry-run output assertions to verify assertion records and relationships.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_publish_mission_trackers_cli.py -q`.

## Task 3: Add tracker-specific dry-run shapes

**Objective:** Make dry-run output describe Linear and GitHub structure precisely.

**Files:**
- Modify: `src/agent_orchestrator/issue_sources/mission_mirror.py`
- Test: `tests/test_publish_mission_trackers_cli.py`

**Steps:**
1. For `linear:*`, emit desired Linear Project, execution Project Milestones, `Assertions` bucket, AO type labels, and related-issue validation links.
2. For `github:*`, emit desired mission issue, milestone sub-issues, feature-task sub-issues, separate assertion issues, AO issue type/label metadata, and linked assertion refs.
3. Keep `noop` and `local` targets useful for deterministic tests.
4. Test both target shapes without network access.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_publish_mission_trackers_cli.py tests/test_mission_tracker_mirror_models.py -q`.

## Task 4: Render mirror health in mission status

**Objective:** Show degraded mirror health without confusing it with mission validity.

**Files:**
- Modify: `src/agent_orchestrator/core/mission/report.py`
- Modify: `src/agent_orchestrator/core/mission/status.py`
- Test: `tests/test_mission_tracker_mirror_models.py`

**Steps:**
1. Render per-target counts for planned, pending, published, failed, skipped.
2. Highlight required target failures separately from optional target failures.
3. Include missing external identity and relationship failures in status output.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_mirror_models.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_mirror_models.py tests/test_publish_mission_trackers_cli.py -q
PYTHONPATH=src python3 -m compileall -q src tests
```

Expected: dry-run mirror plans expose the new AO type and relationship model without mutating external trackers.
