"""Artifact, log, evidence, and structured record discovery for Mission Control."""

from __future__ import annotations

import json
from pathlib import Path

from agent_orchestrator.core.mission.models import ValidationAssertion
from agent_orchestrator_tui.mission_control.domain.models import (
    CHAT_LOG_FILENAME,
    LOG_FILENAMES,
    StructuredRecord,
)
from agent_orchestrator_tui.mission_control.rendering.evidence.png import (
    render_png_preview as _render_png_preview,
)


def _load_run_logs(run_dir: Path) -> dict[str, str]:
    logs: dict[str, str] = {}
    if not run_dir.exists():
        return logs
    for filename in LOG_FILENAMES:
        path = run_dir / filename
        if path.exists() and path.is_file():
            logs[filename] = _tail_text(path, max_chars=2000)
    for path in sorted(run_dir.glob("agent-attempt-*.log"))[-3:]:
        if path.is_file():
            logs[path.name] = _tail_text(path, max_chars=2000)
    validator_dir = run_dir / "validator"
    if validator_dir.exists():
        for path in sorted(validator_dir.glob("*.log"))[:5]:
            logs[f"validator/{path.name}"] = _tail_text(path, max_chars=2000)
    return logs


def _tail_text(path: Path, *, max_chars: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"unable to read {path}: {exc}"
    return text[-max_chars:]


def _load_behavior_artifacts(run_id: str, run_dir: Path) -> list[dict[str, object]]:
    manifest = _behavior_manifest_path(run_dir)
    if not manifest.exists():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [
            {
                "run_id": run_id,
                "artifact_id": "behavior-manifest",
                "kind": "json_report",
                "label": "unreadable behavior artifact manifest",
                "capture_status": "failed",
                "canonical_path": str(manifest),
            }
        ]
    artifacts = data.get("artifacts", []) if isinstance(data, dict) else []
    if not isinstance(artifacts, list):
        return []
    normalized: list[dict[str, object]] = []
    for artifact in artifacts:
        if isinstance(artifact, dict):
            normalized.append({"run_id": run_id, **artifact})
    return normalized


def _behavior_manifest_path(run_dir: Path) -> Path:
    manifest = run_dir / "behavior" / "behavior-artifacts.json"
    if manifest.exists():
        return manifest
    return run_dir / "behavior-artifacts.json"


def _load_artifact_manifest(run_id: str, run_dir: Path) -> list[dict[str, object]]:
    manifest = run_dir / "artifacts.json"
    if not manifest.exists():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [
            {
                "scope": run_id,
                "type": "json",
                "label": "unreadable artifacts.json",
                "path": str(manifest),
            }
        ]
    if not isinstance(data, list):
        return []
    artifacts: list[dict[str, object]] = []
    for artifact in data:
        if isinstance(artifact, dict):
            artifacts.append({"scope": run_id, **artifact})
    return artifacts


def _load_mission_artifact_files(mission_dir: Path) -> list[dict[str, object]]:
    candidates = (
        "mission.json",
        "mission_state.json",
        "milestones.json",
        "feature-tasks.json",
        "validation_contract.json",
        "discovered-issues.json",
        "repair-state.json",
        "master-run-log.json",
        "events.json",
        CHAT_LOG_FILENAME,
        "timeline.md",
        "status.md",
        "master-run-log.md",
    )
    files: list[dict[str, object]] = []
    for filename in candidates:
        path = mission_dir / filename
        if path.exists():
            files.append(
                {
                    "scope": "mission",
                    "type": path.suffix.lstrip(".") or "file",
                    "label": filename,
                    "path": str(path),
                }
            )
    return files


def _load_structured_records(
    *,
    mission_dir: Path,
    runs: tuple[dict[str, object], ...],
    validation_assertions: tuple[ValidationAssertion, ...],
    artifact_files: list[dict[str, object]],
) -> list[StructuredRecord]:
    records: list[StructuredRecord] = []
    seen: set[Path] = set()
    run_dirs = {
        str(run.get("run_id")): Path(str(run.get("run_dir", "")))
        for run in runs
        if run.get("run_id") and run.get("run_dir")
    }

    for filename in (
        "mission.json",
        "mission_state.json",
        "milestones.json",
        "feature-tasks.json",
        "validation_contract.json",
        "discovered-issues.json",
        "repair-state.json",
        "master-run-log.json",
        "events.json",
        CHAT_LOG_FILENAME,
        "master-run-log.md",
    ):
        _append_structured_path(
            records,
            seen,
            record_id=f"mission:{filename}",
            title=f"mission/{filename}",
            path=mission_dir / filename,
            owner_type=_mission_file_owner_type(filename),
            owner_id=mission_dir.name,
        )

    for run in runs:
        run_id = str(run.get("run_id", "run"))
        run_dir = Path(str(run.get("run_dir", "")))
        owner_type, owner_id, related_ids = _run_record_owner(run)
        for relative in (
            "TASK.md",
            "task.md",
            "handoff.json",
            "artifacts.json",
            "validator/TASK.md",
            "validator/validator.json",
            "repair/TASK.md",
            "repair/handoff.json",
        ):
            _append_structured_path(
                records,
                seen,
                record_id=f"{run_id}:{relative}",
                title=f"{run_id}/{relative}",
                path=run_dir / relative,
                owner_type=owner_type,
                owner_id=owner_id,
                related_ids=related_ids,
            )
        behavior_manifest = _behavior_manifest_path(run_dir)
        _append_structured_path(
            records,
            seen,
            record_id=f"{run_id}:behavior-artifacts.json",
            title=f"{run_id}/behavior-artifacts.json",
            path=behavior_manifest,
            owner_type=owner_type,
            owner_id=owner_id,
            related_ids=related_ids,
        )

    for assertion in validation_assertions:
        for evidence_ref in assertion.evidence:
            path = _resolve_evidence_path(evidence_ref, run_dirs)
            if path is None:
                continue
            evidence_run_id = evidence_ref.split(":", 1)[0] if ":" in evidence_ref else ""
            related_ids = tuple(
                value
                for value in (
                    assertion.id,
                    evidence_run_id,
                    *assertion.applicable_feature_task_ids,
                )
                if value
            )
            _append_structured_path(
                records,
                seen,
                record_id=f"contract:{assertion.id}:{evidence_ref}",
                title=f"{assertion.id}/{path.name}",
                path=path,
                owner_type="contract",
                owner_id=assertion.id,
                related_ids=related_ids,
            )

    for artifact in artifact_files:
        raw_path = artifact.get("path")
        if not raw_path:
            continue
        path = Path(str(raw_path))
        if path.suffix.lower() not in {".json", ".md", ".txt", ".log"}:
            continue
        scope = str(artifact.get("scope") or "artifact")
        label = str(artifact.get("label") or path.name)
        _append_structured_path(
            records,
            seen,
            record_id=f"{scope}:{label}:{path.name}",
            title=f"{scope}/{label}",
            path=path,
            owner_type="run" if scope != "mission" else "mission",
            owner_id=scope,
            related_ids=(scope,) if scope != "mission" else (),
        )

    return records


def _resolve_evidence_path(evidence_ref: str, run_dirs: dict[str, Path]) -> Path | None:
    if ":" in evidence_ref:
        run_id, raw_path = evidence_ref.split(":", 1)
        run_dir = run_dirs.get(run_id)
        if run_dir is None:
            return None
        path = Path(raw_path)
        return _existing_file(path if path.is_absolute() else run_dir / path)
    return _existing_file(Path(evidence_ref))


def _existing_file(path: Path) -> Path | None:
    try:
        return path if path.exists() and path.is_file() else None
    except OSError:
        return None


def _append_structured_path(
    records: list[StructuredRecord],
    seen: set[Path],
    *,
    record_id: str,
    title: str,
    path: Path,
    owner_type: str = "mission",
    owner_id: str = "",
    related_ids: tuple[str, ...] = (),
) -> None:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    try:
        exists = path.exists()
        is_file = path.is_file()
    except OSError:
        return
    if resolved in seen or not exists or not is_file:
        return
    seen.add(resolved)
    records.append(
        _structured_record_from_path(
            record_id=record_id,
            title=title,
            path=path,
            owner_type=owner_type,
            owner_id=owner_id,
            related_ids=related_ids,
        )
    )


def _structured_record_from_path(
    *,
    record_id: str,
    title: str,
    path: Path,
    owner_type: str,
    owner_id: str,
    related_ids: tuple[str, ...],
) -> StructuredRecord:
    suffix = path.suffix.lower()
    kind = {
        ".json": "json",
        ".md": "markdown",
        ".txt": "text",
        ".log": "log",
        ".jsonl": "jsonl",
        ".png": "image",
        ".jpg": "image",
        ".jpeg": "image",
        ".webp": "image",
    }.get(suffix, "file")
    if kind == "image":
        return _image_record_from_path(
            record_id=record_id,
            title=title,
            path=path,
            owner_type=owner_type,
            owner_id=owner_id,
            related_ids=related_ids,
        )
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return StructuredRecord(
            record_id=record_id,
            title=title,
            kind=kind,
            owner_type=owner_type,
            owner_id=owner_id,
            related_ids=related_ids,
            path=str(path),
            fields=(("error", str(exc)),),
        )
    if suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            return StructuredRecord(
                record_id=record_id,
                title=title,
                kind="json",
                owner_type=owner_type,
                owner_id=owner_id,
                related_ids=related_ids,
                path=str(path),
                fields=(("parse_error", str(exc)), ("bytes", str(len(text.encode())))),
                content=text,
            )
        return StructuredRecord(
            record_id=record_id,
            title=title,
            kind="json",
            owner_type=owner_type,
            owner_id=owner_id,
            related_ids=related_ids,
            path=str(path),
            fields=_json_fields(data),
            content=json.dumps(data, indent=2, sort_keys=True),
        )
    return StructuredRecord(
        record_id=record_id,
        title=title,
        kind=kind,
        owner_type=owner_type,
        owner_id=owner_id,
        related_ids=related_ids,
        path=str(path),
        fields=(("lines", str(len(text.splitlines()))), ("chars", str(len(text)))),
        content=text,
    )


def _image_record_from_path(
    *,
    record_id: str,
    title: str,
    path: Path,
    owner_type: str,
    owner_id: str,
    related_ids: tuple[str, ...],
) -> StructuredRecord:
    fields: tuple[tuple[str, str], ...]
    try:
        size = path.stat().st_size
    except OSError as exc:
        return StructuredRecord(
            record_id=record_id,
            title=title,
            kind="image",
            owner_type=owner_type,
            owner_id=owner_id,
            related_ids=related_ids,
            path=str(path),
            fields=(("error", str(exc)),),
        )
    if path.suffix.lower() == ".png":
        preview, image_fields = _render_png_preview(path)
        fields = (("file", path.name), ("bytes", str(size)), *image_fields)
        content = preview
    else:
        fields = (
            ("file", path.name),
            ("bytes", str(size)),
            ("preview", "image preview currently supports PNG evidence"),
        )
        content = "Image preview currently supports PNG evidence."
    return StructuredRecord(
        record_id=record_id,
        title=title,
        kind="image",
        owner_type=owner_type,
        owner_id=owner_id,
        related_ids=related_ids,
        path=str(path),
        fields=fields,
        content=content,
    )


def _json_fields(data: object) -> tuple[tuple[str, str], ...]:
    if isinstance(data, dict):
        return tuple((str(key), _summarize_json_value(value)) for key, value in data.items())
    if isinstance(data, list):
        return (("items", str(len(data))), ("type", "array"))
    return (("value", _summarize_json_value(data)),)


def _summarize_json_value(value: object) -> str:
    if isinstance(value, dict):
        return f"object({len(value)})"
    if isinstance(value, list):
        return f"array({len(value)})"
    if isinstance(value, str):
        return value if len(value) <= 80 else value[:77] + "..."
    return str(value)


def _mission_file_owner_type(filename: str) -> str:
    if filename == "milestones.json":
        return "milestone"
    if filename == "feature-tasks.json":
        return "task"
    if filename == "validation_contract.json":
        return "contract"
    if filename == "discovered-issues.json":
        return "issue"
    return "mission"


def _run_record_owner(run: dict[str, object]) -> tuple[str, str, tuple[str, ...]]:
    run_id = str(run.get("run_id") or "")
    feature_task_id = str(run.get("feature_task_id") or "")
    milestone_id = str(run.get("milestone_id") or "")
    issue_id = str(run.get("issue_id") or "")
    related_ids = tuple(
        value for value in (run_id, milestone_id, feature_task_id, issue_id) if value
    )
    if feature_task_id:
        return ("task", feature_task_id, related_ids)
    if milestone_id:
        return ("milestone", milestone_id, related_ids)
    return ("run", run_id, related_ids)
