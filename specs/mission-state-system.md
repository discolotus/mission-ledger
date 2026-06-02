# Mission State System Specification

## Purpose

Mission state is the compact shared memory and broadcast channel for long-running orchestration. It tells planners, workers, validators, repair workers, merge tooling, and human operators what is true now without requiring them to replay every log.

## Current implementation status

Implemented as a detached core persistence substrate plus initial runner-time updates. Mission state JSON stores, lifecycle event records, discovered issue records/transitions, derived status helpers, regenerated markdown summaries, planner artifact persistence, and serial runner updates exist. The runner currently updates feature/milestone indexes, mission state, timeline entries, run refs, discovered issue ids, post-task/milestone issue-review packets, and status reports after worker runs. Remaining work is to make automatic orchestrator-agent execution, repair scheduling, merge, and tracker boundaries feed the same ledger with full review/repair/revalidation loops.

## Canonical state files

A mission should maintain these machine-readable files:

```text
_missions/<mission_id>/
  mission.json                 # identity, source, approval, config summary
  mission_state.json           # compact current state / broadcast summary
  milestones.json              # milestone index and lifecycle status
  feature-tasks.json           # feature task index and lifecycle status
  validation_contract.json     # assertion index and current status
  discovered-issues.json       # discovered issue index and lifecycle status
  timeline.md                  # append-only human-readable event stream
  status.md                    # latest operator summary, regenerated from state
  prompt-provenance.json        # prompt bundle/version/checksums/line budget
```

Per-item files may exist for prompt packets and detailed audit history:

```text
_missions/<mission_id>/
  milestones/M001.json
  milestones/M001.md
  feature-tasks/F001-task-title.md
  repair-tasks/R001-repair-title.md
  discovered-issues/DI-001.json
  discovered-issues/DI-001.md
```

SQLite may mirror records for query speed, but the mission directory remains the portable mission artifact.

## Run references

Mission state stores run references, not full run logs. A run reference should include the `run_id`, `run_role`, status, related mission/milestone/feature ids, evidence path, and any assertion, behavior artifact, discovered issue, repair, or merge-attempt ids derived from that run.

This keeps mission state compact while preserving traceability: humans and agents can read `status.md` for the latest mission view, then follow a run ref to `_runs/<run_id>/` or `RunStore` for the exact task packet, logs, diff, validation output, handoff, behavior artifacts, and evidence.

## `mission_state.json` contents

`mission_state.json` should include:

- mission id and source;
- current mission status;
- goal summary;
- approved plan reference;
- validation contract reference;
- current milestone id;
- active feature task id;
- milestone status summary;
- feature task status summary;
- validation assertion status summary;
- unresolved discovered issue summary, split by blocking/non-blocking;
- latest worker, validator, behavior, repair, and merge run refs;
- operator decisions and waivers;
- budget counters when available;
- next recommended action;
- active prompt bundle summary and line-budget status;
- state schema version and last updated timestamp.

`timeline.md` should provide a human-readable event log. `status.md` should be a regenerated latest snapshot for operators and PR/review comments.

`orchestrator-reviews/NNN-post-task-<feature>.{md,json}` and `orchestrator-reviews/NNN-milestone-<milestone>.{md,json}` are host-owned review packets. They ask the orchestrator to inspect open discovered issues and propose additional work. Their default scope is feature-level repair/follow-up work; milestone task-list adjustments are recommendations only and require a severe issue that affects other steps.

## Lifecycle event model

Every state update should be representable as a lifecycle event. Events should include:

- `event_id`;
- timestamp;
- actor (`host`, `planner`, `worker`, `validator`, `behavior_validator`, `merge_queue`, `operator`, `tracker`);
- event type;
- affected mission/milestone/feature/discovered issue/assertion/run ids;
- previous status and new status when applicable;
- evidence references;
- freeform summary;
- raw source path when the event came from an artifact;
- prompt template id/version when the event came from prompt-controlled output.

Important event types:

- `mission_created`;
- `plan_written`;
- `plan_approved`;
- `milestone_started`;
- `feature_started`;
- `worker_run_completed`;
- `host_validation_completed`;
- `behavior_check_completed`;
- `validator_completed`;
- `discovered_issue_created`;
- `discovered_issue_updated`;
- `repair_task_created`;
- `repair_run_completed`;
- `milestone_passed`;
- `milestone_blocked`;
- `mission_blocked`;
- `operator_waived_issue`;
- `operator_deferred_issue`;
- `merge_attempt_completed`;
- `tracker_updated`;
- `prompt_bundle_selected`;
- `prompt_bundle_changed`;
- `prompt_controlled_decision_recorded`.

## Update boundaries

State should be updated after each durable artifact is written:

1. planner writes plan/contract/feature/milestone artifacts;
2. operator approval is recorded;
3. worker run writes run evidence and handoff;
4. host validation completes;
5. behavior checks and artifact capture complete;
6. validator verdict is written;
7. discovered issue normalization completes;
8. post-task orchestrator issue review packet is written;
9. repair task generation completes;
10. milestone-boundary orchestrator issue review packet is written when the milestone completes, blocks, or needs repair;
11. repair run and re-validation complete;
12. merge queue attempt completes;
13. tracker publication or transition completes.

The host must not advance mission state based only on an agent message. It advances state from written artifacts that pass host-side schema validation.

## Derived status rules

Mission and milestone status are derived from underlying records:

- A milestone is `passed` only when all required feature tasks are passed and there are no unresolved blocking discovered issues for that milestone.
- A milestone is `needs_repair` when accepted blocking discovered issues have repair tasks available or repairable failed assertions exist.
- A milestone is `blocked` when blocking issues need human/external input, repair cap is exceeded, or state/evidence is corrupt.
- A feature task is `passed` only when its required assertions pass or are waived and its required behavior checks pass.
- A mission is `passed` only when every required milestone is passed and merge/tracker policy requirements are satisfied.

Agents may recommend statuses in handoffs/verdicts, but host code owns derived status.

## Broadcast behavior

Workers should receive only the mission subset needed for their feature task:

- mission goal summary;
- current milestone objective;
- feature task scope and non-goals;
- relevant validation assertions;
- relevant discovered issues and repair context;
- constraints and operator decisions.

Validators should receive:

- mission goal summary;
- current milestone and feature task;
- validation contract;
- worker handoff;
- diff and changed files;
- behavior artifacts;
- unresolved discovered issues relevant to the task.

Repair workers should receive:

- original feature task;
- discovered issue packet;
- failing assertion ids;
- validator/behavior evidence;
- changed files and allowed scope;
- prior repair attempts.

## Behavioral requirements

- State updates must be append-friendly and auditable.
- Workers should receive compact state, not full historical logs.
- Validators should receive the contract, current milestone, handoff, diff, behavior artifacts, and relevant discovered issues.
- State should never hide failed validation, waived criteria, deferred issues, or unresolved blocking findings.
- Generated summaries must include enough ids and paths that a human can trace a claim to source evidence.
- Mission state must treat discovered issues as first-class records, not as prose buried in validator logs.

## Failure behavior

- If state cannot be written, pause mission before launching more workers.
- Corrupt state should be recoverable from run artifacts where possible.
- If state indexes disagree, prefer the append-only timeline and source artifacts, then regenerate compact indexes.
- If discovered issue normalization fails, create a blocking system issue and pause before further execution.
