"""Tests for rendered mission repair tasks."""

import pytest

from agent_orchestrator.core.mission.repair import RepairCapExceeded, RepairTaskInput, render_repair_task


def test_render_repair_task_contains_context(tmp_path):
    feature = tmp_path / "F001.md"
    feature.write_text("# Feature\nDo work")
    path = render_repair_task(
        tmp_path,
        RepairTaskInput(
            mission_id="m1",
            milestone_id="M001",
            feature_task_id="F001",
            feature_task_path=feature,
            changed_files=("src/app.py",),
            behavior_artifacts=("runs/artifact.png",),
            validator_summary="AC failed",
            failed_assertions=("AC-1",),
            repair_instructions="Fix AC-1",
        ),
        feature_attempt_count=0,
        milestone_attempt_count=0,
    )
    text = path.read_text()
    assert "Original feature task" in text
    assert "src/app.py" in text
    assert "AC failed" in text
    assert "AC-1" in text
    assert "Acceptance criteria" in text


def test_render_repair_task_enforces_feature_cap(tmp_path):
    feature = tmp_path / "F001.md"
    feature.write_text("# Feature")
    with pytest.raises(RepairCapExceeded):
        render_repair_task(
            tmp_path,
            RepairTaskInput("m1", "M001", "F001", feature),
            feature_attempt_count=1,
            milestone_attempt_count=0,
            max_feature_attempts=1,
        )


def test_render_repair_task_enforces_milestone_cap(tmp_path):
    feature = tmp_path / "F001.md"
    feature.write_text("# Feature")
    with pytest.raises(RepairCapExceeded):
        render_repair_task(
            tmp_path,
            RepairTaskInput("m1", "M001", "F001", feature),
            feature_attempt_count=0,
            milestone_attempt_count=3,
            max_milestone_attempts=3,
        )
