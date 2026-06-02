# Harness Debt Closure And Dogfood

**Status:** implemented

**Goal:** Close the remaining open harness-engineering debt items: TD-017 harness experiments, TD-018 command-template linting, TD-019 runner lifecycle locality, and TD-020 policy profiles/subtraction audits.

**Related debt:** [TD-017](../../TECHNICAL_DEBT.md#td-017-harness-variant-experimentation-and-ablation), [TD-018](../../TECHNICAL_DEBT.md#td-018-command-template-linting-for-prompt-tokenization-hazards), [TD-019](../../TECHNICAL_DEBT.md#td-019-runner-seam-depth-and-lifecycle-locality), [TD-020](../../TECHNICAL_DEBT.md#td-020-validation-policy-profiles-and-subtraction-audits).

**Related GitHub context:** issue #49 and PR #48 are adjacent operator-integration work, not blockers for this slice.

## Implemented

1. Added config safety warnings for raw command templates, especially unquoted `{prompt}`, and updated the sample config to use a quoted `{prompt_file}` command.
2. Added named harness policy profiles and persisted the active profile in effective config, run JSON, evidence, operator reports, and experiment summaries.
3. Added `harness-experiment` to run the same local task through named config variants and write `harness-experiment.json` plus `harness-experiment.md`.
4. Added `harness-audit` to read recent run artifacts and report low-signal validator/behavior/repair/delivery settings without mutating config.
5. Improved runner locality by moving host validation, workspace snapshot, and worker-status decisions behind private runner-step functions while preserving `run_local` behavior.

## Proof

- `uv run --with pytest pytest -q` -> 393 passed.
- `uv run python -m compileall -q src tests` -> passed.
- `uv run python -m agent_orchestrator.cli validate-config --config examples/sample-project/orchestrator.yaml --json` -> passed with no warnings.
- Deterministic fixture experiment coverage: `tests/test_harness_experiment_and_audit.py`.
- Isolated sample-project dogfood root: `/tmp/ao-sample-project-dogfood`; lean and release-strict variants both passed, strict validator passed, evidence was complete, and the primary checkout remained untouched.
