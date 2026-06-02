# Behavior Validation System Specification

## Purpose

Behavior validation checks whether the product works end-to-end, not merely whether code compiles or tests pass.

## Current implementation status

Command-based behavior checks are implemented for the local harness. Dedicated browser/computer-use provider adapters are tracked separately by [TD-025](../docs/TECHNICAL_DEBT.md#td-025-first-class-browsercomputer-use-behavior-providers).

- `BehaviorCheck` / `BehaviorResult` models in `core/models.py`
- `run_behavior_checks` in `core/behavior.py` runs bounded shell commands and copies declared artifacts
- `RunConfig.behavior_checks` and `RunResult.behavior_results` carry config and results
- `--behavior-check`, `--behavior-artifact`, `--behavior-timeout` CLI flags on `run-local`
- Behavior results serialized in `run.json` and rendered in `evidence.md` (`## Behavior QA`)
- Behavior artifacts and results included in validator task packet (`## Behavior QA artifacts`)
- Task markdown supports `[behavior]`, `[screenshot]`, and `Behavior:` hints on assertions

## Inputs

Repo config should be able to declare:

- commands to start required services;
- behavior validation commands;
- artifact directories;
- environment restrictions;
- timeouts.

## Artifact types

Behavior validation may produce:

- screenshots;
- videos;
- Playwright traces;
- logs;
- structured JSON reports.

Artifact typing, manifests, previews, retention, and external delivery are specified in [`behavior-artifact-system.md`](behavior-artifact-system.md).

## Behavioral requirements

- Behavior checks run after worker implementation and basic validation.
- Artifacts are copied or referenced from the canonical run directory.
- Evidence comments should link or attach behavior artifacts when publisher support exists.
- Behavior checks must be optional per repo but first-class when configured.
- Behavior evidence must feed the validator prompt, but behavior command status is not itself an assertion-level validator verdict.
- Behavior checks should emit first-class artifact records for screenshots, videos, traces, logs, and reports rather than treating media as anonymous files.
- Behavior artifact capture must be separate from artifact delivery so validation can run locally while publishers mirror media to the user when configured.

## Failure behavior

- A failing behavior command fails the behavior evidence lane and should be visible to the scrutiny validator as failed evidence.
- Missing expected artifacts should be called out in evidence.
- For `method: behavior` assertions, the validator should mark the assertion `fail` or `unknown` when behavior evidence is failed, missing, or insufficient; behavior failure should not be silently converted to `pass`.
- Flaky checks should be retried only by explicit policy, never unboundedly.
