from agent_orchestrator.core.mission.report import render_discovered_issues_markdown, render_status_markdown
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.mission.status import derive_feature_status, derive_milestone_status
from agent_orchestrator.core.models import DiscoveredIssue, FeatureTaskRecord, MilestoneRecord, ValidationAssertion


def test_status_report_includes_traceable_ids_and_next_action():
    mission = {"mission_id": "mission-1", "title": "Export CSV", "goal": "Users can export CSV", "status": "running"}
    milestone = MilestoneRecord(milestone_id="M001", title="MVP", objective="CSV export", feature_task_ids=("F001",))
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV endpoint")
    assertion = ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="untested")
    issue = DiscoveredIssue(
        issue_id="DI-001",
        mission_id="mission-1",
        milestone_id="M001",
        feature_task_id="F001",
        source_type="handoff",
        source_ref="handoff.json:not_completed[0]",
        title="Headers missing",
        description="Worker did not finish headers",
        severity="high",
        evidence_refs=("_runs/RUN-1/handoff.json",),
    )

    markdown = render_status_markdown(mission, (milestone,), (feature,), (assertion,), (issue,), next_action="Create repair task R001.")

    assert "`DI-001`" in markdown
    assert "`M001`" in markdown
    assert "`F001`" in markdown
    assert "Create repair task R001." in markdown


def test_discovered_issues_report_orders_blocking_before_resolved():
    resolved = DiscoveredIssue(issue_id="DI-002", mission_id="mission-1", source_type="operator", source_ref="comment", title="Resolved", description="done", status="resolved", blocking=False)
    blocked = DiscoveredIssue(issue_id="DI-001", mission_id="mission-1", source_type="validator_finding", source_ref="A001", title="Blocked", description="fix", status="blocked", severity="critical", evidence_refs=("evidence.md",))

    markdown = render_discovered_issues_markdown((resolved, blocked))

    assert markdown.index("## Blocking") < markdown.index("## Resolved")
    assert "evidence.md" in markdown
    assert "`DI-001`" in markdown


def test_generated_mission_state_fixture_loads_derives_and_renders_without_losing_refs(tmp_path):
    store = MissionStateStore(tmp_path, "export-csv-v1")
    mission = {"title": "Export CSV", "goal": "Users can download CSV", "status": "running"}
    milestones = (
        MilestoneRecord(
            milestone_id="M001",
            title="CSV MVP",
            objective="Downloadable CSV endpoint",
            feature_task_ids=("F001", "F002"),
            validation_assertion_ids=("A001", "A002", "A003"),
        ),
    )
    features = (
        FeatureTaskRecord(
            feature_task_id="F001",
            milestone_id="M001",
            title="CSV endpoint",
            scope="Implement /exports.csv",
            validation_assertion_ids=("A001", "A002"),
            latest_run_refs=("_runs/RUN-001/run.json",),
            discovered_issue_ids=("DI-001",),
        ),
        FeatureTaskRecord(
            feature_task_id="F002",
            milestone_id="M001",
            title="CSV authorization",
            scope="Reject unauthorized exports",
            validation_assertion_ids=("A003",),
            latest_run_refs=("_runs/RUN-002/run.json",),
            discovered_issue_ids=("DI-002",),
        ),
    )
    assertions = (
        ValidationAssertion(id="A001", statement="CSV has headers", source="plan", status="pass", evidence=("validator.md#A001",)),
        ValidationAssertion(id="A002", statement="CSV has data rows", source="plan", status="fail", evidence=("validator.md#A002",)),
        ValidationAssertion(id="A003", statement="Unauthorized users are rejected", source="plan", status="pass", evidence=("validator.md#A003",)),
    )
    issues = (
        DiscoveredIssue(
            issue_id="DI-001",
            mission_id="export-csv-v1",
            milestone_id="M001",
            feature_task_id="F001",
            run_id="RUN-001",
            run_role="scrutiny_validator",
            source_type="validator_finding",
            source_ref="validator.md#A002",
            title="CSV rows missing",
            description="Validator found the export contains only headers.",
            status="accepted",
            severity="high",
            assertion_ids=("A002",),
            affected_files=("src/export.py",),
            evidence_refs=("_runs/RUN-001/validator.md", "_runs/RUN-001/output.csv"),
        ),
        DiscoveredIssue(
            issue_id="DI-002",
            mission_id="export-csv-v1",
            milestone_id="M001",
            feature_task_id="F002",
            run_id="RUN-002",
            run_role="worker",
            source_type="handoff",
            source_ref="handoff.json:followups[0]",
            title="Document CSV limits",
            description="Add admin docs for CSV size limits.",
            status="deferred",
            severity="low",
            blocking=False,
            evidence_refs=("_runs/RUN-002/handoff.json",),
            external_tracker_ref="DOC-44",
        ),
    )

    store.save_mission(mission)
    store.save_mission_state({"status": "running", "current_milestone_id": "M001"})
    store.save_milestones(milestones)
    store.save_feature_tasks(features)
    store.save_validation_contract(assertions)
    store.save_discovered_issues(issues)

    loaded_mission = store.load_mission()
    loaded_milestones = store.load_milestones()
    loaded_features = store.load_feature_tasks()
    loaded_assertions = store.load_validation_contract()
    loaded_issues = store.load_discovered_issues()

    assert derive_feature_status(loaded_features[0], loaded_assertions, loaded_issues) == "needs_repair"
    assert derive_feature_status(loaded_features[1], loaded_assertions, loaded_issues) == "passed"
    assert derive_milestone_status(loaded_milestones[0], loaded_features, loaded_assertions, loaded_issues) == "needs_repair"

    status_md = render_status_markdown(loaded_mission, loaded_milestones, loaded_features, loaded_assertions, loaded_issues)
    issues_md = render_discovered_issues_markdown(loaded_issues)

    assert "`export-csv-v1`" in status_md
    assert "`DI-001`" in status_md
    assert "`F001`" in status_md
    assert "validator.md#A002" in issues_md
    assert "_runs/RUN-001/output.csv" in issues_md
    assert loaded_issues[0].affected_files == ("src/export.py",)
    assert loaded_features[0].latest_run_refs == ("_runs/RUN-001/run.json",)
