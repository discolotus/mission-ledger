"""CLI entrypoint."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from agent_orchestrator.agents.adapters import supported_agent_ids
from agent_orchestrator.commands.mission import (
    _default_mission_runs_db,
    _mission_id_candidates,
    _resolve_mission_id_arg,
    _resolve_optional_config_arg,
    approve_mission_plan_command,
    list_missions_command,
    mission_summary_command,
    operator_report_command,
    plan_mission_command,
    publish_mission_trackers_command,
    run_mission_command,
)
from agent_orchestrator.core.config import (
    ConfigError,
    load_orchestrator_config,
    parse_artifact_delivery_target,
    resolve_role,
)
from agent_orchestrator.core.audit import audit_runs, render_audit_markdown
from agent_orchestrator.core.experiments import parse_variant_specs, run_task_experiment
from agent_orchestrator.core.local_runner import run_local
from agent_orchestrator.core.proof_gates import can_close_done, can_mark_review, can_publish_evidence
from agent_orchestrator.core.mission.runner import run_mission
from agent_orchestrator.core.mission.state import MissionStateError
from agent_orchestrator.core.run.models import DEFAULT_AGENT_MAX_TURNS, RunConfig, RunResult
from agent_orchestrator.core.operator_chat import (
    DEFAULT_OPERATOR_SOURCE,
    build_operator_chat_command,
    build_operator_prompt,
    default_tools_for_backend,
    run_operator_chat,
    shell_quote_command,
)
from agent_orchestrator.core.operator_reply import (
    build_operator_reply_from_config_or_default,
)
from agent_orchestrator.core.prompt_bundle import load_prompt_provenance, render_prompt_provenance
from agent_orchestrator.core.validate_run import validate_existing_run
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.merge.queue import (
    candidate_from_run,
    detect_conflict_sets,
    land_integration_branch,
    prepare_integration_workspace,
)
from agent_orchestrator.issue_sources.github import GitHubClient
from agent_orchestrator.issue_sources.lifecycle import TrackerMutationResult
from agent_orchestrator.issue_sources.linear import LinearClient, LinearLifecycle
from agent_orchestrator.publishers.markdown import evidence_comment
from agent_orchestrator.publishers.artifact_delivery import deliver_artifacts, load_manifest


_VALIDATOR_AGENT_CHOICES = supported_agent_ids()
_WORKER_AGENT_CHOICES = tuple(agent for agent in _VALIDATOR_AGENT_CHOICES if agent != "noop-validator")
_MISSION_CONTROL_PAGES = (
    "overview",
    "milestones",
    "tasks",
    "validation",
    "runs",
    "artifacts",
    "chat",
)


def init_orchestrator_config(*, config_path: Path, force: bool = False, defaults: bool = False) -> Path:
    """Interactively write a starter orchestrator config and validate it."""

    path = config_path.expanduser()
    if path.exists() and not force:
        raise ValueError(f"config already exists: {path}; pass --force to overwrite")

    cwd = Path.cwd()
    config_dir = path.resolve().parent
    default_repo_path = os.path.relpath(cwd, config_dir)
    default_workspace_root = os.path.relpath(cwd / ".agent-orchestrator-workspaces", config_dir)
    project_name = _prompt_text("Project name", cwd.name, defaults=defaults)
    repo_path = _prompt_text("Repository path", default_repo_path, defaults=defaults)
    workspace_root = _prompt_text(
        "Workspace root for isolated agent checkouts",
        default_workspace_root,
        defaults=defaults,
    )
    policy_profile = _prompt_choice(
        "Harness policy profile",
        ("standard", "lean-smoke", "release-strict"),
        default="standard",
        defaults=defaults,
    )
    worker_agent = _prompt_choice(
        "Default worker agent",
        _WORKER_AGENT_CHOICES,
        default="noop" if "noop" in _WORKER_AGENT_CHOICES else _WORKER_AGENT_CHOICES[0],
        defaults=defaults,
    )

    command_template = None
    if worker_agent == "codex":
        command_template = _prompt_text(
            "Codex command template",
            "codex exec --cd {workspace} 'Read and follow this task file exactly: {prompt_file}'",
            defaults=defaults,
        )
    elif worker_agent not in {"noop", "noop-validator"}:
        command_template = _prompt_text(
            f"{worker_agent} command template (blank to use built-in adapter)",
            "",
            defaults=defaults,
        ) or None

    validation_commands = _prompt_validation_commands(defaults=defaults)
    validator_agent = "noop-validator"
    validator_agent = _prompt_choice(
        "Scrutiny validator agent",
        _VALIDATOR_AGENT_CHOICES,
        default="noop-validator" if "noop-validator" in _VALIDATOR_AGENT_CHOICES else _VALIDATOR_AGENT_CHOICES[0],
        defaults=defaults,
    )
    strict_validation = _prompt_bool(
        "Require validator pass for run success",
        default=policy_profile in {"standard", "release-strict"},
        defaults=defaults,
    )

    repair_enabled = _prompt_bool(
        "Enable automatic repair after validator failure",
        default=policy_profile in {"standard", "release-strict"},
        defaults=defaults,
    )
    github_repo = _prompt_text("GitHub repo owner/name for issue import (blank to skip)", "", defaults=defaults)

    doc: dict[str, Any] = {
        "project": {"name": project_name},
        "policy": {"profile": policy_profile},
        "repo": {
            "local_path": repo_path,
            "workspace_root": workspace_root,
        },
        "agents": {
            "default": worker_agent,
            "default_role": "worker.default",
            "max_parallel": 1,
            "max_seconds": 900,
            "max_output_bytes": 200000,
        },
        "roles": {
            "worker.default": {
                "agent": worker_agent,
                "timeout_seconds": 900,
                "max_turns": DEFAULT_AGENT_MAX_TURNS,
                "aliases": ["worker"],
            }
        },
        "validation": {
            "commands": validation_commands,
            "strict": strict_validation,
        },
        "behavior": {
            "checks": [],
            "artifact_paths": [],
            "timeout_seconds": 120,
        },
        "repair": {
            "enabled": repair_enabled,
            "max_attempts": 1 if repair_enabled else 0,
            "worker_retry_attempts": 0,
        },
        "merge_queue": {
            "enabled": True,
            "integration_root": f"{workspace_root.rstrip('/')}/_integration",
        },
        "operator": {
            "reply_backend": "pi",
        },
        "security": {
            "allowed_workspace_roots": [workspace_root],
            "never_read": [".env", "*.pem", "*credential*"],
        },
    }
    if command_template:
        doc["roles"]["worker.default"]["command_template"] = command_template  # type: ignore[index]
    doc["roles"]["validator.scrutiny"] = {  # type: ignore[index]
        "agent": validator_agent,
        "timeout_seconds": 300,
        "max_turns": 4,
        "aliases": ["validator"],
    }
    doc["validation"]["validator_role"] = "validator.scrutiny"  # type: ignore[index]
    if repair_enabled:
        doc["repair"]["role"] = "repair.default"  # type: ignore[index]
        doc["roles"]["repair.default"] = {  # type: ignore[index]
            "agent": worker_agent,
            "timeout_seconds": 900,
            "max_turns": DEFAULT_AGENT_MAX_TURNS,
            "aliases": ["repair"],
        }
        if command_template:
            doc["roles"]["repair.default"]["command_template"] = command_template  # type: ignore[index]
    if github_repo:
        doc["issue_sources"] = {"github": {"repo": github_repo, "labels_required": []}}

    try:
        import yaml  # type: ignore[import-not-found]
    except ModuleNotFoundError as exc:  # pragma: no cover - dependency is declared
        raise ConfigError("init requires PyYAML to write YAML config") from exc

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    load_orchestrator_config(path)
    return path


def _prompt_text(label: str, default: str, *, defaults: bool) -> str:
    if defaults:
        return default
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or default


def _prompt_bool(label: str, *, default: bool, defaults: bool) -> bool:
    if defaults:
        return default
    marker = "Y/n" if default else "y/N"
    while True:
        value = input(f"{label} [{marker}]: ").strip().lower()
        if not value:
            return default
        if value in {"y", "yes"}:
            return True
        if value in {"n", "no"}:
            return False
        print("Please answer yes or no.")


def _prompt_choice(label: str, choices: tuple[str, ...], *, default: str, defaults: bool) -> str:
    if defaults:
        return default
    if default not in choices:
        default = choices[0]
    choice_list = ", ".join(choices)
    while True:
        value = input(f"{label} ({choice_list}) [{default}]: ").strip()
        if not value:
            return default
        if value in choices:
            return value
        print(f"Please choose one of: {choice_list}")


def _prompt_list(label: str, default: tuple[str, ...], *, defaults: bool) -> list[str]:
    if defaults:
        return list(default)
    rendered_default = " ; ".join(default)
    value = input(f"{label} (separate with ';') [{rendered_default}]: ").strip()
    if not value:
        return list(default)
    return [part.strip() for part in value.split(";") if part.strip()]


def _prompt_validation_commands(*, defaults: bool) -> list[str]:
    presets: dict[str, tuple[str, tuple[str, ...]]] = {
        "1": ("Basic diff check", ("git diff --check",)),
        "2": ("Python / uv", ("git diff --check", "uv run pytest -q", "uv run python -m compileall -q src tests")),
        "3": ("Node / npm", ("git diff --check", "npm test")),
        "4": ("No validation commands", ()),
    }
    default_key = "1"
    if defaults:
        return list(presets[default_key][1])
    print("Validation preset:")
    for key, (label, commands) in presets.items():
        rendered = "; ".join(commands) if commands else "none"
        print(f"  {key}. {label}: {rendered}")
    print("  5. Custom commands")
    while True:
        value = input(f"Choose validation preset [1]: ").strip() or default_key
        if value in presets:
            return list(presets[value][1])
        if value == "5":
            return _prompt_list("Custom validation commands", ("git diff --check",), defaults=False)
        print("Please choose 1, 2, 3, 4, or 5.")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Local-first coding-agent orchestrator")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create a starter repository orchestrator config")
    init.add_argument("--config", type=Path, default=Path(".orchestrator/orchestrator.yaml"))
    init.add_argument("--force", action="store_true", default=False, help="overwrite an existing config")
    init.add_argument("--defaults", action="store_true", default=False, help="accept safe local defaults without prompting")

    sub.add_parser("mcp-server", help="run the stdio MCP server for Hermes/native MCP clients")

    run = sub.add_parser("run-local", help="run one local task through one agent")
    run.add_argument("--config", type=Path, default=None)
    run.add_argument("--agent", choices=_WORKER_AGENT_CHOICES, default=None)
    run.add_argument("--issue-id", required=True)
    run.add_argument("--repo", type=Path, default=None)
    run.add_argument("--workspace-root", type=Path, default=None)
    run.add_argument("--task-file", type=Path, default=None)
    run.add_argument("--max-seconds", type=float, default=None)
    run.add_argument("--agent-max-turns", type=int, default=None)
    run.add_argument("--validate", action="append", default=None)
    run.add_argument("--runs-db", type=Path, default=None)
    run.add_argument("--validator-agent", choices=_VALIDATOR_AGENT_CHOICES, default=None)
    run.add_argument("--validator-max-seconds", type=float, default=None)
    run.add_argument("--validator-max-turns", type=int, default=None)
    run.add_argument("--strict-validator", action="store_true", default=False)
    run.add_argument("--repair-on-validator-fail", action="store_true", default=False)
    run.add_argument("--strict-handoff", action="store_true", default=False)
    run.add_argument("--behavior-check", action="append", default=None)
    run.add_argument("--behavior-artifact", action="append", default=None)
    run.add_argument("--behavior-timeout", type=float, default=120)
    run.add_argument("--deliver-artifacts", action="append", default=None)
    run.add_argument("--mission-id", default=None)
    run.add_argument("--milestone-id", default=None)
    run.add_argument("--feature-task-id", default=None)
    run.add_argument("--run-role", choices=["worker", "scrutiny_validator", "behavior_validator", "repair_worker", "merge_queue", "operator"], default=None)
    run.add_argument("--agent-retry-attempts", type=int, default=None, metavar="N", help="max worker retry attempts on max-turn interruption (default: 0)")

    github = sub.add_parser("run-github", help="run one GitHub issue through one agent")
    github.add_argument("--github-repo", required=True, help="owner/repo containing the issue")
    github.add_argument("--issue-number", type=int, required=True)
    github.add_argument("--agent", choices=_WORKER_AGENT_CHOICES, required=True)
    github.add_argument("--repo", type=Path, required=True, help="local source repo to clone")
    github.add_argument("--workspace-root", type=Path, required=True)
    github.add_argument("--max-seconds", type=float, default=900)
    github.add_argument("--agent-max-turns", type=int, default=DEFAULT_AGENT_MAX_TURNS)
    github.add_argument("--validate", action="append", default=None)
    github.add_argument("--runs-db", type=Path, default=None)
    github.add_argument(
        "--publish-evidence-comment",
        action="store_true",
        help="post evidence summary to the GitHub issue after the run",
    )
    github.add_argument(
        "--close-on-pass",
        action="store_true",
        help="close the issue only after a passing run and evidence comment publish",
    )

    linear = sub.add_parser("run-linear", help="run one Linear issue through one agent")
    linear.add_argument("--issue-id", required=True)
    linear.add_argument("--agent", choices=_WORKER_AGENT_CHOICES, required=True)
    linear.add_argument("--repo", type=Path, required=True)
    linear.add_argument("--workspace-root", type=Path, required=True)
    linear.add_argument("--max-seconds", type=float, default=900)
    linear.add_argument("--agent-max-turns", type=int, default=DEFAULT_AGENT_MAX_TURNS)
    linear.add_argument("--validate", action="append", default=None)
    linear.add_argument("--runs-db", type=Path, default=None)
    linear.add_argument("--validator-agent", choices=_VALIDATOR_AGENT_CHOICES, default=None)
    linear.add_argument("--validator-max-seconds", type=float, default=300)
    linear.add_argument("--validator-max-turns", type=int, default=4)
    linear.add_argument("--strict-validator", action="store_true", default=False)
    linear.add_argument("--publish-evidence", action="store_true", default=False)
    linear.add_argument("--move-to-review", action="store_true", default=False)
    linear.add_argument("--close-done", action="store_true", default=False)

    list_runs = sub.add_parser("list-runs", help="list recent orchestrator runs")
    list_runs.add_argument("--runs-db", type=Path, required=True)
    list_runs.add_argument("--limit", type=int, default=20)
    list_runs.add_argument("--status", default=None)
    list_runs.add_argument("--json", action="store_true", default=False)

    show_run = sub.add_parser("show-run", help="show one orchestrator run")
    show_run.add_argument("--run-id", required=True)
    show_run.add_argument("--runs-db", type=Path, required=True)
    show_run.add_argument("--json", action="store_true", default=False)

    validate_run = sub.add_parser("validate-run", help="run an independent validator against an existing run directory")
    validate_run.add_argument("--run-dir", type=Path, required=True)
    validate_run.add_argument("--config", type=Path, default=None)
    validate_run.add_argument("--validator-agent", choices=_VALIDATOR_AGENT_CHOICES, default=None)
    validate_run.add_argument("--validator-max-seconds", type=float, default=None)
    validate_run.add_argument("--validator-max-turns", type=int, default=None)
    validate_run.add_argument("--strict-validator", action="store_true", default=False)
    validate_run.add_argument("--json", action="store_true", default=False)

    show_artifacts = sub.add_parser("show-artifacts", help="summarize behavior artifacts for a run")
    show_artifacts.add_argument("--run-id", default=None)
    show_artifacts.add_argument("--run-dir", type=Path, default=None)
    show_artifacts.add_argument("--runs-db", type=Path, default=None)
    show_artifacts.add_argument("--json", action="store_true", default=False)

    retry_delivery = sub.add_parser("deliver-artifacts", help="retry behavior artifact delivery for a run")
    retry_delivery.add_argument("--run-dir", type=Path, required=True)
    retry_delivery.add_argument("--target", action="append", required=True)
    retry_delivery.add_argument("--json", action="store_true", default=False)

    mission_summary = sub.add_parser("mission-summary", help="summarize mission progress")
    mission_summary.add_argument("--mission-id", required=True)
    mission_summary.add_argument("--mission-root", type=Path, default=Path("_missions"))
    mission_summary.add_argument("--json", action="store_true", default=False)

    mission_control = sub.add_parser("mission-control", help="open the interactive mission operator TUI")
    mission_control.add_argument("--mission-id", default=None)
    mission_control.add_argument("--mission-root", type=Path, default=Path("_missions"))
    mission_control.add_argument("--config", type=Path, default=None, help="orchestrator config path; defaults to auto-detection from cwd")
    mission_control.add_argument("--runs-db", type=Path, default=None)
    mission_control.add_argument("--run-limit", type=int, default=50)
    mission_control.add_argument("--refresh-seconds", type=float, default=2.0)
    mission_control.add_argument(
        "--operator-reply-command",
        default=None,
        help="non-interactive command that receives each chat message on stdin and prints a reply",
    )
    mission_control.add_argument(
        "--snapshot",
        action="store_true",
        default=False,
        help="print one page and exit instead of opening Textual",
    )
    mission_control.add_argument("--page", choices=_MISSION_CONTROL_PAGES, default="overview")

    mission_control_json = sub.add_parser(
        "mission-control-json",
        help="print the desktop Mission Control JSON contract",
    )
    mission_control_json.add_argument("--mission-id", default=None)
    mission_control_json.add_argument("--mission-root", type=Path, default=Path("_missions"))
    mission_control_json.add_argument(
        "--config",
        type=Path,
        default=None,
        help="orchestrator config path; defaults to auto-detection from cwd",
    )
    mission_control_json.add_argument("--runs-db", type=Path, default=None)
    mission_control_json.add_argument("--run-limit", type=int, default=50)
    mission_control_json.add_argument(
        "--include-logs",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="include run log tails in the JSON payload",
    )
    mission_control_json.add_argument(
        "--append-chat",
        default=None,
        help="append a local operator chat message before printing the updated snapshot",
    )
    mission_control_rename = sub.add_parser(
        "mission-control-rename",
        help="rename a mission display title for the desktop app",
    )
    mission_control_rename.add_argument("--mission-id", required=True)
    mission_control_rename.add_argument("--mission-root", type=Path, default=Path("_missions"))
    mission_control_rename.add_argument("--title", required=True)
    mission_control_rename.add_argument(
        "--config",
        type=Path,
        default=None,
        help="orchestrator config path; defaults to auto-detection from cwd",
    )
    mission_control_rename.add_argument("--runs-db", type=Path, default=None)
    mission_control_rename.add_argument("--run-limit", type=int, default=50)
    mission_control_discover = sub.add_parser(
        "mission-control-discover",
        help="discover local Mission Control roots for the desktop app",
    )
    mission_control_discover.add_argument(
        "--scan-root",
        action="append",
        type=Path,
        default=[],
        help="root folder to scan; repeat to scan multiple roots",
    )
    mission_control_discover.add_argument("--max-depth", type=int, default=9)
    mission_control_discover.add_argument("--max-roots", type=int, default=200)

    chat = sub.add_parser("chat", help="open a pre-seeded operator chat for agent-orchestrator")
    chat.add_argument("--backend", choices=["pi", "hermes"], default="pi")
    chat.add_argument("--config", type=Path, default=None)
    chat.add_argument("--repo", type=Path, default=None)
    chat.add_argument("--mission-id", default=None)
    chat.add_argument("--mission-root", type=Path, default=Path("_missions"))
    chat.add_argument("--model", default=None, help="backend model, e.g. openai/gpt-4o or gpt-5.5")
    chat.add_argument("--provider", default=None, help="backend provider, e.g. openai, anthropic, openai-codex")
    chat.add_argument("--profile", default=None, help="Hermes profile to launch; ignored by Pi")
    chat.add_argument("--toolsets", default=None, help="comma-separated backend tools/toolsets; defaults depend on --backend")
    chat.add_argument("--source", default=DEFAULT_OPERATOR_SOURCE)
    chat.add_argument("--query", default=None, help="optional initial user request to append to the operator prompt")
    chat.add_argument("--executable", default=None, help="override backend executable path")
    chat.add_argument("--print-command", action="store_true", default=False, help="print the backend command instead of launching it")

    list_missions = sub.add_parser("list-missions", help="list canonical local missions")
    list_missions.add_argument("--mission-root", type=Path, default=Path("_missions"))
    list_missions.add_argument("--json", action="store_true", default=False)

    conflicts = sub.add_parser("conflicts", help="print changed-file conflicts from a run DB")
    conflicts.add_argument("--runs-db", type=Path, required=True)
    conflicts.add_argument("--json", action="store_true", default=False)

    land_run = sub.add_parser("land-run", help="apply one passed run to an integration branch")
    land_run.add_argument("--run-id", required=True)
    land_run.add_argument("--runs-db", type=Path, required=True)
    land_run.add_argument("--integration-root", type=Path, required=True)
    land_run.add_argument("--base", default="main")
    land_run.add_argument("--integration-branch", default=None)
    land_run.add_argument("--validate", action="append", default=[])
    land_run.add_argument("--reset-integration", action="store_true", default=False)
    land_run.add_argument("--allow-non-passing", action="store_true", default=False)
    land_run.add_argument("--json", action="store_true", default=False)

    land_batch = sub.add_parser("land-batch", help="apply passed runs serially to an integration branch")
    land_batch.add_argument("--runs-db", type=Path, required=True)
    land_batch.add_argument("--integration-root", type=Path, required=True)
    land_batch.add_argument("--base", default="main")
    land_batch.add_argument("--integration-branch", default=None)
    land_batch.add_argument("--validate", action="append", default=[])
    land_batch.add_argument("--limit", type=int, default=5)
    land_batch.add_argument("--reset-integration", action="store_true", default=False)
    land_batch.add_argument("--allow-conflicts", action="store_true", default=False)
    land_batch.add_argument("--json", action="store_true", default=False)

    merge_status = sub.add_parser("merge-status", help="show merge queue candidates and blockers")
    merge_status.add_argument("--runs-db", type=Path, required=True)
    merge_status.add_argument("--json", action="store_true", default=False)

    operator_report = sub.add_parser("operator-report", help="render a read-only operator markdown snapshot")
    operator_report.add_argument("--runs-db", type=Path, required=True)
    operator_report.add_argument("--mission-root", type=Path, default=Path("_missions"))
    operator_report.add_argument("--mission-id", action="append", default=[])
    operator_report.add_argument("--output", type=Path, default=None)

    validate = sub.add_parser("validate-config", help="validate repository orchestrator config")
    validate.add_argument("--config", type=Path, required=True)
    validate.add_argument("--json", action="store_true", default=False)

    experiment = sub.add_parser("harness-experiment", help="compare harness config variants on one local task")
    experiment.add_argument("--variant", action="append", required=True, help="variant as name=/path/to/config")
    experiment.add_argument("--issue-id", required=True)
    experiment.add_argument("--task-file", type=Path, required=True)
    experiment.add_argument("--output-dir", type=Path, required=True)
    experiment.add_argument("--runs-db", type=Path, default=None)
    experiment.add_argument("--json", action="store_true", default=False)

    audit = sub.add_parser("harness-audit", help="report low-signal harness settings across recent runs")
    audit.add_argument("--runs-db", type=Path, required=True)
    audit.add_argument("--limit", type=int, default=50)
    audit.add_argument("--output", type=Path, default=None)
    audit.add_argument("--json", action="store_true", default=False)

    prompt_status = sub.add_parser("prompt-bundle-status", help="show active mission prompt bundle provenance")
    prompt_status.add_argument("--config", type=Path, default=None)
    prompt_status.add_argument("--json", action="store_true", default=False)

    plan = sub.add_parser("plan-mission", help="create a mission plan and validation contract without running workers")
    plan.add_argument("--config", type=Path, default=None)
    source = plan.add_mutually_exclusive_group(required=True)
    source.add_argument("--goal-file", type=Path)
    source.add_argument("--discussion-file", type=Path)
    source.add_argument("--github-issue")
    source.add_argument("--linear-issue")
    plan.add_argument("--mission-id", default=None)
    plan.add_argument("--mission-root", type=Path, default=Path("_missions"))
    plan.add_argument("--mode", choices=["deterministic", "agent"], default="deterministic")
    plan.add_argument("--write", action="store_true", default=False)
    plan.add_argument("--force", action="store_true", default=False)

    approve = sub.add_parser("approve-mission-plan", help="record explicit approval for a mission plan")
    approve.add_argument("--mission-id", required=True)
    approve.add_argument("--mission-root", type=Path, default=Path("_missions"))
    approve.add_argument("--approved-by", required=True)
    approve.add_argument("--notes", default="")
    approve.add_argument("--allow-empty-contract", action="store_true", default=False)

    publish_trackers = sub.add_parser("publish-mission-trackers", help="plan tracker mirror records for an approved mission")
    publish_trackers.add_argument("--mission-id", required=True)
    publish_trackers.add_argument("--mission-root", type=Path, default=Path("_missions"))
    publish_trackers.add_argument("--target", required=True, help="mirror target as github:owner/repo, linear:TEAM, local:path, or noop:name")
    publish_trackers.add_argument("--dry-run", action="store_true", default=True)
    publish_trackers.add_argument("--write-records", dest="dry_run", action="store_false")

    mission_run = sub.add_parser("run-mission", help="advance an approved mission serially")
    mission_run.add_argument("--mission-id", default=None)
    mission_run.add_argument("--mission-root", type=Path, default=Path("_missions"))
    mission_run.add_argument("--config", type=Path, default=None, help="orchestrator config path; defaults to auto-detection from cwd")
    mission_run.add_argument("--runs-db", type=Path, default=None, help="run store for Mission Control; with --tui defaults to <workspace_root>/runs.db")
    mission_run.add_argument(
        "--max-feature-runs",
        type=int,
        default=None,
        help="limit feature/repair runs for this invocation; default runs until completion or a stop condition",
    )
    mission_run.add_argument("--tui", "--TUI", dest="tui", action="store_true", default=False, help="open Mission Control while the mission runs")
    mission_run.add_argument(
        "--paused",
        action="store_true",
        default=False,
        help="with --tui, open Mission Control without starting a mission slice",
    )
    mission_run.add_argument(
        "--operator-reply-command",
        default=None,
        help="with --tui, command that receives each chat message on stdin and prints a reply",
    )
    mode = mission_run.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=False)
    mode.add_argument("--write", dest="dry_run", action="store_false", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "init":
        try:
            config_path = init_orchestrator_config(
                config_path=args.config,
                force=args.force,
                defaults=args.defaults,
            )
            loaded = load_orchestrator_config(config_path)
        except (ConfigError, OSError, ValueError) as exc:
            print(f"init error: {exc}", file=sys.stderr)
            return 2
        print(f"wrote {config_path}")
        if loaded.warnings:
            print("warnings:")
            for warning in loaded.warnings:
                print(f"- {warning}")
        print(f"validate: agent-orchestrator validate-config --config {config_path}")
        return 0
    if args.command == "mcp-server":
        from agent_orchestrator.mcp_server import run_stdio_server

        return run_stdio_server()
    if args.command == "chat":
        if args.toolsets:
            toolsets = tuple(part.strip() for part in args.toolsets.split(",") if part.strip())
        else:
            toolsets = default_tools_for_backend(args.backend)
        if not toolsets:
            print("chat error: --toolsets must include at least one tool/toolset", file=sys.stderr)
            return 2
        prompt = build_operator_prompt(
            config_path=args.config,
            repo_path=args.repo,
            mission_root=args.mission_root,
            mission_id=args.mission_id,
        )
        command = build_operator_chat_command(
            backend=args.backend,
            prompt=prompt,
            model=args.model,
            provider=args.provider,
            profile=args.profile,
            toolsets=toolsets,
            source=args.source,
            query=args.query,
            executable=args.executable,
        )
        if args.print_command:
            print(shell_quote_command(command))
            return 0
        try:
            return run_operator_chat(command)
        except RuntimeError as exc:
            print(f"chat error: {exc}", file=sys.stderr)
            return 2
    if args.command == "plan-mission":
        return plan_mission_command(
            args,
            github_client_cls=GitHubClient,
            linear_client_cls=LinearClient,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
    if args.command == "approve-mission-plan":
        return approve_mission_plan_command(args, stdout=sys.stdout, stderr=sys.stderr)
    if args.command == "publish-mission-trackers":
        return publish_mission_trackers_command(args, stdout=sys.stdout, stderr=sys.stderr)
    if args.command == "run-mission":
        if args.paused and not args.tui:
            print("run-mission error: --paused requires --tui", file=sys.stderr)
            return 2
        return run_mission_command(args, runner=run_mission, stdout=sys.stdout, stderr=sys.stderr)
    if args.command == "list-runs":
        try:
            store = _open_existing_run_store(args.runs_db)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        try:
            runs = store.list_runs(limit=args.limit, status=args.status)
        finally:
            store.close()
        if args.json:
            print(json.dumps({"runs": runs}, indent=2))
        else:
            print(_format_run_list(runs))
        return 0
    if args.command == "show-run":
        try:
            store = _open_existing_run_store(args.runs_db)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        try:
            run_data = store.get_run(args.run_id)
        finally:
            store.close()
        if run_data is None:
            print(f"run not found: {args.run_id}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(run_data, indent=2))
        else:
            print(_format_run_detail(run_data))
        return 0
    if args.command == "validate-run":
        try:
            loaded_config = load_orchestrator_config(args.config) if args.config else None
            validator_role = None
            if loaded_config and loaded_config.validation.validator_role:
                validator_role = resolve_role(loaded_config, loaded_config.validation.validator_role, explicit_agent=args.validator_agent)
            validator_agent = args.validator_agent or (validator_role.agent if validator_role else None)
            if validator_agent is None:
                print("validate-run requires --validator-agent or validation.validator_role in --config", file=sys.stderr)
                return 2
            result, validator_run = validate_existing_run(
                run_dir=args.run_dir,
                validator_agent=validator_agent,
                validator_max_seconds=args.validator_max_seconds or (validator_role.timeout_seconds if validator_role and validator_role.timeout_seconds else 300),
                validator_max_turns=args.validator_max_turns or (validator_role.max_turns if validator_role and validator_role.max_turns else 4),
                strict=args.strict_validator or (loaded_config.validation.strict if loaded_config else False),
                validator_command_template=validator_role.command_template if validator_role else None,
            )
        except (ConfigError, FileNotFoundError, ValueError, OSError) as exc:
            print(f"validate-run error: {exc}", file=sys.stderr)
            return 2
        payload = {"run_id": args.run_dir.name, "status": result.status, "validator_run": validator_run.to_json()}
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"{args.run_dir.name}: {result.status} validator={validator_run.status} repair_required={validator_run.repair_required}")
        return 0 if result.status == "pass" else 1
    if args.command == "show-artifacts":
        try:
            summary = _load_behavior_artifacts(args.run_id, args.run_dir, args.runs_db)
        except (ValueError, FileNotFoundError) as exc:
            print(f"show-artifacts error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(_format_artifact_summary(summary))
        return 0
    if args.command == "deliver-artifacts":
        try:
            manifest_path = _behavior_manifest_path(args.run_dir)
            manifest = load_manifest(manifest_path)
            targets = tuple(parse_artifact_delivery_target(spec) for spec in args.target)
            updated, records, required_failed = deliver_artifacts(manifest, targets, manifest_path=manifest_path)
            summary = {
                "status": "failed" if required_failed else "delivered",
                "run_dir": str(args.run_dir),
                "manifest_path": str(manifest_path),
                "delivery": [record.to_json() for record in records],
                "artifacts": [artifact.to_json() for artifact in updated.artifacts],
            }
        except (ValueError, FileNotFoundError, ConfigError, OSError) as exc:
            print(f"deliver-artifacts error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(_format_delivery_retry_summary(summary))
        return 1 if required_failed else 0
    if args.command == "mission-summary":
        return mission_summary_command(args, stdout=sys.stdout, stderr=sys.stderr)
    if args.command == "mission-control":
        try:
            from agent_orchestrator_tui import mission_control as mission_control_tui

            config_path = _resolve_optional_config_arg(args.config)
            loaded_config = load_orchestrator_config(config_path) if config_path is not None else None
            runs_db = args.runs_db or (
                _default_mission_runs_db(loaded_config) if loaded_config is not None else None
            )
            mission_choices = _mission_id_candidates(args.mission_root)
            if args.snapshot:
                mission_id = _resolve_mission_id_arg(args.mission_root, args.mission_id)
                snapshot = mission_control_tui.load_mission_control_snapshot(
                    mission_root=args.mission_root,
                    mission_id=mission_id,
                    runs_db=runs_db,
                    run_limit=args.run_limit,
                )
                print(mission_control_tui.render_mission_control_snapshot(snapshot, page=args.page, width=120))
            else:
                mission_id = args.mission_id
                if mission_id is None and len(mission_choices) == 1:
                    mission_id = mission_choices[0]
                tui_kwargs = {
                    "mission_root": args.mission_root,
                    "mission_id": mission_id,
                    "mission_choices": mission_choices,
                    "runs_db": runs_db,
                    "run_limit": args.run_limit,
                    "refresh_seconds": args.refresh_seconds,
                }
                operator_reply = build_operator_reply_from_config_or_default(
                    command=args.operator_reply_command,
                    operator_config=(
                        getattr(loaded_config, "operator", None)
                        if loaded_config is not None
                        else None
                    ),
                    mission_root=args.mission_root,
                    mission_id=mission_id,
                    runs_db=runs_db,
                    run_limit=args.run_limit,
                    repo_path=(
                        getattr(getattr(loaded_config, "repo", None), "local_path", None)
                        if loaded_config is not None
                        else None
                    ),
                    config_path=getattr(loaded_config, "path", None) if loaded_config is not None else None,
                )
                tui_kwargs["operator_reply"] = operator_reply
                mission_control_tui.run_mission_control_tui(**tui_kwargs)
        except (ConfigError, MissionStateError, OSError, ValueError) as exc:
            print(f"mission-control error: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.command == "mission-control-json":
        try:
            from agent_orchestrator_desktop import (
                append_mission_control_chat_json,
                load_mission_control_json,
            )

            config_path = _resolve_optional_config_arg(args.config)
            loaded_config = load_orchestrator_config(config_path) if config_path is not None else None
            runs_db = args.runs_db or (
                _default_mission_runs_db(loaded_config) if loaded_config is not None else None
            )
            mission_id = _resolve_mission_id_arg(args.mission_root, args.mission_id)
            if args.append_chat is None:
                payload = load_mission_control_json(
                    mission_root=args.mission_root,
                    mission_id=mission_id,
                    runs_db=runs_db,
                    run_limit=args.run_limit,
                    include_logs=args.include_logs,
                )
            else:
                message = args.append_chat.strip()
                if not message:
                    raise ValueError("--append-chat cannot be empty")
                payload = append_mission_control_chat_json(
                    mission_root=args.mission_root,
                    mission_id=mission_id,
                    message=message,
                    runs_db=runs_db,
                    run_limit=args.run_limit,
                )
            print(json.dumps(payload, indent=2))
        except (ConfigError, MissionStateError, OSError, ValueError) as exc:
            print(f"mission-control-json error: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.command == "mission-control-rename":
        try:
            from agent_orchestrator_desktop import rename_mission_title_json

            config_path = _resolve_optional_config_arg(args.config)
            loaded_config = load_orchestrator_config(config_path) if config_path is not None else None
            runs_db = args.runs_db or (
                _default_mission_runs_db(loaded_config) if loaded_config is not None else None
            )
            payload = rename_mission_title_json(
                mission_root=args.mission_root,
                mission_id=args.mission_id,
                title=args.title,
                runs_db=runs_db,
                run_limit=args.run_limit,
            )
            print(json.dumps(payload, indent=2))
        except (ConfigError, MissionStateError, OSError, ValueError) as exc:
            print(f"mission-control-rename error: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.command == "mission-control-discover":
        try:
            from agent_orchestrator_desktop import discover_mission_roots

            payload = discover_mission_roots(
                args.scan_root or None,
                max_depth=args.max_depth,
                max_roots=args.max_roots,
            )
            print(json.dumps(payload, indent=2))
        except (OSError, ValueError) as exc:
            print(f"mission-control-discover error: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.command == "list-missions":
        return list_missions_command(args, stdout=sys.stdout, stderr=sys.stderr)
    if args.command == "operator-report":
        return operator_report_command(args, stdout=sys.stdout, stderr=sys.stderr)
    if args.command == "validate-config":
        try:
            loaded = load_orchestrator_config(args.config)
        except ConfigError as exc:
            print(f"config error: {exc}", file=sys.stderr)
            return 2
        summary = loaded.effective_summary()
        summary["config_path"] = str(loaded.path)
        summary["warnings"] = list(loaded.warnings)
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(f"config: {loaded.path}")
            print(f"repo: {summary['repo']}")
            print(f"roles: {', '.join(summary['roles'])}")
            print(f"validation_commands: {summary['validation_command_count']}")
            print(f"behavior_checks: {summary['behavior_check_count']}")
            print(f"warnings: {', '.join(loaded.warnings) if loaded.warnings else 'none'}")
        return 0
    if args.command == "harness-experiment":
        try:
            variants = parse_variant_specs(tuple(args.variant or ()))
            result = run_task_experiment(
                variants=variants,
                issue_id=args.issue_id,
                task_file=args.task_file,
                output_dir=args.output_dir,
                runs_db=args.runs_db,
            )
        except (ConfigError, OSError, ValueError) as exc:
            print(f"harness-experiment error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result.to_json(), indent=2))
        else:
            print(args.output_dir / "harness-experiment.md")
        return 0 if all(variant.status == "pass" for variant in result.variants) else 1
    if args.command == "harness-audit":
        try:
            store = _open_existing_run_store(args.runs_db)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        try:
            runs = store.list_runs(limit=args.limit)
        finally:
            store.close()
        report = audit_runs(runs)
        if args.json:
            payload = report.to_json()
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            print(json.dumps(payload, indent=2))
        else:
            markdown = render_audit_markdown(report)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(markdown, encoding="utf-8")
                print(str(args.output))
            else:
                print(markdown)
        return 0
    if args.command == "prompt-bundle-status":
        try:
            loaded = load_orchestrator_config(args.config) if args.config else None
            provenance = load_prompt_provenance(loaded.prompt_bundle if loaded else None)
        except (ConfigError, ValueError, OSError) as exc:
            print(f"prompt-bundle-status error: {exc}", file=sys.stderr)
            return 2
        if provenance is None:
            print(json.dumps({"status": "not_configured"}) if args.json else "prompt bundle: not configured")
        elif args.json:
            print(json.dumps(provenance, indent=2, sort_keys=True))
        else:
            print(render_prompt_provenance(provenance, include_checksums=True).strip())
        return 0
    if args.command == "run-local":
        from agent_orchestrator.commands.run_local import run_local_command

        return run_local_command(args, runner=run_local, stdout=sys.stdout, stderr=sys.stderr)
    if args.command == "run-github":
        client = GitHubClient(args.github_repo)
        issue = client.get_issue(args.issue_number)
        validation = tuple(args.validate) if args.validate else ("git diff --check",)
        config = RunConfig(
            issue=issue,
            agent=args.agent,
            repo=args.repo.resolve(),
            workspace_root=args.workspace_root.resolve(),
            task_file=None,
            max_seconds=args.max_seconds,
            agent_max_turns=args.agent_max_turns,
            validation_commands=validation,
        )
        result = run_local(config)
        if args.runs_db:
            store = RunStore(args.runs_db.resolve())
            try:
                store.record_run(result.run_dir.name, result)
            finally:
                store.close()
        published = False
        if args.publish_evidence_comment:
            client.comment(args.issue_number, evidence_comment(result))
            published = True
        if args.close_on_pass:
            if result.status != "pass":
                raise SystemExit("refusing to close: run did not pass")
            if not published:
                raise SystemExit("refusing to close: evidence comment was not published")
            client.close(args.issue_number, comment="Closing after PASS evidence comment was posted.")
        print(json.dumps(result.to_json()))
        return 0 if result.status == "pass" else 1
    if args.command == "run-linear":
        lifecycle = LinearLifecycle(LinearClient.from_env())
        issue = lifecycle.fetch(args.issue_id)
        validation = tuple(args.validate) if args.validate else ("git diff --check",)
        config = RunConfig(
            issue=issue,
            agent=args.agent,
            repo=args.repo.resolve(),
            workspace_root=args.workspace_root.resolve(),
            task_file=None,
            max_seconds=args.max_seconds,
            agent_max_turns=args.agent_max_turns,
            validation_commands=validation,
            validator_agent=args.validator_agent,
            validator_max_seconds=args.validator_max_seconds,
            validator_max_turns=args.validator_max_turns,
            strict_validator=args.strict_validator,
        )
        result = run_local(config)
        mutations: list[TrackerMutationResult] = []
        if args.publish_evidence:
            gate = can_publish_evidence(result)
            if gate.allowed:
                mutations.append(lifecycle.publish_evidence(args.issue_id, evidence_comment(result), run_result=result))
            else:
                mutations.append(TrackerMutationResult(status="blocked_by_policy", action="publish_evidence", message=gate.message, errors=gate.reasons))
        if args.move_to_review:
            gate = can_mark_review(result)
            if gate.allowed:
                mutations.append(lifecycle.move_to_review(args.issue_id, run_result=result))
            else:
                mutations.append(TrackerMutationResult(status="blocked_by_policy", action="move_to_review", message=gate.message, errors=gate.reasons))
        if args.close_done:
            gate = can_close_done(result)
            evidence_ok = any(m.action == "publish_evidence" and m.status == "success" for m in mutations)
            if gate.allowed and evidence_ok:
                mutations.append(lifecycle.close_done(args.issue_id, run_result=result))
            else:
                reasons = gate.reasons or (("evidence publication did not succeed",) if not evidence_ok else ())
                mutations.append(TrackerMutationResult(status="blocked_by_policy", action="close_done", message="; ".join(reasons), errors=reasons))
        if mutations:
            result = RunResult(**{**result.__dict__, "tracker_mutations": tuple(mutations)})
        if args.runs_db:
            store = RunStore(args.runs_db.resolve())
            try:
                store.record_run(result.run_dir.name, result)
            finally:
                store.close()
        print(json.dumps(result.to_json()))
        return 0 if result.status == "pass" else 1
    if args.command == "land-run":
        try:
            store = _open_existing_run_store(args.runs_db)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        try:
            run_data = store.get_run(args.run_id)
        finally:
            store.close()
        if run_data is None:
            print(f"run not found: {args.run_id}", file=sys.stderr)
            return 2
        candidate = candidate_from_run(run_data)
        if candidate.status != "pass" and not args.allow_non_passing:
            print(f"refusing non-passing run: {candidate.status}", file=sys.stderr)
            return 2
        if not candidate.patch_path.exists():
            print(f"missing run patch: {candidate.patch_path}", file=sys.stderr)
            return 2
        try:
            branch = args.integration_branch or f"ao/integration/{args.run_id}"
            workspace = prepare_integration_workspace(
                repo=Path(str(run_data["workspace"])),
                integration_root=args.integration_root,
                base_ref=args.base,
                integration_branch=branch,
                reset_integration=args.reset_integration,
            )
            attempts = land_integration_branch(
                repo=workspace,
                base_branch=args.base,
                integration_branch=branch,
                candidates=(candidate,),
                validation_commands=tuple(args.validate or ("git diff --check",)),
                reset_integration=args.reset_integration,
                allow_non_passing=args.allow_non_passing,
            )
        except (OSError, ValueError) as exc:
            print(f"land-run error: {exc}", file=sys.stderr)
            return 2
        attempt = attempts[0]
        payload = {"attempt": attempt.to_json(), "attempt_path": str(attempt.merge_dir / "attempt.json") if attempt.merge_dir else None}
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"{attempt.run_id}: {attempt.status} validation={attempt.validation_status} attempt={payload['attempt_path']}")
            if attempt.conflict_packet_path:
                print(f"repair_packet={attempt.conflict_packet_path}")
        return 0 if attempt.status == "landed" else 1
    if args.command == "land-batch":
        try:
            store = _open_existing_run_store(args.runs_db)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        try:
            runs = store.list_runs(limit=500, status="pass")
            conflict_sets = detect_conflict_sets(store.changed_file_index())
        finally:
            store.close()
        landed_ids = _landed_run_ids(runs)
        blocked_by_conflict = {run_id for ids in conflict_sets.values() for run_id in ids}
        selected = []
        for run in sorted(runs, key=lambda item: (str(item.get("created_at", "")), str(item.get("run_id", "")))):
            run_id = str(run["run_id"])
            if run_id in landed_ids:
                continue
            if blocked_by_conflict and run_id in blocked_by_conflict and not args.allow_conflicts:
                continue
            selected.append(run)
            if len(selected) >= max(1, args.limit):
                break
        if not selected:
            payload = {"status": "no_candidates", "attempts": [], "skipped_conflict_run_ids": sorted(blocked_by_conflict)}
            print(json.dumps(payload, indent=2) if args.json else "No eligible passed candidates to land.")
            return 0
        try:
            candidates = tuple(candidate_from_run(run) for run in selected)
            branch = args.integration_branch or "ao/integration/batch"
            workspace = prepare_integration_workspace(
                repo=Path(str(selected[0]["workspace"])),
                integration_root=args.integration_root,
                base_ref=args.base,
                integration_branch=branch,
                reset_integration=args.reset_integration,
            )
            attempts = land_integration_branch(
                repo=workspace,
                base_branch=args.base,
                integration_branch=branch,
                candidates=candidates,
                validation_commands=tuple(args.validate or ("git diff --check",)),
                reset_integration=args.reset_integration,
            )
            _write_merge_queue_index(args.integration_root, attempts)
        except (OSError, ValueError) as exc:
            print(f"land-batch error: {exc}", file=sys.stderr)
            return 2
        payload = {"status": "landed" if all(a.status == "landed" for a in attempts) else "partial", "attempts": [a.to_json() for a in attempts]}
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            for attempt in attempts:
                print(f"{attempt.run_id}: {attempt.status} validation={attempt.validation_status} attempt={attempt.merge_dir / 'attempt.json' if attempt.merge_dir else '-'}")
        return 0 if all(a.status == "landed" for a in attempts) else 1
    if args.command == "merge-status":
        try:
            store = _open_existing_run_store(args.runs_db)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        try:
            runs = store.list_runs(limit=100)
            conflict_sets = detect_conflict_sets(store.changed_file_index())
        finally:
            store.close()
        candidates = [run for run in runs if run["status"] == "pass"]
        attempts = []
        for run in runs:
            attempt_path = Path(str(run["run_dir"])) / "merge" / "attempt.json"
            if attempt_path.exists():
                attempts.append(json.loads(attempt_path.read_text(encoding="utf-8")))
        conflicts = [attempt for attempt in attempts if attempt.get("status") == "conflicted"]
        validation_failures = [attempt for attempt in attempts if attempt.get("status") == "validation_failed"]
        integrated = [attempt for attempt in attempts if attempt.get("status") == "landed"]
        payload = {
            "candidates": candidates,
            "integrated": integrated,
            "conflicts": conflicts,
            "validation_failures": validation_failures,
            "changed_file_conflicts": conflict_sets,
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            if candidates:
                print("Passed candidates:")
                for run in candidates:
                    print(f"- {run['run_id']} ({run['issue_id']}): land-run --run-id {run['run_id']} --runs-db {args.runs_db} --integration-root <path> --base main")
            else:
                print("No passed candidates.")
            if integrated:
                print("Integrated candidates:")
                for attempt in integrated:
                    print(f"- {attempt['run_id']}: {attempt.get('integration_branch', '')}")
            if conflicts:
                print("Merge conflicts:")
                for attempt in conflicts:
                    print(f"- {attempt['run_id']}: repair with {attempt.get('repair_task_path')}")
            if validation_failures:
                print("Validation failures:")
                for attempt in validation_failures:
                    print(f"- {attempt['run_id']}: rerun after fixing validation output in {attempt.get('merge_dir')}")
            if conflict_sets:
                print("Changed-file conflict groups:")
                for path, run_ids in sorted(conflict_sets.items()):
                    print(f"- {path}: {', '.join(run_ids)}")
            else:
                print("No changed-file conflicts detected.")
        return 0
    if args.command == "conflicts":
        try:
            store = _open_existing_run_store(args.runs_db)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        try:
            conflicts = detect_conflict_sets(store.changed_file_index())
        finally:
            store.close()
        if args.json:
            details = {
                path: {"run_ids": run_ids, "merge_attempt": None, "repair_packet": None}
                for path, run_ids in conflicts.items()
            }
            print(json.dumps({"conflicts": conflicts, "details": details}, indent=2))
        else:
            if conflicts:
                for path, run_ids in sorted(conflicts.items()):
                    print(f"{path}: {', '.join(run_ids)} (merge_attempt=not_recorded repair_packet=not_recorded)")
            else:
                print("No changed-file conflicts detected.")
        return 0
    raise AssertionError(f"unhandled command: {args.command}")


def _open_existing_run_store(path: Path) -> RunStore:
    resolved = path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"runs DB does not exist: {resolved}")
    return RunStore(resolved)


def _format_run_list(runs: list[dict[str, object]]) -> str:
    if not runs:
        return "No runs recorded."
    lines = ["RUN ID  STATUS  ISSUE  VALIDATION  BEHAVIOR  CHANGED  EVIDENCE  RUN DIR"]
    for run in runs:
        lines.append(
            f"{run['run_id']}  {run['status']}  {run['issue_id']}  "
            f"{run.get('validator_status', 'not_run')}  {run.get('behavior_status', 'not_available')}  "
            f"{run.get('changed_file_count', 0)}  {run.get('evidence_path', '')}  {run.get('run_dir', '')}"
        )
    return "\n".join(lines)


def _format_run_detail(run: dict[str, object]) -> str:
    lines = [
        f"Run: {run['run_id']}",
        f"Status: {run['status']}",
        f"Issue: {run['issue_id']} — {run.get('issue_title', '')}",
        f"Agent: {run['agent']} role={run.get('run_role') or '-'}",
        f"Mission: {run.get('mission_id') or '-'} milestone={run.get('milestone_id') or '-'} feature={run.get('feature_task_id') or '-'}",
        f"Validation: {run.get('validator_status', 'not_run')} {run.get('validation', {})}",
        f"Behavior: {run.get('behavior_status', 'not_available')}",
        f"Changed files: {run.get('changed_file_count', 0)}",
        f"Evidence: {run.get('evidence_path', '')}",
        f"Run dir: {run['run_dir']}",
    ]
    artifacts = run.get("artifacts")
    if isinstance(artifacts, list) and artifacts:
        lines.append("artifacts:")
        for artifact in artifacts:
            if isinstance(artifact, dict):
                label = artifact.get("label") or artifact.get("type")
                target = artifact.get("url") or artifact.get("path") or ""
                lines.append(f"- {label}: {target}")
    return "\n".join(lines)


def _load_behavior_artifacts(run_id: str | None, run_dir: Path | None, runs_db: Path | None) -> dict[str, object]:
    if run_dir is None:
        if not run_id or runs_db is None:
            raise ValueError("provide --run-dir or both --run-id and --runs-db")
        store = _open_existing_run_store(runs_db)
        try:
            run = store.get_run(run_id)
        finally:
            store.close()
        if run is None:
            raise ValueError(f"run not found: {run_id}")
        run_dir_value = run.get("run_dir")
        if not isinstance(run_dir_value, str):
            raise ValueError(f"run has no run_dir: {run_id}")
        run_dir = Path(run_dir_value)
    manifest_path = _behavior_manifest_path(run_dir)
    if not manifest_path.exists():
        return {"status": "not_available", "run_dir": str(run_dir), "manifest_path": str(manifest_path), "artifacts": []}
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifacts = data.get("artifacts", [])
    if not isinstance(artifacts, list):
        artifacts = []
    return {
        "status": "available",
        "run_id": data.get("run_id") or run_id,
        "run_dir": str(run_dir),
        "manifest_path": str(manifest_path),
        "artifacts": artifacts,
    }


def _behavior_manifest_path(run_dir: Path) -> Path:
    manifest_path = run_dir / "behavior" / "behavior-artifacts.json"
    if manifest_path.exists():
        return manifest_path
    legacy_path = run_dir / "behavior-artifacts.json"
    return legacy_path if legacy_path.exists() else manifest_path


def _format_artifact_summary(summary: dict[str, object]) -> str:
    if summary.get("status") != "available":
        return f"behavior artifacts not available: {summary.get('manifest_path')}"
    lines = [f"behavior artifacts: {summary.get('manifest_path')}"]
    artifacts = summary.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        lines.append("No behavior artifacts recorded.")
        return "\n".join(lines)
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            continue
        delivery = artifact.get("delivery")
        delivery_status = "none"
        if isinstance(delivery, list) and delivery:
            statuses = []
            for item in delivery:
                if isinstance(item, dict):
                    statuses.append(f"{item.get('target')}:{item.get('status')}")
            delivery_status = ",".join(statuses) if statuses else "none"
        checksum = str(artifact.get("sha256") or "")[:12]
        lines.append(
            f"- {artifact.get('kind', 'other')} {artifact.get('label') or artifact.get('artifact_id')} "
            f"path={artifact.get('canonical_path') or '-'} "
            f"size={artifact.get('size_bytes', 'unknown')} sha256={checksum or 'unknown'} "
            f"capture={artifact.get('capture_status', 'unknown')} delivery={delivery_status}"
        )
    return "\n".join(lines)


def _format_delivery_retry_summary(summary: dict[str, object]) -> str:
    lines = [f"artifact delivery retry: {summary.get('status')} {summary.get('manifest_path')}"]
    delivery = summary.get("delivery")
    if isinstance(delivery, list):
        for record in delivery:
            if isinstance(record, dict):
                detail = record.get("url") or record.get("error") or ""
                lines.append(f"- {record.get('target')}: {record.get('status')} {detail}")
    return "\n".join(lines)


def _landed_run_ids(runs: list[dict[str, object]]) -> set[str]:
    landed: set[str] = set()
    for run in runs:
        attempt_path = Path(str(run["run_dir"])) / "merge" / "attempt.json"
        if not attempt_path.exists():
            continue
        try:
            attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if attempt.get("status") == "landed":
            landed.add(str(run["run_id"]))
    return landed


def _write_merge_queue_index(integration_root: Path, attempts: tuple[object, ...]) -> Path:
    path = integration_root / "merge-queue-index.json"
    existing: list[object] = []
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            existing = list(raw.get("attempts", [])) if isinstance(raw, dict) else []
        except (OSError, json.JSONDecodeError):
            existing = []
    payload = {
        "schema_version": "1",
        "attempts": [*existing, *(attempt.to_json() for attempt in attempts)],
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
