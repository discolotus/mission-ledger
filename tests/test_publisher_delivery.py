"""Tests for publisher interface and fake publisher."""

from agent_orchestrator.core.models import (
    ArtifactDelivery,
    BehaviorArtifact,
    BehaviorArtifactManifest,
)
from agent_orchestrator.publishers.base import ArtifactPublisher
from agent_orchestrator.publishers.fake import FakePublisher


def _make_manifest(artifacts: list[BehaviorArtifact]) -> BehaviorArtifactManifest:
    return BehaviorArtifactManifest(
        schema_version="1",
        run_id="run-001",
        artifacts=tuple(artifacts),
    )


def test_fake_publisher_implements_protocol() -> None:
    pub = FakePublisher()
    assert isinstance(pub, ArtifactPublisher)
    assert pub.name == "fake"


def test_fake_publisher_delivers_captured_artifact() -> None:
    artifact = BehaviorArtifact(
        artifact_id="check-0",
        run_id="run-001",
        kind="json_report",
        media_type="json",
        capture_status="captured",
        label="report.json",
    )
    pub = FakePublisher()
    records = pub.deliver(_make_manifest([artifact]))

    assert len(records) == 1
    assert records[0].target == "fake"
    assert records[0].status == "uploaded"
    assert records[0].url == "fake://artifacts/check-0"
    assert records[0].adapter_id == "fake-check-0"
    assert records[0].error is None


def test_fake_publisher_skips_missing_artifact() -> None:
    artifact = BehaviorArtifact(
        artifact_id="check-0",
        run_id="run-001",
        kind="other",
        media_type="binary",
        capture_status="missing",
        label="lost.png",
    )
    pub = FakePublisher()
    records = pub.deliver(_make_manifest([artifact]))

    assert len(records) == 1
    assert records[0].status == "skipped"
    assert records[0].error is not None


def test_fake_publisher_skips_sensitive_artifact() -> None:
    artifact = BehaviorArtifact(
        artifact_id="check-0",
        run_id="run-001",
        kind="screenshot",
        media_type="image",
        capture_status="captured",
        redaction_status="skipped_sensitive",
        label="private.png",
    )
    pub = FakePublisher()
    records = pub.deliver(_make_manifest([artifact]))

    assert records[0].status == "skipped"
    assert "skipped_sensitive" in (records[0].error or "")


def test_fake_publisher_records_all_deliveries() -> None:
    artifacts = [
        BehaviorArtifact(artifact_id="a-0", run_id="r", kind="json_report", media_type="json", capture_status="captured"),
        BehaviorArtifact(artifact_id="a-1", run_id="r", kind="other", media_type="binary", capture_status="missing"),
    ]
    pub = FakePublisher()
    pub.deliver(_make_manifest(artifacts))

    assert len(pub.deliveries) == 2
    assert pub.deliveries[0].status == "uploaded"
    assert pub.deliveries[1].status == "skipped"


def test_fake_publisher_delivery_does_not_affect_validation_status() -> None:
    """Delivery failure must not affect behavior pass/fail — this test ensures
    the fake publisher returns records independently of any validation state."""
    artifact = BehaviorArtifact(
        artifact_id="check-0",
        run_id="run-001",
        kind="json_report",
        media_type="json",
        capture_status="captured",
    )
    pub = FakePublisher()
    records = pub.deliver(_make_manifest([artifact]))
    # Delivery records are informational; no exception raised
    assert all(isinstance(r, ArtifactDelivery) for r in records)
