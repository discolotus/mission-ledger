# Worker Runner System Specification

## Purpose

The worker runner executes one worker-sized task in one isolated workspace through one or more bounded agent attempts, then captures canonical local evidence.

## Current implementation status

Implemented as `core/local_runner.py` for local/GitHub issue runs, with private runner-step helpers for host validation, workspace snapshots, and worker-status decisions.

## Run term and boundaries

A worker run is the current concrete implementation of the broader spec term **run**. It is one bounded task execution boundary in one isolated workspace. By default it contains a single agent attempt; when an explicit retry policy is enabled, it may contain additional bounded attempts to recover from interrupted agent calls before persisting the run evidence packet and optional `RunStore` row.

A run boundary starts when host code has selected the source issue or mission feature task, created the workspace, chosen the role command, and written the task packet. It ends after the agent command exits, host validation runs, artifacts are captured, and the host records final status. Mission state may then consume the run output, but the mission itself is not the run.

Worker runs must carry enough identity to connect upward and sideways:

- `run_id` identifies the evidence packet under `_runs/<run_id>/`;
- `run_role` identifies whether the run is a worker, validator, behavior validator, repair worker, or merge/host step as the system grows;
- `mission_id`, `milestone_id`, and `feature_task_id` connect the run to mission state when it is mission-owned;
- issue source/external id connect standalone worker runs to tracker items;
- changed files, validation output, handoff, behavior artifacts, and evidence paths connect the run to validation, discovered-issue normalization, operator reports, and merge queue decisions.

## Behavioral requirements

- Clone the configured repo into a new workspace for every run.
- Create a run branch before worker execution.
- Write `TASK.md` with issue context, guardrails, and acceptance criteria.
- Run one bounded agent command per worker attempt.
- A worker run may contain multiple bounded attempts only when a configured retry policy treats the prior attempt as an interrupted agent call, such as Claude Code `error_max_turns` / `terminal_reason: max_turns` before a trustworthy handoff.
- Retry attempts should reuse the same isolated workspace so a follow-up agent can finish partial safe edits, but each attempt must have separately inspectable logs and retry context.
- Worker retries are distinct from validator repair: retries recover incomplete/interrupted agent calls; repair addresses failed validation assertions after a completed worker attempt.
- Remove orchestration scaffolding from the workspace before diff capture when appropriate.
- Run host-side validation commands after the final worker attempt exits.
- Capture logs, status, diff, changed files, validation results, run JSON, retry attempt metadata, and artifacts manifest.
- Keep host-owned lifecycle decisions behind private runner seams so `run_local` remains the stable interface while validation, snapshot capture, and repair-pass status rules stay localized.

## Guardrails

Worker prompts must tell agents:

- work only inside the workspace;
- do not push, open PRs, close issues, merge, or mutate trackers;
- do not read or write secrets;
- keep changes small;
- report validation and changed files.

## Failure behavior

- Timeout returns status `timeout` unless a future explicit timeout-retry policy classifies it as retryable.
- Nonzero agent exit or validation failure returns status `failed`.
- A configured retry budget may retry a worker attempt that ended in a recognizable agent-loop interruption, especially Claude Code max-turn results (`error_max_turns`, `terminal_reason: max_turns`, or `Reached maximum number of turns`).
- Exhausted retries must leave inspectable attempt logs and must not masquerade as validator repair.
- Future blocked conditions should use status `blocked` when the worker identifies an external prerequisite.

## Open questions

- How to enforce max output bytes across all agent adapters.
- How to provide role-specific minimal homes/environments consistently.
