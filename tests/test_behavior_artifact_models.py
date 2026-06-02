"""Tests for BehaviorArtifact, ArtifactDelivery, BehaviorArtifactManifest models."""

from agent_orchestrator.core.models import (
    ArtifactDelivery,
    BehaviorArtifact,
    BehaviorArtifactManifest,
)


def test_artifact_delivery_to_json() -> None:
    d = ArtifactDelivery(
        target="telegram",
        status="uploaded",
        url="https://t.me/foo",
        adapter_id="msg-123",
        delivered_at="2026-05-13T10:00:00Z",
    )
    assert d.to_json() == {
        "target": "telegram",
        "status": "uploaded",
        "url": "https://t.me/foo",
        "adapter_id": "msg-123",
        "error": None,
        "delivered_at": "2026-05-13T10:00:00Z",
    }


def test_artifact_delivery_failed_to_json() -> None:
    d = ArtifactDelivery(target="telegram", status="failed", error="network timeout")
    j = d.to_json()
    assert j["status"] == "failed"
    assert j["error"] == "network timeout"
    assert j["url"] is None


def test_behavior_artifact_captured_to_json() -> None:
    a = BehaviorArtifact(
        artifact_id="export-smoke-0",
        run_id="run-001",
        kind="json_report",
        media_type="json",
        capture_status="captured",
        behavior_check_id="export-smoke",
        mime_type="application/json",
        original_path="out/report.json",
        canonical_path="/tmp/run/behavior/artifacts/export-smoke-0-report.json",
        size_bytes=42,
        sha256="abc123",
        created_at="2026-05-13T10:00:00Z",
        label="report.json",
        delivery=(ArtifactDelivery(target="fake", status="uploaded"),),
    )
    j = a.to_json()
    assert j["artifact_id"] == "export-smoke-0"
    assert j["kind"] == "json_report"
    assert j["capture_status"] == "captured"
    assert j["size_bytes"] == 42
    assert j["sha256"] == "abc123"
    assert len(j["delivery"]) == 1
    assert j["delivery"][0]["target"] == "fake"


def test_behavior_artifact_missing_to_json() -> None:
    a = BehaviorArtifact(
        artifact_id="check-0",
        run_id="run-001",
        kind="other",
        media_type="binary",
        capture_status="missing",
        original_path="out/missing.png",
        label="missing.png",
    )
    j = a.to_json()
    assert j["capture_status"] == "missing"
    assert j["canonical_path"] is None
    assert j["size_bytes"] is None
    assert j["sha256"] is None
    assert j["delivery"] == []


def test_behavior_artifact_manifest_to_json() -> None:
    a1 = BehaviorArtifact(
        artifact_id="check-0",
        run_id="run-001",
        kind="screenshot",
        media_type="image",
        capture_status="captured",
    )
    a2 = BehaviorArtifact(
        artifact_id="check-1",
        run_id="run-001",
        kind="other",
        media_type="binary",
        capture_status="missing",
    )
    manifest = BehaviorArtifactManifest(
        schema_version="1",
        run_id="run-001",
        artifacts=(a1, a2),
    )
    j = manifest.to_json()
    assert j["schema_version"] == "1"
    assert j["run_id"] == "run-001"
    assert len(j["artifacts"]) == 2
    assert j["artifacts"][0]["kind"] == "screenshot"
    assert j["artifacts"][1]["capture_status"] == "missing"
