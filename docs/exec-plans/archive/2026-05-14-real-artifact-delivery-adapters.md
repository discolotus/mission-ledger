# Real Artifact Delivery Adapters Implementation Plan

## Archive status

Completed on main as the configurable artifact-delivery adapter boundary. Remaining production transport, hosted URL, preview, and retention gaps are tracked in `docs/TECHNICAL_DEBT.md` under TD-014.


> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Status:** Archived — completed on main.
**Date:** 2026-05-14

## Active status

Promoted as a stacked slice on PR #31. This slice adds configurable artifact delivery targets, a delivery orchestrator, a Telegram adapter boundary with fake-transport tests, run-local delivery wiring, and retry/status CLI surfaces while preserving local artifacts as canonical evidence.

**Implementation status notes**

- Added `artifact_delivery.targets` config and `--deliver-artifacts` CLI override support.
- Added delivery orchestration with preflight checks for missing, redacted, oversized, unsupported, and unsafe-path artifacts.
- Added a Telegram delivery adapter boundary that requires an injected transport and never sends during local tests by default.
- Wired optional/required delivery records into local runner results, manifests, `show-artifacts`, and `deliver-artifacts` retry output.

**Implementation proof**

- Targeted delivery suite: `PYTHONPATH=src python3 -m pytest tests/test_artifact_delivery_config.py tests/test_artifact_delivery_orchestrator.py tests/test_telegram_artifact_publisher.py tests/test_run_status_cli.py -q` → `15 passed` locally.
- Full suite: `PYTHONPATH=src python3 -m pytest -q` → `269 passed` locally.
- Compile check: `PYTHONPATH=src python3 -m compileall src tests` → passed locally.
- Markdown local links and diff hygiene are verified before PR push.

**Goal:** Add real, configurable delivery adapters for behavior artifacts so screenshots, videos, traces, and reports can be sent or linked to user-facing surfaces while preserving local artifacts as canonical evidence.

**Architecture:** Keep capture and validation independent from delivery. Use the existing `ArtifactPublisher`/fake publisher boundary. Add target-specific adapters that update `ArtifactDelivery` records and never change run pass/fail unless the target is configured as required.

**Tech Stack:** Existing behavior artifact manifest, publisher protocols, optional Hermes messaging integration behind an adapter boundary, pytest fake transports.

**Related debt:** [TD-014](../../TECHNICAL_DEBT.md#td-014--behavior-artifacts-are-local-only-and-not-user-deliverable), [TD-008](../../TECHNICAL_DEBT.md#td-008--no-behavioral--computer-use-qa-lane).
**Related specs:** [`specs/behavior-artifact-system.md`](../../../specs/behavior-artifact-system.md), [`specs/tracker-integration-system.md`](../../../specs/tracker-integration-system.md).

---

## Current baseline

- Behavior artifact manifest and fake publisher exist.
- Evidence renders artifact metadata.
- Real Telegram/GitHub/Linear delivery is not implemented.

## Target behavior

A run can request artifact delivery:

```bash
PYTHONPATH=src python3 -m agent_orchestrator.cli run-local \
  --config examples/sample-project/orchestrator.yaml \
  --behavior-check "python3 scripts/smoke.py" \
  --behavior-artifact out/screenshot.png \
  --deliver-artifacts telegram:origin
```

The run records delivery status in `behavior-artifacts.json` and `evidence.md`.

## Non-goals

- Do not make external delivery the source of truth.
- Do not require network access for local validation.
- Do not upload secrets or forbidden paths.
- Do not implement a full artifact hosting service.

## Task 1: Define delivery config schema

**Objective:** Let repos declare delivery targets, limits, and required/optional status.

**Files:**
- Modify: `src/agent_orchestrator/core/config.py`
- Modify: `src/agent_orchestrator/core/models.py`
- Test: `tests/test_artifact_delivery_config.py`

**Steps:**
1. Add `artifact_delivery.targets` with `name`, `type`, `required`, `max_bytes`, `allowed_media_types`, and `redact_globs`.
2. Add CLI override `--deliver-artifacts <target>` repeatable.
3. Reject absolute paths outside canonical run artifact dirs.
4. Test config defaults, required target, and media limit parsing.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_artifact_delivery_config.py -q`.

## Task 2: Add delivery orchestrator

**Objective:** Route manifest artifacts to configured publishers.

**Files:**
- Create: `src/agent_orchestrator/publishers/artifact_delivery.py`
- Test: `tests/test_artifact_delivery_orchestrator.py`

**Steps:**
1. Implement `deliver_artifacts(manifest, targets, publishers)`.
2. Skip missing/redacted/oversized artifacts with explicit delivery records.
3. Call target publisher for supported artifacts.
4. Update manifest delivery records atomically.
5. Test success, skip, failed publisher, required target failure.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_artifact_delivery_orchestrator.py -q`.

## Task 3: Add Telegram delivery adapter boundary

**Objective:** Support native media delivery without binding core logic directly to Hermes tools.

**Files:**
- Create: `src/agent_orchestrator/publishers/telegram.py`
- Test: `tests/test_telegram_artifact_publisher.py`

**Steps:**
1. Implement a transport interface `TelegramTransport.send_media(target, path, caption)`.
2. Implement `TelegramArtifactPublisher` using that transport.
3. In tests, use a fake transport that records sent paths and captions.
4. Classify images/videos as native media; traces/logs become file/link captions where supported.
5. Test image delivery, unsupported media skip, and transport error.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_telegram_artifact_publisher.py -q`.

## Task 4: Wire delivery into runner/evidence

**Objective:** Deliver artifacts after capture and record status in evidence.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/core/evidence.py`
- Test: `tests/test_artifact_delivery_runner_integration.py`

**Steps:**
1. After behavior artifact manifest is written, invoke delivery orchestrator if targets are configured.
2. Rewrite manifest with delivery records.
3. Include delivery summary in `RunResult` and evidence.
4. Do not change validation status for optional delivery failures.
5. Fail/mark blocked only when a required delivery target fails and policy says it blocks publication.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_artifact_delivery_runner_integration.py -q`.

## Task 5: Add CLI/status proof

**Objective:** Make artifact delivery inspectable after the run.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_artifact_delivery_cli.py`

**Steps:**
1. Add `show-artifacts --run-dir <path> [--json]`.
2. Print artifact kind, path, size, checksum prefix, and delivery target statuses.
3. Add `deliver-artifacts --run-dir <path> --target <target>` for retrying delivery without rerunning validation.
4. Test text and JSON output with fake manifest.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_artifact_delivery_cli.py -q`.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: fake publisher tests prove delivery semantics; real Telegram transport remains isolated behind an adapter so core tests do not send external messages.
