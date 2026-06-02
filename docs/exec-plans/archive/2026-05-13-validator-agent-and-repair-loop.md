# Validator Agent and Repair Loop Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Add a fresh-context validator lane that checks worker output against the validation contract and can trigger bounded repair runs before evidence is published as passing.

**Architecture:** Keep worker execution as the existing lower-level primitive. Add validator models, prompt rendering, run storage, evidence rendering, and CLI wiring around the existing `RunResult`. Validators read the original task, validation assertions, worker diff, logs, and `handoff.json`; they produce assertion-level verdicts and a repair request when needed. The host, not the validator, decides whether to run one bounded repair attempt.

**Tech Stack:** Python dataclasses, stdlib `json`, pytest, existing agent adapters, existing run-local workspace/evidence pipeline.

**Related technical debt:** TD-002, TD-003, TD-005.  
**Related specs:** `specs/validator-system.md`, `specs/validation-contract-system.md`, `specs/evidence-and-handoff-system.md`, `specs/agent-role-system.md`.

**Archive status:** Completed on 2026-05-13 by PR #15. The merged implementation added validator models, validator prompt/output handling, CLI wiring, strict gating, evidence rendering, and one bounded repair attempt.

---

## Why this is next

PR #12 made validation contracts and worker handoffs first-class. PR #13 hardens the handoff schema. The highest-impact next step is to stop treating those artifacts as passive documentation and make them enforceable by an independent reviewer.

This should still avoid the full mission planner. A single worker run plus a single validator pass is enough to prove the validator contract, repair-loop, and evidence model before larger mission orchestration exists.

## Scope

### In scope

- Add `ValidationVerdict` / `ValidatorRun` models.
- Render a validator prompt from task, assertions, diff, logs, and handoff.
- Add an adapter entry point for validator runs using existing agent adapters.
- Require validator output as structured JSON.
- Store validator output under `_runs/<run_id>/validator/`.
- Render assertion-level validator status in `run.json`, `evidence.md`, and publisher output.
- Add one bounded repair attempt when validator status is failed and repair is enabled.
- Add tests for pass, fail, malformed validator output, and repair-attempt recording.

### Out of scope

- Browser/computer-use QA.
- Multi-milestone mission planning.
- Parallel validators.
- Automatic merge decisions.
- More than one repair attempt by default.

## Target behavior

Given a worker run with three assertions and a valid handoff:

1. `run-local --validator noop-validator` writes a validator task packet.
2. The validator returns assertion verdicts: `pass`, `fail`, or `unknown`.
3. The host records those verdicts in `run.json`.
4. Evidence shows a separate worker status and validator status.
5. If any required assertion is `fail`, the overall run is not publishable as passing.
6. If `--repair-on-validator-fail` is set, the host starts one bounded repair worker run with validator feedback injected.
7. The final evidence links the original worker run, validator run, and repair run.

---

## Task 1: Add validator result models

**Objective:** Represent validator outputs independently from worker handoffs.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Test: `tests/test_validator_models.py`

**Steps:**
1. Add `AssertionVerdict` with fields: `assertion_id`, `status`, `reason`, `evidence`, `required`.
2. Add `ValidatorRun` with fields: `status`, `verdicts`, `summary`, `repair_required`, `repair_instructions`, `raw_output_path`, `errors`.
3. Add `to_json()` methods matching existing model style.
4. Test serialization for pass/fail/unknown verdicts.
5. Run `python3 -m pytest tests/test_validator_models.py -q`.

## Task 2: Parse validator JSON output

**Objective:** Convert validator-authored JSON into safe host-owned models.

**Files:**
- Create: `src/agent_orchestrator/core/validator.py`
- Test: `tests/test_validator_output.py`

**Steps:**
1. Implement `parse_validator_output(path, assertions)`.
2. Accept a JSON object with `summary`, `verdicts`, and optional `repair_instructions`.
3. Reject unknown assertion IDs as errors but preserve raw output.
4. Mark missing required assertion verdicts as `unknown`.
5. Test malformed JSON, unknown IDs, missing IDs, and valid output.
6. Run `python3 -m pytest tests/test_validator_output.py -q`.

## Task 3: Render validator task packet

**Objective:** Give validators the exact artifacts needed for independent review.

**Files:**
- Create: `src/agent_orchestrator/core/validator_prompt.py`
- Test: `tests/test_validator_prompt.py`

**Steps:**
1. Render original issue/task title and body.
2. Render validation contract as numbered assertions.
3. Render worker handoff summary and assertion claims.
4. Include paths to `diff.patch`, `stdout.log`, `stderr.log`, and `validation.txt`.
5. Require JSON output at `validator.json`.
6. Test prompt contains all required sections and schema instructions.
7. Run `python3 -m pytest tests/test_validator_prompt.py -q`.

## Task 4: Wire optional validator execution into `run-local`

**Objective:** Run a validator after worker execution without changing default behavior.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Test: `tests/test_validator_runner.py`

**Steps:**
1. Add CLI options: `--validator-agent`, `--validator-max-seconds`, `--validator-max-turns`.
2. Create `_runs/<run_id>/validator/TASK.md`.
3. Run the selected validator adapter in the same isolated workspace but with a fresh prompt file.
4. Collect `validator.json` into the run directory.
5. Parse and attach `ValidatorRun` to `RunResult`.
6. Test no-validator default and validator-enabled path.
7. Run `python3 -m pytest tests/test_validator_runner.py -q`.

## Task 5: Enforce validator verdicts in run status

**Objective:** Prevent failed required assertions from being reported as passing.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/core/evidence.py`
- Test: `tests/test_validator_gating.py`

**Steps:**
1. Add a host-side status rule: required assertion `fail` means run status `failed`.
2. Required assertion `unknown` should be a warning for this phase unless `--strict-validator` is set.
3. Add `--strict-validator` to fail on unknown required assertions.
4. Render validator verdict table/list in evidence markdown.
5. Test pass, fail, unknown non-strict, and unknown strict.
6. Run `python3 -m pytest tests/test_validator_gating.py -q`.

## Task 6: Add one bounded repair attempt

**Objective:** Let the host perform exactly one validator-guided repair run when enabled.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Test: `tests/test_validator_repair_loop.py`

**Steps:**
1. Add CLI option `--repair-on-validator-fail`.
2. When validator fails and repair is enabled, render a repair `TASK.md` containing the validator verdicts and repair instructions.
3. Run the original worker agent once more with the existing bounds.
4. Re-run host validation and validator once after repair.
5. Record `repair_of_run_id` and `repair_attempt=1` in JSON.
6. Test that no second repair is attempted.
7. Run `python3 -m pytest tests/test_validator_repair_loop.py -q`.

## Task 7: Integration proof

**Objective:** Prove the whole worker-validator-repair path in one deterministic test.

**Files:**
- Test: `tests/test_integration_validator_repair_loop.py`

**Steps:**
1. Build a temporary git repo fixture.
2. Run a task with two assertions.
3. Use deterministic fake/noop adapters for worker, validator fail, repair, validator pass.
4. Assert evidence contains original worker, failed validator, repair run, final validator pass.
5. Assert final `run.json` exposes assertion-level verdicts.
6. Run `python3 -m pytest tests/test_integration_validator_repair_loop.py -q`.

## Final verification

Run:

```bash
python3 -m pytest
python3 -m compileall src tests
```

Expected: all tests pass, and generated evidence makes the validator verdict inspectable without opening raw JSON.
