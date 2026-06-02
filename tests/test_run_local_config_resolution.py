import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent


def init_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    (path / "README.md").write_text("# repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "init"], cwd=path, check=True)


def test_run_local_uses_config_defaults_and_records_effective_config(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)
    task = tmp_path / "task.md"
    task.write_text("noop")
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "repo": {"local_path": str(repo), "workspace_root": str(tmp_path / "workspaces")},
        "agents": {"default": "noop"},
        "validation": {"commands": ["git diff --check"]},
        "security": {"allowed_workspace_roots": [str(tmp_path)]},
    }))

    result = subprocess.run(
        [sys.executable, "-m", "agent_orchestrator.cli", "run-local", "--config", str(cfg), "--issue-id", "CFG-1", "--task-file", str(task)],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["agent"] == "noop"
    assert data["config_path"] == str(cfg.resolve())
    assert data["effective_config"]["agent"] == "noop"
    assert data["effective_config"]["agent_max_turns"] == 30
    assert data["security_policy_summary"]["allowed_workspace_roots"] == [str(tmp_path)]


def test_run_local_cli_agent_overrides_config(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)
    task = tmp_path / "task.md"
    task.write_text("noop")
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "repo": {"local_path": str(repo), "workspace_root": str(tmp_path / "workspaces")},
        "agents": {"default": "codex"},
    }))

    result = subprocess.run(
        [sys.executable, "-m", "agent_orchestrator.cli", "run-local", "--config", str(cfg), "--agent", "noop", "--issue-id", "CFG-2", "--task-file", str(task)],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["agent"] == "noop"


def test_run_local_explicit_timeout_and_agent_turns_can_override_config(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)
    task = tmp_path / "task.md"
    task.write_text("noop")
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "repo": {"local_path": str(repo), "workspace_root": str(tmp_path / "workspaces")},
        "roles": {"worker.default": {"agent": "noop", "timeout_seconds": 120, "max_turns": 2}},
    }))

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_orchestrator.cli",
            "run-local",
            "--config",
            str(cfg),
            "--issue-id",
            "CFG-DEFAULT-OVERRIDE",
            "--task-file",
            str(task),
            "--max-seconds",
            "900",
            "--agent-max-turns",
            "6",
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["effective_config"]["max_seconds"] == 900
    assert data["effective_config"]["agent_max_turns"] == 6
    assert data["status"] == "pass"


def test_run_local_cli_agent_max_turns_overrides_larger_default(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)
    task = tmp_path / "task.md"
    task.write_text("noop")
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "repo": {"local_path": str(repo), "workspace_root": str(tmp_path / "workspaces")},
        "agents": {"default": "noop"},
    }))

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_orchestrator.cli",
            "run-local",
            "--config",
            str(cfg),
            "--issue-id",
            "CFG-TURNS-OVERRIDE",
            "--task-file",
            str(task),
            "--agent-max-turns",
            "8",
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["effective_config"]["agent_max_turns"] == 8


def test_run_local_reports_missing_required_values(capsys) -> None:
    from agent_orchestrator import cli

    assert cli.main(["run-local", "--issue-id", "MISSING"]) == 2
    assert "missing required values" in capsys.readouterr().err
