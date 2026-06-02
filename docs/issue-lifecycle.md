# Issue lifecycle

## Intake

Sources normalize into `NormalizedIssue`:

- local task file
- Linear issue
- GitHub issue

Runnable issue filters should be explicit. For sample-project dogfood, require a label such as `runner-smoke` unless the operator passes an override.

Mission intake remains local-first. Imported Linear/GitHub issues become draft mission discussion input unless an explicit operator policy says otherwise. Externally created issues inside a mirrored mission are planning-request input until Agent Orchestrator accepts them into local mission structure and writes AO identity back to the tracker item.

## Claim

A tracker adapter may move the issue to an in-progress state and add a workpad comment. v0 should write all local run artifacts before mutating remote tracker state beyond a safe claim comment.

For mirrored missions, tracker statuses are execution signals rather than proof. A configured mission control tracker can start, pause, resume, block, or request cancellation of local execution, but local proof gates still own pass/fail status.

## Run

The scheduler creates an isolated workspace, writes `TASK.md`, runs one bounded agent command, removes orchestration scaffolding, and captures diff/status/logs.

## Review

Evidence is published as a tracker comment and/or Telegram notification. Human review can happen before PR creation or before merge queue landing.

Ordinary human comments on mirrored GitHub/Linear items are collected into the mission tracker inbox using per-item comment cursors. Comments on feature-task or validation-assertion items can become content edit requests, tracker-originated discovered issues, or both. Comments on mission or milestone items can become planning or closure requests and must produce an accepted local plan change before mission structure changes.

## Merge

Passed runs become candidates. The merge queue applies candidates to an integration branch, validates, and marks outcomes:

- `landed`
- `conflicted`
- `validation_failed`
- `needs_agent_repair`
- `human_review`

## Mission discovered issues

Mission-oriented runs additionally maintain a local discovered-issue ledger under `_missions/<mission_id>/`. Worker handoffs, validator verdicts, behavior results, host validation, merge conflicts, operator notes, and tracker updates are normalized into `DiscoveredIssue` records before any external tracker mutation.

Discovered issue statuses are:

- `new`
- `triaged`
- `accepted`
- `repair_planned`
- `repair_running`
- `resolved_pending_validation`
- `resolved`
- `waived`
- `deferred`
- `duplicate`
- `blocked`

Host code owns lifecycle transitions. Waived and deferred issues require actor/reason metadata; duplicate issues retain the canonical issue id; unresolved blocking issues prevent derived feature/milestone/mission pass status.

Only accepted blocking discovered issues are mirrored as first-class tracker issues by default. New, triaged, waived, deferred, or resolved discovered issues are published in status/evidence unless they already have a tracker mirror. Repair tasks remain local by default and publish progress to related discovered issue, feature task, and validation assertion tracker items.

## Mission tracker mirrors

Approved mission structure can be mirrored to Linear and GitHub. Local `_missions/<mission_id>/` artifacts remain canonical.

Linear mirrors use:

- Linear Project for the mission;
- execution Project Milestones for mission milestones;
- a dedicated `Assertions` Project Milestone for validation assertion issues;
- AO-typed Linear issues for feature tasks, validation assertions, and accepted blocking discovered issues;
- related-issue links for feature-task/assertion validation links.

GitHub mirrors use:

- a mission issue as the root;
- milestone issues as sub-issues of the mission issue;
- feature task sub-issues under milestone issues;
- separate linked validation assertion issues;
- AO issue types where available, or `ao:type/...` labels as a fallback.

Each mirrored item carries AO identity for recovery and reconciliation. Tracker publication can partially fail; required mission control tracker failures block tracker-driven execution, while optional mirror failures degrade mirror health and are reported in status/evidence.

## Reconciliation and drift

Tracker comments are the preferred pathway for requesting changes from Linear/GitHub. Direct body edits are treated as drift until reconciled. Accepted edits to proven validation assertions create new assertion revisions and require revalidation unless waived. Accepted semantic edits to completed feature tasks create new feature task revisions and require revalidation or repair.

Tracker-side done status without local evidence is reverted to the prior tracker status. Deleting or archiving an active mirrored tracker item is invalid drift and should be restored or recreated where possible. Closing, cancelling, deferring, or materially revising mission work requires a structured orchestrator closure conversation and an accepted local plan change.

## Done

Only after integration validation, required mission assertions, resolved or explicitly waived/deferred blockers, and optional PR merge should the tracker move to done.

Tracker-side completion never satisfies local done criteria by itself. Agent Orchestrator publishes or restores tracker status based on local proof-gated state.
