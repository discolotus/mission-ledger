import json
from pathlib import Path
from unittest.mock import patch

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.artifacts import approve_mission_plan, write_mission_artifacts
from agent_orchestrator.core.mission.runner import MissionRunSummary
from agent_orchestrator.core.models import MissionDiscussionPacket
from agent_orchestrator.core.planning import build_deterministic_plan


def _write_config(tmp_path):
    repo = tmp_path / "repo"
    workspace = tmp_path / "workspaces"
    repo.mkdir()
    workspace.mkdir()
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "project": {"name": "demo"},
        "repo": {"local_path": str(repo), "workspace_root": str(workspace)},
        "agents": {"default": "noop"},
    }))
    return cfg


def _write_config_at(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    repo = path.parent / "repo"
    workspace = path.parent / "workspaces"
    repo.mkdir()
    workspace.mkdir()
    path.write_text(json.dumps({
        "project": {"name": "demo"},
        "repo": {"local_path": str(repo), "workspace_root": str(workspace)},
        "agents": {"default": "noop"},
    }))
    return path


def test_run_mission_cli_dry_run_reports_next_feature(tmp_path, capsys):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    code = main([
        "run-mission",
        "--mission-id",
        "m1",
        "--mission-root",
        str(tmp_path / "_missions"),
        "--config",
        str(_write_config(tmp_path)),
        "--dry-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["selected"]["feature_task_id"] == "F001"
    assert "run-local" in payload["message"]


def test_run_mission_cli_discovers_config_in_orchestrator_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    _write_config_at(tmp_path / ".orchestrator" / "orchestrator.yaml")

    code = main([
        "run-mission",
        "--mission-root",
        "_missions",
        "--dry-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "m1"
    assert payload["selected"]["feature_task_id"] == "F001"


def test_run_mission_cli_discovers_config_in_current_directory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    _write_config_at(tmp_path / "orchestrator.json")

    code = main([
        "run-mission",
        "--mission-root",
        "_missions",
        "--dry-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "m1"
    assert payload["selected"]["feature_task_id"] == "F001"


def test_run_mission_cli_reports_missing_auto_config(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    code = main([
        "run-mission",
        "--mission-root",
        "_missions",
        "--dry-run",
    ])

    assert code == 2
    captured = capsys.readouterr()
    assert "no orchestrator config was found" in captured.err
    assert ".orchestrator/orchestrator.yaml" in captured.err
    assert "orchestrator.json" in captured.err


def test_run_mission_cli_infers_single_mission_id(tmp_path, capsys):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    code = main([
        "run-mission",
        "--mission-root",
        str(tmp_path / "_missions"),
        "--config",
        str(_write_config(tmp_path)),
        "--dry-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "m1"
    assert payload["selected"]["feature_task_id"] == "F001"


def test_run_mission_cli_requires_mission_id_when_multiple_missions_exist(tmp_path, capsys):
    write_mission_artifacts(tmp_path / "_missions", build_deterministic_plan("# One\n\n- [ ] A", mission_id="m1"))
    write_mission_artifacts(tmp_path / "_missions", build_deterministic_plan("# Two\n\n- [ ] B", mission_id="m2"))

    code = main([
        "run-mission",
        "--mission-root",
        str(tmp_path / "_missions"),
        "--config",
        str(_write_config(tmp_path)),
    ])

    assert code == 2
    captured = capsys.readouterr()
    assert "multiple missions were found" in captured.err
    assert "m1, m2" in captured.err


def test_run_mission_cli_tui_opens_control_while_running(tmp_path, capsys):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    with (
        patch("agent_orchestrator.core.operator_reply.shutil.which", return_value=None),
        patch("agent_orchestrator.cli.run_mission") as runner,
        patch("agent_orchestrator_tui.mission_control.run_mission_control_tui") as tui,
    ):
        runner.return_value = MissionRunSummary("m1", False, None, status="passed", message="done")
        code = main([
            "run-mission",
            "--mission-root",
            str(tmp_path / "_missions"),
            "--config",
            str(_write_config(tmp_path)),
            "--TUI",
        ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "m1"
    assert payload["dry_run"] is False
    assert payload["status"] == "passed"
    runner.assert_called_once()
    assert runner.call_args.kwargs["mission_id"] == "m1"
    assert runner.call_args.kwargs["dry_run"] is False
    assert runner.call_args.kwargs["max_feature_runs"] is None
    assert callable(runner.call_args.kwargs["run_recorder"])
    assert callable(runner.call_args.kwargs["run_start_recorder"])
    tui.assert_called_once()
    assert tui.call_args.kwargs["mission_id"] == "m1"
    assert callable(tui.call_args.kwargs["start_mission"])
    assert tui.call_args.kwargs["mission_root"] == tmp_path / "_missions"
    assert tui.call_args.kwargs["runs_db"] == tmp_path / "workspaces" / "runs.db"
    assert "operator_reply" in tui.call_args.kwargs
    assert "Mission `m1` is" in tui.call_args.kwargs["operator_reply"]("status")


def test_run_mission_cli_tui_paused_opens_without_running(tmp_path, capsys):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    with (
        patch("agent_orchestrator.core.operator_reply.shutil.which", return_value=None),
        patch("agent_orchestrator.cli.run_mission") as runner,
        patch("agent_orchestrator_tui.mission_control.run_mission_control_tui") as tui,
    ):
        code = main([
            "run-mission",
            "--mission-root",
            str(tmp_path / "_missions"),
            "--config",
            str(_write_config(tmp_path)),
            "--tui",
            "--paused",
        ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "m1"
    assert payload["status"] == "paused"
    assert payload["selected"] is None
    assert "press `s`" in payload["message"]
    runner.assert_not_called()
    tui.assert_called_once()
    assert callable(tui.call_args.kwargs["start_mission"])


def test_run_mission_cli_tui_paused_start_callback_runs_slice(tmp_path, capsys):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    def run_tui(**kwargs):
        assert kwargs["start_mission"]() == "passed: done"

    with (
        patch("agent_orchestrator.core.operator_reply.shutil.which", return_value=None),
        patch("agent_orchestrator.cli.run_mission") as runner,
        patch("agent_orchestrator_tui.mission_control.run_mission_control_tui", side_effect=run_tui),
    ):
        runner.return_value = MissionRunSummary("m1", False, None, status="passed", message="done")
        code = main([
            "run-mission",
            "--mission-root",
            str(tmp_path / "_missions"),
            "--config",
            str(_write_config(tmp_path)),
            "--tui",
            "--paused",
        ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "passed"
    assert payload["message"] == "done"
    runner.assert_called_once()
    assert runner.call_args.kwargs["max_feature_runs"] is None


def test_run_mission_cli_passes_explicit_feature_run_cap(tmp_path, capsys):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    with patch("agent_orchestrator.cli.run_mission") as runner:
        runner.return_value = MissionRunSummary("m1", False, None, status="running", message="done")
        code = main([
            "run-mission",
            "--mission-root",
            str(tmp_path / "_missions"),
            "--config",
            str(_write_config(tmp_path)),
            "--max-feature-runs",
            "1",
        ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "running"
    runner.assert_called_once()
    assert runner.call_args.kwargs["max_feature_runs"] == 1


def test_run_mission_cli_paused_requires_tui(capsys):
    code = main(["run-mission", "--paused"])

    assert code == 2
    assert "--paused requires --tui" in capsys.readouterr().err


def test_run_mission_cli_default_write_refuses_unapproved_mission(tmp_path, capsys):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    write_mission_artifacts(tmp_path / "_missions", planned)

    code = main([
        "run-mission",
        "--mission-id",
        "m1",
        "--mission-root",
        str(tmp_path / "_missions"),
        "--config",
        str(_write_config(tmp_path)),
    ])

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["message"].startswith("mission is not approved")


def test_run_mission_cli_dry_run_blocks_progress_when_repair_is_pending(tmp_path, capsys):
    discussion_path = Path(__file__).parent.parent / "examples/mission-intake/terminal-pomodoro-v1.discussion.json"
    packet = MissionDiscussionPacket.from_json(json.loads(discussion_path.read_text(encoding="utf-8")))
    planned = build_deterministic_plan(
        packet.goal,
        mission_id="terminal-pomodoro-v1",
        source=f"discussion:{discussion_path}",
        discussion=packet,
    )
    mission_root = tmp_path / "_missions"
    mission_dir = mission_root / "terminal-pomodoro-v1"
    write_mission_artifacts(mission_root, planned)
    approve_mission_plan(mission_root, "terminal-pomodoro-v1", approved_by="tester")

    milestones_path = mission_dir / "milestones.json"
    milestones_doc = json.loads(milestones_path.read_text(encoding="utf-8"))
    milestones_doc["milestones"][0]["status"] = "needs_repair"
    milestones_path.write_text(json.dumps(milestones_doc, indent=2) + "\n", encoding="utf-8")

    features_path = mission_dir / "feature-tasks.json"
    features_doc = json.loads(features_path.read_text(encoding="utf-8"))
    features_doc["feature_tasks"][0]["status"] = "needs_repair"
    features_path.write_text(json.dumps(features_doc, indent=2) + "\n", encoding="utf-8")

    code = main([
        "run-mission",
        "--mission-id",
        "terminal-pomodoro-v1",
        "--mission-root",
        str(mission_root),
        "--config",
        str(_write_config(tmp_path)),
        "--dry-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["selected"] is None
    assert payload["message"] == "no runnable feature tasks"
