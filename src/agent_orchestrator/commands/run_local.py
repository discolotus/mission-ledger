"""Command handler for ``agent-orchestrator run-local``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, TextIO

from agent_orchestrator.core.config import (
    ConfigError,
    enforce_security_policy,
    load_orchestrator_config,
    parse_artifact_delivery_target,
    resolve_role,
)
from agent_orchestrator.core.models import BehaviorCheck
from agent_orchestrator.core.run.models import (
    DEFAULT_AGENT_MAX_TURNS,
    MAX_WORKER_RETRY_ATTEMPTS,
    RunConfig,
    RunResult,
)
from agent_orchestrator.core.prompt_bundle import load_prompt_provenance
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file

RunLocalCallable = Callable[[RunConfig], RunResult]


def run_local_command(
    args: Any,
    *,
    runner: RunLocalCallable,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """Build a RunConfig from CLI args, execute one local run, and print JSON output."""

    loaded_config = None
    worker_role = None
    validator_role = None
    repair_role = None
    if args.config:
        try:
            loaded_config = load_orchestrator_config(args.config)
            worker_role = resolve_role(
                loaded_config,
                loaded_config.default_role,
                explicit_agent=args.agent,
            )
            if loaded_config.validation.validator_role:
                validator_role = resolve_role(
                    loaded_config,
                    loaded_config.validation.validator_role,
                )
            if loaded_config.repair.role:
                repair_role = resolve_role(loaded_config, loaded_config.repair.role)
        except ConfigError as exc:
            print(f"config error: {exc}", file=stderr)
            return 2

    repo = args.repo or (loaded_config.repo.local_path if loaded_config else None)
    workspace_root = args.workspace_root or (
        loaded_config.repo.workspace_root if loaded_config else None
    )
    task_file = args.task_file
    agent = args.agent or (worker_role.agent if worker_role else None)
    if repo is None or workspace_root is None or task_file is None or agent is None:
        print(
            "missing required values: --agent, --repo, --workspace-root, and --task-file "
            "are required unless provided by --config",
            file=stderr,
        )
        return 2

    if loaded_config:
        try:
            policy_summary = enforce_security_policy(
                loaded_config,
                {"repo": repo, "workspace_root": workspace_root, "task_file": task_file},
            )
        except ConfigError as exc:
            print(f"config error: {exc}", file=stderr)
            return 2
    else:
        policy_summary = None

    validation = tuple(args.validate) if args.validate else (
        loaded_config.validation.commands if loaded_config else ("git diff --check",)
    )
    behavior_checks = _behavior_checks_from_args(args, loaded_config)
    validator_agent = args.validator_agent or (validator_role.agent if validator_role else None)
    delivery_targets = tuple(loaded_config.artifact_delivery.targets if loaded_config else ())
    delivery_targets += tuple(
        parse_artifact_delivery_target(spec)
        for spec in (args.deliver_artifacts or ())
    )
    repair_enabled = args.repair_on_validator_fail or (
        loaded_config.repair.enabled if loaded_config else False
    )
    if args.agent_retry_attempts is not None:
        if args.agent_retry_attempts < 0:
            print("--agent-retry-attempts must be non-negative", file=stderr)
            return 2
        if args.agent_retry_attempts > MAX_WORKER_RETRY_ATTEMPTS:
            print(f"--agent-retry-attempts must be <= {MAX_WORKER_RETRY_ATTEMPTS}", file=stderr)
            return 2
    worker_retry_attempts = (
        args.agent_retry_attempts
        if args.agent_retry_attempts is not None
        else (loaded_config.repair.worker_retry_attempts if loaded_config else 0)
    )
    max_seconds = args.max_seconds if args.max_seconds is not None else (
        worker_role.timeout_seconds if worker_role and worker_role.timeout_seconds else 900
    )
    agent_max_turns = args.agent_max_turns if args.agent_max_turns is not None else (
        worker_role.max_turns if worker_role and worker_role.max_turns else DEFAULT_AGENT_MAX_TURNS
    )
    validator_max_seconds = (
        args.validator_max_seconds
        if args.validator_max_seconds is not None
        else (
            validator_role.timeout_seconds
            if validator_role and validator_role.timeout_seconds
            else 300
        )
    )
    validator_max_turns = args.validator_max_turns if args.validator_max_turns is not None else (
        validator_role.max_turns if validator_role and validator_role.max_turns else 4
    )
    issue = issue_from_task_file(args.issue_id, task_file, repo=str(repo))
    require_handoff = args.strict_handoff or (
        loaded_config.validation.require_handoff if loaded_config else False
    )
    effective = _effective_summary(
        loaded_config=loaded_config,
        agent=agent,
        validator_agent=validator_agent,
        repo=repo,
        workspace_root=workspace_root,
        task_file=task_file,
        validation=validation,
        behavior_checks=behavior_checks,
        delivery_targets=delivery_targets,
        repair_enabled=repair_enabled,
        worker_retry_attempts=worker_retry_attempts,
        require_handoff=require_handoff,
        max_seconds=max_seconds,
        agent_max_turns=agent_max_turns,
    )
    config = RunConfig(
        issue=issue,
        agent=agent,
        repo=repo.resolve(),
        workspace_root=workspace_root.resolve(),
        task_file=task_file.resolve(),
        max_seconds=max_seconds,
        agent_max_turns=agent_max_turns,
        validation_commands=validation,
        validator_agent=validator_agent,
        validator_max_seconds=validator_max_seconds,
        validator_max_turns=validator_max_turns,
        strict_validator=args.strict_validator or (
            loaded_config.validation.strict if loaded_config else False
        ),
        repair_on_validator_fail=repair_enabled,
        require_handoff=require_handoff,
        behavior_checks=tuple(behavior_checks),
        config_path=loaded_config.path if loaded_config else None,
        effective_config=effective,
        security_policy_summary=policy_summary,
        security_forbidden_paths=loaded_config.security.forbidden_paths if loaded_config else (),
        security_allowed_workspace_roots=(
            loaded_config.security.allowed_workspace_roots if loaded_config else ()
        ),
        agent_command_template=worker_role.command_template if worker_role else None,
        validator_command_template=validator_role.command_template if validator_role else None,
        repair_agent=repair_role.agent if repair_role else None,
        repair_command_template=repair_role.command_template if repair_role else None,
        mission_id=args.mission_id,
        milestone_id=args.milestone_id,
        feature_task_id=args.feature_task_id,
        run_role=args.run_role,
        artifact_delivery_targets=delivery_targets,
        prompt_provenance=(
            load_prompt_provenance(loaded_config.prompt_bundle) if loaded_config else None
        ),
        worker_retry_attempts=worker_retry_attempts,
    )
    result = runner(config)
    if args.runs_db:
        store = RunStore(args.runs_db.resolve())
        try:
            store.record_run(result.run_dir.name, result)
        finally:
            store.close()
    print(json.dumps(result.to_json()), file=stdout)
    return 0 if result.status == "pass" else 1


def _behavior_checks_from_args(args: Any, loaded_config: Any | None) -> list[BehaviorCheck]:
    behavior_checks = []
    if loaded_config:
        for index, check in enumerate(loaded_config.behavior.checks, start=1):
            behavior_checks.append(
                BehaviorCheck(
                    name=str(check.get("name", f"behavior-{index}")),
                    command=str(check["command"]),
                    expected_artifacts=tuple(
                        str(p)
                        for p in check.get(
                            "expected_artifacts",
                            loaded_config.behavior.artifact_paths,
                        )
                    ),
                    timeout_seconds=float(
                        check.get("timeout_seconds", loaded_config.behavior.timeout_seconds)
                    ),
                )
            )
    behavior_checks.extend(
        BehaviorCheck(
            name=f"behavior-{index}",
            command=command,
            expected_artifacts=tuple(args.behavior_artifact or ()),
            timeout_seconds=args.behavior_timeout,
        )
        for index, command in enumerate(
            args.behavior_check or (),
            start=len(behavior_checks) + 1,
        )
    )
    return behavior_checks


def _effective_summary(
    *,
    loaded_config: Any | None,
    agent: str,
    validator_agent: str | None,
    repo: Path,
    workspace_root: Path,
    task_file: Path,
    validation: tuple[str, ...],
    behavior_checks: list[BehaviorCheck],
    delivery_targets: tuple[object, ...],
    repair_enabled: bool,
    worker_retry_attempts: int,
    require_handoff: bool,
    max_seconds: float,
    agent_max_turns: int,
) -> dict[str, object] | None:
    if loaded_config is None:
        return None
    effective = loaded_config.effective_summary()
    effective.update(
        {
            "agent": agent,
            "validator_agent": validator_agent,
            "repo": str(repo.resolve()),
            "workspace_root": str(workspace_root.resolve()),
            "task_file": str(task_file.resolve()),
            "validation_command_count": len(validation),
            "behavior_check_count": len(behavior_checks),
            "artifact_delivery_target_count": len(delivery_targets),
            "repair_enabled": repair_enabled,
            "worker_retry_attempts": worker_retry_attempts,
            "require_handoff": require_handoff,
            "max_seconds": max_seconds,
            "agent_max_turns": agent_max_turns,
        }
    )
    return effective
