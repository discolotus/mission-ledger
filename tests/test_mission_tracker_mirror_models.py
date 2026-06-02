"""Tests for mission tracker mirror records."""

from agent_orchestrator.core.mission.models import MissionTrackerMirror
from agent_orchestrator.core.mission.report import render_status_markdown


def test_tracker_mirror_round_trips_and_preserves_external_reference():
    mirror = MissionTrackerMirror(
        mirror_id="github:F001",
        target_type="github",
        target_ref="example-org/agent-orchestrator",
        item_type="feature_task",
        item_id="F001",
        publication_mode="create_or_update",
        status="published",
        title="Endpoint task",
        body="Implement endpoint\n\nValidation assertions: A001",
        external_id="123",
        external_url="https://github.com/example-org/agent-orchestrator/issues/123",
        desired_parent_refs=("milestone:M001",),
        related_item_refs=("validation_assertion:A001",),
        ao_identity={"system": "agent-orchestrator", "mission_id": "mission-1"},
        mirror_health="healthy",
        tracker_comment_cursor="comment-1",
        target_metadata={"github": {"kind": "issue", "labels": ["ao:feature-task"]}},
    )

    restored = MissionTrackerMirror.from_json(mirror.to_json())

    assert restored == mirror
    assert restored.to_json()["external_url"].endswith("/issues/123")
    assert restored.local_id == "F001"
    assert restored.related_item_refs == ("validation_assertion:A001",)


def test_tracker_mirror_loads_old_minimal_records_with_defaults():
    restored = MissionTrackerMirror.from_json({
        "mirror_id": "noop:mission:mission-1",
        "target_type": "noop",
        "target_ref": "preview",
        "item_type": "mission",
        "item_id": "mission-1",
    })

    assert restored.status == "planned"
    assert restored.local_id == "mission-1"
    assert restored.desired_parent_refs == ()
    assert restored.ao_identity == {}
    assert restored.required is True


def test_status_markdown_renders_tracker_mirror_state():
    mission = {
        "mission_id": "mission-1",
        "title": "Export CSV",
        "status": "approved",
        "tracker_mirrors": [
            MissionTrackerMirror(
                mirror_id="github:F001",
                target_type="github",
                target_ref="example-org/agent-orchestrator",
                item_type="feature_task",
                item_id="F001",
                publication_mode="create_or_update",
                status="pending",
                title="Endpoint task",
            ).to_json(),
            MissionTrackerMirror(
                mirror_id="linear:M001",
                target_type="linear",
                target_ref="TEAM",
                item_type="milestone",
                item_id="M001",
                publication_mode="create_or_update",
                status="failed",
                title="MVP milestone",
                error="missing Linear token",
                required=True,
            ).to_json(),
            MissionTrackerMirror(
                mirror_id="linear:A001",
                target_type="linear",
                target_ref="TEAM",
                item_type="validation_assertion",
                item_id="A001",
                publication_mode="create_or_update",
                status="failed",
                title="Optional assertion",
                required=False,
                relationship_failures=("missing related issue F001",),
            ).to_json(),
        ],
    }

    rendered = render_status_markdown(mission, (), (), (), ())

    assert "## Tracker mirrors" in rendered
    assert "Target `linear:TEAM`" in rendered
    assert "required failures: 1, optional failures: 1" in rendered
    assert "`github:F001` `pending` github feature_task `F001`" in rendered
    assert "missing Linear token" in rendered
    assert "relationship failures: missing related issue F001" in rendered
