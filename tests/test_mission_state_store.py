import json

import pytest

from agent_orchestrator.core.mission.state import MissionStateError, MissionStateStore
from agent_orchestrator.core.models import DiscoveredIssue, FeatureTaskRecord, LifecycleEvent, MilestoneRecord, ValidationAssertion


def test_mission_state_store_creates_loads_and_updates_indexes(tmp_path):
    store = MissionStateStore(tmp_path, "export-csv-v1")
    store.save_mission({"title": "Export CSV", "goal": "ship export"})
    store.save_mission_state({"status": "planned", "current_milestone_id": "M001"})
    store.save_milestones((MilestoneRecord(milestone_id="M001", title="MVP", objective="Export CSV", feature_task_ids=("F001",)),))
    store.save_feature_tasks((FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV endpoint"),))
    store.save_validation_contract((ValidationAssertion(id="A001", statement="CSV downloads", source="plan"),))
    store.save_discovered_issues((DiscoveredIssue(issue_id="DI-001", mission_id="export-csv-v1", source_type="handoff", source_ref="risk", title="Timeout", description="May timeout"),))

    assert store.load_mission()["mission_id"] == "export-csv-v1"
    assert store.load_mission_state()["status"] == "planned"
    assert store.load_milestones()[0].milestone_id == "M001"
    assert store.load_feature_tasks()[0].feature_task_id == "F001"
    assert store.load_validation_contract()[0].id == "A001"
    assert store.load_discovered_issues()[0].issue_id == "DI-001"


def test_mission_state_store_rejects_unsafe_mission_ids(tmp_path):
    with pytest.raises(ValueError, match="safe single path segment"):
        MissionStateStore(tmp_path, "../escape")
    with pytest.raises(ValueError, match="safe single path segment"):
        MissionStateStore(tmp_path, "/absolute")


def test_mission_state_store_rejects_corrupt_json_and_duplicate_ids(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    store.ensure()
    (store.path / "mission.json").write_text("{not json")
    with pytest.raises(MissionStateError, match="invalid JSON"):
        store.load_mission()

    dup = MilestoneRecord(milestone_id="M001", title="One", objective="test")
    with pytest.raises(MissionStateError, match="duplicate milestone_id"):
        store.save_milestones((dup, dup))


def test_mission_state_store_rejects_non_object_json(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    store.ensure()
    (store.path / "mission.json").write_text("[]")

    with pytest.raises(MissionStateError, match="must contain a JSON object"):
        store.load_mission()


def test_mission_state_store_rejects_duplicate_ids_on_load(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    store.ensure()
    (store.path / "discovered-issues.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "mission_id": "mission-1",
                "issues": [
                    {"issue_id": "DI-001", "mission_id": "mission-1", "source_type": "handoff", "title": "one"},
                    {"issue_id": "DI-001", "mission_id": "mission-1", "source_type": "handoff", "title": "two"},
                ],
            }
        )
    )

    with pytest.raises(MissionStateError, match="duplicate issue_id"):
        store.load_discovered_issues()


def test_mission_state_store_rejects_missing_required_ids_and_cross_mission_issues(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    store.ensure()
    (store.path / "milestones.json").write_text(json.dumps({"schema_version": "1", "mission_id": "mission-1", "milestones": [{"title": "No id"}]}))
    with pytest.raises(MissionStateError, match="invalid milestone record"):
        store.load_milestones()

    (store.path / "discovered-issues.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "mission_id": "mission-1",
                "issues": [{"issue_id": "DI-001", "mission_id": "other", "source_type": "handoff", "title": "Wrong mission"}],
            }
        )
    )
    with pytest.raises(MissionStateError, match="another mission_id"):
        store.load_discovered_issues()


def test_mission_state_store_rejects_invalid_status_and_boolean_json(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    store.ensure()
    (store.path / "discovered-issues.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "mission_id": "mission-1",
                "issues": [
                    {
                        "issue_id": "DI-001",
                        "mission_id": "mission-1",
                        "source_type": "handoff",
                        "title": "Bad status",
                        "status": "definitely-not-real",
                    }
                ],
            }
        )
    )
    with pytest.raises(MissionStateError, match="invalid discovered issue record"):
        store.load_discovered_issues()

    (store.path / "discovered-issues.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "mission_id": "mission-1",
                "issues": [
                    {
                        "issue_id": "DI-001",
                        "mission_id": "mission-1",
                        "source_type": "handoff",
                        "title": "Bad boolean",
                        "blocking": "false",
                    }
                ],
            }
        )
    )
    with pytest.raises(MissionStateError, match="invalid discovered issue record"):
        store.load_discovered_issues()


def test_append_event_updates_timeline_and_events_json(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    event = LifecycleEvent(
        event_id="E001",
        timestamp="2026-05-14T00:00:00Z",
        actor="host",
        event_type="mission_created",
        new_status="planned",
        summary="Mission created",
    )

    timeline = store.append_event(event)
    events = json.loads((store.path / "events.json").read_text())

    assert timeline.read_text().startswith("- 2026-05-14")
    assert events["events"][0]["event_id"] == "E001"


def test_store_records_feature_progress_and_issue_refs(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    store.save_mission({"title": "Mission", "goal": "ship"})
    store.save_mission_state({"status": "approved"})
    store.save_milestones(
        (MilestoneRecord(milestone_id="M001", title="MVP", objective="ship", feature_task_ids=("F001",)),)
    )
    store.save_feature_tasks(
        (FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Task", scope="ship"),)
    )

    store.record_feature_started(milestone_id="M001", feature_task_id="F001")
    store.set_feature_status("F001", "passed", run_id="run-1")
    store.set_milestone_status("M001", "passed", run_id="run-1")
    store.attach_discovered_issue_ids(
        milestone_id="M001",
        feature_task_id="F001",
        issue_ids=("DI-001", "DI-001"),
    )
    store.set_mission_status("passed", clear_current=True)

    assert store.load_mission_state()["status"] == "passed"
    assert "current_feature_task_id" not in store.load_mission_state()
    milestone = store.load_milestones()[0]
    feature = store.load_feature_tasks()[0]
    assert milestone.status == "passed"
    assert milestone.run_refs == ("run-1",)
    assert milestone.discovered_issue_ids == ("DI-001",)
    assert feature.status == "passed"
    assert feature.latest_run_refs == ("run-1",)
    assert feature.discovered_issue_ids == ("DI-001",)
    assert "feature_started" in (store.path / "timeline.md").read_text()


def test_store_uses_atomic_tmp_replace(tmp_path):
    store = MissionStateStore(tmp_path, "mission-1")
    path = store.save_mission({"title": "Atomic"})
    assert path.exists()
    assert not path.with_suffix(".json.tmp").exists()


def test_atomic_write_failure_leaves_existing_file_unchanged(tmp_path, monkeypatch):
    store = MissionStateStore(tmp_path, "mission-1")
    path = store.save_mission({"title": "Original"})
    original = path.read_text()

    def fail_replace(src, dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr("agent_orchestrator.core.mission.state.os.replace", fail_replace)
    with pytest.raises(OSError, match="simulated"):
        store.save_mission({"title": "Replacement"})

    assert path.read_text() == original
