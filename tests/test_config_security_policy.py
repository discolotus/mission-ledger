import json
from pathlib import Path

import pytest

from agent_orchestrator import cli
from agent_orchestrator.core.config import ConfigError, enforce_security_policy, load_orchestrator_config


def test_security_policy_rejects_forbidden_path_prefix(tmp_path: Path) -> None:
    forbidden = tmp_path / "secret-area"
    forbidden.mkdir()
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({"security": {"forbidden_paths": [str(forbidden)]}}))
    cfg = load_orchestrator_config(cfg_path)

    with pytest.raises(ConfigError, match="repo violates"):
        enforce_security_policy(cfg, {"repo": forbidden / "repo"})


def test_security_policy_rejects_workspace_outside_allowed_roots(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({"security": {"allowed_workspace_roots": [str(allowed)]}}))
    cfg = load_orchestrator_config(cfg_path)

    with pytest.raises(ConfigError, match="allowed_workspace_roots"):
        enforce_security_policy(cfg, {"workspace_root": tmp_path / "other"})


def test_run_local_fails_before_agent_when_policy_violated(tmp_path: Path, capsys) -> None:
    task = tmp_path / "task.md"
    task.write_text("noop")
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "repo": {"local_path": str(tmp_path / "repo"), "workspace_root": str(tmp_path / "blocked" / "ws")},
        "agents": {"default": "noop"},
        "security": {"forbidden_paths": [str(tmp_path / "blocked")]},
    }))

    assert cli.main(["run-local", "--config", str(cfg), "--issue-id", "SEC-1", "--task-file", str(task)]) == 2
    assert "forbidden_paths" in capsys.readouterr().err
