import json

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import DiscoveredIssue, FeatureTaskRecord, MilestoneRecord, ValidationAssertion


def seed_mission(tmp_path):
    store = MissionStateStore(tmp_path / "_missions", "mission-1")
    store.save_mission({"title": "Export CSV", "goal": "ship export"})
    store.save_mission_state({"status": "running", "current_milestone_id": "M001"})
    store.save_milestones((MilestoneRecord(milestone_id="M001", title="MVP", objective="Export CSV", feature_task_ids=("F001",)),))
    store.save_feature_tasks((FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV endpoint"),))
    store.save_validation_contract((ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="pass"),))
    store.save_discovered_issues((DiscoveredIssue(issue_id="DI-001", mission_id="mission-1", source_type="handoff", source_ref="risk", title="Timeout", description="May timeout", blocking=True),))
    return tmp_path / "_missions"


def test_mission_summary_text_and_json(tmp_path, capsys) -> None:
    mission_root = seed_mission(tmp_path)

    assert main(["mission-summary", "--mission-id", "mission-1", "--mission-root", str(mission_root)]) == 0
    text = capsys.readouterr().out
    assert "Mission Status" in text
    assert "Blocking discovered issues" in text
    assert "DI-001" in text

    assert main(["mission-summary", "--mission-id", "mission-1", "--mission-root", str(mission_root), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["mission_id"] == "mission-1"
    assert data["blocking_issue_count"] == 1


def test_mission_summary_missing_mission_returns_error(tmp_path, capsys) -> None:
    assert main(["mission-summary", "--mission-id", "missing", "--mission-root", str(tmp_path)]) == 2
    assert "mission-summary error" in capsys.readouterr().err
