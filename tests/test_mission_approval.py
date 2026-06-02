import json

import pytest

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.artifacts import MissionArtifactError, approve_mission_plan, write_mission_artifacts
from agent_orchestrator.core.planning import build_deterministic_plan


def test_approve_mission_plan_records_approval_and_timeline(tmp_path):
    planned = build_deterministic_plan("# Export CSV\n\n- [ ] Users can export CSV", mission_id="export-csv-v1")
    write_mission_artifacts(tmp_path, planned)

    approval = approve_mission_plan(tmp_path, "export-csv-v1", approved_by="Tanner", notes="go")

    mission = json.loads((tmp_path / "export-csv-v1" / "mission.json").read_text())
    assert mission["approved"] is True
    assert mission["approval"]["approved_by"] == "Tanner"
    assert approval.notes == "go"
    assert "plan_approved" in (tmp_path / "export-csv-v1" / "timeline.md").read_text()


def test_approve_mission_plan_rejects_missing_artifacts(tmp_path):
    (tmp_path / "empty").mkdir()

    with pytest.raises(MissionArtifactError):
        approve_mission_plan(tmp_path, "empty", approved_by="Tanner")


def test_approve_mission_plan_rejects_missing_timeline(tmp_path):
    planned = build_deterministic_plan("# Export CSV\n\n- [ ] Users can export CSV", mission_id="export-csv-v1")
    write_mission_artifacts(tmp_path, planned)
    (tmp_path / "export-csv-v1" / "timeline.md").unlink()

    with pytest.raises(MissionArtifactError):
        approve_mission_plan(tmp_path, "export-csv-v1", approved_by="Tanner")


def test_approve_mission_plan_cli(tmp_path, capsys):
    planned = build_deterministic_plan("# Export CSV\n\n- [ ] Users can export CSV", mission_id="export-csv-v1")
    write_mission_artifacts(tmp_path, planned)

    code = main([
        "approve-mission-plan",
        "--mission-root",
        str(tmp_path),
        "--mission-id",
        "export-csv-v1",
        "--approved-by",
        "Tanner",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["approval"]["approved_by"] == "Tanner"
