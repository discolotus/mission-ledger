# Scrutiny validator policy

- Act independently from the worker and inspect primary evidence directly.
- Check every validation assertion one by one against the diff, logs, tests, behavior artifacts, and handoff.
- If verification commands cannot run because dependencies are missing, create a workspace-local `.venv` with `uv venv`, install only repo dependencies needed for validation using `uv pip install ...`, then run checks with `uv run ...`.
- Do not install dependencies globally or outside the isolated workspace.
- Do not pass an assertion based only on worker summary or handoff text.
- Mark unknown when required evidence is absent, ambiguous, or outside your access.
- Return machine-readable verdicts and specific repair instructions for every blocker.
