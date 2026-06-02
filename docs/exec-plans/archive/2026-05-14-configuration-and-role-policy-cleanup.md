# Configuration and Role Policy Cleanup Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

> **Archive status:** Completed and merged in PR #24 on 2026-05-14.


**Goal:** Turn repository orchestration configuration and role-specific agent policy from examples/design intent into validated, live behavior used by the CLI.

**Architecture:** Add a small config loader under `core/config.py`, thread a resolved `OrchestratorConfig` into CLI commands, and resolve planner/worker/validator/repair/merge roles through config before falling back to explicit CLI flags. Keep secrets as environment references only. This is the immediate cleanup slice because it removes flag sprawl before mission orchestration adds more commands.

**Tech Stack:** Python dataclasses, stdlib `json`/`tomllib`, optional PyYAML only if already available, pytest, existing CLI/adapters.

**Related debt:** [TD-009](../../TECHNICAL_DEBT.md#td-009--no-model-role-specialization), [TD-011](../../TECHNICAL_DEBT.md#td-011--repository-config-exists-as-design-intent-not-live-behavior).
**Related specs:** [`specs/configuration-system.md`](../../../specs/configuration-system.md), [`specs/agent-role-system.md`](../../../specs/agent-role-system.md), [`specs/operator-control-system.md`](../../../specs/operator-control-system.md).

---

## Current baseline

- `examples/sample-project/orchestrator.yaml` documents desired repo policy.
- `run-local` / `run-github` mostly depend on explicit flags.
- Agent adapters are selected by one agent name per invocation.
- Validator and repair flags exist, but there is no role profile resolution.
- Secrets policy exists as prose; config loading does not enforce it.

## Target behavior

A user can run:

```bash
PYTHONPATH=src python3 -m agent_orchestrator.cli run-local \
  --config examples/sample-project/orchestrator.yaml \
  --issue-id LOCAL-001 \
  --task-file examples/tasks/noop.md
```

and the CLI resolves:

- repo path;
- workspace root;
- default worker role;
- validator role;
- validation commands;
- behavior checks/artifacts;
- security forbidden paths;
- publish targets;
- repair policy.

Explicit CLI flags override config values and are reflected in `run.json` as the effective config summary.

## Non-goals

- Do not implement the mission planner here.
- Do not add a remote config service.
- Do not store secrets in config.
- Do not require YAML if a safe parser is unavailable; TOML/JSON fallback is acceptable for v0.

## Task 1: Add config model tests

**Objective:** Define the effective config shape before implementing loader behavior.

**Files:**
- Create: `tests/test_config_models.py`
- Create/modify: `src/agent_orchestrator/core/config.py`

**Steps:**
1. Write tests for `RoleConfig`, `ValidationConfig`, `BehaviorConfig`, `RepairConfig`, and `OrchestratorConfig` serialization.
2. Include defaults for missing optional fields.
3. Assert secret-looking literal values are rejected in config fields such as `token`, `api_key`, `password`.
4. Run: `PYTHONPATH=src python3 -m pytest tests/test_config_models.py -q`.
5. Expected first run: fail because `core/config.py` does not exist.

## Task 2: Implement stdlib-first config loading

**Objective:** Load TOML/JSON directly and YAML only through an optional parser.

**Files:**
- Create: `src/agent_orchestrator/core/config.py`
- Test: `tests/test_config_loading.py`

**Steps:**
1. Implement `load_orchestrator_config(path: Path) -> OrchestratorConfig`.
2. Support `.json` and `.toml` with stdlib.
3. Support `.yaml` / `.yml` only if `yaml` import succeeds; otherwise return a clear error telling the operator to install PyYAML or use TOML/JSON.
4. Normalize relative paths relative to the config file directory unless explicitly absolute.
5. Reject unknown top-level keys by default.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_config_loading.py -q`.

## Task 3: Add `validate-config` CLI command

**Objective:** Let operators validate config without running an agent.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_config_cli.py`

**Steps:**
1. Add `validate-config --config <path> [--json]`.
2. On success, print config path, resolved repo path, role names, validation command count, behavior check count, and warnings.
3. On failure, exit non-zero and print exact field errors.
4. Add tests using a temp config file and `capsys`/CLI entrypoint helpers.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_config_cli.py -q`.

## Task 4: Thread config into `run-local`

**Objective:** Make config provide defaults while preserving explicit flag overrides.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Modify: `src/agent_orchestrator/core/models.py`
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Test: `tests/test_run_local_config_resolution.py`

**Steps:**
1. Add `--config` to `run-local`.
2. Resolve effective repo/workspace/task/agent/validator/repair/behavior fields before constructing `RunConfig`.
3. Add `config_path` and compact `effective_config` to `RunResult` JSON.
4. Test config defaults, CLI overrides, and missing required values.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_run_local_config_resolution.py -q`.

## Task 5: Resolve role-specific agents

**Objective:** Make roles first-class: worker, validator, repair, planner, behavior, merge reviewer.

**Files:**
- Modify: `src/agent_orchestrator/core/config.py`
- Modify: `src/agent_orchestrator/agents/adapters.py` if role resolution needs adapter metadata
- Test: `tests/test_role_resolution.py`

**Steps:**
1. Implement `resolve_role(config, role_name, explicit_agent=None)`.
2. Support role aliases such as `worker.default`, `validator.scrutiny`, `repair.default`.
3. Include command template/model/provider/timeout/max_turns fields where present.
4. Enforce that a role cannot request a forbidden home/workdir or secret path.
5. Test fallback to CLI agent, configured role, and unknown role errors.
6. Run: `PYTHONPATH=src python3 -m pytest tests/test_role_resolution.py -q`.

## Task 6: Apply security path policy
- prompt bundle path/version/checksum and 700-line target reporting

**Objective:** Prevent config from silently authorizing unsafe reads/writes.

**Files:**
- Modify: `src/agent_orchestrator/core/config.py`
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Test: `tests/test_config_security_policy.py`

**Steps:**
1. Add `security.forbidden_paths` and `security.allowed_workspace_roots` to config.
2. Check resolved repo/workspace/task/artifact paths against forbidden path prefixes.
3. Fail before agent execution if policy is violated.
4. Record policy summary in `run.json` without listing secrets.
5. Run: `PYTHONPATH=src python3 -m pytest tests/test_config_security_policy.py -q`.

## Task 7: Update examples and docs

**Objective:** Keep the repo map and examples aligned with live behavior.

**Files:**
- Modify: `examples/sample-project/orchestrator.yaml`
- Modify: `README.md`
- Modify: `specs/configuration-system.md`
- Modify: `specs/agent-role-system.md`

**Steps:**
1. Update example config to match the implemented schema.
2. Add a short README example for `validate-config` and `run-local --config`.
3. Update specs with any schema decisions made during implementation.
4. Run markdown local link validation.

## Final verification

Run:

```bash
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m compileall src tests
```

Expected: all tests pass; `validate-config` succeeds on the dogfood config; a noop `run-local --config ...` produces `run.json` with effective config and role resolution.

## Implementation status notes

- Added live config models and loader in `src/agent_orchestrator/core/config.py`.
- Added strict top-level key validation, stdlib JSON/TOML parsing, optional YAML parsing, relative path normalization, secret-looking literal rejection, role resolution, and security path policy enforcement.
- Added `validate-config --config <path> [--json]`.
- Threaded `--config` into `run-local`; explicit CLI flags override config defaults.
- `RunResult.to_json()` now records `config_path`, compact `effective_config`, and redacted `security_policy_summary`.
- Added focused tests: `tests/test_config_models.py`, `tests/test_config_loading.py`, `tests/test_config_cli.py`, `tests/test_run_local_config_resolution.py`, `tests/test_role_resolution.py`, and `tests/test_config_security_policy.py`.
- Updated `examples/sample-project/orchestrator.yaml`, `README.md`, `specs/configuration-system.md`, and `specs/agent-role-system.md` to reflect live behavior.
