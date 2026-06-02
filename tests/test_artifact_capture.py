"""Tests for artifact_capture: classification, sha256, safe names, capture."""

import json
from pathlib import Path

from agent_orchestrator.core.artifact_capture import (
    classify_kind,
    classify_media_type,
    compute_sha256,
    capture_artifact,
    safe_artifact_filename,
    build_behavior_artifact_manifest,
)


def test_classify_kind_screenshot() -> None:
    assert classify_kind(Path("shot.png")) == "screenshot"
    assert classify_kind(Path("frame.jpg")) == "screenshot"
    assert classify_kind(Path("img.webp")) == "screenshot"


def test_classify_kind_video() -> None:
    assert classify_kind(Path("rec.mp4")) == "video"
    assert classify_kind(Path("rec.webm")) == "video"
    assert classify_kind(Path("rec.mov")) == "video"


def test_classify_kind_trace() -> None:
    assert classify_kind(Path("trace.trace")) == "trace"
    assert classify_kind(Path("playwright-trace.zip")) == "trace"


def test_classify_kind_json_report() -> None:
    assert classify_kind(Path("report.json")) == "json_report"


def test_classify_kind_log() -> None:
    assert classify_kind(Path("output.log")) == "log"
    assert classify_kind(Path("output.txt")) == "log"


def test_classify_kind_other() -> None:
    assert classify_kind(Path("binary.bin")) == "other"
    assert classify_kind(Path("archive.zip")) == "other"


def test_classify_media_type() -> None:
    assert classify_media_type("screenshot") == "image"
    assert classify_media_type("video") == "video"
    assert classify_media_type("trace") == "archive"
    assert classify_media_type("log") == "text"
    assert classify_media_type("json_report") == "json"
    assert classify_media_type("other") == "binary"


def test_safe_artifact_filename() -> None:
    name = safe_artifact_filename("check-0", "report.json", ".json")
    assert name == "check-0-report-json.json"

    name2 = safe_artifact_filename("check-1", "My Screenshot", ".png")
    assert name2 == "check-1-my-screenshot.png"


def test_compute_sha256(tmp_path: Path) -> None:
    f = tmp_path / "data.txt"
    f.write_bytes(b"hello world")
    sha = compute_sha256(f)
    import hashlib
    assert len(sha) == 64
    assert sha == hashlib.sha256(b"hello world").hexdigest()


def test_capture_artifact_present(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    artifacts_dir = tmp_path / "artifacts"
    (workspace / "out").mkdir()
    (workspace / "out" / "report.json").write_text('{"ok": true}')

    artifact = capture_artifact(
        artifact_id="check-0",
        run_id="run-001",
        check_id="export-smoke",
        original_rel="out/report.json",
        workspace=workspace,
        artifacts_dir=artifacts_dir,
        label="report.json",
    )

    assert artifact.capture_status == "captured"
    assert artifact.kind == "json_report"
    assert artifact.media_type == "json"
    assert artifact.size_bytes is not None and artifact.size_bytes > 0
    assert artifact.sha256 is not None and len(artifact.sha256) == 64
    assert artifact.canonical_path is not None
    assert Path(artifact.canonical_path).exists()
    assert artifact.original_path == "out/report.json"
    assert artifact.behavior_check_id == "export-smoke"
    assert artifact.run_id == "run-001"


def test_capture_artifact_screenshot(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    artifacts_dir = tmp_path / "artifacts"
    (workspace / "screen.png").write_bytes(b"\x89PNG\r\n")

    artifact = capture_artifact(
        artifact_id="check-0",
        run_id="run-001",
        check_id=None,
        original_rel="screen.png",
        workspace=workspace,
        artifacts_dir=artifacts_dir,
        label="screen.png",
    )

    assert artifact.capture_status == "captured"
    assert artifact.kind == "screenshot"
    assert artifact.media_type == "image"
    assert artifact.mime_type == "image/png"


def test_capture_artifact_missing(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    artifacts_dir = tmp_path / "artifacts"

    artifact = capture_artifact(
        artifact_id="check-0",
        run_id="run-001",
        check_id="some-check",
        original_rel="out/missing.png",
        workspace=workspace,
        artifacts_dir=artifacts_dir,
        label="missing.png",
    )

    assert artifact.capture_status == "missing"
    assert artifact.canonical_path is None
    assert artifact.size_bytes is None
    assert artifact.sha256 is None
    assert artifact.kind == "other"


def test_build_manifest(tmp_path: Path) -> None:
    from agent_orchestrator.core.models import BehaviorArtifact

    a = BehaviorArtifact(
        artifact_id="check-0",
        run_id="run-001",
        kind="json_report",
        media_type="json",
        capture_status="captured",
    )
    manifest = build_behavior_artifact_manifest("run-001", [a])
    assert manifest.schema_version == "1"
    assert manifest.run_id == "run-001"
    assert len(manifest.artifacts) == 1
