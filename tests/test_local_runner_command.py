from __future__ import annotations

import subprocess

from agent_orchestrator.core import local_runner


def test_run_command_closes_stdin_for_noninteractive_agents(tmp_path, monkeypatch):
    seen: dict[str, object] = {}

    def fake_run(args, **kwargs):  # noqa: ANN001, ANN202 - captures subprocess contract shape
        seen["args"] = args
        seen.update(kwargs)

        class Completed:
            returncode = 0

        return Completed()

    monkeypatch.setattr(subprocess, "run", fake_run)

    exit_code, timed_out = local_runner.run_command(
        ["agent", "exec", "do work"],
        tmp_path,
        5,
        tmp_path / "agent.log",
    )

    assert exit_code == 0
    assert timed_out is False
    assert seen["stdin"] is subprocess.DEVNULL
