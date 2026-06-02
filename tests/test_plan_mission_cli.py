import json

from agent_orchestrator.cli import main


def test_plan_mission_cli_dry_run_prints_summary(tmp_path, capsys):
    goal = tmp_path / "goal.md"
    goal.write_text("# Export CSV\n\n- [ ] Users can export filtered rows\n")

    code = main(["plan-mission", "--goal-file", str(goal), "--mission-id", "export-csv-v1"])

    assert code == 0
    out = capsys.readouterr().out
    assert "# Export CSV" in out
    assert "`A001`" in out
    assert not (tmp_path / "_missions").exists()


def test_plan_mission_cli_write_creates_artifacts(tmp_path, capsys):
    goal = tmp_path / "goal.md"
    goal.write_text("# Export CSV\n\n## API\nAdd endpoint.\n\n- [ ] Endpoint returns CSV\n")
    mission_root = tmp_path / "_missions"

    code = main([
        "plan-mission",
        "--goal-file",
        str(goal),
        "--mission-id",
        "export-csv-v1",
        "--mission-root",
        str(mission_root),
        "--write",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "planned"
    assert (mission_root / "export-csv-v1" / "plan.md").exists()
    assert (mission_root / "export-csv-v1" / "feature-tasks" / "F001-api.md").exists()


def test_plan_mission_cli_defaults_mission_id_from_goal_heading(tmp_path, capsys):
    goal = tmp_path / "goal.md"
    goal.write_text("# Export CSV v2!\n\n- [ ] Users can export filtered rows\n")
    mission_root = tmp_path / "_missions"

    code = main([
        "plan-mission",
        "--goal-file",
        str(goal),
        "--mission-root",
        str(mission_root),
        "--write",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "export-csv-v2"
    assert (mission_root / "export-csv-v2" / "mission.json").exists()


def test_plan_mission_cli_rejects_noncanonical_mission_id(tmp_path, capsys):
    goal = tmp_path / "goal.md"
    goal.write_text("Ship it")

    code = main(["plan-mission", "--goal-file", str(goal), "--mission-id", "Export_CSV"])

    err = capsys.readouterr().err
    assert code == 2
    assert "mission_id must be a lowercase folder-safe slug" in err
    assert "suggested: export-csv" in err


def test_plan_mission_cli_rejects_agent_mode(tmp_path, capsys):
    goal = tmp_path / "goal.md"
    goal.write_text("Ship it")

    code = main(["plan-mission", "--goal-file", str(goal), "--mission-id", "m1", "--mode", "agent"])

    assert code == 2
    assert "agent planner mode" in capsys.readouterr().err
