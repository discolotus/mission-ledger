"""CLI coverage for worker retry attempt policy."""

from __future__ import annotations

import json
from pathlib import Path

from agent_orchestrator import cli
from agent_orchestrator.core.models import RunResult


def _task_file(tmp_path: Path) -> Path:
    task = tmp_path / "TASK.md"
    task.write_text("Do the thing.")
    return task


def _config_file(tmp_path: Path, retry_attempts: int) -> Path:
    config = tmp_path / "orchestrator.json"
    config.write_text(
        json.dumps(
            {
                "project": {"name": "retry-cli-test"},
                "repo": {"local_path": str(tmp_path), "workspace_root": str(tmp_path / "ws")},
                "agents": {"default": "noop"},
                "repair": {"worker_retry_attempts": retry_attempts},
            }
        )
    )
    return config


def test_run_local_cli_retry_flag_overrides_config(tmp_path: Path, monkeypatch) -> None:
    captured = {}

    def fake_run_local(config):
        captured["worker_retry_attempts"] = config.worker_retry_attempts
        return RunResult(
            issue=config.issue,
            agent=config.agent,
            status="pass",
            workspace=tmp_path / "workspace",
            run_dir=tmp_path / "run",
            branch="runner/test",
            base_sha="base",
            head_sha="head",
            command=("noop",),
            agent_exit_code=0,
            timed_out=False,
            validation={},
            diff_stat="",
            changed_files=(),
        )

    monkeypatch.setattr(cli, "run_local", fake_run_local)

    code = cli.main(
        [
            "run-local",
            "--config",
            str(_config_file(tmp_path, retry_attempts=1)),
            "--issue-id",
            "CLI-1",
            "--task-file",
            str(_task_file(tmp_path)),
            "--agent-retry-attempts",
            "2",
        ]
    )

    assert code == 0
    assert captured["worker_retry_attempts"] == 2


def test_run_local_cli_retry_flag_above_cap_rejected(tmp_path: Path, capsys) -> None:
    code = cli.main(
        [
            "run-local",
            "--config",
            str(_config_file(tmp_path, retry_attempts=1)),
            "--issue-id",
            "CLI-1",
            "--task-file",
            str(_task_file(tmp_path)),
            "--agent-retry-attempts",
            "4",
        ]
    )

    captured = capsys.readouterr()
    assert code == 2
    assert "--agent-retry-attempts must be <= 3" in captured.err
