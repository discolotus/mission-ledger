"""Repository orchestration config loading and role resolution."""

from __future__ import annotations

import json
import os
import re
import shlex
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_orchestrator.core.models import (
    ArtifactDeliveryTarget,
    ArtifactDeliveryTargetType,
    ArtifactMediaType,
)
from agent_orchestrator.core.prompt_bundle import DEFAULT_LINE_BUDGET_TARGET, PromptBundleConfig, PromptBundleError
from agent_orchestrator.core.run.models import DEFAULT_AGENT_MAX_TURNS, MAX_WORKER_RETRY_ATTEMPTS


class ConfigError(ValueError):
    """Raised when repository config is invalid."""


_SECRET_NAME_RE = re.compile(r"(token|api[_-]?key|password|secret|credential)", re.IGNORECASE)
_ENV_REF_RE = re.compile(r"^(env:[A-Za-z_][A-Za-z0-9_]*|\$\{[A-Za-z_][A-Za-z0-9_]*\})$")
_ALLOWED_TOP_LEVEL = {
    "project",
    "repo",
    "agents",
    "roles",
    "policy",
    "validation",
    "behavior",
    "repair",
    "security",
    "github",
    "publish",
    "issue_sources",
    "merge_queue",
    "notify",
    "operator",
    "prompt_bundle",
    "artifact_delivery",
}
_DELIVERY_TARGET_TYPES = {"fake", "telegram"}
_MEDIA_TYPES = {"image", "video", "archive", "text", "json", "binary"}
_POLICY_PROFILES = {"lean-smoke", "standard", "release-strict"}
_OPERATOR_REPLY_BACKENDS = {"pi", "local"}

@dataclass(frozen=True)
class RoleConfig:
    """Config for a role-specific agent profile."""

    name: str
    agent: str | None = None
    provider: str | None = None
    model: str | None = None
    command_template: str | None = None
    timeout_seconds: float | None = None
    max_turns: int | None = None
    home: Path | None = None
    workdir: Path | None = None
    aliases: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "agent": self.agent,
            "provider": self.provider,
            "model": self.model,
            "command_template": self.command_template,
            "timeout_seconds": self.timeout_seconds,
            "max_turns": self.max_turns,
            "home": str(self.home) if self.home else None,
            "workdir": str(self.workdir) if self.workdir else None,
            "aliases": list(self.aliases),
        }


@dataclass(frozen=True)
class ValidationConfig:
    commands: tuple[str, ...] = ("git diff --check",)
    validator_role: str | None = None
    strict: bool = False
    require_handoff: bool = False

    def to_json(self) -> dict[str, object]:
        return {
            "commands": list(self.commands),
            "validator_role": self.validator_role,
            "strict": self.strict,
            "require_handoff": self.require_handoff,
        }


@dataclass(frozen=True)
class BehaviorConfig:
    checks: tuple[dict[str, object], ...] = ()
    artifact_paths: tuple[str, ...] = ()
    timeout_seconds: float = 120

    def to_json(self) -> dict[str, object]:
        return {
            "checks": [dict(check) for check in self.checks],
            "artifact_paths": list(self.artifact_paths),
            "timeout_seconds": self.timeout_seconds,
        }


@dataclass(frozen=True)
class ArtifactDeliveryConfig:
    targets: tuple[ArtifactDeliveryTarget, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {"targets": [target.to_json() for target in self.targets]}


@dataclass(frozen=True)
class RepairConfig:
    enabled: bool = False
    role: str | None = None
    max_attempts: int = 0
    worker_retry_attempts: int = 0

    def to_json(self) -> dict[str, object]:
        return {"enabled": self.enabled, "role": self.role, "max_attempts": self.max_attempts, "worker_retry_attempts": self.worker_retry_attempts}


@dataclass(frozen=True)
class MergeQueueConfig:
    enabled: bool = False
    integration_root: Path | None = None
    base_branch: str | None = None
    integration_branch: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "integration_root": str(self.integration_root) if self.integration_root else None,
            "base_branch": self.base_branch,
            "integration_branch": self.integration_branch,
        }


@dataclass(frozen=True)
class SecurityConfig:
    forbidden_paths: tuple[Path, ...] = ()
    allowed_workspace_roots: tuple[Path, ...] = ()
    never_read: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "forbidden_path_count": len(self.forbidden_paths),
            "allowed_workspace_roots": [str(p) for p in self.allowed_workspace_roots],
            "never_read": list(self.never_read),
        }

    def summary(self) -> dict[str, object]:
        return {
            "forbidden_path_count": len(self.forbidden_paths),
            "allowed_workspace_roots": [str(p) for p in self.allowed_workspace_roots],
            "never_read_count": len(self.never_read),
        }


@dataclass(frozen=True)
class RepoConfig:
    local_path: Path | None = None
    workspace_root: Path | None = None
    url: str | None = None
    default_branch: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "local_path": str(self.local_path) if self.local_path else None,
            "workspace_root": str(self.workspace_root) if self.workspace_root else None,
            "url": self.url,
            "default_branch": self.default_branch,
        }


@dataclass(frozen=True)
class OperatorConfig:
    reply_command: str | None = None
    reply_backend: str = "pi"
    reply_executable: str | None = None
    reply_provider: str | None = None
    reply_model: str | None = None
    reply_timeout_seconds: float | None = 180.0

    def to_json(self) -> dict[str, object]:
        return {
            "reply_command": self.reply_command,
            "reply_backend": self.reply_backend,
            "reply_executable": self.reply_executable,
            "reply_provider": self.reply_provider,
            "reply_model": self.reply_model,
            "reply_timeout_seconds": self.reply_timeout_seconds,
        }


@dataclass(frozen=True)
class OrchestratorConfig:
    path: Path | None = None
    project_name: str | None = None
    policy_profile: str = "standard"
    repo: RepoConfig = field(default_factory=RepoConfig)
    roles: dict[str, RoleConfig] = field(default_factory=dict)
    default_role: str = "worker.default"
    validation: ValidationConfig = field(default_factory=ValidationConfig)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    repair: RepairConfig = field(default_factory=RepairConfig)
    merge_queue: MergeQueueConfig = field(default_factory=MergeQueueConfig)
    artifact_delivery: ArtifactDeliveryConfig = field(default_factory=ArtifactDeliveryConfig)
    prompt_bundle: PromptBundleConfig = field(default_factory=PromptBundleConfig)
    operator: OperatorConfig = field(default_factory=OperatorConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    warnings: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "path": str(self.path) if self.path else None,
            "project_name": self.project_name,
            "policy_profile": self.policy_profile,
            "repo": self.repo.to_json(),
            "default_role": self.default_role,
            "roles": {name: role.to_json() for name, role in self.roles.items()},
            "validation": self.validation.to_json(),
            "behavior": self.behavior.to_json(),
            "repair": self.repair.to_json(),
            "merge_queue": self.merge_queue.to_json(),
            "artifact_delivery": self.artifact_delivery.to_json(),
            "prompt_bundle": self.prompt_bundle.to_json(),
            "operator": self.operator.to_json(),
            "security": self.security.to_json(),
            "warnings": list(self.warnings),
        }

    def effective_summary(self) -> dict[str, object]:
        return {
            "project_name": self.project_name,
            "policy_profile": self.policy_profile,
            "repo": str(self.repo.local_path) if self.repo.local_path else None,
            "workspace_root": str(self.repo.workspace_root) if self.repo.workspace_root else None,
            "default_role": self.default_role,
            "roles": sorted(self.roles),
            "validation_command_count": len(self.validation.commands),
            "behavior_check_count": len(self.behavior.checks),
            "artifact_delivery_target_count": len(self.artifact_delivery.targets),
            "operator_reply_configured": self.operator.reply_command is not None,
            "operator_reply_backend": self.operator.reply_backend,
            "operator_reply_command_configured": self.operator.reply_command is not None,
            "prompt_bundle": self.prompt_bundle.to_json(),
            "repair_enabled": self.repair.enabled,
            "worker_retry_attempts": self.repair.worker_retry_attempts,
            "merge_queue_enabled": self.merge_queue.enabled,
            "integration_root": str(self.merge_queue.integration_root) if self.merge_queue.integration_root else None,
            "security": self.security.summary(),
        }


@dataclass(frozen=True)
class ResolvedRole:
    name: str
    agent: str
    provider: str | None = None
    model: str | None = None
    command_template: str | None = None
    timeout_seconds: float | None = None
    max_turns: int | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "agent": self.agent,
            "provider": self.provider,
            "model": self.model,
            "command_template": self.command_template,
            "timeout_seconds": self.timeout_seconds,
            "max_turns": self.max_turns,
        }


def _as_mapping(value: Any, field: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{field} must be an object")
    return value


def _as_list(value: Any, field: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"{field} must be a list")
    return value


def _path(value: Any, base_dir: Path, field: str) -> Path | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ConfigError(f"{field} must be a string path")
    p = Path(os.path.expanduser(value))
    return p if p.is_absolute() else (base_dir / p).resolve()


def _default_prompt_bundle_path() -> Path | None:
    candidate = Path(__file__).resolve().parents[3] / "prompts" / "mission"
    return candidate if candidate.exists() else None


def _prompt_bundle_config(value: Any, base_dir: Path) -> PromptBundleConfig:
    default_path = _default_prompt_bundle_path()
    if value is None:
        return PromptBundleConfig(path=default_path)
    raw = _as_mapping(value, "prompt_bundle")
    path = _path(raw.get("path"), base_dir, "prompt_bundle.path") if "path" in raw else default_path
    bundle_id = raw.get("id", "mission")
    version = raw.get("version", "0")
    if not isinstance(bundle_id, str) or not bundle_id:
        raise ConfigError("prompt_bundle.id must be a non-empty string")
    if not isinstance(version, str) or not version:
        raise ConfigError("prompt_bundle.version must be a non-empty string")
    try:
        line_budget = int(raw.get("line_budget_target", DEFAULT_LINE_BUDGET_TARGET))
    except (TypeError, ValueError) as exc:
        raise ConfigError("prompt_bundle.line_budget_target must be an integer") from exc
    if line_budget < 0:
        raise ConfigError("prompt_bundle.line_budget_target must be non-negative")
    if path is not None:
        _validate_prompt_bundle_path(path)
    return PromptBundleConfig(path=path, id=bundle_id, version=version, line_budget_target=line_budget)


def _validate_prompt_bundle_path(path: Path) -> None:
    try:
        from agent_orchestrator.core.prompt_bundle import load_prompt_bundle

        load_prompt_bundle(path)
    except PromptBundleError as exc:
        raise ConfigError(str(exc)) from exc


def parse_artifact_delivery_target(spec: str, *, required: bool = False) -> ArtifactDeliveryTarget:
    """Parse CLI target syntax: ``type:name`` or ``name`` (type defaults to name)."""
    raw = spec.strip()
    if not raw:
        raise ConfigError("artifact delivery target cannot be empty")
    if ":" in raw:
        target_type, name = raw.split(":", 1)
    else:
        target_type, name = raw, raw
    target_type = target_type.strip()
    name = name.strip()
    if target_type not in _DELIVERY_TARGET_TYPES:
        raise ConfigError(f"artifact delivery target type must be one of {sorted(_DELIVERY_TARGET_TYPES)}")
    if not name or "/" in name or ".." in name:
        raise ConfigError("artifact delivery target name must be a safe non-empty segment")
    return ArtifactDeliveryTarget(name=name, type=target_type, required=required)  # type: ignore[arg-type]


def _artifact_delivery_target(value: Any, field: str) -> ArtifactDeliveryTarget:
    if isinstance(value, str):
        return parse_artifact_delivery_target(value)
    item = _as_mapping(value, field)
    name = item.get("name")
    target_type = item.get("type")
    if not isinstance(name, str) or not name:
        raise ConfigError(f"{field}.name must be a non-empty string")
    if not isinstance(target_type, str) or target_type not in _DELIVERY_TARGET_TYPES:
        raise ConfigError(f"{field}.type must be one of {sorted(_DELIVERY_TARGET_TYPES)}")
    max_bytes_raw = item.get("max_bytes")
    max_bytes = None if max_bytes_raw in (None, "") else int(max_bytes_raw)
    if max_bytes is not None and max_bytes < 0:
        raise ConfigError(f"{field}.max_bytes must be non-negative")
    allowed = tuple(str(v) for v in _as_list(item.get("allowed_media_types"), f"{field}.allowed_media_types"))
    invalid_media = sorted(set(allowed) - _MEDIA_TYPES)
    if invalid_media:
        raise ConfigError(f"{field}.allowed_media_types contains unsupported values: {', '.join(invalid_media)}")
    return ArtifactDeliveryTarget(
        name=name,
        type=target_type,  # type: ignore[arg-type]
        required=bool(item.get("required", False)),
        max_bytes=max_bytes,
        allowed_media_types=allowed,  # type: ignore[arg-type]
        redact_globs=tuple(str(v) for v in _as_list(item.get("redact_globs"), f"{field}.redact_globs")),
    )


def _secret_scan(value: Any, path: str = "") -> None:
    key = path.rsplit(".", 1)[-1]
    if isinstance(value, dict):
        for child_key, child in value.items():
            child_path = f"{path}.{child_key}" if path else str(child_key)
            _secret_scan(child, child_path)
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            _secret_scan(child, f"{path}[{index}]")
        return
    if isinstance(value, str) and _SECRET_NAME_RE.search(key):
        if value and not _ENV_REF_RE.match(value):
            raise ConfigError(f"{path} must reference an environment variable, not contain a literal secret")


def _load_raw(path: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    try:
        if suffix == ".json":
            data = json.loads(path.read_text())
        elif suffix == ".toml":
            data = tomllib.loads(path.read_text())
        elif suffix in (".yaml", ".yml"):
            try:
                import yaml  # type: ignore[import-not-found]
            except ModuleNotFoundError as exc:  # pragma: no cover - depends on environment
                raise ConfigError("YAML config requires PyYAML; install PyYAML or use TOML/JSON") from exc
            try:
                data = yaml.safe_load(path.read_text())
            except Exception as exc:  # pragma: no cover - parser exception type varies by PyYAML version
                raise ConfigError(f"failed to parse {path}: {exc}") from exc
        else:
            raise ConfigError(f"unsupported config format: {suffix}; use .json, .toml, .yaml, or .yml")
    except ConfigError:
        raise
    except (OSError, ValueError) as exc:
        raise ConfigError(f"failed to parse {path}: {exc}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError("config root must be an object")
    return data


def _policy_profile(raw: dict[str, Any]) -> str:
    policy = _as_mapping(raw.get("policy"), "policy")
    profile = policy.get("profile", "standard")
    if not isinstance(profile, str):
        raise ConfigError("policy.profile must be a string")
    if profile not in _POLICY_PROFILES:
        raise ConfigError(f"policy.profile must be one of {sorted(_POLICY_PROFILES)}")
    return profile


def _command_template_warnings(roles: dict[str, RoleConfig]) -> tuple[str, ...]:
    warnings: list[str] = []
    for name, role in sorted(roles.items()):
        template = role.command_template
        if not template or "{prompt}" not in template:
            continue
        rendered = template.format(
            workspace="/tmp/workspace",
            prompt="Read and follow this task file exactly: /tmp/workspace/TASK.md",
            prompt_file="/tmp/workspace/TASK.md",
            max_turns=30,
            toolsets="terminal,file",
        )
        prompt_indexes = [
            index
            for index, token in enumerate(shlex.split(rendered))
            if "Read" in token or "TASK.md" in token
        ]
        if len(prompt_indexes) > 1:
            warnings.append(
                f"roles.{name}.command_template interpolates unquoted {{prompt}} across multiple argv tokens; prefer {{prompt_file}} or quote the prompt"
            )
    return tuple(warnings)


def load_orchestrator_config(path: Path) -> OrchestratorConfig:
    path = path.resolve()
    raw = _load_raw(path)
    unknown = sorted(set(raw) - _ALLOWED_TOP_LEVEL)
    if unknown:
        raise ConfigError(f"unknown top-level config keys: {', '.join(unknown)}")
    _secret_scan(raw)
    base = path.parent
    policy_profile = _policy_profile(raw)

    project = _as_mapping(raw.get("project"), "project")
    repo_raw = _as_mapping(raw.get("repo"), "repo")
    repo = RepoConfig(
        local_path=_path(repo_raw.get("local_path"), base, "repo.local_path"),
        workspace_root=_path(repo_raw.get("workspace_root"), base, "repo.workspace_root"),
        url=repo_raw.get("url"),
        default_branch=repo_raw.get("default_branch"),
    )

    agents = _as_mapping(raw.get("agents"), "agents")
    roles_raw = _as_mapping(raw.get("roles"), "roles")
    roles: dict[str, RoleConfig] = {}
    command_templates = _as_mapping(agents.get("command_templates"), "agents.command_templates")
    default_agent = agents.get("default")
    if default_agent is not None and not isinstance(default_agent, str):
        raise ConfigError("agents.default must be a string")
    default_role = agents.get("default_role", "worker.default")
    if not isinstance(default_role, str):
        raise ConfigError("agents.default_role must be a string")

    if default_agent:
        roles["worker.default"] = RoleConfig(
            name="worker.default",
            agent=default_agent,
            command_template=command_templates.get(default_agent),
            timeout_seconds=float(agents.get("max_seconds", 900)),
            max_turns=int(agents.get("max_turns", agents.get("agent_max_turns", DEFAULT_AGENT_MAX_TURNS))),
            aliases=("worker", "default"),
        )

    for name, value in roles_raw.items():
        item = _as_mapping(value, f"roles.{name}")
        aliases = tuple(str(x) for x in _as_list(item.get("aliases"), f"roles.{name}.aliases"))
        agent = item.get("agent")
        if agent is not None and not isinstance(agent, str):
            raise ConfigError(f"roles.{name}.agent must be a string")
        roles[str(name)] = RoleConfig(
            name=str(name),
            agent=agent,
            provider=item.get("provider"),
            model=item.get("model"),
            command_template=item.get("command_template") or (command_templates.get(agent) if agent else None),
            timeout_seconds=float(item["timeout_seconds"]) if "timeout_seconds" in item else None,
            max_turns=int(item["max_turns"]) if "max_turns" in item else None,
            home=_path(item.get("home"), base, f"roles.{name}.home"),
            workdir=_path(item.get("workdir"), base, f"roles.{name}.workdir"),
            aliases=aliases,
        )

    validation_raw = _as_mapping(raw.get("validation"), "validation")
    validation = ValidationConfig(
        commands=tuple(str(c) for c in _as_list(validation_raw.get("commands"), "validation.commands")) or ("git diff --check",),
        validator_role=validation_raw.get("validator_role"),
        strict=bool(validation_raw.get("strict", policy_profile == "release-strict")),
        require_handoff=bool(validation_raw.get("require_handoff", policy_profile == "release-strict")),
    )

    behavior_raw = _as_mapping(raw.get("behavior"), "behavior")
    checks = []
    for index, check in enumerate(_as_list(behavior_raw.get("checks"), "behavior.checks"), start=1):
        if isinstance(check, str):
            checks.append({"name": f"behavior-{index}", "command": check})
        else:
            checks.append(dict(_as_mapping(check, f"behavior.checks[{index - 1}]")))
    behavior = BehaviorConfig(
        checks=tuple(checks),
        artifact_paths=tuple(str(p) for p in _as_list(behavior_raw.get("artifact_paths"), "behavior.artifact_paths")),
        timeout_seconds=float(behavior_raw.get("timeout_seconds", 120)),
    )

    repair_raw = _as_mapping(raw.get("repair"), "repair")
    try:
        _worker_retry_attempts = int(repair_raw.get("worker_retry_attempts", 0))
    except (TypeError, ValueError) as exc:
        raise ConfigError("repair.worker_retry_attempts must be a non-negative integer") from exc
    if _worker_retry_attempts < 0:
        raise ConfigError("repair.worker_retry_attempts must be non-negative")
    if _worker_retry_attempts > MAX_WORKER_RETRY_ATTEMPTS:
        raise ConfigError(f"repair.worker_retry_attempts must be <= {MAX_WORKER_RETRY_ATTEMPTS}")
    repair = RepairConfig(
        enabled=bool(repair_raw.get("enabled", False)),
        role=repair_raw.get("role"),
        max_attempts=int(repair_raw.get("max_attempts", 1 if repair_raw.get("enabled") else 0)),
        worker_retry_attempts=_worker_retry_attempts,
    )

    merge_raw = _as_mapping(raw.get("merge_queue"), "merge_queue")
    merge_queue = MergeQueueConfig(
        enabled=bool(merge_raw.get("enabled", False)),
        integration_root=_path(merge_raw.get("integration_root"), base, "merge_queue.integration_root"),
        base_branch=merge_raw.get("base_branch") and str(merge_raw.get("base_branch")),
        integration_branch=merge_raw.get("integration_branch") and str(merge_raw.get("integration_branch")),
    )

    delivery_raw = _as_mapping(raw.get("artifact_delivery"), "artifact_delivery")
    delivery = ArtifactDeliveryConfig(
        targets=tuple(
            _artifact_delivery_target(item, f"artifact_delivery.targets[{index}]")
            for index, item in enumerate(_as_list(delivery_raw.get("targets"), "artifact_delivery.targets"))
        )
    )
    prompt_bundle = _prompt_bundle_config(raw.get("prompt_bundle"), base)
    operator_raw = _as_mapping(raw.get("operator"), "operator")
    operator_reply_command = operator_raw.get("reply_command")
    if operator_reply_command is not None and not isinstance(operator_reply_command, str):
        raise ConfigError("operator.reply_command must be a string")
    operator_reply_backend = str(operator_raw.get("reply_backend") or "pi")
    if operator_reply_backend not in _OPERATOR_REPLY_BACKENDS:
        raise ConfigError(f"operator.reply_backend must be one of {sorted(_OPERATOR_REPLY_BACKENDS)}")
    operator_reply_executable = operator_raw.get("reply_executable")
    if operator_reply_executable is not None and not isinstance(operator_reply_executable, str):
        raise ConfigError("operator.reply_executable must be a string")
    operator_reply_provider = operator_raw.get("reply_provider")
    if operator_reply_provider is not None and not isinstance(operator_reply_provider, str):
        raise ConfigError("operator.reply_provider must be a string")
    operator_reply_model = operator_raw.get("reply_model")
    if operator_reply_model is not None and not isinstance(operator_reply_model, str):
        raise ConfigError("operator.reply_model must be a string")
    timeout_raw = operator_raw.get("reply_timeout_seconds", 180.0)
    try:
        operator_reply_timeout = (
            None if timeout_raw in (None, "") else float(timeout_raw)
        )
    except (TypeError, ValueError) as exc:
        raise ConfigError("operator.reply_timeout_seconds must be a positive number or null") from exc
    if operator_reply_timeout is not None and operator_reply_timeout <= 0:
        raise ConfigError("operator.reply_timeout_seconds must be positive")
    operator = OperatorConfig(
        reply_command=operator_reply_command or None,
        reply_backend=operator_reply_backend,
        reply_executable=operator_reply_executable or None,
        reply_provider=operator_reply_provider or None,
        reply_model=operator_reply_model or None,
        reply_timeout_seconds=operator_reply_timeout,
    )

    security_raw = _as_mapping(raw.get("security"), "security")
    forbidden_values = security_raw.get("forbidden_paths", security_raw.get("never_read", []))
    security = SecurityConfig(
        forbidden_paths=tuple(p for p in (_path(v, base, "security.forbidden_paths") for v in _as_list(forbidden_values, "security.forbidden_paths")) if p),
        allowed_workspace_roots=tuple(p for p in (_path(v, base, "security.allowed_workspace_roots") for v in _as_list(security_raw.get("allowed_workspace_roots"), "security.allowed_workspace_roots")) if p),
        never_read=tuple(str(v) for v in _as_list(security_raw.get("never_read"), "security.never_read")),
    )

    return OrchestratorConfig(
        path=path,
        project_name=project.get("name"),
        policy_profile=policy_profile,
        repo=repo,
        roles=roles,
        default_role=default_role,
        validation=validation,
        behavior=behavior,
        repair=repair,
        merge_queue=merge_queue,
        artifact_delivery=delivery,
        prompt_bundle=prompt_bundle,
        operator=operator,
        security=security,
        warnings=_command_template_warnings(roles),
    )


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def enforce_security_policy(config: OrchestratorConfig, paths: dict[str, Path | None]) -> dict[str, object]:
    """Validate resolved paths against config policy and return a redacted summary."""
    security = config.security
    for field, path in paths.items():
        if path is None:
            continue
        resolved = path.resolve()
        for forbidden in security.forbidden_paths:
            if _is_relative_to(resolved, forbidden):
                raise ConfigError(f"{field} violates security.forbidden_paths policy")
        if field in {"workspace_root", "integration_root"} and security.allowed_workspace_roots:
            if not any(_is_relative_to(resolved, root) or resolved == root.resolve() for root in security.allowed_workspace_roots):
                raise ConfigError(f"{field} is not under security.allowed_workspace_roots")
    return security.summary()


def resolve_role(config: OrchestratorConfig, role_name: str, explicit_agent: str | None = None) -> ResolvedRole:
    """Resolve role aliases and CLI overrides to an executable agent profile."""
    if explicit_agent:
        return ResolvedRole(name=role_name, agent=explicit_agent)
    candidates = [role_name]
    alias_defaults = {
        "worker": "worker.default",
        "validator": "validator.scrutiny",
        "scrutiny_validator": "validator.scrutiny",
        "repair": "repair.default",
        "planner": "planner.default",
        "behavior": "behavior.default",
        "merge": "merge_reviewer.default",
        "merge_reviewer": "merge_reviewer.default",
    }
    if role_name in alias_defaults:
        candidates.append(alias_defaults[role_name])
    for name, role in config.roles.items():
        if role_name in role.aliases:
            candidates.append(name)
    for candidate in candidates:
        role = config.roles.get(candidate)
        if role:
            if not role.agent:
                raise ConfigError(f"role {candidate} does not define an agent")
            for field, path in (("home", role.home), ("workdir", role.workdir)):
                if path is not None:
                    enforce_security_policy(config, {f"roles.{candidate}.{field}": path})
            return ResolvedRole(
                name=candidate,
                agent=role.agent,
                provider=role.provider,
                model=role.model,
                command_template=role.command_template,
                timeout_seconds=role.timeout_seconds,
                max_turns=role.max_turns,
            )
    raise ConfigError(f"unknown role: {role_name}")
