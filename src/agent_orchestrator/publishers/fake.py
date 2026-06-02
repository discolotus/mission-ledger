"""Fake artifact publisher for testing and local-only mode."""

from __future__ import annotations

import time

from agent_orchestrator.core.models import ArtifactDelivery, BehaviorArtifact, BehaviorArtifactManifest


class FakePublisher:
    """Records delivery attempts without any network or filesystem side effects.

    Useful for:
    - unit/integration tests that need a testable publisher
    - local-only mode where delivery should be skipped but recorded
    """

    name = "fake"
    required = True

    def __init__(self) -> None:
        self.deliveries: list[ArtifactDelivery] = []

    def deliver(self, manifest: BehaviorArtifactManifest) -> list[ArtifactDelivery]:
        records: list[ArtifactDelivery] = []
        for artifact in manifest.artifacts:
            record = _make_delivery_record(artifact)
            self.deliveries.append(record)
            records.append(record)
        return records


def _make_delivery_record(artifact: BehaviorArtifact) -> ArtifactDelivery:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if artifact.capture_status != "captured":
        return ArtifactDelivery(
            target="fake",
            status="skipped",
            error=f"artifact not captured: {artifact.capture_status}",
            delivered_at=now,
        )
    if artifact.redaction_status in ("skipped_sensitive", "failed"):
        return ArtifactDelivery(
            target="fake",
            status="skipped",
            error=f"redaction_status={artifact.redaction_status}",
            delivered_at=now,
        )
    return ArtifactDelivery(
        target="fake",
        status="uploaded",
        url=f"fake://artifacts/{artifact.artifact_id}",
        adapter_id=f"fake-{artifact.artifact_id}",
        delivered_at=now,
    )
