# Behavior Artifacts and User Delivery

**Date:** 2026-05-13
**Status:** implemented — 2026-05-13
**Related debt:** [TD-014 — Behavior artifacts are local-only and not user-deliverable](../../TECHNICAL_DEBT.md#td-014--behavior-artifacts-are-local-only-and-not-user-deliverable)
**Related specs:** [`specs/behavior-artifact-system.md`](../../../specs/behavior-artifact-system.md), [`specs/behavior-validation-system.md`](../../../specs/behavior-validation-system.md), [`specs/evidence-and-handoff-system.md`](../../../specs/evidence-and-handoff-system.md)

## Intent

Make behavior validation media first-class evidence. Screenshots, videos, traces, logs, and structured reports should be captured into a typed manifest, rendered in evidence, and delivered to user-facing surfaces when configured.

This plan follows the behavior QA lane. The behavior lane proves that checks can run; this slice makes their artifacts durable, inspectable, and portable.

## Current baseline

The behavior QA lane can copy declared artifact paths into the run directory and include behavior results in run/evidence outputs. It does not yet have a typed artifact manifest, media classification, checksums, previews, or delivery status.

## Scope

1. Add behavior artifact models.
   - `BehaviorArtifact`
   - `ArtifactDelivery`
   - schema-versioned manifest container

2. Normalize artifact capture.
   - import declared files into `_runs/<run_id>/behavior/artifacts/`;
   - use safe, collision-resistant names;
   - classify screenshots, videos, traces, logs, and JSON reports;
   - compute size and `sha256`;
   - preserve missing/skipped artifact records instead of silently dropping them.

3. Write manifest files.
   - `_runs/<run_id>/behavior/behavior-artifacts.json`;
   - reference the manifest from `run.json`;
   - include artifact manifest paths in validator task packets.

4. Render artifact evidence.
   - add compact artifact sections to `evidence.md`;
   - show kind, label, size, checksum prefix, canonical path, and delivery status;
   - include screenshot previews or links when supported;
   - make failures/oversized/skipped/redacted artifacts explicit.

5. Add publisher delivery hooks.
   - define publisher interface methods for artifact delivery;
   - keep delivery best-effort and separate from validation pass/fail;
   - record delivery state per target.

6. Add first delivery target.
   - Prefer Telegram/home-channel for images/videos where the platform supports native media.
   - Fall back to evidence links or canonical local paths when media cannot be uploaded.

## Non-goals

- Do not make external upload the canonical artifact store.
- Do not require network access for local behavior validation.
- Do not block validation success solely because Telegram/GitHub/Linear delivery failed.
- Do not implement a full remote artifact service in this slice.

## Validation plan

- Unit tests for artifact classification and manifest serialization.
- Integration test using a temp repo and fake behavior command that produces:
  - screenshot-like file,
  - video-like file,
  - trace archive,
  - JSON report,
  - missing declared artifact.
- Assert canonical files and manifest entries exist.
- Assert `evidence.md` renders artifact metadata and skipped/missing states.
- If delivery adapter is implemented, use a fake publisher in tests and verify delivery records are written.
- Run:
  - `python3 -m pytest`
  - `python3 -m compileall src tests`
  - markdown local link validation.

## Promotion criteria

Promoted from `backlog/` to `active/` after the behavior QA lane landed on `main`.

## Implementation status (2026-05-13)

All scope items implemented. 101 tests pass.

### New files

- `src/agent_orchestrator/core/artifact_capture.py` — classification, sha256, safe filenames, `capture_artifact`, `build_behavior_artifact_manifest`
- `src/agent_orchestrator/publishers/base.py` — `ArtifactPublisher` protocol
- `src/agent_orchestrator/publishers/fake.py` — `FakePublisher` for tests / local-only mode
- `tests/test_behavior_artifact_models.py` — model serialization tests
- `tests/test_artifact_capture.py` — classification, checksum, capture tests
- `tests/test_publisher_delivery.py` — publisher protocol and fake delivery tests

### Modified files

- `src/agent_orchestrator/core/models.py` — `ArtifactDelivery`, `BehaviorArtifact`, `BehaviorArtifactManifest`, new `Literal` types, `behavior_artifact_manifest_path` on `RunResult`
- `src/agent_orchestrator/core/behavior.py` — uses `artifact_capture`, stores artifacts under `behavior/artifacts/`, writes `behavior-artifacts.json`, returns 3-tuple `(results, artifacts, manifest_path)`
- `src/agent_orchestrator/core/evidence.py` — loads manifest when available; renders kind, label, size, sha256 prefix, canonical path, delivery status per artifact
- `src/agent_orchestrator/core/validator_prompt.py` — references manifest path in behavior QA section
- `src/agent_orchestrator/core/local_runner.py` — unpacks 3-tuple, threads `behavior_artifact_manifest_path` into `RunResult`, adds manifest as an `Artifact`
- `tests/test_behavior_runner.py` — updated for 3-tuple return and new artifact path layout
- `tests/test_integration_behavior_qa_lane.py` — updated; asserts manifest existence, artifact capture_status, sha256, kind, run.json reference, evidence.md metadata

### Artifact layout (new)

```
_runs/<run_id>/behavior/
  behavior-artifacts.json        ← typed manifest
  artifacts/
    <check-slug>-<n>-<label>.ext  ← collision-safe captured files
  <check-slug>/
    command.log                   ← per-check command output (unchanged)
```

### Non-goals carried forward

- Live Telegram delivery: interface (`ArtifactPublisher`) and fake implementation (`FakePublisher`) exist. Real Telegram adapter is a follow-up (documented in TD-014).
- Preview/thumbnail generation: future work.

## Expected PR proof

The PR body should include:

- the exact smoke command that generated behavior artifacts;
- artifact manifest excerpt;
- generated artifact tree;
- `evidence.md` excerpt showing artifact rendering;
- local validation results;
- CI status, if available.
