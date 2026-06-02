"""Mission discovered-issue ledger persistence."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from agent_orchestrator.core.issues.discovered import (
    TERMINAL_STATUSES,
    from_behavior_results,
    from_handoff,
    from_validator_run,
)
from agent_orchestrator.core.models import DiscoveredIssue, LifecycleEvent
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.run.models import RunResult
from agent_orchestrator.merge.queue import MergeAttempt


def load_discovered_issues(mission_dir: Path) -> tuple[DiscoveredIssue, ...]:
    """Load the mission discovered-issue ledger."""

    path = mission_dir / "discovered-issues.json"
    if not path.exists():
        return ()
    doc = _read_json(path)
    return tuple(
        DiscoveredIssue.from_json(raw)
        for raw in doc.get("issues", [])
        if isinstance(raw, dict)
    )


def issue_ids_for_repair(
    mission_dir: Path,
    *,
    feature_task_id: str,
    failed_assertions: tuple[str, ...],
) -> tuple[str, ...]:
    """Return open blocking discovered issue IDs relevant to a feature repair."""

    failed = set(failed_assertions)
    ids: list[str] = []
    for issue in load_discovered_issues(mission_dir):
        if issue.status in TERMINAL_STATUSES or not issue.blocking:
            continue
        if issue.feature_task_id != feature_task_id:
            continue
        if failed and issue.assertion_ids and not (set(issue.assertion_ids) & failed):
            continue
        ids.append(issue.issue_id)
    return tuple(dict.fromkeys(ids))


def record_discovered_issues_for_result(
    mission_dir: Path,
    *,
    mission_id: str,
    milestone_id: str,
    feature_task_id: str,
    result: RunResult,
) -> tuple[DiscoveredIssue, ...]:
    """Normalize runner outputs into the mission discovered-issue ledger."""

    refs = {
        "mission_id": mission_id,
        "milestone_id": milestone_id,
        "feature_task_id": feature_task_id,
        "run_id": result.run_dir.name,
        "evidence_ref": str(result.run_dir / "run.json"),
    }
    new_issues: list[DiscoveredIssue] = []
    if result.handoff and result.handoff.data:
        new_issues.extend(from_handoff(result.handoff.data, refs))
    if result.validator_run:
        new_issues.extend(from_validator_run(result.validator_run, refs))
    manifest = _load_behavior_manifest(result.behavior_artifact_manifest_path)
    new_issues.extend(from_behavior_results(result.behavior_results, manifest, refs))
    if not new_issues:
        return ()

    _upsert_issues(
        mission_dir,
        mission_id=mission_id,
        issues=tuple(new_issues),
        replace_existing=False,
    )
    MissionStateStore(mission_dir.parent, mission_id).attach_discovered_issue_ids(
        milestone_id=milestone_id,
        feature_task_id=feature_task_id,
        issue_ids=tuple(issue.issue_id for issue in new_issues),
    )
    return tuple(new_issues)


def record_resolved_repair_issue(mission_dir: Path, repair_issue: dict[str, object]) -> None:
    """Record the original validator finding when bounded repair resolves it in-run."""

    mission_id = str(repair_issue.get("mission_id", ""))
    feature_task_id = str(repair_issue.get("feature_task_id", ""))
    milestone_id = str(repair_issue.get("milestone_id", ""))
    run_id = str(repair_issue.get("source_run_id", ""))
    failed_assertion_ids = tuple(str(v) for v in repair_issue.get("failed_assertion_ids", ()) if v)
    if not mission_id or not feature_task_id or not failed_assertion_ids:
        return

    issue_id = "DI-" + "".join(
        ch for ch in f"{mission_id}-{run_id}-REPAIR".upper() if ch.isalnum() or ch == "-"
    )[:96]
    now = _utc_now()
    evidence_refs = tuple(
        str(ref)
        for ref in (
            repair_issue.get("validator_artifact_path"),
            repair_issue.get("post_repair_validator_artifact_path"),
        )
        if ref
    )
    discovered = DiscoveredIssue(
        issue_id=issue_id,
        mission_id=mission_id,
        milestone_id=milestone_id or None,
        feature_task_id=feature_task_id,
        run_id=run_id or None,
        run_role="scrutiny_validator",
        source_type="validator_finding",
        source_ref=", ".join(failed_assertion_ids),
        title="Validator-requested repair resolved during mission run",
        description=str(
            repair_issue.get("validator_reason")
            or repair_issue.get("repair_instructions")
            or "Validator requested repair."
        ),
        category="defect",
        severity="high",
        status="resolved",
        blocking=True,
        assertion_ids=failed_assertion_ids,
        evidence_refs=evidence_refs,
        created_at=now,
        updated_at=now,
    )

    _upsert_issues(mission_dir, mission_id=mission_id, issues=(discovered,), replace_existing=True)
    MissionStateStore(mission_dir.parent, mission_id).attach_discovered_issue_ids(
        milestone_id=milestone_id,
        feature_task_id=feature_task_id,
        issue_ids=(issue_id,),
    )


def mark_repair_source_issues_resolved(
    mission_dir: Path,
    *,
    mission_id: str,
    feature_task_id: str,
    repair_issue_ids: tuple[str, ...],
    result: RunResult,
) -> None:
    """Mark source discovered issues resolved after a successful mission repair task."""

    issues = load_discovered_issues(mission_dir)
    source_ids = set(repair_issue_ids)
    if not source_ids:
        source_ids = {
            issue.issue_id
            for issue in issues
            if issue.feature_task_id == feature_task_id
            and issue.blocking
            and issue.status not in TERMINAL_STATUSES
        }
    if not source_ids:
        return

    now = _utc_now()
    updated: list[DiscoveredIssue] = []
    changed = False
    for issue in issues:
        if issue.issue_id in source_ids and issue.status not in TERMINAL_STATUSES:
            event = LifecycleEvent(
                event_id=f"issue-resolved-{issue.issue_id}-{result.run_dir.name}",
                timestamp=now,
                actor="mission-runner",
                event_type="issue_resolved_by_repair",
                affected_ids={
                    "issue_id": issue.issue_id,
                    "feature_task_id": feature_task_id,
                    "run_id": result.run_dir.name,
                },
                previous_status=issue.status,
                new_status="resolved",
                evidence_refs=(str(result.run_dir / "run.json"),),
                summary="Successful mission repair task resolved this discovered issue.",
            )
            issue = DiscoveredIssue(
                **{
                    **issue.__dict__,
                    "status": "resolved",
                    "updated_at": now,
                    "history": (*issue.history, event),
                }
            )
            changed = True
        updated.append(issue)
    if changed:
        _write_issues(mission_dir, mission_id=mission_id, issues=tuple(updated))


def record_merge_attempt_issue(
    mission_dir: Path,
    *,
    mission_id: str,
    milestone_id: str,
    feature_task_id: str,
    attempt: MergeAttempt,
    result: RunResult,
) -> DiscoveredIssue:
    """Record a blocking discovered issue for a failed merge queue attempt."""

    now = _utc_now()
    issue_id = "DI-" + "".join(
        ch
        for ch in f"{mission_id}-{result.run_dir.name}-MERGE".upper()
        if ch.isalnum() or ch == "-"
    )[:96]
    source_type = "merge_conflict" if attempt.status == "conflicted" else "host_validation"
    category = "merge_conflict" if attempt.status == "conflicted" else "defect"
    evidence_refs = tuple(
        str(ref)
        for ref in (
            attempt.merge_dir / "attempt.json" if attempt.merge_dir else None,
            attempt.conflict_packet_path,
        )
        if ref
    )
    issue = DiscoveredIssue(
        issue_id=issue_id,
        mission_id=mission_id,
        milestone_id=milestone_id,
        feature_task_id=feature_task_id,
        run_id=result.run_dir.name,
        run_role="merge_queue",
        source_type=source_type,  # type: ignore[arg-type]
        source_ref=attempt.status,
        title=f"Feature run did not land on {attempt.integration_branch}",
        description=attempt.notes or f"Merge queue ended with status `{attempt.status}`.",
        category=category,  # type: ignore[arg-type]
        severity="high",
        status="new",
        blocking=True,
        affected_files=attempt.conflict_files or attempt.changed_files,
        evidence_refs=evidence_refs,
        created_at=now,
        updated_at=now,
    )
    _upsert_issues(mission_dir, mission_id=mission_id, issues=(issue,), replace_existing=True)
    MissionStateStore(mission_dir.parent, mission_id).attach_discovered_issue_ids(
        milestone_id=milestone_id,
        feature_task_id=feature_task_id,
        issue_ids=(issue.issue_id,),
    )
    return issue


def _upsert_issues(
    mission_dir: Path,
    *,
    mission_id: str,
    issues: tuple[DiscoveredIssue, ...],
    replace_existing: bool,
) -> None:
    existing = load_discovered_issues(mission_dir)
    by_id = {issue.issue_id: issue for issue in existing}
    for issue in issues:
        if replace_existing:
            by_id[issue.issue_id] = issue
        else:
            by_id.setdefault(issue.issue_id, issue)
    _write_issues(mission_dir, mission_id=mission_id, issues=tuple(by_id.values()))


def _write_issues(
    mission_dir: Path,
    *,
    mission_id: str,
    issues: tuple[DiscoveredIssue, ...],
) -> None:
    _write_json(
        mission_dir / "discovered-issues.json",
        {
            "schema_version": "1",
            "mission_id": mission_id,
            "issues": [issue.to_json() for issue in issues],
        },
    )


def _load_behavior_manifest(path: Path | None) -> dict[str, object] | None:
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"path": str(path)}
    if isinstance(data, dict):
        data.setdefault("path", str(path))
        return data
    return {"path": str(path)}


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict[str, object]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
