#!/usr/bin/env bash
# Codex local-environment setup script for agent-orchestrator worktrees.
#
# Codex docs: setup scripts run when a new local worktree/thread starts. They
# should install/build what the worktree needs, be idempotent, and avoid relying
# on exported environment variables because cloud setup scripts run in a separate
# shell from the agent phase.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  cat >&2 <<'EOF'
Codex setup requires `uv` for this Python-first repo.
Install uv outside this worktree, then rerun setup:
  curl -LsSf https://astral.sh/uv/install.sh | sh
EOF
  exit 127
fi

# Keep dependencies local to the Codex worktree. `uv sync --frozen` uses uv.lock
# and avoids silently rewriting dependency resolution during environment setup.
uv sync --frozen

# Cheap smoke checks catch broken setup without spending a full test-suite run on
# every new Codex thread. Agents should still run targeted/full tests for changes.
uv run python -m compileall -q src tests
uv run agent-orchestrator --help >/dev/null

cat <<'EOF'
Codex setup complete.
Recommended validation commands:
  uv run pytest -q
  uv run python -m compileall -q src tests
EOF
