from agent_orchestrator.core.mission.status import derive_feature_status, derive_milestone_status, derive_mission_status
from agent_orchestrator.core.models import DiscoveredIssue, FeatureTaskRecord, MilestoneRecord, ValidationAssertion


def test_status_passes_when_required_assertions_pass_and_no_blockers():
    assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="pass"),)
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV", validation_assertion_ids=("A001",))
    milestone = MilestoneRecord(milestone_id="M001", title="MVP", objective="CSV", feature_task_ids=("F001",), validation_assertion_ids=("A001",))

    assert derive_feature_status(feature, assertions, ()) == "passed"
    assert derive_milestone_status(milestone, (feature,), assertions, ()) == "passed"
    assert derive_mission_status({"mission_id": "mission-1"}, (milestone,), assertions, (), features=(feature,)) == "passed"


def test_status_needs_repair_for_accepted_blocking_issue():
    assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="fail"),)
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV", validation_assertion_ids=("A001",))
    issue = DiscoveredIssue(
        issue_id="DI-001",
        mission_id="mission-1",
        milestone_id="M001",
        feature_task_id="F001",
        source_type="validator_finding",
        source_ref="A001",
        title="Assertion failed",
        description="CSV missing",
        status="accepted",
        assertion_ids=("A001",),
        blocking=True,
    )

    assert derive_feature_status(feature, assertions, (issue,)) == "needs_repair"


def test_status_blocked_for_blocked_issue_and_waived_issue_allows_pass():
    assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="waived"),)
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV", validation_assertion_ids=("A001",))
    blocked = DiscoveredIssue(issue_id="DI-001", mission_id="mission-1", source_type="operator", source_ref="comment", title="Need key", description="External API key", status="blocked")
    waived = DiscoveredIssue(issue_id="DI-002", mission_id="mission-1", feature_task_id="F001", source_type="operator", source_ref="comment", title="Nice to have", description="Waived", status="waived")

    assert derive_mission_status({"mission_id": "mission-1"}, (), assertions, (blocked,)) == "blocked"
    assert derive_feature_status(feature, assertions, (waived,)) == "passed"


def test_status_respects_merge_policy():
    milestone = MilestoneRecord(milestone_id="M001", title="MVP", objective="CSV", status="passed")
    assert derive_mission_status({"mission_id": "mission-1"}, (milestone,), (), (), {"required": True}) == "validating"
    assert derive_mission_status({"mission_id": "mission-1", "merge_complete": True}, (milestone,), (), (), {"required": True}) == "passed"


def test_status_ignores_waived_deferred_and_duplicate_blocking_issues():
    assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="pass"),)
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV", validation_assertion_ids=("A001",))
    issues = (
        DiscoveredIssue(issue_id="DI-W", mission_id="mission-1", feature_task_id="F001", source_type="operator", title="Waived", description="ok", status="waived", blocking=True),
        DiscoveredIssue(issue_id="DI-D", mission_id="mission-1", feature_task_id="F001", source_type="operator", title="Deferred", description="later", status="deferred", blocking=True),
        DiscoveredIssue(issue_id="DI-X", mission_id="mission-1", feature_task_id="F001", source_type="operator", title="Dupe", description="same", status="duplicate", duplicate_of="DI-W", blocking=True),
    )

    assert derive_feature_status(feature, assertions, issues) == "passed"


def test_status_failed_assertion_needs_repair_and_strict_unknown_blocks():
    failed_assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="fail"),)
    unknown_assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="unknown"),)
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV", validation_assertion_ids=("A001",))

    assert derive_feature_status(feature, failed_assertions, ()) == "needs_repair"
    assert derive_feature_status(feature, unknown_assertions, (), strict_unknown=False) == "planned"
    assert derive_feature_status(feature, unknown_assertions, (), strict_unknown=True) == "blocked"


def test_mission_status_uses_feature_records_before_passing():
    assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="fail"),)
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV", validation_assertion_ids=("A001",))
    milestone = MilestoneRecord(milestone_id="M001", title="MVP", objective="CSV", feature_task_ids=("F001",))

    assert derive_mission_status({"mission_id": "mission-1"}, (milestone,), assertions, (), features=(feature,)) == "needs_repair"


def test_feature_without_assertions_stays_planned():
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV")

    assert derive_feature_status(feature, (), ()) == "planned"


def test_milestone_can_pass_from_feature_level_assertions_only():
    assertions = (ValidationAssertion(id="A001", statement="CSV downloads", source="plan", status="pass"),)
    feature = FeatureTaskRecord(feature_task_id="F001", milestone_id="M001", title="Endpoint", scope="CSV", validation_assertion_ids=("A001",))
    milestone = MilestoneRecord(milestone_id="M001", title="MVP", objective="CSV", feature_task_ids=("F001",))

    assert derive_milestone_status(milestone, (feature,), assertions, ()) == "passed"
    assert derive_mission_status({"mission_id": "mission-1"}, (milestone,), assertions, (), features=(feature,)) == "passed"
