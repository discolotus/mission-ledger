from pathlib import Path

from agent_orchestrator.core.models import ArtifactDeliveryTarget, BehaviorArtifact
from agent_orchestrator.publishers.telegram import TelegramArtifactPublisher


class FakeTransport:
    def __init__(self, fail=False):
        self.fail = fail
        self.sent = []

    def send_media(self, target, path, caption):
        if self.fail:
            raise RuntimeError("network down")
        self.sent.append((target, path, caption))
        return "tg://message/1"


def artifact(tmp_path: Path, **overrides):
    path = tmp_path / "shot.png"
    path.write_bytes(b"png")
    data = dict(
        artifact_id="a1",
        run_id="run-1",
        kind="screenshot",
        media_type="image",
        capture_status="captured",
        canonical_path=str(path),
        size_bytes=3,
        sha256="abcdef1234567890",
        label="shot",
    )
    data.update(overrides)
    return BehaviorArtifact(**data)


def test_telegram_image_delivery_uses_transport(tmp_path):
    transport = FakeTransport()
    publisher = TelegramArtifactPublisher(transport)

    record = publisher.deliver_artifact(artifact(tmp_path), ArtifactDeliveryTarget("origin", "telegram"))

    assert record.status == "uploaded"
    assert record.url == "tg://message/1"
    assert transport.sent[0][0] == "origin"
    assert "sha256=abcdef123456" in transport.sent[0][2]


def test_telegram_unsupported_media_skip(tmp_path):
    transport = FakeTransport()
    publisher = TelegramArtifactPublisher(transport)

    record = publisher.deliver_artifact(
        artifact(tmp_path, media_type="binary", kind="other"), ArtifactDeliveryTarget("origin", "telegram")
    )

    assert record.status == "skipped"
    assert transport.sent == []


def test_telegram_transport_error_failed(tmp_path):
    publisher = TelegramArtifactPublisher(FakeTransport(fail=True))

    record = publisher.deliver_artifact(artifact(tmp_path), ArtifactDeliveryTarget("origin", "telegram"))

    assert record.status == "failed"
    assert "network down" in (record.error or "")
