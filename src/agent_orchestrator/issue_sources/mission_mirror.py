"""Build tracker mirror records from canonical mission artifacts."""

from __future__ import annotations

from agent_orchestrator.core.mission.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    MilestoneRecord,
    MissionTrackerMirror,
    ValidationAssertion,
)

ACTIVE_DISCOVERED_ISSUE_STATUSES = {"accepted", "repair_planned", "repair_running", "resolved_pending_validation"}


def build_mission_tracker_mirrors(
    mission: dict[str, object],
    milestones: tuple[MilestoneRecord, ...],
    features: tuple[FeatureTaskRecord, ...],
    assertions: tuple[ValidationAssertion, ...],
    *,
    target: str,
    discovered_issues: tuple[DiscoveredIssue, ...] = (),
) -> tuple[MissionTrackerMirror, ...]:
    """Return pending tracker mirror records for an approved local mission."""

    target_type, target_ref = parse_mirror_target(target)
    mission_id = str(mission.get("mission_id", ""))
    active_issues = tuple(
        issue for issue in discovered_issues if issue.blocking and issue.status in ACTIVE_DISCOVERED_ISSUE_STATUSES
    )
    mirrors: list[MissionTrackerMirror] = [
        MissionTrackerMirror(
            mirror_id=f"{target_type}:mission:{mission_id}",
            target_type=target_type,
            target_ref=target_ref,
            item_type="mission",
            item_id=mission_id,
            status="pending",
            title=str(mission.get("title") or mission.get("goal") or mission_id),
            body=_mission_body(mission, milestones, assertions),
            desired_child_refs=tuple([*(f"milestone:{m.milestone_id}" for m in milestones), *(f"discovered_issue:{i.issue_id}" for i in active_issues)]),
            ao_identity=_ao_identity(mission_id, "mission", mission_id, target),
            mirror_health="healthy",
            target_metadata=_target_metadata(target_type, "mission"),
        )
    ]
    for milestone in milestones:
        mirrors.append(
            MissionTrackerMirror(
                mirror_id=f"{target_type}:milestone:{milestone.milestone_id}",
                target_type=target_type,
                target_ref=target_ref,
                item_type="milestone",
                item_id=milestone.milestone_id,
                status="pending",
                title=milestone.title,
                body=_milestone_body(mission_id, milestone, assertions),
                desired_parent_refs=(f"mission:{mission_id}",),
                desired_child_refs=tuple(f"feature_task:{task_id}" for task_id in milestone.feature_task_ids),
                related_item_refs=tuple(f"validation_assertion:{assertion_id}" for assertion_id in milestone.validation_assertion_ids),
                ao_identity=_ao_identity(mission_id, "milestone", milestone.milestone_id, target),
                mirror_health="healthy",
                target_metadata=_target_metadata(target_type, "milestone", parent_ref=f"mission:{mission_id}"),
            )
        )
    if target_type == "linear" and assertions:
        mirrors.append(
            MissionTrackerMirror(
                mirror_id=f"{target_type}:assertions:{mission_id}",
                target_type=target_type,
                target_ref=target_ref,
                item_type="milestone",
                item_id="Assertions",
                status="pending",
                title="Assertions",
                body=f"Mission: `{mission_id}`\n\nValidation assertion issue bucket.\n",
                local_id=f"{mission_id}:Assertions",
                desired_parent_refs=(f"mission:{mission_id}",),
                desired_child_refs=tuple(f"validation_assertion:{assertion.id}" for assertion in assertions),
                ao_identity=_ao_identity(mission_id, "milestone", "Assertions", target, role="assertion_bucket"),
                mirror_health="healthy",
                target_metadata=_target_metadata(target_type, "milestone", parent_ref=f"mission:{mission_id}", role="assertion_bucket"),
            )
        )
    for feature in features:
        mirrors.append(
            MissionTrackerMirror(
                mirror_id=f"{target_type}:feature_task:{feature.feature_task_id}",
                target_type=target_type,
                target_ref=target_ref,
                item_type="feature_task",
                item_id=feature.feature_task_id,
                status="pending",
                title=feature.title,
                body=_feature_body(mission_id, feature, assertions),
                desired_parent_refs=(f"mission:{mission_id}", f"milestone:{feature.milestone_id}"),
                related_item_refs=tuple(f"validation_assertion:{assertion_id}" for assertion_id in feature.validation_assertion_ids),
                ao_identity=_ao_identity(mission_id, "feature_task", feature.feature_task_id, target),
                mirror_health="healthy",
                target_metadata=_target_metadata(target_type, "feature_task", parent_ref=f"milestone:{feature.milestone_id}"),
            )
        )
    for assertion in assertions:
        feature_refs = _assertion_feature_refs(assertion, features)
        parent_refs = (f"mission:{mission_id}",)
        if target_type == "linear":
            parent_refs = (*parent_refs, "milestone:Assertions")
        mirrors.append(
            MissionTrackerMirror(
                mirror_id=f"{target_type}:validation_assertion:{assertion.id}",
                target_type=target_type,
                target_ref=target_ref,
                item_type="validation_assertion",
                item_id=assertion.id,
                status="pending",
                title=f"{assertion.id}: {assertion.statement}",
                body=_assertion_body(mission_id, assertion, feature_refs),
                desired_parent_refs=parent_refs,
                related_item_refs=feature_refs,
                ao_identity=_ao_identity(mission_id, "validation_assertion", assertion.id, target),
                mirror_health="healthy",
                required=assertion.required,
                target_metadata=_target_metadata(target_type, "validation_assertion", parent_ref=parent_refs[-1]),
            )
        )
    for issue in active_issues:
        parent_refs = [f"mission:{mission_id}"]
        if issue.milestone_id:
            parent_refs.append(f"milestone:{issue.milestone_id}")
        if issue.feature_task_id:
            parent_refs.append(f"feature_task:{issue.feature_task_id}")
        mirrors.append(
            MissionTrackerMirror(
                mirror_id=f"{target_type}:discovered_issue:{issue.issue_id}",
                target_type=target_type,
                target_ref=target_ref,
                item_type="discovered_issue",
                item_id=issue.issue_id,
                status="pending",
                title=issue.title,
                body=_discovered_issue_body(issue),
                desired_parent_refs=tuple(parent_refs),
                related_item_refs=tuple(f"validation_assertion:{assertion_id}" for assertion_id in issue.assertion_ids),
                ao_identity=_ao_identity(mission_id, "discovered_issue", issue.issue_id, target),
                mirror_health="healthy",
                required=issue.blocking,
                target_metadata=_target_metadata(target_type, "discovered_issue", parent_ref=parent_refs[-1]),
            )
        )
    return tuple(mirrors)


def parse_mirror_target(target: str) -> tuple[str, str]:
    """Parse ``type:reference`` tracker target syntax."""

    if ":" not in target:
        raise ValueError("target must use type:reference syntax")
    target_type, target_ref = target.split(":", 1)
    if target_type not in {"github", "linear", "local", "noop"}:
        raise ValueError("target type must be one of github, linear, local, noop")
    if not target_ref:
        raise ValueError("target reference is required")
    return target_type, target_ref


def _mission_body(mission: dict[str, object], milestones: tuple[MilestoneRecord, ...], assertions: tuple[ValidationAssertion, ...]) -> str:
    lines = [f"Mission: {mission.get('title') or mission.get('mission_id')}", "", str(mission.get("goal", "")), ""]
    lines.extend(["Milestones:", *[f"- `{m.milestone_id}` {m.title}" for m in milestones], ""])
    _append_assertions(lines, assertions)
    return "\n".join(lines).rstrip() + "\n"


def _milestone_body(mission_id: str, milestone: MilestoneRecord, assertions: tuple[ValidationAssertion, ...]) -> str:
    relevant = tuple(assertion for assertion in assertions if assertion.id in milestone.validation_assertion_ids)
    lines = [f"Mission: `{mission_id}`", f"Milestone: `{milestone.milestone_id}`", "", milestone.objective, ""]
    lines.extend(["Feature tasks:", *[f"- `{task_id}`" for task_id in milestone.feature_task_ids], ""])
    _append_assertions(lines, relevant)
    return "\n".join(lines).rstrip() + "\n"


def _feature_body(mission_id: str, feature: FeatureTaskRecord, assertions: tuple[ValidationAssertion, ...]) -> str:
    relevant = tuple(assertion for assertion in assertions if assertion.id in feature.validation_assertion_ids)
    lines = [
        f"Mission: `{mission_id}`",
        f"Milestone: `{feature.milestone_id}`",
        f"Feature task: `{feature.feature_task_id}`",
        "",
        feature.scope,
        "",
    ]
    _append_assertions(lines, relevant)
    return "\n".join(lines).rstrip() + "\n"


def _assertion_body(mission_id: str, assertion: ValidationAssertion, feature_refs: tuple[str, ...]) -> str:
    required = "required" if assertion.required else "optional"
    lines = [
        f"Mission: `{mission_id}`",
        f"Validation assertion: `{assertion.id}`",
        f"Method: `{assertion.method}`",
        f"Required: `{required}`",
        f"Status: `{assertion.status}`",
        "",
        assertion.statement,
        "",
        "Related feature tasks:",
    ]
    if feature_refs:
        lines.extend(f"- `{ref.removeprefix('feature_task:')}`" for ref in feature_refs)
    else:
        lines.append("- None linked.")
    return "\n".join(lines).rstrip() + "\n"


def _discovered_issue_body(issue: DiscoveredIssue) -> str:
    lines = [
        f"Discovered issue: `{issue.issue_id}`",
        f"Status: `{issue.status}`",
        f"Severity: `{issue.severity}`",
        f"Category: `{issue.category}`",
        f"Blocking: `{issue.blocking}`",
        "",
        issue.description,
    ]
    if issue.evidence_refs:
        lines.extend(["", "Evidence:", *[f"- `{ref}`" for ref in issue.evidence_refs]])
    return "\n".join(lines).rstrip() + "\n"


def _append_assertions(lines: list[str], assertions: tuple[ValidationAssertion, ...]) -> None:
    lines.append("Validation assertions:")
    if assertions:
        lines.extend(f"- `{assertion.id}` {assertion.statement}" for assertion in assertions)
    else:
        lines.append("- None recorded.")


def _assertion_feature_refs(
    assertion: ValidationAssertion,
    features: tuple[FeatureTaskRecord, ...],
) -> tuple[str, ...]:
    feature_ids = list(assertion.applicable_feature_task_ids)
    for feature in features:
        if assertion.id in feature.validation_assertion_ids and feature.feature_task_id not in feature_ids:
            feature_ids.append(feature.feature_task_id)
    return tuple(f"feature_task:{feature_id}" for feature_id in feature_ids)


def _ao_identity(
    mission_id: str,
    item_type: str,
    item_id: str,
    target: str,
    *,
    role: str | None = None,
) -> dict[str, object]:
    identity: dict[str, object] = {
        "system": "agent-orchestrator",
        "mission_id": mission_id,
        "item_type": item_type,
        "item_id": item_id,
        "target": target,
    }
    if role:
        identity["role"] = role
    return identity


def _target_metadata(
    target_type: str,
    item_type: str,
    *,
    parent_ref: str | None = None,
    role: str | None = None,
) -> dict[str, object]:
    if target_type == "linear":
        if item_type == "mission":
            return {"linear": {"kind": "project", "ao_type": "mission"}}
        if item_type == "milestone":
            data = {"kind": "project_milestone", "ao_type": "milestone"}
            if role == "assertion_bucket":
                data["name"] = "Assertions"
                data["role"] = "assertion_bucket"
            if parent_ref:
                data["project_ref"] = parent_ref
            return {"linear": data}
        data = {"kind": "issue", "ao_type": item_type, "labels": [f"AO Type: {item_type.replace('_', ' ')}"]}
        if parent_ref:
            data["project_milestone_ref"] = parent_ref
        return {"linear": data}
    if target_type == "github":
        data = {"kind": "issue", "ao_type": item_type, "labels": [f"ao:{item_type.replace('_', '-')}"]}
        if item_type in {"milestone", "feature_task"} and parent_ref:
            data["sub_issue_parent_ref"] = parent_ref
        if item_type in {"validation_assertion", "discovered_issue"} and parent_ref:
            data["linked_parent_ref"] = parent_ref
        return {"github": data}
    return {target_type: {"kind": item_type, "ao_type": item_type}}
