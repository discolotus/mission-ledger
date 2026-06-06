from pathlib import Path

from agent_orchestrator.core.issues.discovered import (
    from_behavior_results,
    from_handoff,
    from_merge_conflict,
    from_validator_run,
)
from agent_orchestrator.core.models import AssertionVerdict, BehaviorResult, DiscoveredIssue, ValidatorRun


MISSION_REFS = {
    "mission_id": "export-csv-v1",
    "milestone_id": "M001",
    "feature_task_id": "F001",
    "run_id": "RUN-001",
    "evidence_ref": "_runs/RUN-001/handoff.json _runs/RUN-001/diff.patch",
}


def test_from_handoff_preserves_refs_evidence_and_stable_generated_ids():
    issues = from_handoff(
        {
            "not_completed": ["CSV header ordering is unfinished"],
            "blockers": ["CSV export crashes before writing a file"],
            "risks": ["Large exports may timeout"],
            "followups": ["Add XLSX export later"],
            "acceptance_criteria": [
                {"id": "A001", "status": "failed", "statement": "CSV contains headers", "reason": "headers absent", "evidence": "validator.md#A001", "evidence_refs": ["trace.json"]},
                {"id": "A002", "status": "pass", "statement": "Ignored passing claim"},
            ],
        },
        MISSION_REFS,
    )

    assert [issue.issue_id for issue in issues] == [
        "DI-EXPORTCS-RUN001-HANDOFF-001",
        "DI-EXPORTCS-RUN001-HANDOFF-002",
        "DI-EXPORTCS-RUN001-HANDOFF-003",
        "DI-EXPORTCS-RUN001-HANDOFF-004",
        "DI-EXPORTCS-RUN001-HANDOFF-005",
    ]
    assert issues[0].source_type == "handoff"
    assert issues[0].source_ref == "not_completed"
    assert issues[0].evidence_refs == ("_runs/RUN-001/handoff.json", "_runs/RUN-001/diff.patch")
    assert issues[1].source_ref == "blockers"
    assert issues[1].blocking is True
    assert issues[2].source_ref == "risks"
    assert issues[2].blocking is False
    assert issues[3].source_ref == "followups"
    assert issues[3].blocking is False
    assert issues[4].assertion_ids == ("A001",)
    assert issues[4].milestone_id == "M001"
    assert issues[4].feature_task_id == "F001"
    assert issues[4].run_id == "RUN-001"
    assert issues[4].evidence_refs == ("validator.md#A001", "trace.json", "_runs/RUN-001/handoff.json", "_runs/RUN-001/diff.patch")


def test_historical_handoff_risks_load_as_nonblocking() -> None:
    issue = DiscoveredIssue.from_json(
        {
            "issue_id": "DI-1",
            "mission_id": "m1",
            "source_type": "handoff",
            "source_ref": "risks",
            "title": "Later slice still needs integration",
            "description": "Future integration is not done yet.",
            "blocking": True,
        }
    )

    assert issue.blocking is False

    promoted = DiscoveredIssue.from_json(
        {
            "issue_id": "DI-2",
            "mission_id": "m1",
            "source_type": "handoff",
            "source_ref": "risks",
            "title": "Unsafe live trading guardrail",
            "description": "Unsafe to continue.",
            "status": "blocked",
            "blocking": True,
        }
    )

    assert promoted.blocking is True


def test_from_handoff_preserves_structured_risk_severity_and_evidence() -> None:
    issues = from_handoff(
        {
            "risks": [
                {
                    "title": "Unsafe live trading guardrail",
                    "description": "Unsafe to continue because this affects later steps.",
                    "severity": "critical",
                    "category": "security_risk",
                    "evidence": ["risk.md"],
                }
            ],
        },
        MISSION_REFS,
    )

    assert len(issues) == 1
    assert issues[0].title == "Unsafe live trading guardrail"
    assert issues[0].severity == "critical"
    assert issues[0].category == "security_risk"
    assert issues[0].blocking is False
    assert issues[0].evidence_refs == ("risk.md", "_runs/RUN-001/handoff.json", "_runs/RUN-001/diff.patch")


def test_from_validator_run_preserves_failed_unknown_verdict_evidence_and_required_blocking():
    issues = from_validator_run(
        ValidatorRun(
            status="failed",
            summary="validator summary",
            repair_required=True,
            repair_instructions="fix headers",
            raw_output_path=Path("_runs/RUN-002/validator.json"),
            verdicts=(
                AssertionVerdict(assertion_id="A001", status="pass"),
                AssertionVerdict(assertion_id="A002", status="fail", reason="No data rows", evidence="validator.md#A002", required=True),
                AssertionVerdict(assertion_id="A003", status="unknown", reason="Could not inspect", evidence="validator.md#A003", required=False),
            ),
        ),
        {"mission_id": "export-csv-v1", "run_id": "RUN-002"},
    )

    assert [issue.source_ref for issue in issues] == ["A002", "A003"]
    assert issues[0].issue_id == "DI-EXPORTCS-RUN002-VALIDATOR-001"
    assert issues[0].blocking is True
    assert issues[0].evidence_refs == ("validator.md#A002", "_runs/RUN-002/validator.json")
    assert "Repair recommendation: fix headers" in issues[0].description
    assert issues[1].blocking is False
    assert issues[1].category == "unknown"


def test_from_behavior_results_preserves_artifact_paths_manifest_and_missing_artifacts():
    issues = from_behavior_results(
        (
            BehaviorResult(
                name="download-smoke",
                status="failed",
                command="pytest tests/e2e",
                log_path=Path("_runs/RUN-003/behavior.log"),
                artifacts=(Path("_runs/RUN-003/screenshot.png"), Path("_runs/RUN-003/trace.zip")),
                missing_artifacts=("video.mp4",),
                notes="Download button did not respond",
            ),
        ),
        {"path": "_runs/RUN-003/artifacts.json"},
        {"mission_id": "export-csv-v1", "run_id": "RUN-003"},
    )

    assert len(issues) == 1
    assert issues[0].source_type == "behavior_result"
    assert issues[0].source_ref == "download-smoke"
    assert issues[0].evidence_refs == (
        "_runs/RUN-003/screenshot.png",
        "_runs/RUN-003/trace.zip",
        "_runs/RUN-003/behavior.log",
        "_runs/RUN-003/artifacts.json",
    )
    assert "video.mp4" in issues[0].description


def test_from_merge_conflict_preserves_conflict_refs_files_and_evidence():
    issues = from_merge_conflict(
        {
            "conflict_id": "merge-RUN-1-RUN-2",
            "summary": "app.py has overlapping edits",
            "files": ["src/app.py", "tests/test_app.py"],
            "run_ids": ["RUN-1", "RUN-2"],
            "evidence_refs": ["_runs/merge/conflict.patch"],
        },
        {"mission_id": "export-csv-v1", "milestone_id": "M002"},
    )

    assert issues[0].issue_id == "DI-EXPORTCS-MERGE-001"
    assert issues[0].source_type == "merge_conflict"
    assert issues[0].source_ref == "merge-RUN-1-RUN-2"
    assert issues[0].milestone_id == "M002"
    assert issues[0].affected_files == ("src/app.py", "tests/test_app.py")
    assert issues[0].evidence_refs == ("_runs/merge/conflict.patch",)


def test_generated_ids_do_not_collide_across_runs():
    first = from_validator_run(
        ValidatorRun(status="failed", verdicts=(AssertionVerdict(assertion_id="A001", status="fail"),)),
        {"mission_id": "export-csv-v1", "run_id": "RUN-2026-05-14-A"},
    )
    second = from_validator_run(
        ValidatorRun(status="failed", verdicts=(AssertionVerdict(assertion_id="A001", status="fail"),)),
        {"mission_id": "export-csv-v1", "run_id": "RUN-2026-05-14-B"},
    )

    assert first[0].issue_id != second[0].issue_id
