# Live Tracker Publication and Enforcement Execution Plan

**Status:** Backlog. Depends on the tracker mirror domain model plan; enforcement depends on tracker inbox/reconciliation for drift reporting.

**Goal:** Turn the local mirror plan into idempotent Linear/GitHub mutations, enforce proof-gated tracker status, and publish PR/evidence traceability without letting trackers become canonical.

**Architecture:** Tracker adapters mutate external systems from local mirror records by AO identity. Publication is per-item and retryable. Tracker statuses map into execution signal categories; local proof gates drive completion. Unsupported tracker done/archive/delete is restored to the last locally accepted state.

**Related docs:** [`CONTEXT.md`](../../../CONTEXT.md), [`docs/adr/0001-tracker-mirror-representation.md`](../../adr/0001-tracker-mirror-representation.md), [`specs/tracker-integration-system.md`](../../../specs/tracker-integration-system.md), [`docs/issue-lifecycle.md`](../../issue-lifecycle.md).

---

## Current baseline

- GitHub single-issue fetch/comment/close exists via `gh`.
- Linear issue fetch/comment/update-state exists for tactical `run-linear`.
- Mission tracker publication currently supports dry-run and pending local mirror records.
- No live mission mirror publisher creates Linear Projects, GitHub issue trees, assertion issues, validation links, or idempotent updates.

## Target behavior

- `publish-mission-trackers` can publish/update configured Linear and GitHub mission mirrors.
- Publication is idempotent by AO identity block and local mirror records.
- Required mission control tracker failures block tracker-driven execution; optional failures degrade mirror health.
- Tracker statuses map into execution signal categories.
- Tracker-side done/delete/archive without local proof is reverted/restored.
- PR descriptions and evidence comments link to mission, feature tasks, and validation assertions.

## Non-goals

- No full polling daemon unless a minimal manual sync command needs it.
- No automatic merge or PR creation policy changes beyond traceability links.
- No token storage in repo config.
- No broad GitHub Projects v2 implementation unless required for issue type fallback.

## Task 1: Define tracker publisher protocol

**Objective:** Separate mirror planning from external mutation.

**Files:**
- Create: `src/agent_orchestrator/issue_sources/mission_publishers.py`
- Test: `tests/test_mission_tracker_publishers.py`

**Steps:**
1. Define a `MissionTrackerPublisher` protocol with `publish_mission_mirror`, `fetch_comments`, `restore_status`, and optional relationship methods.
2. Define mutation result models with external ids, URLs, status, errors, and retry hints.
3. Ensure missing credentials fail before mutation.
4. Test fake publisher behavior and result serialization.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_publishers.py -q`.

## Task 2: Implement Linear mission publisher

**Objective:** Create/update the Linear Project mirror shape.

**Files:**
- Modify: `src/agent_orchestrator/issue_sources/linear.py`
- Modify: `src/agent_orchestrator/issue_sources/mission_publishers.py`
- Test: `tests/test_linear_mission_publisher.py`

**Steps:**
1. Add GraphQL operations for project create/update, project milestone create/update, issue create/update, label lookup/create, and issue relation create/update.
2. Use AO identity to find existing items before creating.
3. Publish execution milestones and the `Assertions` bucket.
4. Publish feature-task, validation-assertion, and accepted blocking discovered issue issues with AO type labels.
5. Publish related-issue validation links for task/assertion mappings.
6. Use fakes/fixtures for tests; do not hit live Linear in unit tests.
7. Run: `PYTHONPATH=src python3 -m pytest tests/test_linear_mission_publisher.py -q`.

## Task 3: Implement GitHub mission publisher

**Objective:** Create/update the GitHub issue tree and assertion links.

**Files:**
- Modify: `src/agent_orchestrator/issue_sources/github.py`
- Modify: `src/agent_orchestrator/issue_sources/mission_publishers.py`
- Test: `tests/test_github_mission_publisher.py`

**Steps:**
1. Add issue create/update and label/type resolution through `gh` or a narrow GitHub API wrapper.
2. Publish mission issue, milestone sub-issues, feature-task sub-issues, and separate validation assertion issues.
3. Use native issue types when available; fall back to `ao:type/...` labels.
4. Link assertions from feature task issues using the best available native issue link or explicit issue references.
5. Preserve idempotency through AO identity lookup.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_github_mission_publisher.py -q`.

## Task 4: Wire CLI publication modes

**Objective:** Let operators dry-run, record, and publish mission mirrors safely.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/issue_sources/mission_mirror.py`
- Test: `tests/test_publish_mission_trackers_cli.py`

**Steps:**
1. Preserve `--dry-run` and `--write-records`.
2. Add explicit live mutation flag such as `--publish`.
3. Add required/optional target configuration.
4. Persist per-item mirror health and external ids/URLs after publication.
5. Return nonzero when required mirror publication fails.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_publish_mission_trackers_cli.py -q`.

## Task 5: Enforce tracker status and deletion drift

**Objective:** Keep local proof gates authoritative after external tracker changes.

**Files:**
- Create/modify: `src/agent_orchestrator/issue_sources/reconciliation.py`
- Modify: `src/agent_orchestrator/core/proof_gates.py`
- Test: `tests/test_tracker_status_enforcement.py`

**Steps:**
1. Map raw Linear/GitHub statuses or labels to execution signal categories.
2. Treat tracker-side done without local evidence as invalid drift.
3. Restore invalid done status to the prior tracker status.
4. Restore or recreate active mirrored items that were deleted or archived externally when the adapter supports it.
5. Store drift events in the tracker inbox and discovered issue ledger when appropriate.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_tracker_status_enforcement.py -q`.

## Task 6: Add PR traceability publishing

**Objective:** Connect code review to exact AO work and assertions.

**Files:**
- Modify: `src/agent_orchestrator/publishers/markdown.py`
- Modify: `src/agent_orchestrator/merge/queue.py`
- Test: `tests/test_pr_traceability.py`

**Steps:**
1. Render mission, feature task, and validation assertion links in PR descriptions or PR evidence payloads.
2. Include evidence links/comments on related feature task and assertion tracker items.
3. Support one PR satisfying multiple feature tasks/assertions.
4. Keep merge completion local-first, then update tracker statuses through proof gates.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_pr_traceability.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_publishers.py tests/test_linear_mission_publisher.py tests/test_github_mission_publisher.py tests/test_publish_mission_trackers_cli.py tests/test_tracker_status_enforcement.py tests/test_pr_traceability.py -q
PYTHONPATH=src python3 -m compileall -q src tests
```

Expected: live publication is explicit, idempotent, proof-gated, and recoverable from unsupported tracker-side completion/deletion.
