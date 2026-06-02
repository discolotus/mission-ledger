# Tracker Integration System Specification

## Purpose

Tracker integrations mirror approved mission structure and publish proof back to external systems without letting agents directly mutate trackers. They can still support explicit issue import and tactical single-ticket runs, but trackers are not the default canonical mission source.

## Current implementation status

- Local task files: implemented.
- GitHub issue fetch/comment/close: implemented for single issue path.
- Linear fetch/comment exists, and the `run-linear` CLI can execute one Linear issue, publish evidence, and move review/done states through shared proof gates. Linear polling and broad status mapping are scheduler/tracker hardening work tracked by [TD-023](../docs/TECHNICAL_DEBT.md#td-023-long-running-polling-and-mission-scheduling).
- A shared tracker lifecycle interface and mutation-result model normalize `claim`, `publish_evidence`, `move_to_review`, and `close_done` outcomes across adapters.
- Local task files have a dry-run lifecycle adapter for no-network tests and explicit opt-in lifecycle state writes.
- Tracker evidence can include behavior artifact delivery records; local canonical paths remain present even when an external adapter uploads or links media.
- The intended mission mirror shape is recorded in [ADR-0001](../docs/adr/0001-tracker-mirror-representation.md). The current implementation still has simpler mirror planning records and needs live Linear/GitHub mutation, idempotency, tracker inbox, and reconciliation hardening.

## Canonical source model

For missions, local mission artifacts are canonical. Trackers are projections by default: approved milestones, feature tasks, validation assertions, evidence, and completion state may be mirrored outward to GitHub/Linear.

Explicit tracker import remains supported as a secondary path. Imported trackers normalize into `NormalizedIssue` with:

- source;
- external id;
- title;
- body;
- URL;
- state;
- labels;
- priority;
- repo;
- attachments;
- acceptance criteria / validation contract.

Tracker-side content may inform local mission artifacts only through host-owned reconciliation. Ordinary GitHub/Linear comments are preferred as edit requests; direct body edits, unexpected relationship changes, and externally created tracker items are treated as drift or planning input until accepted locally.

## Mirror representation model

Tracker mirrors use native tracker structure where available, plus tracker-visible AO identity metadata for recovery and reconciliation. Structure must not live only in issue body text.

Shared AO types are:

- `Mission`;
- `Milestone`;
- `Feature Task`;
- `Validation Assertion`;
- `Discovered Issue`.

Each mirrored item should carry stable AO identity, including `mission_id`, AO type, local item id, and mirror id. Labels or native issue types classify the item; the AO identity block is a fallback for reconciliation, not the structural source of truth.

Linear is the preferred rich mission control tracker:

- Mission -> Linear Project.
- Execution milestones -> Linear Project Milestones.
- Validation contract -> dedicated Linear Project Milestone named `Assertions`.
- Feature tasks -> Linear issues in the mission project and execution milestone.
- Validation assertions -> Linear issues in the `Assertions` bucket.
- Feature-task/assertion many-to-many mapping -> Linear related-issue links.
- Accepted blocking discovered issues -> Linear issues only when they need first-class tracker visibility.
- AO type -> exactly one label from the configured `AO Type` label group.

GitHub may mirror the same conceptual structure when the repository supports the needed issue capabilities:

- Mission -> top-level GitHub mission issue.
- Milestones -> sub-issues under the mission issue.
- Feature tasks -> sub-issues under their milestone issue.
- Validation assertions -> separate linked issues, not milestone sub-issues.
- Feature-task/assertion many-to-many mapping -> linked issue references or native issue links where available.
- AO type -> native issue type when available, otherwise labels such as `ao:type/feature-task`.

GitHub can also remain an optional lightweight mirror for PR traceability, evidence comments, and issue links when Linear is the mission control tracker.

## Mirror publication rules

- Mission-to-tracker publication should happen only after human approval or explicit non-interactive policy.
- Parent/child and related-item tracker relationships should mirror mission/milestone/feature/assertion structure where supported.
- Every local validation assertion should be published as a first-class assertion issue. Unlinked required assertions remain visible and block mission pass unless waived or satisfied through another accepted evidence path.
- Repair tasks remain local by default; their progress and evidence publish to related discovered issue, feature task, and assertion tracker items.
- Only accepted blocking discovered issues become first-class mirrored discovered issue tracker items by default.
- External ids/URLs must be written back to local mission records.
- External tracker edits should be treated as drift or tracker inbox input until reconciled by host-owned mission state.
- Publication may partially succeed. Per-item mirror health records should show planned, pending, published, failed, or skipped states.
- Publication must be idempotent: retries find existing tracker records by AO identity and update them instead of creating duplicates.
- Required mission control tracker mirror failures block tracker-driven execution until repaired. Optional mirror failures are reported but do not block local execution.

## Tracker inbox and reconciliation

Tracker comments are collected into a local mission tracker inbox before they can change mission state. Reconciliation should store raw comment metadata, inferred AO target, interpretation status, and any proposed local diff.

- A per-mirrored-item tracker comment cursor limits collection to new human comments since the last AO publication or reconciliation.
- AO-authored evidence and status comments are ignored as edit requests.
- Comments on feature-task or validation-assertion items may become content-level tracker edit requests, tracker-originated discovered issues, or both.
- Comments on mission or milestone items may become orchestrator planning requests because they can imply structural changes.
- Externally created tracker items inside a mirrored mission become planning requests until local mission structure accepts them and assigns AO identity.
- Direct edits to tracker issue bodies are detectable drift. They do not mutate local mission artifacts until explicitly reconciled.
- Accepted edits to proven validation assertions create new assertion revisions and require revalidation unless explicitly waived.
- Accepted semantic scope edits to completed feature tasks create new feature task revisions and require revalidation or repair. Non-semantic wording edits can be accepted without invalidating evidence.

## Proof-gated mutation rules

- Claiming work may be allowed before a run, but should be safe and reversible.
- Evidence comments must be published before closing/completing tracker items.
- Completion requires pass status and required validation assertions passed.
- Required validation assertions without validator verdicts block evidence, review, and done transitions.
- Linear `close_done` requires a successful evidence publication mutation in the same lifecycle operation.
- Remote mutation must be explicit via flags/config.
- Tracker statuses are execution signals, not proof. They may start, pause, resume, block, or request cancellation of local execution depending on configured status mappings.
- Tracker-side done status without local evidence cannot satisfy proof gates and should be reverted to the prior tracker status.
- Tracker-side deletion or archival of active mirrored items is invalid drift and should be restored or recreated where possible.
- Closing, cancelling, deferring, or materially revising mission work requires a structured orchestrator closure conversation and an accepted local plan change.
- Tracker adapters should map raw Linear/GitHub statuses or labels into tracker-neutral execution signal categories such as `ready`, `paused`, `blocked`, `cancel_requested`, `in_progress`, `review`, and `done`.

## Failure behavior

- Missing credentials fail before mutation.
- Failed evidence publication blocks close/done transitions.
- Tracker API failures should preserve local evidence and record degraded mirror health.
- Required mirror failures should return nonzero or otherwise prevent tracker-driven execution from starting.
- Optional mirror failures should be visible in mission status/evidence while allowing local execution to continue.

## Open questions

- Whether tracker polling belongs in this repo or a thin external scheduler is tracked by [TD-023](../docs/TECHNICAL_DEBT.md#td-023-long-running-polling-and-mission-scheduling).
- Live tracker mutation, idempotency, and drift handling are tracked by [TD-022](../docs/TECHNICAL_DEBT.md#td-022-live-tracker-mirror-mutation-and-idempotency).
- Exact adapter mappings for team-specific Linear workflows and GitHub issue/project metadata belong with live mirror mutation and scheduling policy.
