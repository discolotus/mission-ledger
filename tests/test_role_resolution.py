import json
from pathlib import Path

import pytest

from agent_orchestrator.core.config import ConfigError, load_orchestrator_config, resolve_role


def test_resolve_configured_role_and_alias(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({
        "roles": {
            "validator.scrutiny": {
                "agent": "noop-validator",
                "provider": "local",
                "model": "noop",
                "timeout_seconds": 33,
                "max_turns": 2,
                "aliases": ["validator"],
            }
        }
    }))
    cfg = load_orchestrator_config(cfg_path)

    role = resolve_role(cfg, "validator")

    assert role.name == "validator.scrutiny"
    assert role.agent == "noop-validator"
    assert role.timeout_seconds == 33
    assert role.max_turns == 2


def test_explicit_agent_overrides_config(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text('{"agents":{"default":"codex"}}')
    cfg = load_orchestrator_config(cfg_path)

    role = resolve_role(cfg, "worker.default", explicit_agent="noop")

    assert role.agent == "noop"
    assert role.name == "worker.default"


def test_unknown_role_errors(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text("{}")
    cfg = load_orchestrator_config(cfg_path)

    with pytest.raises(ConfigError, match="unknown role"):
        resolve_role(cfg, "validator.scrutiny")


def test_role_forbidden_workdir_rejected(tmp_path: Path) -> None:
    forbidden = tmp_path / "secrets"
    forbidden.mkdir()
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({
        "roles": {"worker.default": {"agent": "noop", "workdir": str(forbidden / "nested")}},
        "security": {"forbidden_paths": [str(forbidden)]},
    }))
    cfg = load_orchestrator_config(cfg_path)

    with pytest.raises(ConfigError, match="forbidden_paths"):
        resolve_role(cfg, "worker.default")
