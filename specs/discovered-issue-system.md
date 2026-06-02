# Discovered Issue System Specification

## Purpose

Discovered issues are defects, risks, missing requirements, scope gaps, regressions, flaky behavior, or follow-up work found by workers, validators, behavior checks, merge attempts, or human operators while a mission is running.

They are not loose TODOs in logs. They are durable mission records that can be triaged, linked to feature tasks and validation assertions, converted into repair work, waived by a human, or promoted to tracker items.

## Current implementation status

Implemented as a first-class core subsystem for local mission state: discovered issue records, host-owned lifecycle transitions, normalization helpers for handoffs/validator runs/behavior results/merge conflicts, JSON persistence through the mission state store, and regenerated markdown summaries.

## Discovery sources

A discovered issue may originate from:

- worker `handoff.json` fields such as `not_completed`, `risks`, `followups`, and failed/unknown acceptance criteria claims;
- scrutiny validator findings;
- behavior validator failures, screenshots, videos, traces, or missing artifacts;
- host validation command failures;
- merge queue conflict packets or validation failures on an integration branch;
- operator review comments or manual triage;
- tracker feedback after evidence publication.

Every discovered issue must preserve its source. The system must never collapse a finding into a vague repair task without retaining who/what found it and which artifact proved it.

## Discovered issue model

Each issue should include:

- stable `issue_id`, unique within the mission, e.g. `DI-001`;
- `mission_id`;
- optional `milestone_id`;
- optional `feature_task_id`;
- optional `run_id` and `run_role` (`worker`, `scrutiny_validator`, `behavior_validator`, `repair_worker`, `merge_queue`, `operator`);
- `source_type` (`handoff`, `validator_finding`, `behavior_result`, `host_validation`, `merge_conflict`, `operator`, `tracker`);
- `source_ref`, such as file path, assertion id, artifact id, validator verdict id, or tracker comment URL;
- `title`;
- `description`;
- `category` (`defect`, `missing_requirement`, `scope_drift`, `regression`, `flaky_test`, `merge_conflict`, `security_risk`, `documentation`, `followup`, `unknown`);
- `severity` (`critical`, `high`, `medium`, `low`, `info`);
- `status`;
- `blocking` boolean;
- affected validation assertion ids;
- affected files/subsystems when known;
- evidence references, including local canonical paths and optional external URLs;
- `created_at`, `updated_at`, and append-only history entries;
- optional `assigned_repair_task_id`;
- optional `external_tracker_ref`;
- optional `waiver` with actor, timestamp, reason, and expiry/condition when relevant.

## Status lifecycle

Allowed statuses:

- `new` — created from a source artifact and not yet triaged;
- `triaged` — classified and severity/blocking status assigned;
- `accepted` — accepted as real mission work to resolve;
- `repair_planned` — repair task exists but has not run;
- `repair_running` — repair worker is active;
- `resolved_pending_validation` — repair landed locally and awaits validation;
- `resolved` — required validators passed or human accepted resolution;
- `waived` — human explicitly waived it with reason;
- `deferred` — intentionally moved out of the mission scope, ideally with tracker reference;
- `duplicate` — linked to canonical discovered issue;
- `blocked` — cannot proceed without human/external input.

Illegal transitions must be rejected by host code. Examples:

- `new` may become `triaged`, `accepted`, `duplicate`, `deferred`, `waived`, or `blocked`.
- `accepted` may become `repair_planned`, `deferred`, `waived`, or `blocked`.
- `repair_planned` may become `repair_running` or `blocked`.
- `repair_running` may become `resolved_pending_validation`, `blocked`, or `accepted` if the repair failed and needs rescoping.
- `resolved_pending_validation` may become `resolved` or `accepted` if validation still fails.
- `resolved`, `waived`, `deferred`, and `duplicate` are terminal unless a human reopens them.

## Blocking semantics

A discovered issue blocks a milestone when any of the following are true:

- it is tied to a required validation assertion with status `fail`;
- it is tied to a required validation assertion with status `unknown` under strict validation mode;
- it originates from a worker handoff `not_completed`, `risk`, `followup`, or failed/unknown acceptance-criteria claim and has not been resolved, waived, deferred out of mission scope, or converted into accepted repair work;
- it is a failed behavior check required by the validation contract;
- it is a merge conflict for a candidate required by the milestone;
- a validator marks it blocking;
- a human marks it blocking.

Non-blocking issues may still be recorded and shown in mission status, but they must not silently prevent completion.

## Persistence requirements

Discovered issues are persisted under the mission directory:

```text
_missions/<mission_id>/
  discovered-issues.json       # current issue index, machine-readable
  discovered-issues.md         # human-readable triage view
  discovered-issues/
    DI-001.json                # optional per-issue history/detail file
    DI-001.md                  # optional human-readable issue packet
```

`discovered-issues.json` is the canonical compact index for orchestration. Per-issue files are useful when issues become large, need repair packets, or are promoted externally.

SQLite may mirror the same records for querying, but JSON files remain the portable mission artifact.

## Update rules

- New worker/validator/behavior/merge outputs are normalized into discovered issues by host code after the source artifact is written.
- Handoff-derived issues are normalized before the mission runner decides the next feature-task or milestone transition, so unresolved blocking handoff issues can deterministically stop progress.
- Updates must append history; they must not rewrite away earlier findings.
- Deduplication should preserve all source references on the canonical issue.
- A repair task must reference the discovered issue ids it claims to fix.
- A validator that confirms a repair must update the issue to `resolved` or reopen it to `accepted` with new evidence.
- Human waivers and deferrals require actor, timestamp, and reason.
- Mission summaries must show unresolved blocking issues before non-blocking follow-ups.

## Relationship to feature tasks and repairs

A discovered issue may produce one of three outcomes:

1. **Repair task inside the current mission** — when it blocks a required assertion or milestone.
2. **New feature task inside the current mission** — when it reveals a missing but in-scope requirement that is not merely a repair.
3. **External follow-up** — when it is useful but out of current mission scope.

Repair and follow-up tasks must link back to discovered issue ids. The discovered issue remains the durable problem record; the task is one attempt to resolve it.

## Failure behavior

- If discovered issue persistence fails, the mission must pause before launching more workers.
- If a validator emits malformed findings, preserve the raw validator output and create a `blocked` discovered issue describing the malformed evidence.
- If deduplication is uncertain, create separate issues and let human/operator triage merge them later.
- If an issue is waived, evidence must still show the waiver; do not delete the underlying finding.
