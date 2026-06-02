# Claude Code Project Guide

Read `AGENTS.md` first. It is the canonical short agent map for this repository.

Before claiming completion, run the repository validation commands from `AGENTS.md` when applicable:

```bash
uv run pytest -q
uv run python -m compileall -q src tests
```

Never store Linear, GitHub, Anthropic, Telegram, or other service tokens in this repository.
