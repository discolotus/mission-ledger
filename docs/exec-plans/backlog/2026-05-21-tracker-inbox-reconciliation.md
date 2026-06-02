# Tracker Inbox and Reconciliation Execution Plan

**Status:** Backlog. Depends on the tracker mirror domain model plan.

**Goal:** Capture tracker comments and drift as durable local mission inputs before any tracker-originated change mutates mission state.

**Architecture:** Add a mission-local tracker inbox with raw comment records, inferred targets, interpretation status, and optional proposed local diffs. Reconciliation is host-owned: comments and direct body/status drift become inbox items, then accepted inbox items update feature task revisions, assertion revisions, discovered issues, or planning requests.

**Related docs:** [`CONTEXT.md`](../../../CONTEXT.md), [`docs/adr/0001-tracker-mirror-representation.md`](../../adr/0001-tracker-mirror-representation.md), [`specs/tracker-integration-system.md`](../../../specs/tracker-integration-system.md), [`docs/issue-lifecycle.md`](../../issue-lifecycle.md).

---

## Current baseline

- Mission state persists discovered issues, feature tasks, milestones, and status artifacts.
- No tracker inbox model exists.
- No comment cursor exists on mirror records.
- Tracker imports can become draft mission discussions, but ongoing tracker comments do not reconcile into missions.

## Target behavior

- Each mission can persist `tracker-inbox.json`, `tracker-inbox.md`, and per-item inbox packets.
- Reconciliation imports only new human comments after each mirror item's comment cursor.
- AO-authored evidence/status comments are ignored as edit requests.
- Accepted comments can create tracker-originated discovered issues, content edits, planning requests, closure requests, or both discovered issues and edits.
- Accepted semantic edits create feature task or assertion revisions and trigger required revalidation/repair behavior.

## Non-goals

- No autonomous LLM interpretation in the first slice unless behind a deterministic fake interface.
- No live webhooks or daemon.
- No external tracker mutation except optional dry-run/fake cursor updates.

## Task 1: Add tracker inbox models

**Objective:** Persist tracker comments and interpreted reconciliation records.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/mission/models.py`
- Test: `tests/test_tracker_inbox_models.py`

**Steps:**
1. Add `TrackerInboxItem` with source, external item id/url, AO target identity, comment metadata, raw body, interpretation, status, proposed diff refs, and timestamps.
2. Add statuses: `new`, `interpreted`, `accepted`, `rejected`, `needs_clarification`, `applied`.
3. Add request types: content edit, discovered issue, planning request, closure request, status drift, relationship drift, unknown.
4. Test JSON round-trips and validation defaults.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_inbox_models.py -q`.

## Task 2: Persist tracker inbox artifacts

**Objective:** Add mission store support and human-readable inbox rendering.

**Files:**
- Modify: `src/agent_orchestrator/core/mission/state.py`
- Modify: `src/agent_orchestrator/core/mission/report.py`
- Test: `tests/test_mission_state_store.py`
- Test: `tests/test_tracker_inbox_models.py`

**Steps:**
1. Add `save_tracker_inbox` and `load_tracker_inbox` to `MissionStateStore`.
2. Write compact `tracker-inbox.json`.
3. Render `tracker-inbox.md` and per-item markdown packets under `tracker-inbox/`.
4. Include inbox counts in mission status.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_state_store.py tests/test_tracker_inbox_models.py -q`.

## Task 3: Add deterministic reconciliation import

**Objective:** Convert fetched comments/drift into inbox records without applying them.

**Files:**
- Create: `src/agent_orchestrator/issue_sources/reconciliation.py`
- Test: `tests/test_tracker_reconciliation.py`

**Steps:**
1. Define a tracker comment input DTO that fake Linear/GitHub adapters can supply.
2. Filter comments by per-item cursor and AO author identity.
3. Resolve AO target from mirror external id and AO identity block when available.
4. Create inbox records with raw comment body and conservative `unknown` or inferred request type.
5. Update the cursor only after inbox records are durably written.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_reconciliation.py -q`.

## Task 4: Apply accepted content edits safely

**Objective:** Support host-approved mission changes from inbox records.

**Files:**
- Create/modify: `src/agent_orchestrator/core/mission/reconciliation.py`
- Test: `tests/test_tracker_reconciliation.py`
- Test: `tests/test_mission_state_transitions.py`

**Steps:**
1. Add functions that accept inbox items and produce local updates for feature task text, assertion text, or discovered issue creation.
2. Create assertion revisions when proven assertions change.
3. Create feature task revisions when semantic completed-task scope changes.
4. Trigger revalidation/repair status changes when accepted edits affect required evidence.
5. Keep structural comments as planning requests, not direct structure mutation.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_reconciliation.py tests/test_mission_state_transitions.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_tracker_inbox_models.py tests/test_tracker_reconciliation.py tests/test_mission_state_store.py -q
PYTHONPATH=src python3 -m compileall -q src tests
```

Expected: tracker comments and drift become durable local inputs first, and accepted inputs mutate mission artifacts only through explicit reconciliation paths.
