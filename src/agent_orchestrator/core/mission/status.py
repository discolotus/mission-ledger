"""Derived mission status rules."""

from __future__ import annotations

from agent_orchestrator.core.mission.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    MilestoneRecord,
    MissionTrackerMirror,
    ValidationAssertion,
)

RESOLVED_ISSUE_STATUSES = {"resolved", "waived", "deferred", "duplicate"}
REPAIRABLE_ISSUE_STATUSES = {"accepted", "repair_planned", "repair_running", "resolved_pending_validation"}
TRACKER_MIRROR_STATUS_ORDER = ("planned", "pending", "published", "failed", "skipped")


def _assertions_by_id(assertions: tuple[ValidationAssertion, ...]) -> dict[str, ValidationAssertion]:
    return {assertion.id: assertion for assertion in assertions}


def _blocking_issues(issues: tuple[DiscoveredIssue, ...]) -> list[DiscoveredIssue]:
    return [issue for issue in issues if issue.blocking and issue.status not in RESOLVED_ISSUE_STATUSES]


def _assertions_passed_or_waived(assertion_ids: tuple[str, ...], assertions: dict[str, ValidationAssertion], strict_unknown: bool) -> bool:
    for assertion_id in assertion_ids:
        assertion = assertions.get(assertion_id)
        if assertion is None:
            return False
        if not assertion.required:
            continue
        if assertion.status in {"pass", "waived"}:
            continue
        if assertion.status == "unknown" and not strict_unknown:
            return False
        return False
    return True


def _assertion_problem_status(
    assertion_ids: tuple[str, ...], assertions: dict[str, ValidationAssertion], strict_unknown: bool
) -> str | None:
    """Return a repair/blocking status implied by required assertion states, if any."""

    for assertion_id in assertion_ids:
        assertion = assertions.get(assertion_id)
        if assertion is None or not assertion.required:
            continue
        if assertion.status == "fail":
            return "needs_repair"
        if assertion.status == "unknown" and strict_unknown:
            return "blocked"
    return None


def _feature_assertion_ids(feature: FeatureTaskRecord, assertions: tuple[ValidationAssertion, ...]) -> tuple[str, ...]:
    ids = list(feature.validation_assertion_ids)
    ids.extend(
        assertion.id
        for assertion in assertions
        if feature.feature_task_id in assertion.applicable_feature_task_ids
    )
    return tuple(dict.fromkeys(ids))


def derive_feature_status(
    feature: FeatureTaskRecord,
    assertions: tuple[ValidationAssertion, ...],
    discovered_issues: tuple[DiscoveredIssue, ...],
    strict_unknown: bool = False,
) -> str:
    """Compute feature task status from required assertions and blocking issues."""

    relevant = tuple(
        issue
        for issue in discovered_issues
        if issue.feature_task_id == feature.feature_task_id or issue.issue_id in feature.discovered_issue_ids
    )
    blocking = _blocking_issues(relevant)
    if any(issue.status == "blocked" for issue in blocking):
        return "blocked"
    if any(issue.status in REPAIRABLE_ISSUE_STATUSES or issue.status in {"new", "triaged"} for issue in blocking):
        return "needs_repair"
    assertion_map = _assertions_by_id(assertions)
    assertion_ids = _feature_assertion_ids(feature, assertions)
    assertion_problem = _assertion_problem_status(assertion_ids, assertion_map, strict_unknown)
    if assertion_problem:
        return assertion_problem
    if assertion_ids and _assertions_passed_or_waived(assertion_ids, assertion_map, strict_unknown):
        return "passed"
    if feature.status in {"running", "validating"}:
        return feature.status
    return "planned"


def derive_milestone_status(
    milestone: MilestoneRecord,
    features: tuple[FeatureTaskRecord, ...],
    assertions: tuple[ValidationAssertion, ...],
    discovered_issues: tuple[DiscoveredIssue, ...],
    strict_unknown: bool = False,
) -> str:
    """Compute milestone status from features, assertions, and blocking issues."""

    relevant_issues = tuple(
        issue
        for issue in discovered_issues
        if issue.milestone_id == milestone.milestone_id or issue.issue_id in milestone.discovered_issue_ids
    )
    blocking = _blocking_issues(relevant_issues)
    if any(issue.status == "blocked" for issue in blocking):
        return "blocked"
    if any(issue.status in REPAIRABLE_ISSUE_STATUSES or issue.status in {"new", "triaged"} for issue in blocking):
        return "needs_repair"
    relevant_features = tuple(f for f in features if f.feature_task_id in milestone.feature_task_ids)
    feature_statuses = [derive_feature_status(f, assertions, discovered_issues, strict_unknown) for f in relevant_features]
    if any(status == "blocked" for status in feature_statuses):
        return "blocked"
    if any(status == "needs_repair" for status in feature_statuses):
        return "needs_repair"
    assertion_map = _assertions_by_id(assertions)
    assertion_problem = _assertion_problem_status(milestone.validation_assertion_ids, assertion_map, strict_unknown)
    if assertion_problem:
        return assertion_problem
    if milestone.feature_task_ids and not relevant_features:
        return "planned"
    features_passed = bool(milestone.feature_task_ids) and all(status == "passed" for status in feature_statuses)
    assertions_passed = bool(milestone.validation_assertion_ids) and _assertions_passed_or_waived(
        milestone.validation_assertion_ids, assertion_map, strict_unknown
    )
    if features_passed and (not milestone.validation_assertion_ids or assertions_passed):
        return "passed"
    if assertions_passed and not milestone.feature_task_ids:
        return "passed"
    if not milestone.feature_task_ids and not milestone.validation_assertion_ids and milestone.status == "passed":
        return "passed"
    if milestone.status in {"running", "validating"}:
        return milestone.status
    return "planned"


def derive_mission_status(
    mission: dict[str, object],
    milestones: tuple[MilestoneRecord, ...],
    assertions: tuple[ValidationAssertion, ...],
    discovered_issues: tuple[DiscoveredIssue, ...],
    merge_policy: dict[str, object] | None = None,
    features: tuple[FeatureTaskRecord, ...] = (),
) -> str:
    """Compute mission status from milestone status and global blocking issues."""

    strict_unknown = bool(mission.get("strict_unknown", False))
    global_blocking = _blocking_issues(tuple(issue for issue in discovered_issues if not issue.milestone_id))
    if any(issue.status == "blocked" for issue in global_blocking):
        return "blocked"
    if any(issue.status in REPAIRABLE_ISSUE_STATUSES or issue.status in {"new", "triaged"} for issue in global_blocking):
        return "needs_repair"
    milestone_statuses = [derive_milestone_status(m, features, assertions, discovered_issues, strict_unknown) for m in milestones]
    if any(status == "blocked" for status in milestone_statuses):
        return "blocked"
    if any(status == "needs_repair" for status in milestone_statuses):
        return "needs_repair"
    if milestone_statuses and all(status == "passed" for status in milestone_statuses):
        if merge_policy and merge_policy.get("required") and not mission.get("merge_complete"):
            return "validating"
        return "passed"
    return str(mission.get("status", "planned"))


def summarize_tracker_mirror_health(mission: dict[str, object]) -> dict[str, dict[str, int]]:
    """Return per-target mirror status and health counts for operator display."""

    summary: dict[str, dict[str, int]] = {}
    raw = mission.get("tracker_mirrors", ())
    for item in (raw if isinstance(raw, (list, tuple)) else ()):
        if not isinstance(item, dict):
            continue
        mirror = MissionTrackerMirror.from_json(item)
        target = f"{mirror.target_type}:{mirror.target_ref}"
        counts = summary.setdefault(
            target,
            {
                "planned": 0,
                "pending": 0,
                "published": 0,
                "failed": 0,
                "skipped": 0,
                "required_failures": 0,
                "optional_failures": 0,
                "missing_external_identity": 0,
                "relationship_failures": 0,
                "degraded": 0,
            },
        )
        counts[mirror.status] = counts.get(mirror.status, 0) + 1
        if mirror.status == "failed":
            if mirror.required:
                counts["required_failures"] += 1
            else:
                counts["optional_failures"] += 1
        if mirror.status == "published" and not (mirror.external_id or mirror.external_url):
            counts["missing_external_identity"] += 1
        if mirror.relationship_failures:
            counts["relationship_failures"] += len(mirror.relationship_failures)
        if mirror.mirror_health == "degraded":
            counts["degraded"] += 1
    return summary
