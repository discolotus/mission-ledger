#!/usr/bin/env bash
# Codex local-environment cleanup script for agent-orchestrator worktrees.
#
# Keep this idempotent and workspace-local. Do not assume cleanup always runs,
# and do not rely on it for external resources or shared host state.

set -euo pipefail
shopt -s globstar nullglob

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# Remove generated local dependency/build/test state only. These paths are all
# ignored or reproducible from source + uv.lock.
rm -rf \
  .venv \
  .pytest_cache \
  .ruff_cache \
  .mypy_cache \
  .coverage \
  htmlcov \
  build \
  dist \
  src/*.egg-info \
  *.egg-info \
  __pycache__ \
  ./**/__pycache__

# Remove agent-orchestrator run artifacts that may be produced during Codex
# experimentation inside the worktree. Durable evidence should be copied out or
# published before cleanup.
rm -rf _runs runs.db _missions

# Avoid failing cleanup on partially-created or already-deleted worktrees.
true
