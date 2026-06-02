import json
from pathlib import Path

from agent_orchestrator.issue_sources.local_files import LocalTrackerLifecycle


def test_local_tracker_lifecycle_dry_by_default_does_not_mutate_task(tmp_path: Path) -> None:
    task = tmp_path / "task.md"
    task.write_text("# Task\nbody")
    lifecycle = LocalTrackerLifecycle(task_file=task, issue_id="LOCAL-1")
    result = lifecycle.claim("LOCAL-1", assignee="me")
    assert result.status == "skipped"
    assert task.read_text() == "# Task\nbody"
    assert not task.with_suffix(".md.tracker.json").exists()


def test_local_tracker_lifecycle_writes_under_run_tracker_when_explicit(tmp_path: Path) -> None:
    task = tmp_path / "task.md"
    task.write_text("# Task\nbody")
    lifecycle = LocalTrackerLifecycle(task_file=task, issue_id="LOCAL-1", write=True, run_id="run-1", run_root=tmp_path)
    result = lifecycle.publish_evidence("LOCAL-1", "evidence.md")
    assert result.status == "success"
    state_path = tmp_path / "_runs" / "run-1" / "tracker" / "LOCAL-1.json"
    data = json.loads(state_path.read_text())
    assert data["publish_evidence"]["evidence"] == "evidence.md"
    assert task.read_text() == "# Task\nbody"
