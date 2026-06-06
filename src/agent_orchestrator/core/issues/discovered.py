"""Discovered issue lifecycle and normalization helpers."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from agent_orchestrator.core.models import (
    BehaviorResult,
    DiscoveredIssue,
    LifecycleEvent,
    ValidatorRun,
)

TERMINAL_STATUSES = {"resolved", "waived", "deferred", "duplicate"}
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "new": {"triaged", "accepted", "duplicate", "deferred", "waived", "blocked"},
    "triaged": {"accepted", "duplicate", "deferred", "waived", "blocked"},
    "accepted": {"repair_planned", "deferred", "waived", "blocked"},
    "repair_planned": {"repair_running", "blocked"},
    "repair_running": {"resolved_pending_validation", "blocked", "accepted"},
    "resolved_pending_validation": {"resolved", "accepted"},
    "blocked": {"accepted", "repair_planned", "deferred", "waived"},
    "resolved": set(),
    "waived": set(),
    "deferred": set(),
    "duplicate": set(),
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def transition_discovered_issue(
    issue: DiscoveredIssue,
    new_status: str,
    actor: str,
    reason: str,
    evidence_refs: tuple[str, ...] = (),
    *,
    duplicate_of: str | None = None,
    external_tracker_ref: str | None = None,
) -> DiscoveredIssue:
    """Return a copy of ``issue`` moved through an allowed lifecycle transition."""

    if not actor:
        raise ValueError("actor is required for discovered issue transitions")
    if not reason:
        raise ValueError("reason is required for discovered issue transitions")
    if new_status not in ALLOWED_TRANSITIONS:
        raise ValueError(f"unknown discovered issue status: {new_status}")
    allowed = ALLOWED_TRANSITIONS.get(issue.status, set())
    if new_status not in allowed:
        raise ValueError(f"illegal discovered issue transition: {issue.status} -> {new_status}")
    if new_status in {"waived", "deferred"} and not reason.strip():
        raise ValueError(f"{new_status} requires a reason")
    if new_status == "duplicate" and not duplicate_of:
        raise ValueError("duplicate transition requires duplicate_of")

    now = utc_now()
    event = LifecycleEvent(
        event_id=f"{issue.issue_id}-{len(issue.history) + 1:03d}",
        timestamp=now,
        actor=actor,
        event_type="discovered_issue_updated",
        affected_ids={"discovered_issue_id": issue.issue_id},
        previous_status=issue.status,
        new_status=new_status,
        evidence_refs=evidence_refs,
        summary=reason,
    )
    waiver = issue.waiver
    if new_status in {"waived", "deferred"}:
        waiver = {"actor": actor, "timestamp": now, "reason": reason}
        if external_tracker_ref:
            waiver["external_tracker_ref"] = external_tracker_ref
    return replace(
        issue,
        status=new_status,  # type: ignore[arg-type]
        updated_at=now,
        evidence_refs=tuple(dict.fromkeys((*issue.evidence_refs, *evidence_refs))),
        waiver=waiver,
        duplicate_of=duplicate_of or issue.duplicate_of,
        external_tracker_ref=external_tracker_ref or issue.external_tracker_ref,
        history=(*issue.history, event),
    )


def _issue_id(source: str, mission_id: str, ordinal: int, run_id: str | None = None) -> str:
    sanitized = "".join(ch for ch in mission_id.upper() if ch.isalnum())[:8] or "MISSION"
    run_part = ""
    if run_id:
        run_part = "-" + ("".join(ch for ch in run_id.upper() if ch.isalnum()) or "RUN")
    return f"DI-{sanitized}{run_part}-{source.upper()}-{ordinal:03d}"


def _refs(mission_refs: dict[str, str]) -> dict[str, str | None]:
    return {
        "mission_id": mission_refs["mission_id"],
        "milestone_id": mission_refs.get("milestone_id"),
        "feature_task_id": mission_refs.get("feature_task_id"),
        "run_id": mission_refs.get("run_id"),
    }


def _claim_evidence_refs(claim: dict[str, Any], mission_refs: dict[str, str]) -> tuple[str, ...]:
    refs: list[str] = []
    for raw in (claim.get("evidence"), claim.get("evidence_refs")):
        if isinstance(raw, str):
            refs.extend(raw.split())
        elif raw:
            refs.extend(str(ref) for ref in raw)
    if mission_refs.get("evidence_ref"):
        refs.extend(mission_refs["evidence_ref"].split())
    return tuple(dict.fromkeys(refs))


def _handoff_issue_value(
    value: Any,
    *,
    key: str,
    category: str,
    severity: str,
) -> tuple[str, str, str, str, tuple[str, ...]]:
    if not isinstance(value, dict):
        description = str(value)
        title = description.splitlines()[0][:100] or key
        return title, description, category, severity, ()

    raw_description = (
        value.get("description")
        or value.get("risk")
        or value.get("blocker")
        or value.get("followup")
        or value.get("title")
        or value
    )
    description = str(raw_description)
    title = str(value.get("title") or description.splitlines()[0] or key)[:100]
    item_category = str(value.get("category") or category)
    if item_category not in {"defect", "missing_requirement", "scope_drift", "regression", "flaky_test", "merge_conflict", "security_risk", "documentation", "followup", "unknown"}:
        item_category = category
    item_severity = str(value.get("severity") or severity).lower()
    if item_severity not in {"critical", "high", "medium", "low", "info"}:
        item_severity = severity
    evidence_refs = _claim_evidence_refs(value, {})
    return title, description, item_category, item_severity, evidence_refs


def from_handoff(handoff: dict[str, Any], mission_refs: dict[str, str]) -> tuple[DiscoveredIssue, ...]:
    """Normalize worker handoff blockers, not-completed work, risks, followups, and failed criteria."""

    issues: list[DiscoveredIssue] = []
    refs = _refs(mission_refs)
    for key, category, severity, blocking in (
        ("not_completed", "missing_requirement", "high", True),
        ("blockers", "defect", "high", True),
        ("risks", "unknown", "medium", False),
        ("followups", "followup", "low", False),
    ):
        values = handoff.get(key, ()) or ()
        if isinstance(values, str):
            values = (values,)
        for value in values:
            title, description, item_category, item_severity, evidence_refs = _handoff_issue_value(
                value,
                key=key,
                category=category,
                severity=severity,
            )
            if mission_refs.get("evidence_ref"):
                evidence_refs = tuple(dict.fromkeys((*evidence_refs, *mission_refs["evidence_ref"].split())))
            issues.append(
                DiscoveredIssue(
                    issue_id=_issue_id("handoff", refs["mission_id"] or "mission", len(issues) + 1, refs["run_id"]),
                    mission_id=refs["mission_id"] or "",
                    milestone_id=refs["milestone_id"],
                    feature_task_id=refs["feature_task_id"],
                    run_id=refs["run_id"],
                    run_role="worker",
                    source_type="handoff",
                    source_ref=key,
                    title=title,
                    description=description,
                    category=item_category,  # type: ignore[arg-type]
                    severity=item_severity,  # type: ignore[arg-type]
                    blocking=blocking,
                    evidence_refs=evidence_refs,
                )
            )
    for claim_key in ("acceptance_criteria", "acceptance_criteria_status"):
        for claim in handoff.get(claim_key, ()) or ():
            if not isinstance(claim, dict) or claim.get("status") not in {"fail", "failed", "unknown"}:
                continue
            issues.append(
                DiscoveredIssue(
                    issue_id=_issue_id("handoff", refs["mission_id"] or "mission", len(issues) + 1, refs["run_id"]),
                    mission_id=refs["mission_id"] or "",
                    milestone_id=refs["milestone_id"],
                    feature_task_id=refs["feature_task_id"],
                    run_id=refs["run_id"],
                    run_role="worker",
                    source_type="handoff",
                    source_ref=str(claim.get("id", claim_key)),
                    title=str(claim.get("statement") or claim.get("id") or "Acceptance criterion not satisfied"),
                    description=str(claim.get("reason") or claim),
                    category="defect",
                    severity="high",
                    blocking=True,
                    assertion_ids=(str(claim["id"]),) if claim.get("id") else (),
                    evidence_refs=_claim_evidence_refs(claim, mission_refs),
                )
            )
    return tuple(issues)


def from_validator_run(validator_run: ValidatorRun, mission_refs: dict[str, str]) -> tuple[DiscoveredIssue, ...]:
    """Normalize failed/unknown validator verdicts into discovered issues."""

    refs = _refs(mission_refs)
    issues: list[DiscoveredIssue] = []
    raw_output_ref = str(validator_run.raw_output_path) if validator_run.raw_output_path else ""
    for verdict in validator_run.verdicts:
        if verdict.status == "pass":
            continue
        description = verdict.reason or validator_run.summary
        if validator_run.repair_instructions:
            description = f"{description}\n\nRepair recommendation: {validator_run.repair_instructions}" if description else validator_run.repair_instructions
        evidence_refs = tuple(ref for ref in (verdict.evidence, raw_output_ref) if ref)
        issues.append(
            DiscoveredIssue(
                issue_id=_issue_id("validator", refs["mission_id"] or "mission", len(issues) + 1, refs["run_id"]),
                mission_id=refs["mission_id"] or "",
                milestone_id=refs["milestone_id"],
                feature_task_id=refs["feature_task_id"],
                run_id=refs["run_id"],
                run_role="scrutiny_validator",
                source_type="validator_finding",
                source_ref=verdict.assertion_id,
                title=f"Validator marked {verdict.assertion_id} {verdict.status}",
                description=description,
                category="defect" if verdict.status == "fail" else "unknown",
                severity="high" if verdict.required else "medium",
                blocking=verdict.required,
                assertion_ids=(verdict.assertion_id,),
                evidence_refs=evidence_refs,
            )
        )
    if validator_run.repair_required and validator_run.repair_instructions and not issues:
        issues.append(
            DiscoveredIssue(
                issue_id=_issue_id("validator", refs["mission_id"] or "mission", 1, refs["run_id"]),
                mission_id=refs["mission_id"] or "",
                milestone_id=refs["milestone_id"],
                feature_task_id=refs["feature_task_id"],
                run_id=refs["run_id"],
                run_role="scrutiny_validator",
                source_type="validator_finding",
                source_ref="repair_recommendation",
                title="Validator requested repair",
                description=validator_run.repair_instructions,
                category="defect",
                severity="high",
                blocking=True,
                evidence_refs=(raw_output_ref,) if raw_output_ref else (),
            )
        )
    return tuple(issues)


def from_behavior_results(
    behavior_results: tuple[BehaviorResult, ...],
    manifest: dict[str, Any] | None,
    mission_refs: dict[str, str],
) -> tuple[DiscoveredIssue, ...]:
    """Normalize behavior failures and missing artifacts into discovered issues."""

    refs = _refs(mission_refs)
    manifest_ref = str(manifest.get("path", "")) if manifest else ""
    issues: list[DiscoveredIssue] = []
    for result in behavior_results:
        if result.status in {"pass", "not_run"} and not result.missing_artifacts:
            continue
        description = result.notes or f"Behavior check `{result.name}` ended with status `{result.status}`."
        if result.missing_artifacts:
            description += f" Missing artifacts: {', '.join(result.missing_artifacts)}."
        evidence_refs = tuple(str(p) for p in result.artifacts)
        if result.log_path:
            evidence_refs = (*evidence_refs, str(result.log_path))
        if manifest_ref:
            evidence_refs = (*evidence_refs, manifest_ref)
        issues.append(
            DiscoveredIssue(
                issue_id=_issue_id("behavior", refs["mission_id"] or "mission", len(issues) + 1, refs["run_id"]),
                mission_id=refs["mission_id"] or "",
                milestone_id=refs["milestone_id"],
                feature_task_id=refs["feature_task_id"],
                run_id=refs["run_id"],
                run_role="behavior_validator",
                source_type="behavior_result",
                source_ref=result.name,
                title=f"Behavior check failed: {result.name}",
                description=description,
                category="defect",
                severity="high",
                blocking=True,
                evidence_refs=evidence_refs,
            )
        )
    return tuple(issues)


def from_merge_conflict(packet: dict[str, Any], mission_refs: dict[str, str]) -> tuple[DiscoveredIssue, ...]:
    """Normalize a merge conflict packet into a blocking discovered issue."""

    refs = _refs(mission_refs)
    files = tuple(str(p) for p in packet.get("files", ()) or packet.get("changed_files", ()))
    run_ids = ", ".join(str(r) for r in packet.get("run_ids", ()))
    return (
        DiscoveredIssue(
            issue_id=_issue_id("merge", refs["mission_id"] or "mission", 1, refs["run_id"]),
            mission_id=refs["mission_id"] or "",
            milestone_id=refs["milestone_id"],
            feature_task_id=refs["feature_task_id"],
            source_type="merge_conflict",
            source_ref=str(packet.get("conflict_id") or packet.get("path") or "merge_conflict"),
            title="Merge queue conflict requires repair",
            description=str(packet.get("summary") or f"Conflicting runs: {run_ids}"),
            category="merge_conflict",
            severity="high",
            blocking=True,
            affected_files=files,
            evidence_refs=tuple(str(v) for v in packet.get("evidence_refs", ())),
        ),
    )
