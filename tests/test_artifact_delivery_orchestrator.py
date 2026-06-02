from pathlib import Path

from agent_orchestrator.core.models import ArtifactDelivery, ArtifactDeliveryTarget, BehaviorArtifact, BehaviorArtifactManifest
from agent_orchestrator.publishers.artifact_delivery import deliver_artifacts


class RecordingPublisher:
    def __init__(self, status="uploaded"):
        self.seen = []
        self.status = status

    def deliver_artifact(self, artifact, target):
        self.seen.append((artifact.artifact_id, target.name))
        if self.status == "failed":
            return ArtifactDelivery(target=target.name, status="failed", error="boom")
        return ArtifactDelivery(target=target.name, status="uploaded", url=f"fake://{artifact.artifact_id}")


def artifact(tmp_path: Path, **overrides):
    path = tmp_path / "behavior" / "artifacts" / "shot.png"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"png")
    data = dict(
        artifact_id="a1",
        run_id="run-1",
        kind="screenshot",
        media_type="image",
        capture_status="captured",
        canonical_path=str(path),
        size_bytes=3,
        sha256="abc123",
        label="shot",
    )
    data.update(overrides)
    return BehaviorArtifact(**data)


def test_orchestrator_delivers_and_updates_manifest(tmp_path):
    manifest_path = tmp_path / "behavior" / "behavior-artifacts.json"
    manifest = BehaviorArtifactManifest("1", "run-1", (artifact(tmp_path),))
    target = ArtifactDeliveryTarget("origin", "fake")
    publisher = RecordingPublisher()

    updated, records, required_failed = deliver_artifacts(
        manifest, (target,), {"fake": publisher}, manifest_path=manifest_path
    )

    assert required_failed is False
    assert records[0].status == "uploaded"
    assert updated.artifacts[0].delivery[0].target == "origin"
    assert "origin" in manifest_path.read_text(encoding="utf-8")


def test_orchestrator_skips_oversized_without_publisher(tmp_path):
    ba = artifact(tmp_path, size_bytes=10)
    manifest = BehaviorArtifactManifest("1", "run-1", (ba,))
    target = ArtifactDeliveryTarget("small", "fake", max_bytes=1)
    publisher = RecordingPublisher()

    _, records, required_failed = deliver_artifacts(manifest, (target,), {"fake": publisher})

    assert required_failed is False
    assert records[0].status == "skipped"
    assert "max_bytes" in (records[0].error or "")
    assert publisher.seen == []


def test_orchestrator_marks_required_failure(tmp_path):
    manifest = BehaviorArtifactManifest("1", "run-1", (artifact(tmp_path),))
    target = ArtifactDeliveryTarget("origin", "fake", required=True)

    _, records, required_failed = deliver_artifacts(manifest, (target,), {"fake": RecordingPublisher("failed")})

    assert required_failed is True
    assert records[0].status == "failed"


def test_required_target_blocks_when_preflight_skips(tmp_path):
    ba = artifact(tmp_path, size_bytes=10)
    manifest = BehaviorArtifactManifest("1", "run-1", (ba,))
    target = ArtifactDeliveryTarget("small", "fake", required=True, max_bytes=1)

    _, records, required_failed = deliver_artifacts(manifest, (target,), {"fake": RecordingPublisher()})

    assert required_failed is True
    assert records[0].status == "skipped"
    assert "max_bytes" in (records[0].error or "")


def test_rejects_canonical_paths_outside_artifact_directory(tmp_path):
    manifest_path = tmp_path / "behavior" / "behavior-artifacts.json"
    sibling = tmp_path / "behavior" / "secret.log"
    sibling.parent.mkdir(parents=True, exist_ok=True)
    sibling.write_text("secret", encoding="utf-8")
    ba = artifact(tmp_path, canonical_path=str(sibling), size_bytes=6)
    manifest = BehaviorArtifactManifest("1", "run-1", (ba,))
    target = ArtifactDeliveryTarget("origin", "fake", required=True)

    _, records, required_failed = deliver_artifacts(
        manifest, (target,), {"fake": RecordingPublisher()}, manifest_path=manifest_path
    )

    assert required_failed is True
    assert records[0].status == "failed"
    assert "outside run behavior artifact directories" in (records[0].error or "")
