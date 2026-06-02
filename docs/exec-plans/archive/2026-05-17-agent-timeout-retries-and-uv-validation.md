# Agent Timeout Retries and UV Validation Implementation Plan

> **For Hermes:** Use Claude Code / subagent-driven implementation, but the parent Hermes agent must review the resulting tree, run validation, commit, and open the PR.

**Status:** implemented in this PR — worker max-turn retry policy, uv-preferred examples, config/CLI propagation, run/evidence retry metadata, and regression tests landed.

**Proof:**
- `uv run pytest tests/test_worker_retry.py tests/test_config_loading.py tests/test_run_local_cli_retry.py -q` → `28 passed`
- `uv run pytest -q` → `366 passed`
- `uv run python -m compileall -q src tests` → passed
- `git diff --check` → passed

Created after the Pomodoro dogfood run exposed that a real Claude Code worker can stop at `error_max_turns` before producing a durable handoff.

**Goal:** Make transient worker interruption, especially Claude Code `error_max_turns`, recoverable through bounded task retries while standardizing Python validation examples and prompts on `uv run`.

**Architecture:** Keep the runner deterministic and thin. A retry is a new bounded agent attempt against the same isolated workspace and task prompt, with explicit retry context appended from the previous attempt's log/status/handoff state. Retries are not validator repairs: validator repair addresses failed acceptance criteria after a completed worker attempt; task retries address incomplete/interrupted agent calls before the host can trust worker output.

**Tech Stack:** Python stdlib dataclasses/subprocess/pathlib, existing `RunConfig`/`RunResult`, pytest, `uv run` for Python validation commands.

---

## Dogfood learnings

- The failed real-agent call did not fail because the feature task was conceptually impossible. The captured Claude Code result at `/tmp/agent-orchestrator-claude-milestone-runner-output.json` ended with `subtype: error_max_turns`, `terminal_reason: max_turns`, `stop_reason: tool_use`, and `Reached maximum number of turns (40)`.
- Existing host repair logic only runs after an initial worker completion plus validator failure. It does not help if the worker agent exits at max turns before a valid handoff.
- Validation examples and generated configs still sometimes use `python -m pytest`; the worker command policy now says `uv run` by default, so examples/tests/specs should converge on that.
- Deterministic scripted dogfood passed, but it does not exercise a real agent reaching max turns. We need an adapter-level/scripted regression for interrupted calls.

## Scope

### In scope

- Add explicit worker task retry policy, defaulting to zero retries unless configured or passed by CLI.
- Treat agent max-turn interruption as retryable when detectable from agent output/logs or a nonzero exit paired with max-turn markers.
- Persist retry attempt artifacts distinctly enough for operators to inspect them.
- Append retry context to the next worker prompt so the agent knows it is retrying an interrupted task and must finish with `handoff.json`.
- Expose retry policy in config/effective config/run evidence.
- Update validation examples and fixture configs toward `uv run`.
- Add focused tests for retry-on-max-turn and no-retry behavior.

### Out of scope

- Unbounded retries.
- Retrying validation failures as if they were transport interruptions.
- Replacing validator repair semantics.
- Changing tracker/merge policy.
- Adding real Claude Code integration tests that require external credentials in CI.

---

## Task 1: Specify retry policy data model and config

**Objective:** Make retry limits first-class and visible.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/config.py`
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_config.py` or the nearest existing config/CLI tests

**Steps:**
1. Add `worker_retry_attempts: int = 0` or similarly named field to `RunConfig`.
2. Add a config field under `repair` or a new top-level `execution`/`retries` domain only if already compatible with strict top-level keys. Prefer the smallest compatible option, e.g. `repair.worker_retry_attempts`, if introducing a new top-level key would broaden schema more than needed.
3. Add `run-local --agent-retry-attempts N` and mission config propagation if `run-mission` constructs `RunConfig` directly.
4. Include the effective retry count in `effective_config` / `run.json` where current limits are recorded.
5. Validate negative values with a clear error.

**Verification:**
- Focused config test proves the field parses and rejects negative values.
- CLI test proves explicit flag overrides config and rejects values above the bounded retry cap.

---

## Task 2: Detect retryable max-turn interruption

**Objective:** Isolate max-turn detection from the runner control flow.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py` or create a tiny helper in a nested runner module if cleaner.
- Test: `tests/test_local_runner.py` or nearest runner tests.

**Steps:**
1. Add a helper such as `is_retryable_agent_interruption(exit_code, timed_out, log_text) -> tuple[bool, str]`.
2. It should return retryable for known Claude Code markers:
   - `error_max_turns`
   - `terminal_reason":"max_turns"`
   - `Reached maximum number of turns`
   - `max_turns` / `max turns` in structured JSON logs
3. Treat host subprocess timeout as retryable only if policy says timeout retries are allowed; otherwise preserve current `timeout` status. The immediate ask is max-turn retries, not general timeout loops.
4. Keep unknown nonzero exits as `failed`.

**Verification:**
- Unit tests cover max-turn JSON, max-turn text, timeout-only, and generic nonzero error.

---

## Task 3: Implement bounded worker retry attempts

**Objective:** Retry interrupted worker calls before host validation/validator repair semantics take over.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/core/models.py`
- Test: runner integration tests with scripted worker commands.

**Steps:**
1. Factor the current worker command invocation into a loop over attempts `1..1+worker_retry_attempts`.
2. Preserve a single workspace for retries so partial useful edits can be completed by the next attempt, unless the implementation discovers a safer existing workspace convention; document the decision in code comments/tests.
3. Persist per-attempt logs, e.g. `agent-attempt-1.log`, `agent-attempt-2.log`, while keeping `agent.log` as the final or combined operator-facing log.
4. Before retrying, rewrite `TASK.md` with the original task plus a `## Retry context` section summarizing the prior max-turn interruption and pointing at the prior attempt log. Do not ask the agent to broaden scope.
5. Stop retrying after the first non-retryable failure, first successful worker exit, or exhausted retry budget.
6. If retries are exhausted after max-turn interruptions, final status should remain `failed` or a clearly documented retry-exhausted state if adding a new status is worth it. Prefer no new status unless strongly needed.

**Verification:**
- Scripted worker exits once with a max-turn-looking log and no handoff, then succeeds on retry with handoff; final run passes and artifacts show both attempts.
- Scripted worker exits once with max-turn-looking log and retries disabled; final run fails and no second attempt occurs.
- Scripted worker exits with generic nonzero error; no retry occurs.

---

## Task 4: Standardize dogfood validation examples on uv

**Objective:** Align examples, configs, and prompts with the command policy Tanner wants.

**Files:**
- Modify: `examples/mission-intake/README.md` if it names Python test commands.
- Modify: relevant tests/fixtures that construct validation commands for Pomodoro or standard Python fixtures.
- Modify: specs as needed.

**Steps:**
1. Replace new/example validation commands like `PYTHONPATH=src python -m pytest -q` with `uv run pytest -q` where the fixture/repo has a `pyproject.toml` and can support uv.
2. If a subprocess needs module execution, prefer `uv run python -m ...`.
3. Keep fallback behavior in worker command policy for repos without uv.
4. Avoid making core test execution depend on uv if CI image lacks it; if necessary, tests may assert generated text rather than executing uv.

**Verification:**
- Existing tests remain portable.
- Generated worker prompts still include the `uv run` command policy.

---

## Task 5: Update evidence/specs and finish

**Objective:** Make the behavior reviewable and documented.

**Files:**
- Modify: `specs/worker-runner-system.md`
- Modify: `specs/configuration-system.md`
- Modify: `specs/agent-role-system.md` if role retry limits live there.
- Modify: `docs/TECHNICAL_DEBT.md`
- Modify: this exec plan with completion proof.

**Steps:**
1. Update specs to distinguish worker retries from validator repair attempts.
2. Update technical debt baseline with the dogfood learning and current status.
3. Run focused tests.
4. Run full validation:
   - `uv run pytest -q` if available and configured, otherwise `PYTHONPATH=src python3 -m pytest -q`
   - `uv run python -m compileall -q src tests` if available, otherwise `PYTHONPATH=src python3 -m compileall -q src tests`
   - `git diff --check`
5. Update this plan's status/proof section before PR.

---

## PR proof expectations

The PR body should include:

- Root cause excerpt: max-turn result from `/tmp/agent-orchestrator-claude-milestone-runner-output.json`.
- Summary of retry policy and why it is separate from validator repair.
- Artifact/log naming for retry attempts.
- Focused retry tests.
- Full local validation results.

---

## Completion proof

**Status:** complete — all tasks landed on branch `fix/agent-max-turn-retries`.

### Files changed

- `src/agent_orchestrator/core/models.py` — `worker_retry_attempts: int = 0` on `RunConfig`; `worker_retry_count: int = 0` on `RunResult` with `to_json` coverage.
- `src/agent_orchestrator/core/config.py` — `worker_retry_attempts: int = 0` on `RepairConfig`; strict non-negative validation in `load_orchestrator_config`; exposed in `effective_summary`.
- `src/agent_orchestrator/cli.py` — `--agent-retry-attempts N` flag on `run-local`; CLI validation; propagation to `RunConfig` and effective config dict.
- `src/agent_orchestrator/core/local_runner.py` — `_MAX_TURN_RE` compiled regex covering all required markers; `is_retryable_agent_interruption`; `build_retry_prompt`; retry loop with per-attempt logs (`agent-attempt-N.log`), `agent.log` backward-compatible copy, retry TASK.md saved to `run_dir/TASK-retry-N.md`, `worker_retry_count` in result.
- `src/agent_orchestrator/core/mission/runner.py` — `worker_retry_attempts=config.repair.worker_retry_attempts` propagated to `RunConfig`.
- `tests/test_worker_retry.py` — worker retry coverage: unit detection parametrize, success/timeout/generic-nonzero no-retry, max-turn retry succeeds, retry disabled, generic nonzero no-retry, missing required handoff retry, and programmatic retry cap rejection.
- `tests/test_config_loading.py` — config tests for parsing, default zero, negative rejection, and cap rejection.
- `tests/test_run_local_cli_retry.py` — CLI tests for retry flag config override and cap rejection.
- `examples/mission-intake/README.md` — `PYTHONPATH=src python3` → `uv run python` for CLI examples.
- `specs/worker-runner-system.md`, `specs/configuration-system.md`, `specs/agent-role-system.md` — updated to reflect retry semantics distinct from validator repair.
- `docs/TECHNICAL_DEBT.md` — updated TD-011 status.

### Validation run

```
uv run pytest -q           → 366 passed
uv run python -m compileall -q src tests  → OK
git diff --check           → OK
```

### Simplifications applied (post-simplify skill)

- Replaced 5-element `_MAX_TURN_MARKERS` tuple with single compiled `_MAX_TURN_RE` regex.
- Removed redundant docstring from `is_retryable_agent_interruption`.
- Inlined `_repair_max_attempts` temporary variable.
- Hoisted `len(attempt_logs) > 1` guard out of the generator expression.
