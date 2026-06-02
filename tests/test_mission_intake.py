"""Tests for conversation-first mission intake packets."""

from __future__ import annotations

import json
from pathlib import Path

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.artifacts import (
    render_discussion_markdown,
    write_mission_artifacts,
)
from agent_orchestrator.core.mission.models import MissionDiscussionPacket
from agent_orchestrator.core.planning import build_deterministic_plan, build_goal_from_discussion

PROJECT_ROOT = Path(__file__).parent.parent


def test_mission_discussion_packet_round_trips_and_renders_markdown():
    packet = MissionDiscussionPacket(
        mission_id="factory-dashboard-v1",
        goal="Build a mission dashboard for factory-style orchestration.",
        context_summary="North Star comes from the Factory Droid Talk note.",
        constraints=("Trackers are mirrors, not source of truth.",),
        non_goals=("Do not auto-create GitHub issues during intake.",),
        acceptance_criteria_candidates=("Discussion is persisted as canonical mission input.",),
        open_questions=("Which behavior QA lane runs first?",),
        assumptions=("Planner runs deterministic mode first.",),
        publication_intent={"github": "dry_run"},
        provenance={"source_type": "telegram_discussion", "source_ref": "chat:example-thread"},
    )

    restored = MissionDiscussionPacket.from_json(packet.to_json())

    assert restored == packet
    rendered = render_discussion_markdown(restored)
    assert "# Mission Discussion: factory-dashboard-v1" in rendered
    assert "Trackers are mirrors" in rendered
    assert "chat:example-thread" in rendered


def test_write_mission_artifacts_persists_discussion_packet(tmp_path):
    packet = MissionDiscussionPacket(
        mission_id="factory-dashboard-v1",
        goal="Build a mission dashboard for factory-style orchestration.",
        acceptance_criteria_candidates=("Discussion is persisted as canonical mission input.",),
        provenance={"source_type": "mission_discussion", "source_ref": "discussion.json"},
    )
    planned = build_deterministic_plan(
        build_goal_from_discussion(packet),
        mission_id=packet.mission_id,
        source="discussion:discussion.json",
        discussion=packet,
    )

    path = write_mission_artifacts(tmp_path, planned)

    discussion = json.loads((path / "discussion.json").read_text())
    assert discussion["goal"] == packet.goal
    assert discussion["provenance"]["source_type"] == "mission_discussion"
    assert (path / "discussion.md").read_text().startswith("# Mission Discussion: factory-dashboard-v1")
    mission = json.loads((path / "mission.json").read_text())
    assert mission["source"] == "discussion:discussion.json"


def test_plan_mission_cli_accepts_discussion_file_and_writes_discussion_artifacts(tmp_path, capsys):
    discussion_file = tmp_path / "discussion.json"
    discussion_file.write_text(json.dumps({
        "mission_id": "factory-dashboard-v1",
        "goal": "Build a mission dashboard for factory-style orchestration.",
        "context_summary": "North Star comes from the Factory Droid Talk note.",
        "constraints": ["Trackers are mirrors, not source of truth."],
        "acceptance_criteria_candidates": ["Discussion is persisted as canonical mission input."],
        "open_questions": [],
        "assumptions": ["Planner runs deterministic mode first."],
        "publication_intent": {"github": "dry_run"},
        "provenance": {"source_type": "telegram_discussion", "source_ref": "chat:example-thread"},
    }))
    mission_root = tmp_path / "_missions"

    code = main([
        "plan-mission",
        "--discussion-file",
        str(discussion_file),
        "--mission-id",
        "factory-dashboard-v1",
        "--mission-root",
        str(mission_root),
        "--write",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "planned"
    mission_dir = mission_root / "factory-dashboard-v1"
    assert (mission_dir / "discussion.json").exists()
    assert (mission_dir / "discussion.md").exists()
    contract = json.loads((mission_dir / "validation_contract.json").read_text())
    assert contract["assertions"][0]["statement"] == "Discussion is persisted as canonical mission input."


def test_discussion_open_questions_and_assumptions_are_preserved_in_plan():
    packet = MissionDiscussionPacket(
        mission_id="pomodoro-v1",
        goal="Build a Pomodoro app.",
        acceptance_criteria_candidates=("Timer can be started from the CLI.",),
        open_questions=("Should the timer keep running after terminal exit?",),
        assumptions=("Use local-only persistence unless told otherwise.",),
    )

    planned = build_deterministic_plan(
        build_goal_from_discussion(packet),
        mission_id=packet.mission_id,
        source="discussion:discussion.json",
        discussion=packet,
    )

    assert planned.plan.status == "needs_clarification"
    assert planned.plan.open_questions == packet.open_questions
    assert planned.plan.assumptions == packet.assumptions


def test_discussion_planning_turns_acceptance_criteria_into_product_tasks_not_meta_sections():
    packet = MissionDiscussionPacket(
        mission_id="terminal-pomodoro-v1",
        goal="Build a terminal-based Pomodoro timer MVP",
        context_summary="First product mission for a small Python CLI app.",
        constraints=(
            "Use deterministic local tests; avoid sleeping in tests.",
            "Keep implementation serial and compact.",
        ),
        non_goals=("No GUI or desktop notifications in v1.",),
        acceptance_criteria_candidates=(
            "CLI exposes configurable work minutes, break minutes, and cycle count.",
            "Timer engine can run in a fast/test mode with no real sleeps.",
            "Terminal output shows phase, remaining time, cycle progress, and completion summary.",
            "README documents install/run/test commands and an example session.",
        ),
        assumptions=("Use Python for the first simulated product mission.",),
        provenance={"source_type": "telegram_discussion", "source_ref": "chat:example-thread"},
    )

    planned = build_deterministic_plan(
        build_goal_from_discussion(packet),
        mission_id=packet.mission_id,
        source="discussion:pomodoro-discussion.json",
        discussion=packet,
    )

    task_titles = [task.title for task in planned.feature_tasks]
    assert len(task_titles) == len(packet.acceptance_criteria_candidates)
    assert "Context" not in task_titles
    assert "Constraints" not in task_titles
    assert "Non-goals" not in task_titles
    assert (
        task_titles[0]
        == "CLI exposes configurable work minutes, break minutes, and cycle count"
    )
    assert planned.feature_tasks[0].validation_assertion_ids == ("A001",)
    assert any("No GUI" in item for item in planned.feature_tasks[0].non_goals)


def test_discussion_planning_groups_product_tasks_into_meaningful_milestones():
    packet = MissionDiscussionPacket(
        mission_id="terminal-pomodoro-v1",
        goal="Build a terminal-based Pomodoro timer MVP",
        acceptance_criteria_candidates=(
            "CLI exposes a pomodoro command with configurable work minutes, break minutes, and cycle count.",
            "Timer engine can run in a fast/test mode using an injectable clock or tick callback so tests do not sleep.",
            "Terminal output clearly shows current phase, remaining time, cycle progress, and completion summary.",
            "User can pause, resume, and quit via keyboard-friendly controls or documented commands.",
            "Automated tests cover phase transitions, formatting, argument validation, and pause/resume/quit behavior.",
            "README documents install/run/test commands and a short example session.",
        ),
    )

    planned = build_deterministic_plan(
        build_goal_from_discussion(packet),
        mission_id=packet.mission_id,
        source="discussion:pomodoro-discussion.json",
        discussion=packet,
    )

    assert [milestone.milestone_id for milestone in planned.milestones] == [
        "M001",
        "M002",
        "M003",
    ]
    assert [milestone.title for milestone in planned.milestones] == [
        "Timer CLI foundation",
        "Terminal user experience",
        "Quality and documentation",
    ]
    assert planned.milestones[0].feature_task_ids == ("F001", "F002")
    assert planned.milestones[1].feature_task_ids == ("F003", "F004")
    assert planned.milestones[2].feature_task_ids == ("F005", "F006")
    assert [task.milestone_id for task in planned.feature_tasks] == [
        "M001",
        "M001",
        "M002",
        "M002",
        "M003",
        "M003",
    ]
    assert planned.plan.milestone_ids == ("M001", "M002", "M003")



def test_pomodoro_intake_cli_writes_full_mission_plan_hierarchy(tmp_path, capsys):
    discussion_file = PROJECT_ROOT / "examples/mission-intake/terminal-pomodoro-v1.discussion.json"
    mission_root = tmp_path / "_missions"

    code = main([
        "plan-mission",
        "--discussion-file",
        str(discussion_file),
        "--mission-id",
        "terminal-pomodoro-v1",
        "--mission-root",
        str(mission_root),
        "--write",
    ])

    assert code == 0
    assert json.loads(capsys.readouterr().out) == {
        "mission_id": "terminal-pomodoro-v1",
        "path": str(mission_root / "terminal-pomodoro-v1"),
        "status": "planned",
    }
    mission_dir = mission_root / "terminal-pomodoro-v1"

    mission = json.loads((mission_dir / "mission.json").read_text())
    milestones_doc = json.loads((mission_dir / "milestones.json").read_text())
    feature_tasks_doc = json.loads((mission_dir / "feature-tasks.json").read_text())
    validation_contract = json.loads((mission_dir / "validation_contract.json").read_text())

    assert mission["milestone_ids"] == ["M001", "M002", "M003"]
    assert mission["feature_task_ids"] == ["F001", "F002", "F003", "F004", "F005", "F006"]
    assert mission["validation_assertion_ids"] == [
        "A001",
        "A002",
        "A003",
        "A004",
        "A005",
        "A006",
    ]

    milestones = milestones_doc["milestones"]
    assert [(m["milestone_id"], m["title"], m["feature_task_ids"]) for m in milestones] == [
        ("M001", "Timer CLI foundation", ["F001", "F002"]),
        ("M002", "Terminal user experience", ["F003", "F004"]),
        ("M003", "Quality and documentation", ["F005", "F006"]),
    ]

    tasks = feature_tasks_doc["feature_tasks"]
    assert [(task["feature_task_id"], task["milestone_id"]) for task in tasks] == [
        ("F001", "M001"),
        ("F002", "M001"),
        ("F003", "M002"),
        ("F004", "M002"),
        ("F005", "M003"),
        ("F006", "M003"),
    ]
    assert tasks[0]["validation_assertion_ids"] == ["A001"]
    assert tasks[1]["validation_assertion_ids"] == ["A002"]
    assert tasks[5]["validation_assertion_ids"] == ["A006"]

    assertions = validation_contract["assertions"]
    assert [assertion["id"] for assertion in assertions] == [
        "A001",
        "A002",
        "A003",
        "A004",
        "A005",
        "A006",
    ]
    assert assertions[0]["applicable_feature_task_ids"] == ["F001"]
    assert assertions[5]["applicable_feature_task_ids"] == ["F006"]

    for milestone in milestones:
        for task_id in milestone["feature_task_ids"]:
            task_file = next((mission_dir / "feature-tasks").glob(f"{task_id}-*.md"))
            task_text = task_file.read_text()
            assert f"**Milestone:** `{milestone['milestone_id']}`" in task_text
            assert "## Validation Assertions" in task_text
            assert f"--task-file feature-tasks/{task_file.name}" in task_text
