# Tracker Mirror Domain Model Worker Handoff

This handoff prepares worker agents to implement the active tracker mirror domain model plan. The work should stay local/dry-run only: no live Linear or GitHub mutation in this slice.

## Shared context

Read these first:

- `CONTEXT.md`
- `docs/adr/0001-tracker-mirror-representation.md`
- `docs/exec-plans/active/2026-05-21-tracker-mirror-domain-model.md`
- `specs/tracker-integration-system.md`
- `specs/mission-system.md`

Preserve these decisions:

- Local `_missions/<mission_id>/` artifacts are canonical.
- Linear mirror shape: Mission -> Linear Project; milestones -> execution Project Milestones; assertions -> `Assertions` Project Milestone; feature/assertion/discovered-issue records -> AO-typed Linear issues; feature/assertion mappings -> related-issue validation links.
- GitHub mirror shape: Mission Issue -> Milestone sub-issues -> Feature Task sub-issues; assertions are separate linked issues.
- Every mirrored item needs AO identity for recovery and idempotency.
- Assertions are first-class mirror items, not body-only checklist text.
- No tracker status or external done state can satisfy proof gates.

## Worker 1: Mirror model vocabulary

**Ownership:**

- `src/agent_orchestrator/core/models.py`
- `src/agent_orchestrator/core/mission/models.py`
- `tests/test_mission_tracker_mirror_models.py`

**Objective:** Expand `MissionTrackerMirror` or adjacent model types so local records can represent AO item types, AO identity, relationship refs, mirror health, and tracker comment cursor fields while preserving backward-compatible JSON loading.

**Expected shape:**

- AO item type supports `mission`, `milestone`, `feature_task`, `validation_assertion`, and `discovered_issue`.
- Mirror records can express local item id, desired parent refs, related refs, external id/url, AO identity block payload, per-item mirror health/status, and optional tracker comment cursor.
- Old saved records with only the current fields still load successfully.

**Proof commands:**

```bash
PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_mirror_models.py -q
PYTHONPATH=src python3 -m compileall -q src tests
```

## Worker 2: Assertion and validation-link mirror planning

**Ownership:**

- `src/agent_orchestrator/issue_sources/mission_mirror.py`
- `tests/test_publish_mission_trackers_cli.py`

**Objective:** Update dry-run mirror planning so validation assertions become first-class mirror records and feature tasks link to assertion records by validation assertion id.

**Expected shape:**

- `publish-mission-trackers --dry-run` includes one mirror record per validation assertion.
- Feature task mirrors include related assertion refs.
- Unlinked assertions are still emitted and visible.
- The existing mission/milestone/feature records continue to appear in deterministic order.

**Proof commands:**

```bash
PYTHONPATH=src python3 -m pytest tests/test_publish_mission_trackers_cli.py tests/test_mission_tracker_mirror_models.py -q
PYTHONPATH=src python3 -m compileall -q src tests
```

## Worker 3: Target-specific dry-run shape

**Ownership:**

- `src/agent_orchestrator/issue_sources/mission_mirror.py`
- `tests/test_publish_mission_trackers_cli.py`

**Objective:** Make dry-run output describe Linear and GitHub native structures without live network mutation.

**Expected shape:**

- Linear target records describe desired Project, execution Project Milestones, `Assertions` bucket, AO Type label metadata, and related-issue validation links.
- GitHub target records describe desired Mission Issue, Milestone sub-issues, Feature Task sub-issues, separate assertion issues, AO issue type/label metadata, and assertion links.
- `noop` and `local` targets remain deterministic and network-free.

**Coordination note:** This worker depends on Worker 1 model fields and may conflict with Worker 2 in `mission_mirror.py`. If run in parallel, assign Worker 2 to generic assertion records first and Worker 3 to target metadata tests after Worker 2 lands.

**Proof commands:**

```bash
PYTHONPATH=src python3 -m pytest tests/test_publish_mission_trackers_cli.py -q
PYTHONPATH=src python3 -m compileall -q src tests
```

## Worker 4: Mission status mirror health

**Ownership:**

- `src/agent_orchestrator/core/mission/report.py`
- `src/agent_orchestrator/core/mission/status.py`
- `tests/test_mission_tracker_mirror_models.py`

**Objective:** Render mirror health separately from mission validity.

**Expected shape:**

- Status output summarizes planned, pending, published, failed, and skipped mirror items per target.
- Required target failures are visually distinct from optional target failures.
- Missing external identity or relationship failures are shown as mirror health problems, not mission proof failures.

**Proof commands:**

```bash
PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_mirror_models.py -q
PYTHONPATH=src python3 -m compileall -q src tests
```

## Suggested sequencing

1. Worker 1 first: model vocabulary.
2. Worker 2 second: assertion records and generic validation links.
3. Worker 3 third: Linear/GitHub target-specific dry-run metadata.
4. Worker 4 can run after Worker 1 and should integrate the fields Workers 2 and 3 introduce.

## Completion bar

Before closing this active slice, run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_mission_tracker_mirror_models.py tests/test_publish_mission_trackers_cli.py -q
PYTHONPATH=src python3 -m compileall -q src tests
git diff --check
```

Update `docs/exec-plans/active/2026-05-21-tracker-mirror-domain-model.md` with status/proof notes, then move it to `docs/exec-plans/archive/` when complete.
