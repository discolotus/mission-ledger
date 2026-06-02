"""Tests for publishing approved mission structure to tracker mirror plans."""

from __future__ import annotations

import json

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import DiscoveredIssue, FeatureTaskRecord, MilestoneRecord, ValidationAssertion


def seed_approved_mission(tmp_path):
    root = tmp_path / "_missions"
    store = MissionStateStore(root, "mission-1")
    store.save_mission({
        "title": "Export CSV",
        "goal": "ship CSV export",
        "status": "approved",
        "approved": True,
    })
    store.save_mission_state({"status": "approved"})
    store.save_milestones((
        MilestoneRecord(
            milestone_id="M001",
            title="MVP",
            objective="Export CSV",
            feature_task_ids=("F001",),
            validation_assertion_ids=("A001",),
        ),
    ))
    store.save_feature_tasks((
        FeatureTaskRecord(
            feature_task_id="F001",
            milestone_id="M001",
            title="Endpoint",
            scope="Implement a CSV download endpoint",
            validation_assertion_ids=("A001",),
        ),
    ))
    store.save_validation_contract((
        ValidationAssertion(id="A001", statement="CSV downloads include expected columns", source="discussion"),
        ValidationAssertion(id="A002", statement="CSV export handles empty result sets", source="discussion"),
    ))
    store.save_discovered_issues((
        DiscoveredIssue(
            issue_id="D001",
            mission_id="mission-1",
            title="Empty result behavior still needs repair",
            description="Validator found empty CSV responses are ambiguous.",
            source_type="validator_finding",
            status="accepted",
            severity="medium",
            blocking=True,
            feature_task_id="F001",
            assertion_ids=("A002",),
        ),
    ))
    return root


def test_publish_mission_trackers_dry_run_builds_parent_milestone_and_feature_payloads(tmp_path, capsys):
    root = seed_approved_mission(tmp_path)

    code = main([
        "publish-mission-trackers",
        "--mission-id",
        "mission-1",
        "--mission-root",
        str(root),
        "--target",
        "github:example-org/agent-orchestrator",
        "--dry-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "dry_run"
    mirrors = payload["tracker_mirrors"]
    assert [m["item_type"] for m in mirrors] == [
        "mission",
        "milestone",
        "feature_task",
        "validation_assertion",
        "validation_assertion",
        "discovered_issue",
    ]
    assert mirrors[0]["target_type"] == "github"
    assert mirrors[0]["target_ref"] == "example-org/agent-orchestrator"
    assert mirrors[0]["status"] == "pending"
    assert mirrors[0]["ao_identity"]["mission_id"] == "mission-1"
    assert "Validation assertions" in mirrors[2]["body"]
    assert "A001" in mirrors[2]["body"]
    assert mirrors[2]["related_item_refs"] == ["validation_assertion:A001"]
    assert mirrors[3]["item_id"] == "A001"
    assert mirrors[3]["related_item_refs"] == ["feature_task:F001"]
    assert mirrors[4]["item_id"] == "A002"
    assert mirrors[4]["related_item_refs"] == []
    assert mirrors[5]["item_id"] == "D001"
    assert mirrors[5]["related_item_refs"] == ["validation_assertion:A002"]
    mission_data = json.loads((root / "mission-1" / "mission.json").read_text())
    assert "tracker_mirrors" not in mission_data


def test_publish_mission_trackers_dry_run_describes_linear_assertion_bucket(tmp_path, capsys):
    root = seed_approved_mission(tmp_path)

    code = main([
        "publish-mission-trackers",
        "--mission-id",
        "mission-1",
        "--mission-root",
        str(root),
        "--target",
        "linear:AO",
        "--dry-run",
    ])

    assert code == 0
    mirrors = json.loads(capsys.readouterr().out)["tracker_mirrors"]
    assertion_bucket = mirrors[2]
    assert assertion_bucket["item_type"] == "milestone"
    assert assertion_bucket["item_id"] == "Assertions"
    assert assertion_bucket["target_metadata"]["linear"]["role"] == "assertion_bucket"
    assert assertion_bucket["desired_child_refs"] == ["validation_assertion:A001", "validation_assertion:A002"]
    assert mirrors[4]["item_type"] == "validation_assertion"
    assert mirrors[4]["desired_parent_refs"] == ["mission:mission-1", "milestone:Assertions"]
    assert mirrors[4]["target_metadata"]["linear"]["kind"] == "issue"


def test_publish_mission_trackers_write_records_persists_pending_mirrors(tmp_path, capsys):
    root = seed_approved_mission(tmp_path)

    code = main([
        "publish-mission-trackers",
        "--mission-id",
        "mission-1",
        "--mission-root",
        str(root),
        "--target",
        "noop:local-preview",
        "--write-records",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "recorded"
    mission_data = json.loads((root / "mission-1" / "mission.json").read_text())
    assert mission_data["tracker_mirrors"][0]["mirror_id"] == "noop:mission:mission-1"
    assert mission_data["tracker_mirrors"][0]["status"] == "pending"


def test_publish_mission_trackers_refuses_unapproved_mission(tmp_path, capsys):
    root = seed_approved_mission(tmp_path)
    mission_path = root / "mission-1" / "mission.json"
    mission_data = json.loads(mission_path.read_text())
    mission_data["approved"] = False
    mission_data["status"] = "draft"
    mission_path.write_text(json.dumps(mission_data))

    code = main([
        "publish-mission-trackers",
        "--mission-id",
        "mission-1",
        "--mission-root",
        str(root),
        "--target",
        "github:example-org/agent-orchestrator",
    ])

    assert code == 2
    assert "approved mission" in capsys.readouterr().err
