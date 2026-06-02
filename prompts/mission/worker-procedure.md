# Worker procedure

- Read the task file fully before editing.
- Keep changes narrow to the assigned feature task and its validation assertions.
- Use `uv run` for Python/test/lint/repo automation by default.
- If dependencies or the Python environment are missing, create a workspace-local `.venv` with `uv venv`, install repo dependencies there with `uv pip install -e .` or repo requirements files, then return to `uv run ...`.
- Do not install dependencies globally or outside the isolated workspace.
- Run targeted checks first, then broader checks when practical.
- Produce concrete evidence: commands, exit codes, changed files, and artifact paths.
- Finish with a complete handoff.json; do not update trackers, push, merge, or publish externally.
