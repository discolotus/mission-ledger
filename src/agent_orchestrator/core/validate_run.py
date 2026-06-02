"""Standalone validation for an existing worker run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_orchestrator.core.local_runner import _compute_run_status_with_validator, _run_validator
from agent_orchestrator.core.models import (
    BehaviorResult,
    NormalizedIssue,
    ValidationAssertion,
    ValidatorRun,
)
from agent_orchestrator.core.run.models import Artifact, Handoff, RunConfig, RunResult


def validate_existing_run(
    *,
    run_dir: Path,
    validator_agent: str,
    validator_max_seconds: float = 300,
    validator_max_turns: int = 4,
    strict: bool = False,
    validator_command_template: str | None = None,
) -> tuple[RunResult, ValidatorRun]:
    """Run an independent validator against a persisted ``run.json`` artifact."""

    run_dir = run_dir.resolve()
    run_json_path = run_dir / "run.json"
    if not run_json_path.exists():
        raise FileNotFoundError(f"run.json not found: {run_json_path}")
    data = json.loads(run_json_path.read_text(encoding="utf-8"))
    result = _run_result_from_json(data, run_dir=run_dir)
    config = RunConfig(
        issue=result.issue,
        agent=result.agent,
        repo=result.workspace,
        workspace_root=run_dir.parent.parent if run_dir.parent.name == "_runs" else run_dir.parent,
        max_seconds=validator_max_seconds,
        agent_max_turns=validator_max_turns,
        validation_commands=tuple(str(command) for command in result.validation),
        validator_agent=validator_agent,
        validator_max_seconds=validator_max_seconds,
        validator_max_turns=validator_max_turns,
        strict_validator=strict,
        validator_command_template=validator_command_template,
        prompt_provenance=result.prompt_provenance,
    )
    validator_run = _run_validator(config, result, result.workspace, run_dir / "validator")
    status = _compute_run_status_with_validator(result.status, validator_run, strict)  # type: ignore[arg-type]
    updated = RunResult(**{**result.__dict__, "status": status, "validator_run": validator_run})
    run_json_path.write_text(json.dumps(updated.to_json(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return updated, validator_run


def _run_result_from_json(data: dict[str, Any], *, run_dir: Path) -> RunResult:
    issue_data = data.get("issue") if isinstance(data.get("issue"), dict) else {}
    issue = NormalizedIssue(
        source=str(issue_data.get("source", "local")),  # type: ignore[arg-type]
        external_id=str(issue_data.get("external_id", data.get("feature_task_id") or run_dir.name)),
        title=str(issue_data.get("title", data.get("feature_task_id") or run_dir.name)),
        body=str(issue_data.get("body", "")),
        url=issue_data.get("url") and str(issue_data.get("url")),
        state=issue_data.get("state") and str(issue_data.get("state")),
        labels=tuple(str(v) for v in issue_data.get("labels", ())),
        repo=issue_data.get("repo") and str(issue_data.get("repo")),
        validation_contract=tuple(_assertion_from_json(raw) for raw in issue_data.get("validation_contract", ()) if isinstance(raw, dict)),
    )
    handoff = _handoff_from_json(data.get("handoff"))
    artifacts = tuple(_artifact_from_json(raw) for raw in data.get("artifacts", ()) if isinstance(raw, dict))
    behavior_results = tuple(_behavior_from_json(raw) for raw in data.get("behavior_results", ()) if isinstance(raw, dict))
    return RunResult(
        issue=issue,
        agent=str(data.get("agent", "unknown")),
        status=str(data.get("status", "failed")),  # type: ignore[arg-type]
        workspace=Path(str(data.get("workspace", run_dir.parent))),
        run_dir=run_dir,
        branch=str(data.get("branch", "")),
        base_sha=str(data.get("base_sha", "")),
        head_sha=data.get("head_sha") and str(data.get("head_sha")),
        command=tuple(str(v) for v in data.get("command", ())),
        agent_exit_code=int(data.get("agent_exit_code", 0)),
        timed_out=bool(data.get("timed_out", False)),
        validation={str(k): int(v) for k, v in dict(data.get("validation", {})).items()},
        diff_stat=str(data.get("diff_stat", "")),
        changed_files=tuple(str(v) for v in data.get("changed_files", ())),
        artifacts=artifacts,
        notes=str(data.get("notes", "")),
        handoff=handoff,
        behavior_results=behavior_results,
        behavior_artifact_manifest_path=(Path(str(data.get("behavior_artifact_manifest_path"))) if data.get("behavior_artifact_manifest_path") else None),
        config_path=(Path(str(data.get("config_path"))) if data.get("config_path") else None),
        effective_config=data.get("effective_config") if isinstance(data.get("effective_config"), dict) else None,
        security_policy_summary=data.get("security_policy_summary") if isinstance(data.get("security_policy_summary"), dict) else None,
        mission_id=data.get("mission_id") and str(data.get("mission_id")),
        mission_title=data.get("mission_title") and str(data.get("mission_title")),
        milestone_id=data.get("milestone_id") and str(data.get("milestone_id")),
        milestone_title=data.get("milestone_title") and str(data.get("milestone_title")),
        feature_task_id=data.get("feature_task_id") and str(data.get("feature_task_id")),
        feature_task_title=data.get("feature_task_title") and str(data.get("feature_task_title")),
        run_role=data.get("run_role") and str(data.get("run_role")),  # type: ignore[arg-type]
        prompt_provenance=data.get("prompt_provenance") if isinstance(data.get("prompt_provenance"), dict) else None,
    )


def _assertion_from_json(data: dict[str, Any]) -> ValidationAssertion:
    method = str(data.get("method", "scrutiny"))
    human_review_required = bool(data.get("human_review_required", False))
    if method == "human_review":
        method = "scrutiny"
        human_review_required = True
    return ValidationAssertion(
        id=str(data.get("id", "AC-001")),
        statement=str(data.get("statement", "Complete the requested work.")),
        source=str(data.get("source", "run.json")),
        required=bool(data.get("required", True)),
        method=method,  # type: ignore[arg-type]
        status=str(data.get("status", "untested")),  # type: ignore[arg-type]
        evidence=tuple(str(v) for v in data.get("evidence", ())),
        applicable_feature_task_ids=tuple(str(v) for v in data.get("applicable_feature_task_ids", ())),
        human_review_required=human_review_required,
    )


def _handoff_from_json(value: object) -> Handoff | None:
    if not isinstance(value, dict):
        return None
    return Handoff(
        path=Path(str(value["path"])) if value.get("path") else None,
        present=bool(value.get("present", False)),
        valid=bool(value.get("valid", False)),
        data=value.get("data") if isinstance(value.get("data"), dict) else None,
        errors=tuple(str(v) for v in value.get("errors", ())),
    )


def _artifact_from_json(data: dict[str, Any]) -> Artifact:
    return Artifact(
        type=str(data.get("type", "other")),  # type: ignore[arg-type]
        label=str(data.get("label", "artifact")),
        path=Path(str(data["path"])) if data.get("path") else None,
        url=data.get("url") and str(data.get("url")),
        mime_type=data.get("mime_type") and str(data.get("mime_type")),
    )


def _behavior_from_json(data: dict[str, Any]) -> BehaviorResult:
    return BehaviorResult(
        name=str(data.get("name", "behavior")),
        status=str(data.get("status", "not_run")),  # type: ignore[arg-type]
        command=str(data.get("command", "")),
        exit_code=int(data["exit_code"]) if data.get("exit_code") is not None else None,
        timed_out=bool(data.get("timed_out", False)),
        log_path=Path(str(data["log_path"])) if data.get("log_path") else None,
        artifacts=tuple(Path(str(v)) for v in data.get("artifacts", ())),
        missing_artifacts=tuple(str(v) for v in data.get("missing_artifacts", ())),
        notes=str(data.get("notes", "")),
    )
