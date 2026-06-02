"""Behavior artifact capture: classify, copy, checksum, record."""

from __future__ import annotations

import hashlib
import re
import shutil
import time
from pathlib import Path

from agent_orchestrator.core.models import (
    ArtifactCaptureStatus,
    ArtifactKind,
    ArtifactMediaType,
    BehaviorArtifact,
    BehaviorArtifactManifest,
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")

_KIND_BY_EXT: dict[str, ArtifactKind] = {
    ".png": "screenshot",
    ".jpg": "screenshot",
    ".jpeg": "screenshot",
    ".webp": "screenshot",
    ".mp4": "video",
    ".webm": "video",
    ".mov": "video",
    ".trace": "trace",
    ".json": "json_report",
    ".log": "log",
    ".txt": "log",
}

_MIME_BY_EXT: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".zip": "application/zip",
    ".json": "application/json",
    ".log": "text/plain",
    ".txt": "text/plain",
    ".trace": "application/octet-stream",
}

_MEDIA_BY_KIND: dict[ArtifactKind, ArtifactMediaType] = {
    "screenshot": "image",
    "video": "video",
    "trace": "archive",
    "log": "text",
    "json_report": "json",
    "other": "binary",
}


def classify_kind(path: Path) -> ArtifactKind:
    suffix = path.suffix.lower()
    name_lower = path.name.lower()
    if suffix == ".zip" and "trace" in name_lower:
        return "trace"
    return _KIND_BY_EXT.get(suffix, "other")


def classify_media_type(kind: ArtifactKind) -> ArtifactMediaType:
    return _MEDIA_BY_KIND[kind]


def mime_for(path: Path) -> str | None:
    return _MIME_BY_EXT.get(path.suffix.lower())


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _slugify(text: str, max_len: int = 40) -> str:
    return _SLUG_RE.sub("-", text.lower()).strip("-")[:max_len] or "artifact"


def safe_artifact_filename(artifact_id: str, label: str, suffix: str) -> str:
    label_slug = _slugify(label)
    return f"{artifact_id}-{label_slug}{suffix}"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def capture_artifact(
    *,
    artifact_id: str,
    run_id: str,
    check_id: str | None,
    original_rel: str,
    workspace: Path,
    artifacts_dir: Path,
    label: str,
) -> BehaviorArtifact:
    """Import one declared artifact from workspace into artifacts_dir."""
    src = workspace / original_rel
    if not src.exists():
        return BehaviorArtifact(
            artifact_id=artifact_id,
            run_id=run_id,
            behavior_check_id=check_id,
            kind="other",
            media_type="binary",
            mime_type=None,
            original_path=original_rel,
            canonical_path=None,
            capture_status="missing",
            label=label or original_rel,
            created_at=_now_iso(),
        )

    kind = classify_kind(src)
    media_type = classify_media_type(kind)
    mime = mime_for(src)

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    dest_name = safe_artifact_filename(artifact_id, label or src.stem, src.suffix)
    dest = artifacts_dir / dest_name
    shutil.copy2(src, dest)

    size = dest.stat().st_size
    sha = compute_sha256(dest)

    return BehaviorArtifact(
        artifact_id=artifact_id,
        run_id=run_id,
        behavior_check_id=check_id,
        kind=kind,
        media_type=media_type,
        mime_type=mime,
        original_path=original_rel,
        canonical_path=str(dest),
        capture_status="captured",
        size_bytes=size,
        sha256=sha,
        label=label or src.name,
        created_at=_now_iso(),
    )


def build_behavior_artifact_manifest(
    run_id: str,
    behavior_artifacts: list[BehaviorArtifact],
) -> BehaviorArtifactManifest:
    return BehaviorArtifactManifest(
        schema_version="1",
        run_id=run_id,
        artifacts=tuple(behavior_artifacts),
    )
