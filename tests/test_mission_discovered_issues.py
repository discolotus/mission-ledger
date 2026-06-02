import json
from pathlib import Path

from agent_orchestrator.core.mission.discovered_issues import (
    mark_repair_source_issues_resolved,
    record_discovered_issues_for_result,
    record_merge_attempt_issue,
    record_resolved_repair_issue,
)
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    Handoff,
    MilestoneRecord,
    NormalizedIssue,
    RunResult,
)
from agent_orchestrator.merge.queue import MergeAttempt


def _store(tmp_path: Path) -> MissionStateStore:
    store = MissionStateStore(tmp_path / "_missions", "mission-1")
    store.save_mission({"title": "Mission", "goal": "ship"})
    store.save_mission_state({"status": "running"})
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="MVP",
                objective="ship",
                feature_task_ids=("F001",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Task",
                scope="ship",
            ),
        )
    )
    store.save_discovered_issues(())
    return store


def _result(tmp_path: Path, *, run_id: str = "RUN-001") -> RunResult:
    run_dir = tmp_path / "_runs" / run_id
    workspace = tmp_path / "workspace"
    run_dir.mkdir(parents=True, exist_ok=True)
    workspace.mkdir(exist_ok=True)
    return RunResult(
        issue=NormalizedIssue(source="local", external_id="F001", title="Task", body="ship"),
        agent="noop",
        status="pass",
        workspace=workspace,
        run_dir=run_dir,
        branch="runner/test",
        base_sha="base",
        head_sha="head",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={},
        diff_stat="",
        changed_files=(),
    )


def test_record_discovered_issues_for_result_persists_and_attaches_refs(tmp_path):
    store = _store(tmp_path)
    result = _result(tmp_path)
    handoff = Handoff(
        path=result.run_dir / "handoff.json",
        present=True,
        valid=True,
        data={"risks": ["Export may timeout"]},
    )
    result = RunResult(**{**result.__dict__, "handoff": handoff})

    issues = record_discovered_issues_for_result(
        store.path,
        mission_id="mission-1",
        milestone_id="M001",
        feature_task_id="F001",
        result=result,
    )

    assert len(issues) == 1
    assert issues[0].source_type == "handoff"
    persisted = json.loads((store.path / "discovered-issues.json").read_text())["issues"]
    assert persisted[0]["title"] == "Export may timeout"
    assert store.load_milestones()[0].discovered_issue_ids == (issues[0].issue_id,)
    assert store.load_feature_tasks()[0].discovered_issue_ids == (issues[0].issue_id,)


def test_mark_repair_source_issues_resolved_records_history(tmp_path):
    store = _store(tmp_path)
    issue = DiscoveredIssue(
        issue_id="DI-001",
        mission_id="mission-1",
        milestone_id="M001",
        feature_task_id="F001",
        source_type="handoff",
        source_ref="risks",
        title="Export may timeout",
        description="risk",
        blocking=True,
    )
    store.save_discovered_issues((issue,))

    mark_repair_source_issues_resolved(
        store.path,
        mission_id="mission-1",
        feature_task_id="F001",
        repair_issue_ids=("DI-001",),
        result=_result(tmp_path, run_id="RUN-REPAIR"),
    )

    resolved = store.load_discovered_issues()[0]
    assert resolved.status == "resolved"
    assert resolved.history[0].event_type == "issue_resolved_by_repair"
    assert resolved.history[0].affected_ids["run_id"] == "RUN-REPAIR"


def test_record_resolved_repair_issue_preserves_validator_evidence(tmp_path):
    store = _store(tmp_path)

    record_resolved_repair_issue(
        store.path,
        {
            "mission_id": "mission-1",
            "milestone_id": "M001",
            "feature_task_id": "F001",
            "source_run_id": "RUN-001",
            "failed_assertion_ids": ["A001"],
            "validator_reason": "CSV missing",
            "validator_artifact_path": str(tmp_path / "_runs" / "RUN-001" / "validator.json"),
            "post_repair_validator_artifact_path": str(
                tmp_path / "_runs" / "RUN-001" / "post.json"
            ),
        },
    )

    issue = store.load_discovered_issues()[0]
    assert issue.status == "resolved"
    assert issue.source_type == "validator_finding"
    assert issue.assertion_ids == ("A001",)
    assert len(issue.evidence_refs) == 2
    assert store.load_feature_tasks()[0].discovered_issue_ids == (issue.issue_id,)


def test_record_merge_attempt_issue_persists_blocking_merge_issue(tmp_path):
    store = _store(tmp_path)
    merge_dir = tmp_path / "_runs" / "RUN-001" / "merge"
    merge_dir.mkdir(parents=True)
    attempt = MergeAttempt(
        run_id="RUN-001",
        status="conflicted",
        integration_branch="ao/integration",
        changed_files=("src/app.py",),
        conflict_files=("src/app.py",),
        merge_dir=merge_dir,
        notes="conflict",
    )

    issue = record_merge_attempt_issue(
        store.path,
        mission_id="mission-1",
        milestone_id="M001",
        feature_task_id="F001",
        attempt=attempt,
        result=_result(tmp_path),
    )

    assert issue.source_type == "merge_conflict"
    assert issue.blocking is True
    assert store.load_discovered_issues()[0].affected_files == ("src/app.py",)
    assert store.load_milestones()[0].discovered_issue_ids == (issue.issue_id,)
