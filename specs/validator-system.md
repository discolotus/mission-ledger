# Validator System Specification

## Purpose

Validators independently evaluate worker output against the validation contract using fresh context.

## Current implementation status

Implemented for the local harness as a validator subsystem, not as a large standalone package. The current code is intentionally split across:

- `core/validator_prompt.py` — renders the fresh-context validator `TASK.md` with mission context, validation assertions, worker artifacts, behavior evidence, guardrails, and output schema.
- `core/local_runner.py` — creates validator workspaces, invokes the selected validator agent, parses `validator.json`, and optionally routes failures into bounded repair.
- `core/mission/validation.py` — aggregates assertion-level verdicts back into mission and milestone state.
- `core/discovered_issues.py` and mission repair modules — normalize failed/unknown validator findings into durable repair inputs.
- `core/behavior.py` — runs host-owned behavior checks and captures evidence that validators may inspect; it is not itself the scrutiny validator.

A future `core/validators/` package may collect these pieces once there is enough surface area to justify the move. Until then, avoid a broad source shuffle: the important boundary is semantic, not directory-shaped.

## Validator roles

### Scrutiny validator

Reviews code and evidence against the validation contract from a fresh context. Inputs:

- mission, milestone, and feature-task context when available;
- issue or task body;
- validation contract assertions, including method and expected evidence;
- worker handoff as a claim to verify, not proof;
- `diff.patch`;
- changed files/status;
- `validation.log` and other host command logs;
- behavior QA results and artifact manifests when configured;
- relevant specs or prompt provenance when available.

Outputs:

- `validator.json` with one verdict per assertion;
- assertion-level status: `pass`, `fail`, or `unknown`;
- evidence strings tied to concrete artifacts, commands, or inspected files;
- `repair_required` and scoped repair instructions when required assertions fail or evidence is insufficient;
- findings suitable for normalization into discovered issues.

### Behavior evidence lane

Runs configured app-level checks and captures user-visible evidence. This lane is deliberately distinct from the scrutiny validator: behavior checks can prove that a command, smoke flow, browser trace, screenshot, or report exists, but they do not by themselves issue assertion-level validator verdicts.

Inputs:

- repo config or CLI behavior checks;
- workspace path;
- bounded behavior commands;
- declared artifact output paths.

Outputs:

- `BehaviorResult` command status, exit code, timeout flag, log path, captured artifacts, and missing artifact records;
- `behavior/behavior-artifacts.json` manifest;
- screenshots/videos/traces/logs/reports suitable for validator inspection;
- behavior findings suitable for normalization into discovered issues when checks fail.

The scrutiny validator consumes behavior results as evidence. It may pass, fail, or mark unknown a `method: behavior` assertion based on that evidence, but the behavior lane should not be treated as a validator verdict substitute.

## Behavioral requirements

- Validators must not reuse the worker's conversation context.
- Validator output must be machine-readable.
- Missing or malformed validator output is not a pass.
- Failed required assertions block completion.
- Validator findings must first be persisted as discovered issues; accepted blocking discovered issues can then create repair tasks.

## Verdict statuses

Validator agents currently emit assertion verdict statuses:

- `pass`
- `fail`
- `unknown`

Mission and repair state may separately represent aggregate or workflow states such as `needs_repair`, `blocked`, or `resolved_pending_validation`; those are not valid per-assertion `validator.json` statuses.

## Failure behavior

- If validator agent fails, preserve `validator.log` and mark validation `unknown` or `blocked`.
- If behavior validation infrastructure is unavailable, mark affected assertions `unknown`, not `pass`.
