import json
from pathlib import Path
from unittest.mock import patch

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.runner import MissionRunSummary


def _write_config(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    workspace = tmp_path / "workspaces"
    repo.mkdir()
    workspace.mkdir()
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(
        json.dumps({
            "project": {"name": "demo"},
            "repo": {"local_path": str(repo), "workspace_root": str(workspace)},
            "agents": {"default": "noop"},
        }),
        encoding="utf-8",
    )
    return cfg


def test_start_cli_plans_and_approves_from_goal_text_without_config(tmp_path, capsys):
    mission_root = tmp_path / "_missions"

    code = main([
        "start",
        "--quick",
        "Ship CSV export",
        "--mission-root",
        str(mission_root),
        "--no-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "ship-csv-export"
    assert payload["status"] == "approved"
    assert "ao run-mission" in payload["next"]

    mission_dir = mission_root / "ship-csv-export"
    mission = json.loads((mission_dir / "mission.json").read_text(encoding="utf-8"))
    assert mission["approved"] is True
    assert mission["approval"]["approved_by"]
    assert (mission_dir / "feature-tasks" / "F001-ship-csv-export.md").exists()


def test_start_cli_can_run_first_slice_without_tui(tmp_path, capsys):
    mission_root = tmp_path / "_missions"
    config = _write_config(tmp_path)

    with patch("agent_orchestrator.cli.run_mission") as runner:
        runner.return_value = MissionRunSummary(
            "ship-csv-export",
            False,
            None,
            status="running",
            message="mission advanced",
        )
        code = main([
            "start",
            "--quick",
            "Ship CSV export",
            "--mission-id",
            "ship-csv-export",
            "--mission-root",
            str(mission_root),
            "--config",
            str(config),
            "--no-tui",
        ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "started"
    assert payload["run"]["message"] == "mission advanced"
    runner.assert_called_once()
    assert runner.call_args.kwargs["mission_id"] == "ship-csv-export"
    assert runner.call_args.kwargs["dry_run"] is False
    assert runner.call_args.kwargs["max_feature_runs"] == 1


def test_start_cli_defaults_to_tui_run_when_configured(tmp_path, capsys):
    mission_root = tmp_path / "_missions"
    config = _write_config(tmp_path)

    with patch("agent_orchestrator.commands.mission._run_mission_with_tui") as tui:
        tui.return_value = MissionRunSummary(
            "ship-csv-export",
            False,
            None,
            status="running",
            message="mission advanced",
        )
        code = main([
            "start",
            "--quick",
            "Ship CSV export",
            "--mission-id",
            "ship-csv-export",
            "--mission-root",
            str(mission_root),
            "--config",
            str(config),
        ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "started"
    tui.assert_called_once()
    assert tui.call_args.kwargs["mission_id"] == "ship-csv-export"
    assert tui.call_args.kwargs["max_feature_runs"] == 1


def test_start_cli_default_run_requires_config_before_writing(tmp_path, capsys):
    mission_root = tmp_path / "_missions"

    code = main([
        "start",
        "--quick",
        "Ship CSV export",
        "--mission-root",
        str(mission_root),
    ])

    assert code == 2
    assert "no orchestrator config was found" in capsys.readouterr().err
    assert not mission_root.exists()


def test_start_cli_defaults_to_guided_pi_intake(capsys):
    code = main([
        "start",
        "Ship CSV export",
        "--mission-id",
        "ship-csv-export",
        "--repo",
        "/tmp/project",
        "--config",
        ".orchestrator/orchestrator.yaml",
        "--print-command",
    ])

    output = capsys.readouterr().out
    assert code == 0
    assert output.startswith("pi ")
    assert "--append-system-prompt" in output
    assert "Guided start contract" in output
    assert "Push back on vague goals" in output
    assert "Repository: /tmp/project" in output
    assert "Initial goal: Ship CSV export" in output
    assert "Requested mission id: ship-csv-export" in output


def test_start_cli_guided_mode_accepts_no_initial_goal(capsys):
    code = main(["start", "--print-command"])

    output = capsys.readouterr().out
    assert code == 0
    assert "No goal was provided yet" in output
    assert "confirm the project folder" in output


def test_start_cli_guided_mode_rejects_multiple_sources(tmp_path, capsys):
    goal = tmp_path / "goal.md"
    goal.write_text("# Ship CSV export\n", encoding="utf-8")

    code = main([
        "start",
        "Ship CSV export",
        "--goal-file",
        str(goal),
        "--print-command",
    ])

    assert code == 2
    assert "provide at most one start source" in capsys.readouterr().err
