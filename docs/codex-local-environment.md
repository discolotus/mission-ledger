# Codex local environment scripts

This repo is Python-first and uses `uv`. For Codex App local environments, use these scripts in the project’s Codex settings:

- Setup script: `scripts/codex/setup.sh`
- Cleanup script: `scripts/codex/cleanup.sh`

## Why these scripts look this way

Relevant Codex docs checked:

- [Local environments](https://developers.openai.com/codex/app/local-environments): setup scripts run automatically when Codex creates a new worktree at the start of a new thread. They should install dependencies or run build/setup commands needed by the worktree. Codex stores local-environment config under `.codex/` when exported from the app.
- [Cloud environments](https://developers.openai.com/codex/cloud/environments): setup scripts run before the agent phase; exported shell variables do not persist into the agent phase. Persistent non-secret variables belong in environment settings or shell startup files. Setup runs with internet access; the agent phase may not.
- The official local-environment page currently documents setup scripts and actions, not cleanup semantics. Treat cleanup as best-effort, idempotent, and workspace-local; do not rely on it to release shared host resources.

## Setup behavior

`scripts/codex/setup.sh`:

1. Fails clearly if `uv` is unavailable.
2. Runs `uv sync --frozen` so the worktree uses `uv.lock` without rewriting dependency resolution.
3. Runs cheap smoke checks:
   - `uv run python -m compileall -q src tests`
   - `uv run agent-orchestrator --help >/dev/null`
4. Prints the normal validation commands agents should run after making changes.

The setup script deliberately does **not** run the full test suite on every new Codex thread. Agents should run targeted tests while editing and the full suite before claiming completion.

## Cleanup behavior

`scripts/codex/cleanup.sh` removes only reproducible, workspace-local generated state:

- `.venv`
- pytest/ruff/mypy/coverage caches
- build/dist/egg-info output
- Python `__pycache__` directories
- local orchestrator artifacts: `_runs`, `_missions`, `runs.db`

Do not put secrets, tokens, database drops, port-registry updates, or shared host cleanup in this script unless the corresponding setup script creates those resources and the cleanup operation is safe to run repeatedly. Codex cleanup may be delayed or skipped, so setup should avoid creating external resources whenever possible.

## Suggested Codex actions

Useful app actions for the Codex top bar:

```bash
uv run pytest -q
```

```bash
uv run python -m compileall -q src tests
```

```bash
uv run agent-orchestrator --help
```
