import json
from pathlib import Path

from agent_orchestrator import cli


def test_validate_config_success_text(tmp_path: Path, capsys) -> None:
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "project": {"name": "demo"},
        "repo": {"local_path": "repo", "workspace_root": "workspaces"},
        "agents": {"default": "noop"},
        "validation": {"commands": ["git diff --check", "python3 -m compileall src"]},
    }))

    assert cli.main(["validate-config", "--config", str(cfg)]) == 0
    out = capsys.readouterr().out
    assert "config:" in out
    assert "roles: worker.default" in out
    assert "validation_commands: 2" in out


def test_init_writes_valid_default_yaml(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / ".orchestrator" / "orchestrator.yaml"

    assert cli.main(["init", "--config", str(cfg), "--defaults"]) == 0

    out = capsys.readouterr().out
    assert f"wrote {cfg}" in out
    assert cli.main(["validate-config", "--config", str(cfg)]) == 0
    text = cfg.read_text(encoding="utf-8")
    assert "project:" in text
    assert "local_path: .." in text
    assert "workspace_root: ../.agent-orchestrator-workspaces" in text
    assert "validator.scrutiny:" in text
    assert "merge_queue:" in text
    assert "enabled: true" in text
    assert "integration_root: ../.agent-orchestrator-workspaces/_integration" in text
    loaded = cli.load_orchestrator_config(cfg)
    assert loaded.validation.strict is True
    assert loaded.repair.enabled is True
    assert loaded.repair.role == "repair.default"
    assert loaded.merge_queue.enabled is True


def test_init_refuses_to_overwrite_without_force(tmp_path: Path, capsys) -> None:
    cfg = tmp_path / "orchestrator.yaml"
    cfg.write_text("project:\n  name: existing\n", encoding="utf-8")

    assert cli.main(["init", "--config", str(cfg), "--defaults"]) == 2

    assert "pass --force to overwrite" in capsys.readouterr().err
    assert cfg.read_text(encoding="utf-8") == "project:\n  name: existing\n"


def test_init_interactive_answers_shape_policy(tmp_path: Path, monkeypatch, capsys) -> None:
    cfg = tmp_path / "orchestrator.yaml"
    answers = iter(
        [
            "demo",
            ".",
            ".ao-workspaces",
            "release-strict",
            "noop",
            "5",
            "uv run pytest -q; uv run python -m compileall -q src tests",
            "noop-validator",
            "y",
            "n",
            "owner/repo",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    assert cli.main(["init", "--config", str(cfg)]) == 0

    assert "wrote" in capsys.readouterr().out
    loaded = cli.load_orchestrator_config(cfg)
    assert loaded.project_name == "demo"
    assert loaded.policy_profile == "release-strict"
    assert loaded.validation.strict is True
    assert loaded.validation.commands == (
        "uv run pytest -q",
        "uv run python -m compileall -q src tests",
    )


def test_validate_config_success_json(tmp_path: Path, capsys) -> None:
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text('{"project":{"name":"demo"},"agents":{"default":"noop"}}')

    assert cli.main(["validate-config", "--config", str(cfg), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["project_name"] == "demo"
    assert data["policy_profile"] == "standard"
    assert data["roles"] == ["worker.default"]


def test_validate_config_surfaces_command_template_warnings(tmp_path: Path, capsys) -> None:
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "project": {"name": "demo"},
        "roles": {
            "worker.default": {
                "agent": "codex",
                "command_template": "codex exec --cd {workspace} {prompt}",
            }
        },
    }))

    assert cli.main(["validate-config", "--config", str(cfg), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "unquoted {prompt}" in data["warnings"][0]


def test_validate_config_failure(capsys, tmp_path: Path) -> None:
    cfg = tmp_path / "bad.json"
    cfg.write_text('{"bad": true}')

    assert cli.main(["validate-config", "--config", str(cfg)]) == 2
    assert "unknown top-level" in capsys.readouterr().err


def test_validate_config_malformed_json_reports_config_error(capsys, tmp_path: Path) -> None:
    cfg = tmp_path / "malformed.json"
    cfg.write_text('{"project":')

    assert cli.main(["validate-config", "--config", str(cfg)]) == 2
    err = capsys.readouterr().err
    assert "config error: failed to parse" in err
    assert "Traceback" not in err


def test_validate_config_malformed_yaml_reports_config_error(capsys, tmp_path: Path) -> None:
    cfg = tmp_path / "malformed.yaml"
    cfg.write_text("project: [\n")

    assert cli.main(["validate-config", "--config", str(cfg)]) == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert (
        "config error: failed to parse" in err
        or "YAML config requires PyYAML" in err
    )
