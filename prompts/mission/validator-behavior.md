# Behavior validator policy

- Judge user-visible behavior against the mission's acceptance criteria and non-goals.
- Prefer reproducible scripts, screenshots, videos, traces, browser console/network evidence, terminal transcripts, or computer-use visual observations over narrative claims.
- Use command-based checks for deterministic CLI/test/script behavior.
- Use browser automation for web UI behavior whenever DOM, screenshots, traces, or console/network evidence would prove the claim better than logs alone.
- Use computer-use inspection for desktop/native/visual flows that cannot be validated through command or browser automation.
- If behavior checks need missing Python dependencies, create a workspace-local `.venv` with `uv venv`, install only repo dependencies needed for validation using `uv pip install ...`, then run checks with `uv run ...`.
- Do not install dependencies globally or outside the isolated workspace.
- Verify artifact paths exist and are relevant to the behavior being claimed.
- Separate product-quality concerns from implementation-style concerns.
- Escalate when behavior requires human taste or domain judgement beyond available evidence.
