"""Tests for mission artifact writer (core/mission/artifacts.py)."""

from __future__ import annotations

import json

import pytest

from agent_orchestrator.core.mission.artifacts import MissionArtifactError, create_mission_workspace, write_mission_artifacts
from agent_orchestrator.core.planning import build_deterministic_plan


def test_write_mission_artifacts_creates_stable_files(tmp_path):
    planned = build_deterministic_plan(
        "# Export CSV\n\n## Button\nAdd button.\n\n- [ ] Users can download CSV",
        mission_id="export-csv-v1",
        source="goal.md",
    )

    path = write_mission_artifacts(tmp_path, planned)

    assert (path / "mission.json").exists()
    assert (path / "mission_state.json").exists()
    assert (path / "plan.md").read_text().startswith("# Export CSV")
    assert (path / "milestones.json").exists()
    assert (path / "feature-tasks.json").exists()
    assert (path / "validation_contract.json").exists()
    assert (path / "discovered-issues.json").exists()
    assert (path / "discovered-issues.md").exists()
    assert (path / "markdown" / "index.md").exists()
    assert (path / "markdown" / "context.md").exists()
    assert (path / "markdown" / "milestones" / "M001.md").exists()
    assert (path / "markdown" / "feature-tasks" / "F001.md").exists()
    assert (path / "markdown" / "validation-assertions" / "A001.md").exists()
    assert (path / "repair-tasks").is_dir()
    assert (path / "orchestrator-reviews").is_dir()
    assert (path / "discovered-issues").is_dir()
    assert (path / "feature-tasks" / "F001-button.md").exists()
    index = (path / "markdown" / "index.md").read_text()
    assert "[M001 - Default milestone](milestones/M001.md)" in index
    assert "[F001 - Button](feature-tasks/F001.md)" in index
    worker_packet = (path / "feature-tasks" / "F001-button.md").read_text()
    assert "[Mission index](../markdown/index.md)" in worker_packet
    assert "## API" not in worker_packet
    mission = json.loads((path / "mission.json").read_text())
    assert mission["mission_id"] == "export-csv-v1"
    assert mission["approved"] is False


def test_mission_workspace_rejects_unsafe_and_duplicate_ids(tmp_path):
    with pytest.raises(MissionArtifactError):
        create_mission_workspace(tmp_path, "../bad")

    create_mission_workspace(tmp_path, "safe-id")
    (tmp_path / "safe-id" / "mission.json").write_text("{}")
    with pytest.raises(MissionArtifactError):
        create_mission_workspace(tmp_path, "safe-id")


def test_write_artifacts_refuses_overwrite_without_force(tmp_path):
    planned = build_deterministic_plan("Do the thing", mission_id="m1")
    write_mission_artifacts(tmp_path, planned)
    with pytest.raises(MissionArtifactError, match="already exists"):
        write_mission_artifacts(tmp_path, planned)


def test_write_artifacts_force_overwrites(tmp_path):
    planned = build_deterministic_plan("Do the thing", mission_id="m1")
    write_mission_artifacts(tmp_path, planned)
    path = write_mission_artifacts(tmp_path, planned, force=True)
    assert (path / "mission.json").exists()


def test_validation_contract_has_assertions(tmp_path):
    planned = build_deterministic_plan(
        "# M\n\n- [ ] Endpoint returns CSV",
        mission_id="m1",
    )
    path = write_mission_artifacts(tmp_path, planned)
    contract = json.loads((path / "validation_contract.json").read_text())
    assert contract["assertions"]
    assert contract["mission_id"] == "m1"


def test_timeline_written_on_create(tmp_path):
    planned = build_deterministic_plan("Ship it", mission_id="ship-v1")
    path = write_mission_artifacts(tmp_path, planned)
    timeline = (path / "timeline.md").read_text()
    assert "plan_created" in timeline
    assert "ship-v1" in timeline
