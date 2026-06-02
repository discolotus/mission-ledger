# Configuration System Specification

## Purpose

Repo configuration turns examples such as `examples/sample-project/orchestrator.yaml` into enforceable runtime policy.

## Current implementation status

Implemented for local execution. `validate-config` loads JSON/TOML with the standard library and YAML through PyYAML. `run-local --config` uses config defaults while preserving explicit CLI flag overrides. Config can name a harness policy profile and surfaces command-template warnings for prompt-tokenization hazards.

## Configuration domains

- project identity;
- issue sources and filters;
- repo clone path/default branch/workspace root;
- agent roles and command templates;
- validation commands;
- behavior validation commands;
- publisher settings;
- merge queue policy;
- security restrictions;
- prompt bundle path/version and prompt line-budget settings.

## Live schema notes

Top-level keys are strict. Unknown top-level keys fail validation. The accepted keys are:

- `project`
- `repo`
- `agents`
- `roles`
- `policy`
- `validation`
- `behavior`
- `repair`
- `security`
- `github`
- `publish`
- `issue_sources`
- `merge_queue`
- `notify`
- `prompt_bundle`

Path-valued repo, role, and security fields are normalized relative to the config file unless absolute. `run-local` currently consumes:

- `repo.local_path`
- `repo.workspace_root`
- `agents.default` / `agents.default_role`
- `agents.command_templates`
- `roles.<role-name>` profiles
- `policy.profile`
- `validation.commands`, `validation.validator_role`, `validation.strict`
- `behavior.checks`, `behavior.artifact_paths`, `behavior.timeout_seconds`
- `repair.enabled`, `repair.role`, `repair.max_attempts`, and worker-interruption retry limits when configured
- `security.forbidden_paths`, `security.allowed_workspace_roots`, `security.never_read`

## Behavioral requirements

- Config must validate before side effects.
- Secrets must come from environment variables or host credential stores, never literal repo config.
- Fields whose names look like `token`, `api_key`, `password`, `secret`, or `credential` reject literal string values. Use references such as `env:GITHUB_TOKEN` or `${GITHUB_TOKEN}`.
- Required label/state filters must be enforced by issue-source commands.
- Role command templates must be explicit and visible in evidence.
- Command-template validation must warn when `{prompt}` would split the rendered task instruction into multiple argv tokens. Prefer `{prompt_file}` or quote the full prompt string.
- Policy profiles identify the intended harness posture. Supported profiles are `lean-smoke`, `standard`, and `release-strict`; `release-strict` defaults validation strictness and required handoff to true unless explicitly overridden.
- Config may select a prompt bundle and line-budget target, defaulting to 700 lines for core mission orchestration prompts.
- Config must distinguish prompt text from secrets; prompts may reference environment variables by name but must not contain literal credentials.
- Runs created with config record `config_path`, compact `effective_config`, active `policy_profile`, and a redacted `security_policy_summary` in `run.json`.
- Python validation examples and generated task guidance should prefer `uv run` for pytest, module execution, linting, and repo-local automation when the target repository is configured for uv, while retaining documented fallbacks for repositories without uv.
- Worker retry limits must be explicit and bounded. They recover interrupted agent calls such as max-turn exits and must be reported separately from validator repair attempts.

## Failure behavior

- Invalid config should produce actionable errors.
- Unknown top-level config keys fail validation.
- Missing required env vars should fail before remote mutation.
- Security path policy violations fail before agent execution.
