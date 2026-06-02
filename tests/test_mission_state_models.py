from agent_orchestrator.core.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    LifecycleEvent,
    MilestoneRecord,
    RepairTaskRecord,
)


def test_mission_record_required_fields_are_enforced_by_constructors():
    try:
        LifecycleEvent(timestamp="2026-05-14T00:00:00Z", actor="host", event_type="mission_created")  # type: ignore[call-arg]
    except TypeError as exc:
        assert "event_id" in str(exc)
    else:  # pragma: no cover - documents required dataclass field behavior
        raise AssertionError("LifecycleEvent accepted a missing event_id")

    try:
        MilestoneRecord(title="Missing id", objective="test")  # type: ignore[call-arg]
    except TypeError as exc:
        assert "milestone_id" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("MilestoneRecord accepted a missing milestone_id")

    try:
        FeatureTaskRecord(feature_task_id="F001", title="Missing milestone", scope="test")  # type: ignore[call-arg]
    except TypeError as exc:
        assert "milestone_id" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("FeatureTaskRecord accepted a missing milestone_id")


def test_mission_records_round_trip_json():
    event = LifecycleEvent(
        event_id="E001",
        timestamp="2026-05-14T00:00:00Z",
        actor="host",
        event_type="feature_started",
        affected_ids={"feature_task_id": "F001"},
        previous_status="planned",
        new_status="running",
        evidence_refs=("run.json",),
        summary="Started feature",
    )
    milestone = MilestoneRecord(
        milestone_id="M001",
        title="Export CSV",
        objective="Deliver CSV export",
        status="running",
        feature_task_ids=("F001",),
        validation_assertion_ids=("A001",),
        history=(event,),
    )
    feature = FeatureTaskRecord(
        feature_task_id="F001",
        milestone_id="M001",
        title="Add endpoint",
        scope="Create CSV endpoint",
        validation_assertion_ids=("A001",),
        status_history=(event,),
    )
    repair = RepairTaskRecord(
        repair_task_id="R001",
        source_discovered_issue_ids=("DI-001",),
        target_feature_task_id="F001",
        attempt_number=2,
    )

    assert MilestoneRecord.from_json(milestone.to_json()).milestone_id == "M001"
    assert FeatureTaskRecord.from_json(feature.to_json()).feature_task_id == "F001"
    assert RepairTaskRecord.from_json(repair.to_json()).source_discovered_issue_ids == ("DI-001",)
    assert LifecycleEvent.from_json(event.to_json()).affected_ids == {"feature_task_id": "F001"}


def test_discovered_issue_preserves_ids_and_refs():
    issue = DiscoveredIssue(
        issue_id="DI-001",
        mission_id="export-csv-v1",
        milestone_id="M001",
        feature_task_id="F001",
        run_id="RUN-1",
        run_role="worker",
        source_type="handoff",
        source_ref="handoff.json:not_completed[0]",
        title="CSV headers unfinished",
        description="Worker did not complete header ordering.",
        assertion_ids=("A001",),
        evidence_refs=("handoff.json",),
    )

    loaded = DiscoveredIssue.from_json(issue.to_json())

    assert loaded.issue_id == "DI-001"
    assert loaded.mission_id == "export-csv-v1"
    assert loaded.assertion_ids == ("A001",)
    assert loaded.evidence_refs == ("handoff.json",)
