"""Mission-level run/blocker ledger generation."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_orchestrator.core.issues.discovered import TERMINAL_STATUSES
from agent_orchestrator.core.models import DiscoveredIssue


def write_master_run_log(
    mission_dir: Path,
    *,
    workspace_root: Path | None = None,
) -> tuple[Path, Path]:
    """Write durable mission run/blocker ledger artifacts."""

    ledger = build_master_run_log(mission_dir, workspace_root=workspace_root)
    json_path = mission_dir / "master-run-log.json"
    md_path = mission_dir / "master-run-log.md"
    json_path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md_path.write_text(render_master_run_log_markdown(ledger), encoding="utf-8")
    return json_path, md_path


def build_master_run_log(
    mission_dir: Path,
    *,
    workspace_root: Path | None = None,
) -> dict[str, object]:
    mission = _read_json_if_exists(mission_dir / "mission.json")
    state = _read_json_if_exists(mission_dir / "mission_state.json")
    features_doc = _read_json_if_exists(mission_dir / "feature-tasks.json")
    milestones_doc = _read_json_if_exists(mission_dir / "milestones.json")
    issues_doc = _read_json_if_exists(mission_dir / "discovered-issues.json")
    repair_state = _read_json_if_exists(mission_dir / "repair-state.json")
    mission_id = str(mission.get("mission_id") or state.get("mission_id") or mission_dir.name)
    features = [
        item for item in features_doc.get("feature_tasks", ()) if isinstance(item, dict)
    ]
    milestones = [
        item for item in milestones_doc.get("milestones", ()) if isinstance(item, dict)
    ]
    issues = _issue_records(issues_doc)
    run_refs = _collect_run_refs(features, milestones, issues, repair_state)
    runs = [
        _run_entry(run_ref, mission_dir=mission_dir, workspace_root=workspace_root)
        for run_ref in run_refs
    ]
    blockers = [_blocker_entry(issue) for issue in issues if issue.blocking]
    repairs = _repair_entries(repair_state)
    run_blockers = _run_blocker_entries(runs)
    feature_attempts = _feature_attempt_entries(
        features,
        runs,
        blockers,
        run_blockers,
        repairs,
    )
    open_blockers = [
        blocker for blocker in blockers if blocker["status"] not in TERMINAL_STATUSES
    ]
    open_repairs = [repair for repair in repairs if repair.get("status") != "resolved"]
    worker_attempt_count = sum(int(run.get("worker_attempt_count", 0)) for run in runs)
    generated_at = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {
        "schema_version": "1",
        "mission_id": mission_id,
        "generated_at": generated_at,
        "status": str(state.get("status") or mission.get("status") or "planned"),
        "summary": {
            "run_count": len(runs),
            "worker_attempt_count": worker_attempt_count,
            "blocker_count": len(blockers) + len(repairs) + len(run_blockers),
            "discovered_blocker_count": len(blockers),
            "run_blocker_count": len(run_blockers),
            "open_blocker_count": len(open_blockers) + len(open_repairs),
            "repair_blocker_count": len(repairs),
        },
        "features": feature_attempts,
        "runs": runs,
        "blockers": blockers,
        "run_blockers": run_blockers,
        "repairs": repairs,
    }


def render_master_run_log_markdown(ledger: dict[str, object]) -> str:
    summary = dict(ledger.get("summary") or {})
    lines = [
        f"# Master Run Log: {ledger.get('mission_id')}",
        "",
        f"Generated: `{ledger.get('generated_at')}`",
        f"Mission status: `{ledger.get('status')}`",
        "",
        "## Summary",
        "",
        f"- Runs recorded: {summary.get('run_count', 0)}",
        f"- Worker attempts recorded: {summary.get('worker_attempt_count', 0)}",
        f"- Blocker events ever hit: {summary.get('blocker_count', 0)}",
        f"- Discovered issue blockers: {summary.get('discovered_blocker_count', 0)}",
        f"- Run-level blockers: {summary.get('run_blocker_count', 0)}",
        f"- Open blockers: {summary.get('open_blocker_count', 0)}",
        f"- Repair blocker records: {summary.get('repair_blocker_count', 0)}",
        "",
        "## Feature Attempts",
        "",
    ]
    features = list(ledger.get("features") or [])
    if features:
        for feature in features:
            if not isinstance(feature, dict):
                continue
            lines.append(
                "- "
                f"`{feature.get('feature_task_id')}` `{feature.get('status')}` - "
                f"runs={feature.get('run_count')} "
                f"worker_attempts={feature.get('worker_attempt_count')} "
                f"blockers={feature.get('blocker_count')} "
                f"repairs={feature.get('repair_count')}"
            )
    else:
        lines.append("- No feature attempts recorded.")
    lines.extend(["", "## Runs", ""])
    runs = list(ledger.get("runs") or [])
    if runs:
        for run in runs:
            if not isinstance(run, dict):
                continue
            lines.append(
                "- "
                f"`{run.get('run_id')}` `{run.get('status')}` "
                f"feature=`{run.get('feature_task_id') or '-'}` "
                f"worker_attempts={run.get('worker_attempt_count')} "
                f"repair_attempt={run.get('repair_attempt')} "
                f"retry_count={run.get('worker_retry_count')} "
                f"validator_repair_required={run.get('validator_repair_required')}"
            )
    else:
        lines.append("- No runs recorded.")
    lines.extend(["", "## Blockers Ever Hit", ""])
    blockers = list(ledger.get("blockers") or [])
    if blockers:
        for blocker in blockers:
            if not isinstance(blocker, dict):
                continue
            assertions = ", ".join(blocker.get("assertion_ids") or ()) or "none"
            lines.append(
                "- "
                f"`{blocker.get('issue_id')}` `{blocker.get('status')}` "
                f"`{blocker.get('severity')}` scope=`{blocker.get('scope')}` "
                f"run=`{blocker.get('run_id') or '-'}` assertions={assertions}: "
                f"{blocker.get('title')}"
            )
            description = str(blocker.get("description") or "").strip()
            if description:
                lines.append(f"  - Blocking reason: {description}")
    else:
        lines.append("- No blocking discovered issues recorded.")
    run_blockers = list(ledger.get("run_blockers") or [])
    if run_blockers:
        lines.extend(["", "### Run-Level Blockers", ""])
        for blocker in run_blockers:
            if not isinstance(blocker, dict):
                continue
            lines.append(
                "- "
                f"`{blocker.get('run_id')}` `{blocker.get('status')}` "
                f"feature=`{blocker.get('feature_task_id') or '-'}` "
                f"attempts={blocker.get('worker_attempt_count')}: "
                f"{blocker.get('reason')}"
            )
    lines.extend(["", "## Repair / Validator Blockers", ""])
    repairs = list(ledger.get("repairs") or [])
    if repairs:
        for repair in repairs:
            if not isinstance(repair, dict):
                continue
            failed = ", ".join(repair.get("failed_assertion_ids") or ()) or "unknown"
            lines.append(
                "- "
                f"`{repair.get('repair_id')}` `{repair.get('status')}` "
                f"feature=`{repair.get('feature_task_id')}` "
                f"attempts={repair.get('repair_attempts')} cap={repair.get('repair_cap')} "
                f"failed={failed}"
            )
            reason = str(repair.get("validator_reason") or repair.get("validator_summary") or "")
            if reason:
                lines.append(f"  - Blocking reason: {reason}")
            instructions = str(repair.get("repair_instructions") or "")
            if instructions:
                lines.append(f"  - Repair instructions: {instructions}")
    else:
        lines.append("- No repair blocker records.")
    return "\n".join(lines) + "\n"


def _collect_run_refs(
    features: list[dict[str, object]],
    milestones: list[dict[str, object]],
    issues: tuple[DiscoveredIssue, ...],
    repair_state: dict[str, object],
) -> list[str]:
    refs: list[str] = []
    for feature in features:
        refs.extend(str(ref) for ref in feature.get("latest_run_refs", ()) if ref)
    for milestone in milestones:
        refs.extend(str(ref) for ref in milestone.get("run_refs", ()) if ref)
    refs.extend(str(issue.run_id) for issue in issues if issue.run_id)
    for repair in repair_state.get("repairs", ()):
        if isinstance(repair, dict) and repair.get("source_run_id"):
            refs.append(str(repair["source_run_id"]))
    return list(dict.fromkeys(refs))


def _run_entry(
    run_ref: str,
    *,
    mission_dir: Path,
    workspace_root: Path | None,
) -> dict[str, object]:
    run_json_path = _resolve_run_json(
        run_ref,
        mission_dir=mission_dir,
        workspace_root=workspace_root,
    )
    data = _read_json_if_exists(run_json_path) if run_json_path else {}
    fallback_run_id = Path(run_ref).parent.name if run_ref.endswith("run.json") else run_ref
    run_id = str(data.get("run_id") or fallback_run_id)
    worker_attempts = [
        item for item in data.get("worker_attempts", ()) if isinstance(item, dict)
    ]
    validator = data.get("validator_run") if isinstance(data.get("validator_run"), dict) else {}
    validator_verdicts = [
        item for item in validator.get("verdicts", ()) if isinstance(item, dict)
    ]
    failed_verdicts = [
        item for item in validator_verdicts
        if item.get("status") == "fail" and bool(item.get("required", True))
    ]
    unknown_verdicts = [
        item for item in validator_verdicts
        if item.get("status") == "unknown" and bool(item.get("required", True))
    ]
    issue = data.get("issue") if isinstance(data.get("issue"), dict) else {}
    required_assertion_ids = [
        str(item.get("id"))
        for item in issue.get("validation_contract", ())
        if isinstance(item, dict) and bool(item.get("required", True)) and item.get("id")
    ]
    verdict_assertion_ids = {
        str(item.get("assertion_id"))
        for item in validator_verdicts
        if item.get("assertion_id")
    }
    missing_required_assertion_ids = [
        assertion_id
        for assertion_id in required_assertion_ids
        if assertion_id not in verdict_assertion_ids
    ]
    merge_attempt = data.get("merge_attempt") if isinstance(data.get("merge_attempt"), dict) else {}
    return {
        "run_id": run_id,
        "run_ref": run_ref,
        "run_json_path": str(run_json_path) if run_json_path else None,
        "status": data.get("status", "unknown"),
        "agent": data.get("agent"),
        "run_role": data.get("run_role"),
        "milestone_id": data.get("milestone_id"),
        "feature_task_id": data.get("feature_task_id"),
        "repair_attempt": int(data.get("repair_attempt") or 0),
        "worker_retry_count": int(data.get("worker_retry_count") or 0),
        "worker_attempt_count": len(worker_attempts) or (1 if data else 0),
        "worker_attempts": [
            {
                "attempt": item.get("attempt"),
                "exit_code": item.get("exit_code"),
                "retryable": item.get("retryable"),
                "retry_reason": item.get("retry_reason"),
                "handoff_valid": item.get("handoff_valid"),
                "log_path": item.get("log_path"),
            }
            for item in worker_attempts
        ],
        "validator_status": validator.get("status"),
        "validator_repair_required": bool(validator.get("repair_required", False)),
        "validator_summary": validator.get("summary", ""),
        "validator_repair_instructions": validator.get("repair_instructions", ""),
        "validator_failed_assertion_ids": [
            str(item.get("assertion_id")) for item in failed_verdicts if item.get("assertion_id")
        ],
        "validator_unknown_assertion_ids": [
            str(item.get("assertion_id")) for item in unknown_verdicts if item.get("assertion_id")
        ],
        "missing_required_assertion_ids": missing_required_assertion_ids,
        "validator_blocking_reasons": _validator_blocking_reasons(
            validator,
            failed_verdicts=failed_verdicts,
            unknown_verdicts=unknown_verdicts,
            missing_required_assertion_ids=missing_required_assertion_ids,
        ),
        "merge_status": merge_attempt.get("status"),
        "merge_notes": merge_attempt.get("notes", ""),
        "validation": data.get("validation", {}),
        "notes": data.get("notes", ""),
    }


def _blocker_entry(issue: DiscoveredIssue) -> dict[str, object]:
    scope = issue.feature_task_id or issue.milestone_id or issue.mission_id
    return {
        "issue_id": issue.issue_id,
        "status": issue.status,
        "severity": issue.severity,
        "category": issue.category,
        "scope": scope,
        "mission_id": issue.mission_id,
        "milestone_id": issue.milestone_id,
        "feature_task_id": issue.feature_task_id,
        "run_id": issue.run_id,
        "run_role": issue.run_role,
        "source_type": issue.source_type,
        "source_ref": issue.source_ref,
        "title": issue.title,
        "description": issue.description,
        "assertion_ids": list(issue.assertion_ids),
        "evidence_refs": list(issue.evidence_refs),
        "history_count": len(issue.history),
        "created_at": issue.created_at,
        "updated_at": issue.updated_at,
    }


def _repair_entries(repair_state: dict[str, object]) -> list[dict[str, object]]:
    repairs: list[dict[str, object]] = []
    for item in repair_state.get("repairs", ()):
        if not isinstance(item, dict):
            continue
        repairs.append(
            {
                "repair_id": item.get("repair_id"),
                "status": item.get("status"),
                "mission_id": item.get("mission_id"),
                "milestone_id": item.get("milestone_id"),
                "feature_task_id": item.get("feature_task_id"),
                "failed_assertion_ids": list(item.get("failed_assertion_ids", ())),
                "validator_summary": item.get("validator_summary"),
                "validator_reason": item.get("validator_reason"),
                "validator_evidence": item.get("validator_evidence"),
                "repair_instructions": item.get("repair_instructions"),
                "repair_attempts": int(item.get("repair_attempts") or 0),
                "repair_cap": int(item.get("repair_cap") or 0),
                "cap_reached": bool(item.get("cap_reached", False)),
                "source_run_id": item.get("source_run_id"),
                "validator_artifact_path": item.get("validator_artifact_path"),
                "post_repair_validator_artifact_path": item.get(
                    "post_repair_validator_artifact_path"
                ),
            }
        )
    return repairs


def _feature_attempt_entries(
    features: list[dict[str, object]],
    runs: list[dict[str, object]],
    blockers: list[dict[str, object]],
    run_blockers: list[dict[str, object]],
    repairs: list[dict[str, object]],
) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for feature in features:
        feature_id = str(feature.get("feature_task_id") or "")
        feature_runs = [run for run in runs if run.get("feature_task_id") == feature_id]
        feature_blockers = [
            blocker for blocker in blockers if blocker.get("feature_task_id") == feature_id
        ]
        feature_run_blockers = [
            blocker for blocker in run_blockers if blocker.get("feature_task_id") == feature_id
        ]
        feature_repairs = [
            repair for repair in repairs if repair.get("feature_task_id") == feature_id
        ]
        entries.append(
            {
                "feature_task_id": feature_id,
                "status": feature.get("status", "planned"),
                "title": feature.get("title", ""),
                "run_count": len(feature_runs),
                "run_ids": [run.get("run_id") for run in feature_runs],
                "worker_attempt_count": sum(
                    int(run.get("worker_attempt_count", 0)) for run in feature_runs
                ),
                "blocker_count": len(feature_blockers) + len(feature_run_blockers),
                "blocker_ids": (
                    [blocker.get("issue_id") for blocker in feature_blockers]
                    + [f"run:{blocker.get('run_id')}" for blocker in feature_run_blockers]
                ),
                "repair_count": len(feature_repairs),
                "repair_ids": [repair.get("repair_id") for repair in feature_repairs],
            }
        )
    return entries


def _run_blocker_entries(runs: list[dict[str, object]]) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    for run in runs:
        reasons: list[str] = []
        status = str(run.get("status") or "unknown")
        if status in {"failed", "timeout", "blocked"}:
            notes = str(run.get("notes") or "").strip()
            if notes:
                reasons.append(notes)
            elif status == "timeout":
                reasons.append("worker attempt timed out")
            else:
                reasons.append(f"worker run ended with status {status}")
        validator_reasons = run.get("validator_blocking_reasons", ())
        if isinstance(validator_reasons, (list, tuple)):
            reasons.extend(str(reason) for reason in validator_reasons if reason)
        elif validator_reasons:
            reasons.append(str(validator_reasons))
        merge_status = str(run.get("merge_status") or "")
        if merge_status and merge_status != "landed":
            merge_notes = str(run.get("merge_notes") or "").strip()
            reasons.append(merge_notes or f"merge queue ended with status {merge_status}")
        if not reasons:
            continue
        blockers.append(
            {
                "run_id": run.get("run_id"),
                "status": status,
                "milestone_id": run.get("milestone_id"),
                "feature_task_id": run.get("feature_task_id"),
                "worker_attempt_count": run.get("worker_attempt_count", 0),
                "worker_retry_count": run.get("worker_retry_count", 0),
                "reason": "; ".join(dict.fromkeys(reasons)),
            }
        )
    return blockers


def _validator_blocking_reasons(
    validator: dict[str, object],
    *,
    failed_verdicts: list[dict[str, object]],
    unknown_verdicts: list[dict[str, object]],
    missing_required_assertion_ids: list[str],
) -> list[str]:
    reasons: list[str] = []
    for verdict in failed_verdicts:
        assertion_id = str(verdict.get("assertion_id") or "unknown assertion")
        reason = str(verdict.get("reason") or "").strip()
        reasons.append(f"{assertion_id}: {reason or 'required assertion failed'}")
    for verdict in unknown_verdicts:
        assertion_id = str(verdict.get("assertion_id") or "unknown assertion")
        reason = str(verdict.get("reason") or "").strip()
        reasons.append(f"{assertion_id}: {reason or 'required assertion was unknown'}")
    if missing_required_assertion_ids:
        reasons.append(
            "missing validator verdicts for required assertions: "
            + ", ".join(missing_required_assertion_ids)
        )
    if bool(validator.get("repair_required", False)):
        instructions = str(validator.get("repair_instructions") or "").strip()
        summary = str(validator.get("summary") or "").strip()
        reasons.append(instructions or summary or "validator requested repair")
    return list(dict.fromkeys(reasons))


def _issue_records(doc: dict[str, object]) -> tuple[DiscoveredIssue, ...]:
    issues: list[DiscoveredIssue] = []
    for item in doc.get("issues", ()):
        if not isinstance(item, dict):
            continue
        try:
            issues.append(DiscoveredIssue.from_json(item))
        except (KeyError, TypeError, ValueError):
            continue
    return tuple(issues)


def _resolve_run_json(
    run_ref: str,
    *,
    mission_dir: Path,
    workspace_root: Path | None,
) -> Path | None:
    candidates: list[Path] = []
    ref_path = Path(run_ref)
    if ref_path.is_absolute():
        candidates.append(ref_path)
    else:
        candidates.append((mission_dir / run_ref).resolve())
    if ref_path.name == "run.json":
        candidate = ref_path if ref_path.is_absolute() else (mission_dir / ref_path).resolve()
        candidates.append(candidate)
    else:
        if workspace_root is not None:
            candidates.append(workspace_root / "_runs" / run_ref / "run.json")
        candidates.append(mission_dir / "_runs" / run_ref / "run.json")
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}
