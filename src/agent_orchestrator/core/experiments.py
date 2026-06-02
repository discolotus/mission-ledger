"""Harness variant experiment execution and summaries."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from agent_orchestrator.core.config import (
    OrchestratorConfig,
    enforce_security_policy,
    load_orchestrator_config,
    resolve_role,
)
from agent_orchestrator.core.local_runner import run_local
from agent_orchestrator.core.models import BehaviorCheck
from agent_orchestrator.core.prompt_bundle import load_prompt_provenance
from agent_orchestrator.core.run.models import DEFAULT_AGENT_MAX_TURNS, RunConfig, RunResult
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file


@dataclass(frozen=True)
class HarnessVariant:
    name: str
    config_path: Path


@dataclass(frozen=True)
class HarnessVariantResult:
    name: str
    config_path: Path
    policy_profile: str
    run_id: str
    run_dir: Path
    status: str
    runtime_seconds: float
    worker_retry_count: int
    repair_attempt: int
    changed_file_count: int
    validator_status: str
    behavior_status: str
    evidence_complete: bool
    prompt_bundle_checksum: str | None
    role_mapping: dict[str, object]
    validation_settings: dict[str, object]
    behavior_settings: dict[str, object]
    repair_settings: dict[str, object]

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "config_path": str(self.config_path),
            "policy_profile": self.policy_profile,
            "run_id": self.run_id,
            "run_dir": str(self.run_dir),
            "status": self.status,
            "runtime_seconds": self.runtime_seconds,
            "worker_retry_count": self.worker_retry_count,
            "repair_attempt": self.repair_attempt,
            "changed_file_count": self.changed_file_count,
            "validator_status": self.validator_status,
            "behavior_status": self.behavior_status,
            "evidence_complete": self.evidence_complete,
            "prompt_bundle_checksum": self.prompt_bundle_checksum,
            "role_mapping": self.role_mapping,
            "validation_settings": self.validation_settings,
            "behavior_settings": self.behavior_settings,
            "repair_settings": self.repair_settings,
        }


@dataclass(frozen=True)
class HarnessExperimentResult:
    experiment_id: str
    issue_id: str
    task_file: Path
    output_dir: Path
    variants: tuple[HarnessVariantResult, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "experiment_id": self.experiment_id,
            "issue_id": self.issue_id,
            "task_file": str(self.task_file),
            "output_dir": str(self.output_dir),
            "variants": [variant.to_json() for variant in self.variants],
        }


def parse_variant_specs(specs: tuple[str, ...]) -> tuple[HarnessVariant, ...]:
    variants: list[HarnessVariant] = []
    for spec in specs:
        if "=" not in spec:
            raise ValueError("--variant must use name=/path/to/config")
        name, path_text = spec.split("=", 1)
        name = name.strip()
        if not name:
            raise ValueError("--variant name cannot be empty")
        variants.append(HarnessVariant(name=name, config_path=Path(path_text).expanduser().resolve()))
    if len(variants) < 2:
        raise ValueError("harness-experiment requires at least two --variant values")
    return tuple(variants)


def run_task_experiment(
    *,
    variants: tuple[HarnessVariant, ...],
    issue_id: str,
    task_file: Path,
    output_dir: Path,
    runs_db: Path | None = None,
) -> HarnessExperimentResult:
    """Run the same local task through each named config variant."""

    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[HarnessVariantResult] = []
    for variant in variants:
        config = load_orchestrator_config(variant.config_path)
        run_config = _build_local_run_config(config, issue_id=issue_id, task_file=task_file)
        start = time.monotonic()
        result = run_local(run_config)
        runtime = time.monotonic() - start
        if runs_db:
            store = RunStore(runs_db)
            try:
                store.record_run(result.run_dir.name, result)
            finally:
                store.close()
        results.append(_variant_result(variant.name, config, result, runtime))
    experiment = HarnessExperimentResult(
        experiment_id=output_dir.name,
        issue_id=issue_id,
        task_file=task_file.resolve(),
        output_dir=output_dir.resolve(),
        variants=tuple(results),
    )
    (output_dir / "harness-experiment.json").write_text(
        json.dumps(experiment.to_json(), indent=2),
        encoding="utf-8",
    )
    (output_dir / "harness-experiment.md").write_text(
        render_experiment_markdown(experiment),
        encoding="utf-8",
    )
    return experiment


def render_experiment_markdown(experiment: HarnessExperimentResult) -> str:
    lines = [
        "# Harness Experiment",
        "",
        f"Experiment: `{experiment.experiment_id}`",
        f"Issue: `{experiment.issue_id}`",
        f"Task: `{experiment.task_file}`",
        "",
        "| Variant | Profile | Status | Runtime | Retries | Repairs | Changed | Validator | Behavior | Evidence | Run |",
        "|---------|---------|--------|---------|---------|---------|---------|-----------|----------|----------|-----|",
    ]
    for variant in experiment.variants:
        evidence = "yes" if variant.evidence_complete else "no"
        lines.append(
            f"| `{variant.name}` | `{variant.policy_profile}` | `{variant.status}` | "
            f"{variant.runtime_seconds:.2f}s | {variant.worker_retry_count} | {variant.repair_attempt} | "
            f"{variant.changed_file_count} | `{variant.validator_status}` | `{variant.behavior_status}` | "
            f"{evidence} | `{variant.run_id}` |"
        )
    lines.extend(["", "## Run Directories", ""])
    for variant in experiment.variants:
        lines.append(f"- `{variant.name}`: `{variant.run_dir}`")
    return "\n".join(lines) + "\n"


def _build_local_run_config(config: OrchestratorConfig, *, issue_id: str, task_file: Path) -> RunConfig:
    worker_role = resolve_role(config, config.default_role)
    validator_role = resolve_role(config, config.validation.validator_role) if config.validation.validator_role else None
    repair_role = resolve_role(config, config.repair.role) if config.repair.role else None
    repo = config.repo.local_path
    workspace_root = config.repo.workspace_root
    if repo is None or workspace_root is None:
        raise ValueError("harness-experiment requires repo.local_path and repo.workspace_root in each config")
    policy_summary = enforce_security_policy(config, {"repo": repo, "workspace_root": workspace_root, "task_file": task_file})
    issue = issue_from_task_file(issue_id, task_file, repo=str(repo))
    behavior_checks = tuple(
        BehaviorCheck(
            name=str(check.get("name", f"behavior-{index}")),
            command=str(check["command"]),
            expected_artifacts=tuple(str(p) for p in check.get("expected_artifacts", config.behavior.artifact_paths)),
            timeout_seconds=float(check.get("timeout_seconds", config.behavior.timeout_seconds)),
        )
        for index, check in enumerate(config.behavior.checks, start=1)
    )
    effective = config.effective_summary()
    effective.update(
        {
            "agent": worker_role.agent,
            "validator_agent": validator_role.agent if validator_role else None,
            "repo": str(repo.resolve()),
            "workspace_root": str(workspace_root.resolve()),
            "task_file": str(task_file.resolve()),
            "validation_command_count": len(config.validation.commands),
            "behavior_check_count": len(behavior_checks),
            "artifact_delivery_target_count": len(config.artifact_delivery.targets),
            "repair_enabled": config.repair.enabled,
            "worker_retry_attempts": config.repair.worker_retry_attempts,
            "require_handoff": config.validation.require_handoff,
            "max_seconds": worker_role.timeout_seconds or 900,
            "agent_max_turns": worker_role.max_turns or DEFAULT_AGENT_MAX_TURNS,
        }
    )
    return RunConfig(
        issue=issue,
        agent=worker_role.agent,
        repo=repo.resolve(),
        workspace_root=workspace_root.resolve(),
        task_file=task_file.resolve(),
        max_seconds=worker_role.timeout_seconds or 900,
        agent_max_turns=worker_role.max_turns or DEFAULT_AGENT_MAX_TURNS,
        validation_commands=config.validation.commands,
        validator_agent=validator_role.agent if validator_role else None,
        validator_max_seconds=validator_role.timeout_seconds if validator_role and validator_role.timeout_seconds else 300,
        validator_max_turns=validator_role.max_turns if validator_role and validator_role.max_turns else 4,
        strict_validator=config.validation.strict,
        repair_on_validator_fail=config.repair.enabled,
        require_handoff=config.validation.require_handoff,
        behavior_checks=behavior_checks,
        config_path=config.path,
        effective_config=effective,
        security_policy_summary=policy_summary,
        security_forbidden_paths=config.security.forbidden_paths,
        security_allowed_workspace_roots=config.security.allowed_workspace_roots,
        agent_command_template=worker_role.command_template,
        validator_command_template=validator_role.command_template if validator_role else None,
        repair_agent=repair_role.agent if repair_role else None,
        repair_command_template=repair_role.command_template if repair_role else None,
        artifact_delivery_targets=config.artifact_delivery.targets,
        prompt_provenance=load_prompt_provenance(config.prompt_bundle),
        worker_retry_attempts=config.repair.worker_retry_attempts,
    )


def _variant_result(name: str, config: OrchestratorConfig, result: RunResult, runtime: float) -> HarnessVariantResult:
    prompt_checksum = None
    if result.prompt_provenance:
        prompt_checksum = str(result.prompt_provenance.get("bundle_checksum") or result.prompt_provenance.get("checksum") or "")
    return HarnessVariantResult(
        name=name,
        config_path=config.path or Path(""),
        policy_profile=config.policy_profile,
        run_id=result.run_dir.name,
        run_dir=result.run_dir,
        status=result.status,
        runtime_seconds=round(runtime, 3),
        worker_retry_count=result.worker_retry_count,
        repair_attempt=result.repair_attempt,
        changed_file_count=len(result.changed_files),
        validator_status=result.validator_run.status if result.validator_run else "not_run",
        behavior_status=_behavior_status(result),
        evidence_complete=(result.run_dir / "evidence.md").exists() and (result.run_dir / "run.json").exists(),
        prompt_bundle_checksum=prompt_checksum or None,
        role_mapping={
            "default_role": config.default_role,
            "roles": {name: role.to_json() for name, role in config.roles.items()},
        },
        validation_settings=config.validation.to_json(),
        behavior_settings=config.behavior.to_json(),
        repair_settings=config.repair.to_json(),
    )


def _behavior_status(result: RunResult) -> str:
    if not result.behavior_results:
        return "not_run"
    if any(item.status in {"failed", "timeout"} for item in result.behavior_results):
        return "failed"
    return "pass"
