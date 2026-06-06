import asyncio
import base64
import importlib
import json
import struct
import sys
import zlib
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import (
    Artifact,
    DiscoveredIssue,
    FeatureTaskRecord,
    MilestoneRecord,
    RunResult,
    ValidationAssertion,
)
from agent_orchestrator.core.run.models import RunStarted
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file
from agent_orchestrator_tui.mission_control import (
    load_mission_control_snapshot,
    render_mission_control_snapshot,
)
from agent_orchestrator_tui.mission_control.data.chat.store import append_chat_message
from agent_orchestrator_tui.mission_control.rendering.evidence.png import render_png_preview

pytestmark = pytest.mark.tui


def seed_control_data(tmp_path: Path) -> tuple[Path, Path]:
    mission_root = tmp_path / "_missions"
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_mission({"title": "Mission Control Demo", "goal": "Monitor the mission"})
    store.save_mission_state(
        {
            "status": "running",
            "current_milestone_id": "M001",
            "next_recommended_action": "Review validator evidence.",
        }
    )
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Operator surface",
                objective="Expose mission state",
                status="running",
                feature_task_ids=("F001",),
                validation_assertion_ids=("A001",),
                run_refs=("run-1",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Build TUI",
                scope="Show logs and artifacts",
                status="running",
                validation_assertion_ids=("A001",),
                latest_run_refs=("run-1",),
            ),
        )
    )
    store.save_validation_contract(
        (
            ValidationAssertion(
                id="A001",
                statement="Operator can inspect worker logs",
                source="plan",
                method="scrutiny",
                status="pass",
                evidence=("run-1:agent.log", "run-1:behavior/home.png"),
                applicable_feature_task_ids=("F001",),
            ),
        )
    )
    store.save_discovered_issues(
        (
            DiscoveredIssue(
                issue_id="DI-001",
                mission_id="mission-control-demo",
                title="Behavior screenshot missing",
                description="Need screenshot evidence before passing.",
                source_type="behavior_result",
                source_ref="run-1",
                severity="high",
                status="new",
                blocking=True,
                milestone_id="M001",
                feature_task_id="F001",
                run_id="run-1",
                run_role="behavior_validator",
                evidence_refs=("run-1:behavior/home.png",),
            ),
        )
    )

    run_dir = tmp_path / "runs" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "agent.log").write_text(
        "worker started\nworker completed handoff\n",
        encoding="utf-8",
    )
    (run_dir / "validation.log").write_text("validation passed\n", encoding="utf-8")
    (run_dir / "TASK.md").write_text(
        "# Agent task\n\nBuild the mission control TUI.\n",
        encoding="utf-8",
    )
    (run_dir / "handoff.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "completed": ["Built the TUI"],
                "not_completed": [],
                "commands_run": [{"command": "pytest", "exit_code": 0}],
                "acceptance_criteria_status": [{"id": "A001", "status": "pass"}],
                "risks": [],
                "followups": [],
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "artifacts.json").write_text(
        json.dumps(
            [
                {
                    "type": "evidence",
                    "label": "handoff",
                    "path": str(run_dir / "handoff.json"),
                    "mime_type": "application/json",
                }
            ]
        ),
        encoding="utf-8",
    )
    behavior_dir = run_dir / "behavior"
    behavior_dir.mkdir()
    (behavior_dir / "home.png").write_bytes(
        base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEElEQVR4nGP8z4AATAxEcQAz"
            "0QEHOoQ+uAAAAABJRU5ErkJggg=="
        )
    )
    (behavior_dir / "behavior-artifacts.json").write_text(
        json.dumps(
            {
                "run_id": "run-1",
                "artifacts": [
                    {
                        "artifact_id": "BA001",
                        "kind": "screenshot",
                        "media_type": "image",
                        "label": "home page",
                        "capture_status": "captured",
                        "canonical_path": str(behavior_dir / "home.png"),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
    chat_log.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": "2026-05-17T08:00:00Z",
                        "role": "operator",
                        "kind": "guidance",
                        "content": "Please split task F001 into smaller validation checkpoints.",
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-17T08:01:00Z",
                        "role": "orchestrator",
                        "kind": "message",
                        "content": (
                            "Acknowledged. I will adjust the task details before the next run."
                        ),
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    task = tmp_path / "task.md"
    task.write_text("# Build TUI\n", encoding="utf-8")
    issue = issue_from_task_file("ISSUE-1", task)
    runs_db = tmp_path / "runs.db"
    run_store = RunStore(runs_db)
    try:
        run_store.record_run(
            "run-1",
            RunResult(
                issue=issue,
                agent="noop",
                status="pass",
                workspace=tmp_path / "workspace",
                run_dir=run_dir,
                branch="agent/ISSUE-1",
                base_sha="abc",
                head_sha="def",
                command=("noop",),
                agent_exit_code=0,
                timed_out=False,
                validation={"git diff --check": 0},
                diff_stat="1 file changed",
                changed_files=("src/app.py",),
                artifacts=(Artifact("evidence", "evidence", run_dir / "evidence.md"),),
                notes="ok",
                mission_id="mission-control-demo",
                milestone_id="M001",
                feature_task_id="F001",
                run_role="worker",
            ),
        )
    finally:
        run_store.close()
    return mission_root, runs_db


def test_mission_control_snapshot_loads_mission_runs_logs_and_artifacts(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    assert snapshot.title == "Mission Control Demo"
    assert snapshot.runs[0]["run_id"] == "run-1"
    assert snapshot.run_logs is not None
    assert "worker completed handoff" in snapshot.run_logs["run-1"]["agent.log"]
    assert snapshot.behavior_artifacts[0]["label"] == "home page"
    assert any(artifact["label"] == "handoff" for artifact in snapshot.artifact_files)
    assert snapshot.chat_messages[0].role == "operator"
    assert "split task F001" in snapshot.chat_messages[0].content
    assert any(record.title.endswith("TASK.md") for record in snapshot.structured_records)
    assert any(record.title.endswith("handoff.json") for record in snapshot.structured_records)
    image_records = [record for record in snapshot.structured_records if record.kind == "image"]
    assert image_records
    assert image_records[0].owner_type == "contract"
    assert "PNG preview" in image_records[0].content


def test_mission_control_loads_referenced_run_json_without_run_db(tmp_path: Path) -> None:
    mission_root = tmp_path / "_missions"
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_mission({"title": "Mission Control Demo", "goal": "Monitor the mission"})
    store.save_mission_state({"status": "running"})
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Operator surface",
                objective="Expose mission state",
                status="running",
                feature_task_ids=("F001",),
                validation_assertion_ids=("A001",),
                run_refs=("run-1",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Build TUI",
                scope="Show logs and artifacts",
                status="passed",
                validation_assertion_ids=("A001",),
                latest_run_refs=("run-1",),
            ),
        )
    )
    store.save_validation_contract(
        (
            ValidationAssertion(
                id="A001",
                statement="Operator can inspect worker logs",
                source="plan",
                method="scrutiny",
                status="pass",
                applicable_feature_task_ids=("F001",),
            ),
        )
    )
    store.save_discovered_issues(())
    run_dir = tmp_path / "workspaces" / "_runs" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "agent.log").write_text("worker started\n", encoding="utf-8")
    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "issue": {"source": "local", "external_id": "F001", "title": "Build TUI"},
                "agent": "codex",
                "status": "pass",
                "workspace": str(tmp_path / "workspaces" / "run-1"),
                "run_dir": str(run_dir),
                "branch": "runner/f001",
                "base_sha": "abc",
                "head_sha": "def",
                "agent_exit_code": 0,
                "timed_out": False,
                "validation": {"git diff --check": 0},
                "diff_stat": "1 file changed",
                "changed_files": ["src/app.py"],
                "notes": "ok",
                "mission_id": "mission-control-demo",
                "milestone_id": "M001",
                "feature_task_id": "F001",
                "run_role": "worker",
            }
        ),
        encoding="utf-8",
    )

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=None,
    )

    assert snapshot.runs[0]["run_id"] == "run-1"
    assert snapshot.runs[0]["status"] == "pass"
    assert snapshot.runs[0]["changed_file_count"] == 1
    assert snapshot.run_logs["run-1"]["agent.log"] == "worker started\n"


def test_mission_control_snapshot_pages_render_operator_views(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    overview = render_mission_control_snapshot(snapshot, page="overview", width=100, height=72)
    validation = render_mission_control_snapshot(snapshot, page="validation", width=100, height=64)
    runs = render_mission_control_snapshot(snapshot, page="runs", width=100, height=64)
    artifacts = render_mission_control_snapshot(snapshot, page="artifacts", width=100, height=160)
    chat = render_mission_control_snapshot(snapshot, page="chat", width=100, height=40)

    assert "MISSION CONTROL" in overview
    assert "╭ OVERVIEW" in overview
    assert "7 Chat" in overview
    assert "Features" in overview
    assert "Keys:" in overview
    assert "Progress Log" in overview
    assert "Behavior" in overview
    assert "screenshot missing" in overview
    assert "Latest Worker" in overview
    assert "Tool calls / commands" in overview
    assert "$ pytest  exit=0" in overview
    assert "Live log tail" in overview
    assert "worker completed handoff" in overview
    overview_lines = overview.rstrip("\n").splitlines()
    assert len(overview_lines) == 72
    assert max(len(line) for line in overview_lines) == 100
    assert "Operator can inspect worker logs" in validation
    assert "STRUCTURED DATA" in validation
    assert "handoff.json" in validation
    assert "home.png" in validation
    assert "worker completed handoff" in runs
    assert "STRUCTURED RUN FILES" in runs
    assert "TASK.md" in runs
    assert "STRUCTURED DATA BROWSER" in artifacts
    assert "\n│ ARTIFACTS" not in artifacts
    assert "TASK F001" in artifacts
    assert "related=run-1, M001, F001, ISSUE-1" in artifacts
    assert "home page" in artifacts
    expanded_artifacts = render_mission_control_snapshot(
        snapshot,
        page="artifacts",
        width=100,
        height=96,
        selected_record_id="contract:A001:run-1:behavior/home.png",
        expanded_record_ids={"contract:A001:run-1:behavior/home.png"},
    )
    assert "PNG preview" in expanded_artifacts
    assert "behavior-artifacts" in artifacts
    assert "╭ CHAT" in chat
    assert "Operator Guidance Log" in chat
    assert "Mission Context" in chat
    assert "Guidance Contract" in chat
    assert "╭ Operator Guidance Log" not in chat
    assert "╭ Mission Context" not in chat
    assert "split task F001" in chat
    assert "Acknowledged" in chat
    assert "Latest orchestrator" in chat
    assert "live replies when a reply backend is configured" in chat
    assert "one lightweight input" in chat
    assert "c compose" in chat


def test_mission_control_snapshot_counts_passed_milestones_separately(
    tmp_path: Path,
) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_mission_state({"status": "passed"})
    store.save_milestones(
        tuple(replace(milestone, status="passed") for milestone in store.load_milestones())
    )
    store.save_feature_tasks(
        tuple(replace(task, status="passed") for task in store.load_feature_tasks())
    )

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    overview = render_mission_control_snapshot(snapshot, page="overview", width=100, height=72)
    chat = render_mission_control_snapshot(snapshot, page="chat", width=100, height=40)

    assert "Progress: milestones 1/1 passed, tasks 1/1 passed" in overview
    assert "milestones 2/1 passed" not in overview
    assert "Active Feature -" in overview
    assert "Mission passed; review" in chat
    assert "evidence and publish" in chat
    assert "Target: mission-control-demo" in chat


def test_mission_control_home_shows_feature_assertion_details_from_contract(
    tmp_path: Path,
) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    task = store.load_feature_tasks()[0]
    store.save_feature_tasks((replace(task, validation_assertion_ids=()),))

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    overview = render_mission_control_snapshot(snapshot, page="overview", width=120, height=72)
    tasks = render_mission_control_snapshot(snapshot, page="tasks", width=120, height=72)

    assert "Validation Assertions" in overview
    assert "A001 [pass] scrutiny required: Operator can inspect worker logs" in overview
    assert "Evidence: run-1:agent.log, run-1:behavior/home.png" in overview
    assert "No validation contracts linked" not in overview
    assert "Validation assertions:" in tasks
    assert "A001 [pass] scrutiny required: Operator can inspect worker logs" in tasks


def test_mission_control_ignores_prose_evidence_when_discovering_files(
    tmp_path: Path,
) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    assertion = store.load_validation_contract()[0]
    store.save_validation_contract(
        (
            replace(
                assertion,
                evidence=(
                    "validator checked runtime output and reviewed a long prose transcript "
                    + "x" * 400,
                ),
            ),
        )
    )

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    assert snapshot.validation_assertions[0].evidence
    assert render_mission_control_snapshot(snapshot, page="overview", width=120, height=72)


def test_mission_control_cli_snapshot(tmp_path: Path, capsys) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    assert (
        main(
            [
                "mission-control",
                "--mission-id",
                "mission-control-demo",
                "--mission-root",
                str(mission_root),
                "--runs-db",
                str(runs_db),
                "--snapshot",
                "--page",
                "runs",
            ]
        )
        == 0
    )

    text = capsys.readouterr().out
    assert "RUNS AND LOGS" in text
    assert "STRUCTURED RUN FILES" in text
    assert "Enter expand" in text


def test_mission_control_cli_snapshot_infers_single_mission(tmp_path: Path, capsys) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    assert (
        main(
            [
                "mission-control",
                "--mission-root",
                str(mission_root),
                "--runs-db",
                str(runs_db),
                "--snapshot",
                "--page",
                "overview",
            ]
        )
        == 0
    )

    text = capsys.readouterr().out
    assert "MISSION CONTROL | mission-control-demo" in text


def test_mission_control_cli_autodetects_config_runs_db_for_single_project(
    tmp_path: Path, capsys
) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    config_dir = tmp_path / ".orchestrator"
    config_dir.mkdir()
    (config_dir / "orchestrator.yaml").write_text(
        "project:\n"
        "  name: demo\n"
        "repo:\n"
        "  local_path: .\n"
        "  workspace_root: workspace\n"
        "agents:\n"
        "  default: noop\n"
        "validation:\n"
        "  commands: []\n",
        encoding="utf-8",
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    configured_runs_db = workspace / "runs.db"
    configured_runs_db.write_bytes(runs_db.read_bytes())

    cwd = Path.cwd()
    try:
        import os

        os.chdir(tmp_path)
        assert main(["mission-control", "--snapshot", "--page", "runs"]) == 0
    finally:
        os.chdir(cwd)

    text = capsys.readouterr().out
    assert "RUNS AND LOGS" in text
    assert "MISSION CONTROL | mission-control-demo" in text


def test_mission_control_cli_live_defers_multiple_missions_to_textual_selector(
    tmp_path: Path,
) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    other = MissionStateStore(mission_root, "other-mission")
    other.save_mission({"title": "Other", "goal": "Other"})
    other.save_mission_state({"status": "planned"})
    other.save_milestones(())
    other.save_feature_tasks(())
    other.save_validation_contract(())
    other.save_discovered_issues(())

    with patch("agent_orchestrator_tui.mission_control.run_mission_control_tui") as runner:
        assert (
            main(
                [
                    "mission-control",
                    "--mission-root",
                    str(mission_root),
                    "--runs-db",
                    str(runs_db),
                ]
            )
            == 0
        )

    runner.assert_called_once()
    assert runner.call_args.kwargs["mission_id"] is None
    assert runner.call_args.kwargs["mission_choices"] == ["mission-control-demo", "other-mission"]


def _record_run(
    run_store: RunStore,
    tmp_path: Path,
    *,
    run_id: str,
    mission_id: str,
    created_at: str,
) -> None:
    run_dir = tmp_path / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    task = tmp_path / f"{run_id}.md"
    task.write_text(f"# {run_id}\n", encoding="utf-8")
    run_store.record_run(
        run_id,
        RunResult(
            issue=issue_from_task_file(run_id, task),
            agent="noop",
            status="pass",
            workspace=tmp_path / "workspace" / run_id,
            run_dir=run_dir,
            branch=f"agent/{run_id}",
            base_sha="abc",
            head_sha="def",
            command=("noop",),
            agent_exit_code=0,
            timed_out=False,
            validation={},
            diff_stat="",
            changed_files=(),
            artifacts=(),
            notes="ok",
            mission_id=mission_id,
            milestone_id="M001" if mission_id == "mission-control-demo" else None,
            feature_task_id="F001" if mission_id == "mission-control-demo" else None,
            run_role="worker",
        ),
    )
    run_store.conn.execute("UPDATE runs SET created_at = ? WHERE run_id = ?", (created_at, run_id))
    run_store.conn.commit()


def test_mission_control_includes_referenced_run_beyond_recent_limit(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Operator surface",
                objective="Expose mission state",
                status="running",
                feature_task_ids=("F001",),
                validation_assertion_ids=("A001",),
                run_refs=("target-run",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Build TUI",
                scope="Show logs and artifacts",
                status="running",
                validation_assertion_ids=("A001",),
                latest_run_refs=("target-run",),
            ),
        )
    )
    run_store = RunStore(runs_db)
    try:
        _record_run(
            run_store,
            tmp_path,
            run_id="target-run",
            mission_id="mission-control-demo",
            created_at="2026-05-16T00:00:00Z",
        )
        for index in range(55):
            _record_run(
                run_store,
                tmp_path,
                run_id=f"unrelated-{index:02d}",
                mission_id="other-mission",
                created_at=f"2026-05-17T00:{index:02d}:00Z",
            )
    finally:
        run_store.close()

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        run_limit=50,
        include_logs=False,
    )

    assert "target-run" in {str(run["run_id"]) for run in snapshot.runs}


def test_mission_control_cli_live_passes_run_limit(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    with patch("agent_orchestrator_tui.mission_control.run_mission_control_tui") as runner:
        assert (
            main(
                [
                    "mission-control",
                    "--mission-id",
                    "mission-control-demo",
                    "--mission-root",
                    str(mission_root),
                    "--runs-db",
                    str(runs_db),
                    "--run-limit",
                    "7",
                    "--operator-reply-command",
                    "python reply.py",
                ]
            )
            == 0
        )

    runner.assert_called_once()
    assert runner.call_args.kwargs["run_limit"] == 7
    assert "operator_reply" in runner.call_args.kwargs


def test_mission_control_cli_can_configure_operator_reply_command(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    command = (
        f"{sys.executable} -c "
        "\"import sys; print('reply:' + sys.stdin.read().strip())\""
    )

    with patch("agent_orchestrator_tui.mission_control.run_mission_control_tui") as runner:
        assert (
            main(
                [
                    "mission-control",
                    "--mission-id",
                    "mission-control-demo",
                    "--mission-root",
                    str(mission_root),
                    "--runs-db",
                    str(runs_db),
                    "--operator-reply-command",
                    command,
                ]
            )
            == 0
        )

    operator_reply = runner.call_args.kwargs["operator_reply"]
    assert operator_reply("hello") == "reply:hello"


def test_mission_control_cli_enables_default_operator_reply(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    with (
        patch("agent_orchestrator.core.operator_reply.shutil.which", return_value=None),
        patch("agent_orchestrator_tui.mission_control.run_mission_control_tui") as runner,
    ):
        assert (
            main(
                [
                    "mission-control",
                    "--mission-id",
                    "mission-control-demo",
                    "--mission-root",
                    str(mission_root),
                    "--runs-db",
                    str(runs_db),
                ]
            )
            == 0
        )

    operator_reply = runner.call_args.kwargs["operator_reply"]
    reply = operator_reply("status")
    assert "Mission `mission-control-demo` is" in reply
    assert "Progress:" in reply


def test_mission_control_cli_uses_configured_operator_reply_command(
    tmp_path: Path,
) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    command = (
        f"{sys.executable} -c "
        "\"import sys; print('configured:' + sys.stdin.read().strip())\""
    )
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({
        "project": {"name": "demo"},
        "repo": {"workspace_root": str(tmp_path)},
        "operator": {"reply_command": command},
    }))

    with patch("agent_orchestrator_tui.mission_control.run_mission_control_tui") as runner:
        assert (
            main(
                [
                    "mission-control",
                    "--mission-id",
                    "mission-control-demo",
                    "--mission-root",
                    str(mission_root),
                    "--runs-db",
                    str(runs_db),
                    "--config",
                    str(cfg),
                ]
            )
            == 0
        )

    operator_reply = runner.call_args.kwargs["operator_reply"]
    assert operator_reply("hello") == "configured:hello"


def test_mission_control_runner_uses_textual_app(tmp_path: Path) -> None:
    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        run_mission_control_tui,
    )

    mission_root = tmp_path / "_missions"
    runs_db = tmp_path / "runs.db"

    with patch(
        "agent_orchestrator_tui.mission_control.terminal.textual_app.MissionControlTextualApp"
    ) as app:
        run_mission_control_tui(
            mission_root=mission_root,
            mission_id="mission-control-demo",
            runs_db=runs_db,
            run_limit=7,
            refresh_seconds=0.5,
        )

    app.assert_called_once_with(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        run_limit=7,
        refresh_seconds=0.5,
    )
    app.return_value.run.assert_called_once_with()


def test_mission_control_textual_content_uses_semantic_color() -> None:
    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        _styled_content,
    )

    styled = _styled_content(
        "\n".join(
            [
                "> F001 Build TUI status=running",
                "A001 pass evidence=run-1:behavior/home.png",
                "DI-001 high new blocking=True",
                "$ pytest  exit=0",
                "operator: Please review handoff.json",
            ]
        )
    )
    span_styles = {str(span.style) for span in styled.spans}

    assert any("#115e59" in style for style in span_styles)
    assert any("#22c55e" in style for style in span_styles)
    assert any("#ef4444" in style for style in span_styles)
    assert any("#67e8f9" in style for style in span_styles)
    assert any("#a78bfa" in style for style in span_styles)


def test_mission_control_textual_app_handles_navigation_and_expansion(tmp_path: Path) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("2")
            assert app.page_index == 1
            await pilot.press("right")
            assert app.page_index == 2
            await pilot.press("6")
            assert app.page_index == 5
            await pilot.press("n")
            await pilot.press("enter")
            assert app.expanded_record_ids
            await pilot.press("7")
            await pilot.press("c")
            chat_input = app.query_one("#chat-input")
            assert chat_input.has_class("composing")
            assert chat_input.has_focus
            await pilot.press("h", "e", "l", "l", "o", "enter")
            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "Saved message locally" in notice_text
            assert "no live reply backend is configured" in notice_text
            assert not chat_input.has_class("composing")

    asyncio.run(exercise_app())
    chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
    assert "hello" in chat_log.read_text(encoding="utf-8")



def test_mission_control_textual_app_records_live_reply_when_configured(
    tmp_path: Path,
) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
        operator_reply=lambda message: f"reply to {message}",
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("7", "c")
            await pilot.press("h", "i", "enter")
            await pilot.pause(0.2)

            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "Reply received" in notice_text

    asyncio.run(exercise_app())
    chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
    messages = [json.loads(line) for line in chat_log.read_text(encoding="utf-8").splitlines()]
    assert messages[-2]["role"] == "operator"
    assert messages[-2]["content"] == "hi"
    assert messages[-1]["role"] == "orchestrator"
    assert messages[-1]["kind"] == "reply"
    assert messages[-1]["content"] == "reply to hi"


def test_mission_control_chat_render_keeps_long_transcript_scrollable(tmp_path: Path) -> None:
    from agent_orchestrator_tui.mission_control.rendering.snapshot import _render_sections

    mission_root, runs_db = seed_control_data(tmp_path)
    long_reply = "\n".join(f"stream line {index:02d}" for index in range(40))
    append_chat_message(
        mission_root,
        "mission-control-demo",
        long_reply,
        role="orchestrator",
        kind="reply",
    )
    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    _header, content, _footer = _render_sections(
        snapshot,
        page="chat",
        width=100,
        content_height=8,
    )
    rendered = "\n".join(content)

    assert len(content) > 8
    assert "stream line 00" in rendered
    assert "stream line 39" in rendered


def test_mission_control_textual_app_streams_live_reply(
    tmp_path: Path,
) -> None:
    import time

    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)

    def reply(message: str) -> str:
        return f"fallback reply to {message}"

    def stream(message: str, on_delta) -> str:
        on_delta("partial ")
        time.sleep(0.3)
        on_delta(f"reply to {message}")
        return f"partial reply to {message}"

    reply.stream = stream  # type: ignore[attr-defined]
    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
        operator_reply=reply,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("7", "c")
            await pilot.press("h", "i", "enter")

            for _ in range(20):
                await pilot.pause(0.05)
                content = app.query_one("#content", Static).render()
                content_text = getattr(content, "plain", str(content))
                if "partial" in content_text and "streaming" in content_text:
                    break
            else:
                raise AssertionError(content_text)

            await pilot.pause(0.4)
            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "Reply received" in notice_text

    asyncio.run(exercise_app())
    chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
    messages = [json.loads(line) for line in chat_log.read_text(encoding="utf-8").splitlines()]
    assert messages[-1]["role"] == "orchestrator"
    assert messages[-1]["kind"] == "reply"
    assert messages[-1]["content"] == "partial reply to hi"


def test_mission_control_textual_app_queues_live_replies(tmp_path: Path) -> None:
    import time

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)

    def reply(message: str) -> str:
        time.sleep(0.5)
        return f"reply to {message}"

    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
        operator_reply=reply,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("7", "c")
            await pilot.press("o", "n", "e", "enter")
            await pilot.press("c")
            await pilot.press("t", "w", "o", "enter")
            chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
            for _ in range(40):
                await pilot.pause(0.1)
                text = chat_log.read_text(encoding="utf-8")
                if "reply to one" in text and "reply to two" in text:
                    return
            raise AssertionError(chat_log.read_text(encoding="utf-8"))

    asyncio.run(exercise_app())
    chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
    messages = [json.loads(line) for line in chat_log.read_text(encoding="utf-8").splitlines()]
    replies = [
        message["content"]
        for message in messages
        if message["role"] == "orchestrator" and message["kind"] == "reply"
    ]
    assert replies[-2:] == ["reply to one", "reply to two"]


def test_mission_control_textual_app_cancels_and_rejects_empty_chat(
    tmp_path: Path,
) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
    original_chat = chat_log.read_text(encoding="utf-8")
    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("7", "c")
            chat_input = app.query_one("#chat-input")
            await pilot.press("d", "r", "a", "f", "t", "escape")

            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "Draft discarded" in notice_text
            assert not chat_input.has_class("composing")

            await pilot.press("c", "enter")
            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "Empty message was not saved" in notice_text
            assert not chat_input.has_class("composing")

    asyncio.run(exercise_app())
    assert chat_log.read_text(encoding="utf-8") == original_chat


def test_mission_control_textual_app_reports_reply_failures_and_empty_replies(
    tmp_path: Path,
) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    calls: list[str] = []

    def reply(message: str) -> str:
        calls.append(message)
        if message == "boom":
            raise RuntimeError("backend unavailable")
        return "   "

    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
        operator_reply=reply,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("7", "c")
            await pilot.press("b", "o", "o", "m", "enter")
            await pilot.pause(0.2)

            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "Reply failed: backend unavailable" in notice_text

            await pilot.press("c")
            await pilot.press("e", "m", "p", "t", "y", "enter")
            await pilot.pause(0.2)

            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "Reply backend returned no text" in notice_text

    asyncio.run(exercise_app())
    chat_log = mission_root / "mission-control-demo" / "operator-chat.jsonl"
    messages = [json.loads(line) for line in chat_log.read_text(encoding="utf-8").splitlines()]
    assert calls == ["boom", "empty"]
    assert messages[-2]["role"] == "operator"
    assert messages[-2]["content"] == "boom"
    assert messages[-1]["role"] == "operator"
    assert messages[-1]["content"] == "empty"


def test_mission_control_overview_uses_sticky_pane_headers(tmp_path: Path) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(80, 18)) as pilot:
            worker_header = app.query_one("#overview-worker-header", Static)
            worker_content = app.query_one("#overview-worker", Static)

            header_text = getattr(worker_header.render(), "plain", str(worker_header.render()))
            content_text = getattr(worker_content.render(), "plain", str(worker_content.render()))

            assert "WORKER" in header_text.upper()
            assert not content_text.startswith(header_text)

            await pilot.press("j", "j")
            scrolled_header_text = getattr(
                worker_header.render(), "plain", str(worker_header.render())
            )
            assert scrolled_header_text == header_text

    asyncio.run(exercise_app())

def test_mission_control_overview_uses_fixed_scrollable_panes(tmp_path: Path) -> None:
    from textual.containers import VerticalScroll

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(80, 18)) as pilot:
            content_scroll = app.query_one("#content-scroll", VerticalScroll)
            worker_scroll = app.query_one("#overview-worker-scroll", VerticalScroll)
            feature_scroll = app.query_one("#overview-feature-scroll", VerticalScroll)

            assert content_scroll.has_class("hidden")
            assert worker_scroll.has_class("active")

            await pilot.press("j")
            assert worker_scroll.scroll_y > 0
            assert feature_scroll.scroll_y == 0

            await pilot.press("tab")
            assert feature_scroll.has_class("active")
            worker_position = worker_scroll.scroll_y
            await pilot.press("j")
            assert worker_scroll.scroll_y == worker_position
            assert feature_scroll.scroll_y > 0

            progress_scroll = app.query_one("#overview-progress-scroll", VerticalScroll)
            feature_position = feature_scroll.scroll_y
            await pilot.click("#overview-progress-scroll", offset=(2, 1))
            assert progress_scroll.has_class("active")
            await pilot.press("j")
            assert feature_scroll.scroll_y == feature_position

            await pilot.press("2")
            assert not content_scroll.has_class("hidden")

    asyncio.run(exercise_app())


def test_mission_control_overview_feature_detail_follows_selected_task(tmp_path: Path) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Build TUI",
                scope="Show logs and artifacts",
                status="running",
                validation_assertion_ids=("A001",),
                latest_run_refs=("run-1",),
            ),
            FeatureTaskRecord(
                feature_task_id="F002",
                milestone_id="M001",
                title="Wire operator controls",
                scope="Support pane clicks and feature-specific task inspection.",
                status="planned",
                validation_assertion_ids=("A002",),
            ),
        )
    )
    store.save_validation_contract(
        (
            ValidationAssertion(
                id="A001",
                statement="Operator can inspect worker logs",
                source="plan",
                method="scrutiny",
                status="pass",
                evidence=("run-1:agent.log",),
                applicable_feature_task_ids=("F001",),
            ),
            ValidationAssertion(
                id="A002",
                statement="Operator can select a feature and see its unique scope",
                source="plan",
                method="scrutiny",
                status="untested",
                applicable_feature_task_ids=("F002",),
            ),
        )
    )

    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            detail = app.query_one("#overview-feature", Static)
            assert "Build TUI" in getattr(detail.render(), "plain", str(detail.render()))

            await pilot.press("tab", "tab")
            await pilot.press("n")

            detail_text = getattr(detail.render(), "plain", str(detail.render()))
            assert "Task: F002" in detail_text
            assert "Wire operator controls" in detail_text
            assert "Support pane clicks" in detail_text
            assert "Operator can select a feature" in detail_text
            assert "unique scope" in detail_text

    asyncio.run(exercise_app())


def test_mission_control_tasks_page_lifts_repeated_mission_scope(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    shared_goal = "Build a terminal Pomodoro timer with a menu bar companion."
    shared_context = "Repository is currently minimal."
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Start and inspect a timer",
                scope=(
                    f"Mission goal: {shared_goal}\n\n"
                    "Acceptance criterion: A CLI command can start, pause, and inspect a timer.\n\n"
                    f"Context: {shared_context}\n\n"
                    "Constraints:\n- CLI must be the source of truth."
                ),
                status="planned",
                validation_assertion_ids=("A001",),
            ),
            FeatureTaskRecord(
                feature_task_id="F002",
                milestone_id="M001",
                title="Configure durations",
                scope=(
                    f"Mission goal: {shared_goal}\n\n"
                    "Acceptance criterion: CLI configuration supports work and break durations.\n\n"
                    f"Context: {shared_context}\n\n"
                    "Constraints:\n- CLI must be the source of truth."
                ),
                status="planned",
                dependencies=("F001",),
                validation_assertion_ids=("A002",),
            ),
            FeatureTaskRecord(
                feature_task_id="F003",
                milestone_id="M001",
                title=(
                    "Timer state can be persisted or exposed through a local mechanism "
                    "that both CLI a..."
                ),
                scope=(
                    f"Mission goal: {shared_goal}\n\n"
                    "Acceptance criterion: Timer state can be persisted or exposed through a local "
                    "mechanism that both CLI and macOS companion can read reliably.\n\n"
                    f"Context: {shared_context}\n\n"
                    "Constraints:\n- CLI must be the source of truth."
                ),
                status="planned",
                dependencies=("F001", "F002"),
                validation_assertion_ids=("A003",),
            ),
        )
    )
    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    tasks = render_mission_control_snapshot(snapshot, page="tasks", width=120, height=64)

    assert "│ Mission goal:" in tasks
    assert "│   Build a terminal Pomodoro timer with a menu bar companion." in tasks
    assert "F002 [planned]" in tasks
    assert "│   Task:" in tasks
    assert "│   Dependencies:" in tasks
    assert "│     - F001" in tasks
    assert "F003 [planned]" in tasks
    assert (
        "│     Timer state can be persisted or exposed through a local mechanism that both "
        "CLI and macOS"
        in tasks
    )
    assert (
        "Timer state can be persisted or exposed through a local mechanism that both CLI a..."
        not in tasks
    )
    assert "│   Acceptance:" in tasks
    assert "│     A CLI command can start, pause, and inspect a timer." in tasks
    assert "│     CLI configuration supports work and break durations." in tasks
    assert "│ Context:" in tasks
    assert "│   Repository is currently minimal." in tasks
    assert "Scope: Mission goal:" not in tasks


def test_mission_control_displays_paused_when_state_running_without_live_worker(
    tmp_path: Path,
) -> None:
    mission_root, _runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_mission_state(
        {
            "status": "running",
            "current_milestone_id": "M001",
            "next_recommended_action": "Start the next planned feature.",
        }
    )
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Operator surface",
                objective="Expose mission state",
                status="planned",
                feature_task_ids=("F001",),
                validation_assertion_ids=("A001",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Build TUI",
                scope="Show logs and artifacts",
                status="planned",
                validation_assertion_ids=("A001",),
            ),
        )
    )
    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=None,
    )

    overview = render_mission_control_snapshot(
        snapshot,
        page="overview",
        width=100,
        height=48,
    )

    assert snapshot.status == "running"
    assert snapshot.display_status == "paused"
    assert "MISSION CONTROL | mission-control-demo | paused (state: running)" in overview
    assert "Worker Activity - paused" in overview
    assert "No live worker is currently recorded." in overview


def test_mission_control_displays_telemetry_pending_for_running_feature_without_run_row(
    tmp_path: Path,
) -> None:
    mission_root, _runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_mission_state(
        {
            "status": "running",
            "current_milestone_id": "M001",
            "current_feature_task_id": "F001",
            "next_recommended_action": "Wait for worker telemetry.",
        }
    )
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Operator surface",
                objective="Expose mission state",
                status="running",
                feature_task_ids=("F001",),
                validation_assertion_ids=("A001",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Build TUI",
                scope="Show logs and artifacts",
                status="running",
                validation_assertion_ids=("A001",),
            ),
        )
    )
    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=None,
    )

    overview = render_mission_control_snapshot(
        snapshot,
        page="overview",
        width=100,
        height=48,
    )

    assert snapshot.status == "running"
    assert snapshot.display_status == "running"
    assert "MISSION CONTROL | mission-control-demo | running" in overview
    assert "Worker Activity - telemetry pending" in overview
    assert "A feature task is marked running." in overview


def test_mission_control_home_prefers_current_needs_repair_feature(
    tmp_path: Path,
) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_mission_state(
        {
            "status": "needs_repair",
            "current_milestone_id": "M001",
            "current_feature_task_id": "F003",
            "next_recommended_action": "Repair F003.",
        }
    )
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Operator surface",
                objective="Expose mission state",
                status="needs_repair",
                feature_task_ids=("F001", "F002", "F003", "F004"),
                validation_assertion_ids=("A001",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="First slice",
                scope="Already passed",
                status="passed",
            ),
            FeatureTaskRecord(
                feature_task_id="F002",
                milestone_id="M001",
                title="Second slice",
                scope="Already passed",
                status="passed",
            ),
            FeatureTaskRecord(
                feature_task_id="F003",
                milestone_id="M001",
                title="Repair target",
                scope="Worked on and now needs repair",
                status="needs_repair",
            ),
            FeatureTaskRecord(
                feature_task_id="F004",
                milestone_id="M001",
                title="Future slice",
                scope="Not started",
                status="planned",
            ),
        )
    )
    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    overview = render_mission_control_snapshot(snapshot, page="overview", width=100, height=56)

    assert "Active Feature F003" in overview
    assert "Task: F003" in overview
    assert "needs_repair" in overview
    assert "Repair target" in overview


def test_mission_control_textual_home_auto_selection_follows_new_active_feature(
    tmp_path: Path,
) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    store = MissionStateStore(mission_root, "mission-control-demo")
    store.save_mission_state(
        {
            "status": "running",
            "current_milestone_id": "M001",
            "current_feature_task_id": "F002",
        }
    )
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Operator surface",
                objective="Expose mission state",
                status="running",
                feature_task_ids=("F001", "F002", "F003"),
                validation_assertion_ids=("A001",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="First slice",
                scope="Already passed",
                status="passed",
            ),
            FeatureTaskRecord(
                feature_task_id="F002",
                milestone_id="M001",
                title="Second slice",
                scope="Currently running",
                status="running",
            ),
            FeatureTaskRecord(
                feature_task_id="F003",
                milestone_id="M001",
                title="Third slice",
                scope="Next repair target",
                status="planned",
            ),
        )
    )

    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)):
            detail = app.query_one("#overview-feature", Static)
            detail_text = getattr(detail.render(), "plain", str(detail.render()))
            assert "Task: F002" in detail_text

            store.save_mission_state(
                {
                    "status": "needs_repair",
                    "current_milestone_id": "M001",
                    "current_feature_task_id": "F003",
                }
            )
            store.save_feature_tasks(
                (
                    FeatureTaskRecord(
                        feature_task_id="F001",
                        milestone_id="M001",
                        title="First slice",
                        scope="Already passed",
                        status="passed",
                    ),
                    FeatureTaskRecord(
                        feature_task_id="F002",
                        milestone_id="M001",
                        title="Second slice",
                        scope="Already passed",
                        status="passed",
                    ),
                    FeatureTaskRecord(
                        feature_task_id="F003",
                        milestone_id="M001",
                        title="Third slice",
                        scope="Needs repair after worker attempt",
                        status="needs_repair",
                    ),
                )
            )
            app._load_snapshot(force=True)
            app._update_view()

            detail_text = getattr(detail.render(), "plain", str(detail.render()))
            assert "Task: F003" in detail_text
            assert "Third slice" in detail_text
            assert "needs_repair" in detail_text

    asyncio.run(exercise_app())


def test_mission_control_tails_live_agent_attempt_log(tmp_path: Path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)
    mission_id = "mission-control-demo"
    store = MissionStateStore(mission_root, mission_id)
    store.record_feature_started(milestone_id="M001", feature_task_id="F001")
    run_id = "live-run"
    run_dir = tmp_path / "runs" / run_id
    workspace = tmp_path / "workspace" / run_id
    run_dir.mkdir(parents=True)
    workspace.mkdir(parents=True)
    (run_dir / "agent-attempt-1.log").write_text("worker started\nediting files\n", encoding="utf-8")
    task = tmp_path / "live-run.md"
    task.write_text("# Live run\n", encoding="utf-8")
    run_store = RunStore(runs_db)
    try:
        run_store.record_run_started(
            run_id,
            RunStarted(
                issue=issue_from_task_file("F001", task),
                agent="codex",
                workspace=workspace,
                run_dir=run_dir,
                branch="runner/f001",
                base_sha="abc",
                command=("codex", "exec"),
                mission_id=mission_id,
                milestone_id="M001",
                feature_task_id="F001",
                run_role="worker",
            ),
        )
    finally:
        run_store.close()

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id=mission_id,
        runs_db=runs_db,
    )
    overview = render_mission_control_snapshot(snapshot, page="overview", width=100, height=48)

    assert snapshot.has_live_worker
    assert "Active Worker live-run  F001" in overview
    assert "agent-attempt-1.log | worker started" in overview
    assert "agent-attempt-1.log | editing files" in overview


def test_mission_control_textual_app_can_start_paused_mission(
    tmp_path: Path,
) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    starts: list[str] = []

    def start_mission() -> str:
        starts.append("started")
        return "passed: mission advanced"

    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=60,
        start_mission=start_mission,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("s")
            await pilot.pause(0.2)

            notice = app.query_one("#notice", Static).render()
            notice_text = getattr(notice, "plain", str(notice))
            assert "passed: mission advanced" in notice_text

    asyncio.run(exercise_app())
    assert starts == ["started"]


def test_mission_control_textual_full_operator_flow(tmp_path: Path) -> None:
    from textual.containers import VerticalScroll
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root = tmp_path / "_missions"
    mission_id = "mission-control-demo"
    store = MissionStateStore(mission_root, mission_id)
    shared_goal = "Build a terminal Pomodoro timer with a menu bar companion."
    shared_context = "Repository is currently minimal."
    store.save_mission({"title": "Pomodoro Mission", "goal": shared_goal})
    store.save_mission_state(
        {
            "status": "running",
            "current_milestone_id": "M001",
            "next_recommended_action": "Start the next planned feature.",
        }
    )
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="Timer foundation",
                objective="Build CLI timer slices",
                status="planned",
                feature_task_ids=("F001", "F002", "F003"),
                validation_assertion_ids=("A001", "A002", "A003"),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Start and inspect a timer",
                scope=(
                    f"Mission goal: {shared_goal}\n\n"
                    "Acceptance criterion: A CLI command can start, pause, and inspect a timer.\n\n"
                    f"Context: {shared_context}\n\n"
                    "Constraints:\n- CLI must be the source of truth."
                ),
                status="planned",
                validation_assertion_ids=("A001",),
            ),
            FeatureTaskRecord(
                feature_task_id="F002",
                milestone_id="M001",
                title="Configure durations",
                scope=(
                    f"Mission goal: {shared_goal}\n\n"
                    "Acceptance criterion: CLI configuration supports work and break durations.\n\n"
                    f"Context: {shared_context}\n\n"
                    "Constraints:\n- CLI must be the source of truth."
                ),
                status="planned",
                dependencies=("F001",),
                validation_assertion_ids=("A002",),
            ),
            FeatureTaskRecord(
                feature_task_id="F003",
                milestone_id="M001",
                title=(
                    "Timer state can be persisted or exposed through a local mechanism "
                    "that both CLI a..."
                ),
                scope=(
                    f"Mission goal: {shared_goal}\n\n"
                    "Acceptance criterion: Timer state can be persisted or exposed through a local "
                    "mechanism that both CLI and macOS companion can read reliably.\n\n"
                    f"Context: {shared_context}\n\n"
                    "Constraints:\n- CLI must be the source of truth."
                ),
                status="planned",
                dependencies=("F001", "F002"),
                validation_assertion_ids=("A003",),
            ),
        )
    )
    store.save_validation_contract(
        (
            ValidationAssertion(
                id="A001",
                statement="CLI can start, pause, and inspect a timer",
                source="plan",
                method="scrutiny",
                status="untested",
                applicable_feature_task_ids=("F001",),
            ),
            ValidationAssertion(
                id="A002",
                statement="CLI configuration supports work and break durations",
                source="plan",
                method="scrutiny",
                status="untested",
                applicable_feature_task_ids=("F002",),
            ),
            ValidationAssertion(
                id="A003",
                statement="Timer state can be read by CLI and macOS companion",
                source="plan",
                method="scrutiny",
                status="untested",
                applicable_feature_task_ids=("F003",),
            ),
        )
    )
    store.save_discovered_issues(())

    runs_db = tmp_path / "runs.db"
    RunStore(runs_db).close()

    def start_mission() -> str:
        run_id = "live-run"
        run_dir = tmp_path / "runs" / run_id
        run_dir.mkdir(parents=True)
        (run_dir / "agent.log").write_text("worker started\nstill running\n", encoding="utf-8")
        task_file = tmp_path / f"{run_id}.md"
        task_file.write_text("# Live run\n", encoding="utf-8")
        run_store = RunStore(runs_db)
        try:
            run_store.record_run(
                run_id,
                RunResult(
                    issue=issue_from_task_file(run_id, task_file),
                    agent="noop",
                    status="pass",
                    workspace=tmp_path / "workspace" / run_id,
                    run_dir=run_dir,
                    branch=f"agent/{run_id}",
                    base_sha="abc",
                    head_sha="def",
                    command=("noop",),
                    agent_exit_code=0,
                    timed_out=False,
                    validation={},
                    diff_stat="",
                    changed_files=(),
                    artifacts=(),
                    notes="started",
                    mission_id=mission_id,
                    milestone_id="M001",
                    feature_task_id="F001",
                    run_role="worker",
                ),
            )
            run_store.conn.execute(
                "UPDATE runs SET status = ? WHERE run_id = ?",
                ("running", run_id),
            )
            run_store.conn.commit()
        finally:
            run_store.close()
        store.record_feature_started(milestone_id="M001", feature_task_id="F001")
        store.set_milestone_status("M001", "running", run_id=run_id)
        store.set_feature_status("F001", "running", run_id=run_id)
        return "running: mission advanced"

    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id=mission_id,
        runs_db=runs_db,
        refresh_seconds=0.05,
        operator_reply=lambda message: f"reply to {message}",
        start_mission=start_mission,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            assert app.last_snapshot is not None
            assert app.last_snapshot.display_status == "paused"
            summary = app.query_one("#summary", Static).render()
            assert "paused state=running" in getattr(summary, "plain", str(summary))

            await pilot.click("#overview-progress-scroll", offset=(2, 1))
            progress_scroll = app.query_one("#overview-progress-scroll", VerticalScroll)
            assert progress_scroll.has_class("active")

            await pilot.press("3")
            content = app.query_one("#content", Static).render()
            task_text = getattr(content, "plain", str(content))
            assert "SHARED MISSION CONTEXT" in task_text
            assert "F002 [planned]" in task_text
            assert "Dependencies:" in task_text
            assert "- F001" in task_text
            assert (
                "Timer state can be persisted or exposed through a local mechanism that both CLI"
                in task_text
            )
            assert (
                "Timer state can be persisted or exposed through a local mechanism that both "
                "CLI a..."
                not in task_text
            )

            await pilot.press("7")
            await pilot.pause(0.1)
            assert app.page_index == 6
            await pilot.press("c")
            await pilot.pause(0.1)
            chat_input = app.query_one("#chat-input")
            assert chat_input.has_class("composing")
            assert chat_input.has_focus
            await pilot.press("h", "e", "l", "l", "o", "enter")
            await pilot.pause(0.2)
            chat_log = mission_root / mission_id / "operator-chat.jsonl"
            chat_text = chat_log.read_text(encoding="utf-8")
            assert "hello" in chat_text
            assert "reply to hello" in chat_text

            store.save_mission_state(
                {
                    "status": "validating",
                    "current_milestone_id": "M001",
                    "next_recommended_action": "Wait for validation.",
                }
            )
            await pilot.pause(0.2)
            assert app.last_snapshot is not None
            assert app.last_snapshot.status == "validating"

            await pilot.press("s")
            await pilot.pause(0.3)
            assert app.last_snapshot is not None
            assert app.last_snapshot.has_live_worker
            assert app.last_snapshot.display_status == "running"
            summary = app.query_one("#summary", Static).render()
            assert "| running |" in getattr(summary, "plain", str(summary))
            notice = app.query_one("#notice", Static).render()
            assert "running: mission advanced" in getattr(notice, "plain", str(notice))

    asyncio.run(exercise_app())


def test_mission_control_textual_app_auto_polls_status_updates(tmp_path: Path) -> None:
    from textual.widgets import Static

    from agent_orchestrator_tui.mission_control.terminal.textual_app import (
        MissionControlTextualApp,
    )

    mission_root, runs_db = seed_control_data(tmp_path)
    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
        refresh_seconds=0.05,
    )
    store = MissionStateStore(mission_root, "mission-control-demo")

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            assert app.last_snapshot is not None
            assert app.last_snapshot.status == "running"

            store.save_mission_state(
                {
                    "status": "validating",
                    "current_milestone_id": "M001",
                    "next_recommended_action": "Wait for validator evidence.",
                }
            )
            await pilot.pause(0.25)

            assert app.last_snapshot is not None
            assert app.last_snapshot.status == "validating"
            summary = app.query_one("#summary", Static).render()
            summary_text = getattr(summary, "plain", str(summary))
            assert "| validating |" in summary_text

    asyncio.run(exercise_app())


def test_mission_control_malformed_png_preview_does_not_crash(tmp_path: Path) -> None:
    def _png_chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", 0)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
        + _png_chunk(b"IDAT", zlib.compress(b"\x00"))
        + _png_chunk(b"IEND", b"")
    )
    path = tmp_path / "truncated.png"
    path.write_bytes(png)

    preview, fields = render_png_preview(path)

    assert "Unable to render PNG preview" in preview
    assert ("preview", "unavailable") in fields


def test_cli_import_does_not_eagerly_import_mission_control_tui() -> None:
    for module_name in list(sys.modules):
        if module_name == "agent_orchestrator_tui" or module_name.startswith(
            "agent_orchestrator_tui."
        ):
            sys.modules.pop(module_name, None)

    import agent_orchestrator.cli as cli_module

    importlib.reload(cli_module)

    assert "agent_orchestrator_tui" not in sys.modules
