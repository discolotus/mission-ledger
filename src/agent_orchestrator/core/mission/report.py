"""Markdown renderers for mission status and discovered issue ledgers."""

from __future__ import annotations

from agent_orchestrator.core.mission.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    MilestoneRecord,
    MissionTrackerMirror,
    ValidationAssertion,
)
from agent_orchestrator.core.mission.status import derive_feature_status, derive_milestone_status, summarize_tracker_mirror_health

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

ISSUE_GROUP_ORDER = (
    "blocked",
    "accepted",
    "new",
    "triaged",
    "repair_planned",
    "repair_running",
    "resolved_pending_validation",
    "deferred",
    "waived",
    "duplicate",
    "resolved",
)


def render_status_markdown(
    mission: dict[str, object],
    milestones: tuple[MilestoneRecord, ...],
    features: tuple[FeatureTaskRecord, ...],
    assertions: tuple[ValidationAssertion, ...],
    discovered_issues: tuple[DiscoveredIssue, ...],
    *,
    next_action: str | None = None,
) -> str:
    """Render a regenerated operator status snapshot."""

    title = str(mission.get("title") or mission.get("goal") or mission.get("mission_id") or "Mission")
    lines = [f"# Mission Status: {title}", ""]
    lines.append(f"Mission ID: `{mission.get('mission_id', '')}`  ")
    lines.append(f"Status: `{mission.get('status', 'planned')}`  ")
    if mission.get("goal"):
        lines.extend(["", "## Goal", "", str(mission["goal"])])
    current_milestone_id = mission.get("current_milestone_id")
    if current_milestone_id:
        current = next((m for m in milestones if m.milestone_id == current_milestone_id), None)
        if current:
            current_status = derive_milestone_status(current, features, assertions, discovered_issues)
            lines.extend(["", "## Current milestone", "", f"`{current.milestone_id}` `{current_status}` — **{current.title}**: {current.objective}"])
        else:
            lines.extend(["", "## Current milestone", "", f"`{current_milestone_id}` — not found in milestones index."])
    blocking = [issue for issue in discovered_issues if issue.blocking and issue.status not in {"resolved", "waived", "deferred", "duplicate"}]
    lines.extend(["", "## Blocking discovered issues", ""])
    if blocking:
        for issue in blocking:
            lines.append(f"- `{issue.issue_id}` **{issue.severity}** `{issue.status}` — {issue.title} ({issue.source_ref})")
    else:
        lines.append("None.")
    lines.extend(["", "## Milestones", ""])
    for milestone in milestones:
        status = derive_milestone_status(milestone, features, assertions, discovered_issues)
        lines.append(f"- `{milestone.milestone_id}` `{status}` — **{milestone.title}**: {milestone.objective}")
        for feature in features:
            if feature.feature_task_id in milestone.feature_task_ids:
                f_status = derive_feature_status(feature, assertions, discovered_issues)
                lines.append(f"  - `{feature.feature_task_id}` `{f_status}` — {feature.title}")
    lines.extend(["", "## Validation assertions", ""])
    if assertions:
        for assertion in assertions:
            evidence = f" Evidence: {', '.join(assertion.evidence)}" if assertion.evidence else ""
            lines.append(f"- `{assertion.id}` `{assertion.status}` — {assertion.statement}{evidence}")
    else:
        lines.append("No assertions recorded.")
    _append_tracker_mirrors(lines, mission)
    lines.extend(["", "## Validator and behavior evidence", ""])
    evidence_issues = [issue for issue in discovered_issues if issue.run_role in {"scrutiny_validator", "behavior_validator"} or issue.source_type in {"validator_finding", "behavior_result"}]
    if evidence_issues:
        for issue in evidence_issues:
            refs = ", ".join(issue.evidence_refs) if issue.evidence_refs else "no evidence refs recorded"
            lines.append(f"- `{issue.issue_id}` `{issue.source_type}` — {refs}")
    else:
        lines.append("No validator or behavior evidence recorded.")
    lines.extend(["", "## Next recommended action", "", next_action or str(mission.get("next_recommended_action") or "Continue from the first non-passed feature or resolve blocking issues.")])
    return "\n".join(lines) + "\n"


def render_discovered_issues_markdown(issues: tuple[DiscoveredIssue, ...]) -> str:
    """Render the canonical human-readable discovered issue triage view."""

    lines = ["# Discovered Issues", ""]
    grouped = {status: [] for status in ISSUE_GROUP_ORDER}
    blocking_issues = sorted(
        (issue for issue in issues if issue.blocking and issue.status not in {"resolved", "waived", "deferred", "duplicate"}),
        key=lambda issue: (SEVERITY_ORDER.get(issue.severity, 99), issue.issue_id),
    )
    for issue in issues:
        if issue in blocking_issues:
            continue
        grouped.setdefault(issue.status, []).append(issue)
    if blocking_issues:
        lines.extend(["## Blocking", ""])
        for issue in blocking_issues:
            _append_issue(lines, issue)
        lines.append("")
    for status in ISSUE_GROUP_ORDER:
        bucket = sorted(grouped.get(status, ()), key=lambda issue: (not issue.blocking, SEVERITY_ORDER.get(issue.severity, 99), issue.issue_id))
        if not bucket:
            continue
        lines.extend([f"## {status.replace('_', ' ').title()}", ""])
        for issue in bucket:
            _append_issue(lines, issue)
        lines.append("")
    if len(lines) == 2:
        lines.append("No discovered issues recorded.\n")
    return "\n".join(lines).rstrip() + "\n"


def _append_tracker_mirrors(lines: list[str], mission: dict[str, object]) -> None:
    raw = mission.get("tracker_mirrors", ())
    if not raw:
        return
    mirrors = tuple(MissionTrackerMirror.from_json(dict(item)) for item in raw)  # type: ignore[arg-type]
    lines.extend(["", "## Tracker mirrors", ""])
    summary = summarize_tracker_mirror_health(mission)
    for target, counts in sorted(summary.items()):
        status_counts = ", ".join(f"{status}: {counts[status]}" for status in ("planned", "pending", "published", "failed", "skipped") if counts[status])
        status_counts = status_counts or "no mirror records"
        health = (
            f"required failures: {counts['required_failures']}, optional failures: {counts['optional_failures']}, "
            f"missing external identity: {counts['missing_external_identity']}, relationship failures: {counts['relationship_failures']}"
        )
        lines.append(f"- Target `{target}` — {status_counts}; {health}")
    for mirror in mirrors:
        suffix = f" — {mirror.title}" if mirror.title else ""
        external = f" ({mirror.external_url or mirror.external_id})" if mirror.external_url or mirror.external_id else ""
        error = f" — error: {mirror.error}" if mirror.error else ""
        relationships = f"; relationship failures: {', '.join(mirror.relationship_failures)}" if mirror.relationship_failures else ""
        lines.append(
            f"- `{mirror.mirror_id}` `{mirror.status}` {mirror.target_type} "
            f"{mirror.item_type} `{mirror.item_id}` via `{mirror.publication_mode}`{suffix}{external}{error}{relationships}"
        )


def _append_issue(lines: list[str], issue: DiscoveredIssue) -> None:
    blocking = "blocking" if issue.blocking else "non-blocking"
    assertions = f" assertions: {', '.join(issue.assertion_ids)}" if issue.assertion_ids else ""
    evidence = f" evidence: {', '.join(issue.evidence_refs)}" if issue.evidence_refs else ""
    repair = f" repair: `{issue.assigned_repair_task_id}`" if issue.assigned_repair_task_id else ""
    lines.append(f"- `{issue.issue_id}` **{issue.severity}** {blocking} `{issue.status}` — {issue.title}")
    lines.append(f"  - source: `{issue.source_type}` `{issue.source_ref}`{assertions}{evidence}{repair}")
    if issue.description:
        lines.append(f"  - {issue.description}")
