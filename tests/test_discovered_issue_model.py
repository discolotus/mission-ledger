import pytest

from agent_orchestrator.core.issues.discovered import (
    from_behavior_results,
    from_handoff,
    from_merge_conflict,
    from_validator_run,
    transition_discovered_issue,
)
from agent_orchestrator.core.models import AssertionVerdict, BehaviorResult, DiscoveredIssue, ValidatorRun


def test_transition_discovered_issue_records_history_and_waiver():
    issue = DiscoveredIssue(
        issue_id="DI-001",
        mission_id="mission-1",
        source_type="validator_finding",
        source_ref="A001",
        title="Assertion failed",
        description="Expected behavior missing",
    )

    accepted = transition_discovered_issue(issue, "accepted", "host", "Real defect")
    planned = transition_discovered_issue(accepted, "repair_planned", "host", "Repair task R001", ("repair.md",))

    assert planned.status == "repair_planned"
    assert planned.history[-1].previous_status == "accepted"
    assert planned.evidence_refs == ("repair.md",)

    with pytest.raises(ValueError, match="illegal"):
        transition_discovered_issue(planned, "resolved", "host", "Skipping validation")

    waived = transition_discovered_issue(accepted, "waived", "operator", "Accepted risk")
    assert waived.waiver["actor"] == "operator"


def test_duplicate_transition_requires_canonical_issue():
    issue = DiscoveredIssue(
        issue_id="DI-002",
        mission_id="mission-1",
        source_type="handoff",
        source_ref="risks[0]",
        title="Duplicate",
        description="Same as DI-001",
    )
    with pytest.raises(ValueError, match="duplicate_of"):
        transition_discovered_issue(issue, "duplicate", "host", "same issue")
    duplicate = transition_discovered_issue(issue, "duplicate", "host", "same issue", duplicate_of="DI-001")
    assert duplicate.duplicate_of == "DI-001"


def test_transitions_require_actor_reason_reject_unknown_and_terminal_reopen():
    issue = DiscoveredIssue(
        issue_id="DI-003",
        mission_id="mission-1",
        source_type="operator",
        source_ref="comment",
        title="Manual finding",
        description="Needs triage",
    )

    with pytest.raises(ValueError, match="actor"):
        transition_discovered_issue(issue, "accepted", "", "valid")
    with pytest.raises(ValueError, match="reason"):
        transition_discovered_issue(issue, "accepted", "host", "")
    with pytest.raises(ValueError, match="unknown"):
        transition_discovered_issue(issue, "reopened", "host", "not a lifecycle status")

    accepted = transition_discovered_issue(issue, "accepted", "host", "real issue")
    waived = transition_discovered_issue(accepted, "waived", "operator", "documented exception", external_tracker_ref="OPS-12")

    assert waived.waiver["reason"] == "documented exception"
    assert waived.external_tracker_ref == "OPS-12"
    assert len(waived.history) == 2
    assert waived.history[-1].evidence_refs == ()
    with pytest.raises(ValueError, match="illegal"):
        transition_discovered_issue(waived, "accepted", "operator", "reopen")


def test_normalizes_handoff_findings():
    issues = from_handoff(
        {
            "not_completed": ["Export headers still unordered"],
            "risks": ["Large exports may timeout"],
            "followups": ["Add XLSX later"],
            "acceptance_criteria": [{"id": "A001", "status": "fail", "reason": "Missing headers"}],
        },
        {"mission_id": "mission-1", "milestone_id": "M001", "feature_task_id": "F001", "run_id": "RUN-1"},
    )

    assert len(issues) == 4
    assert issues[0].blocking is True
    assert issues[2].blocking is False
    assert issues[3].assertion_ids == ("A001",)


def test_normalizes_validator_behavior_and_merge_findings():
    validator_issues = from_validator_run(
        ValidatorRun(
            status="failed",
            verdicts=(AssertionVerdict(assertion_id="A001", status="fail", reason="No CSV", evidence="evidence.md"),),
        ),
        {"mission_id": "mission-1", "run_id": "RUN-2"},
    )
    behavior_issues = from_behavior_results(
        (BehaviorResult(name="smoke", status="failed", command="pytest", missing_artifacts=("trace.zip",)),),
        {"path": "artifacts.json"},
        {"mission_id": "mission-1", "run_id": "RUN-3"},
    )
    merge_issues = from_merge_conflict(
        {"conflict_id": "C001", "files": ["src/app.py"], "run_ids": ["RUN-1", "RUN-2"]},
        {"mission_id": "mission-1"},
    )

    assert validator_issues[0].source_type == "validator_finding"
    assert behavior_issues[0].source_type == "behavior_result"
    assert behavior_issues[0].evidence_refs[-1] == "artifacts.json"
    assert merge_issues[0].category == "merge_conflict"
    assert merge_issues[0].affected_files == ("src/app.py",)
