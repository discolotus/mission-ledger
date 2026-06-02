import json
from pathlib import Path

import pytest

from agent_orchestrator.core.config import ConfigError, load_orchestrator_config


def test_load_json_and_normalize_relative_paths(tmp_path: Path) -> None:
    cfg_path = tmp_path / "conf" / "orchestrator.json"
    cfg_path.parent.mkdir()
    cfg_path.write_text(json.dumps({
        "project": {"name": "demo"},
        "repo": {"local_path": "repo", "workspace_root": "workspaces"},
        "agents": {"default": "noop"},
    }))

    cfg = load_orchestrator_config(cfg_path)

    assert cfg.repo.local_path == (cfg_path.parent / "repo").resolve()
    assert cfg.repo.workspace_root == (cfg_path.parent / "workspaces").resolve()
    assert cfg.roles["worker.default"].agent == "noop"


def test_load_toml(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.toml"
    cfg_path.write_text('''
[project]
name = "demo"
[repo]
local_path = "repo"
workspace_root = "workspaces"
[agents]
default = "noop"
''')

    assert load_orchestrator_config(cfg_path).project_name == "demo"


def test_unknown_top_level_keys_are_rejected(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text('{"project":{"name":"x"},"surprise":{}}')

    with pytest.raises(ConfigError, match="unknown top-level"):
        load_orchestrator_config(cfg_path)


def test_worker_retry_attempts_parses(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({
        "project": {"name": "x"},
        "repair": {"worker_retry_attempts": 2},
    }))
    cfg = load_orchestrator_config(cfg_path)
    assert cfg.repair.worker_retry_attempts == 2
    assert cfg.effective_summary()["worker_retry_attempts"] == 2


def test_worker_retry_attempts_default_zero(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({"project": {"name": "x"}}))
    cfg = load_orchestrator_config(cfg_path)
    assert cfg.repair.worker_retry_attempts == 0


def test_worker_retry_attempts_negative_rejected(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({"repair": {"worker_retry_attempts": -1}}))
    with pytest.raises(ConfigError, match="non-negative"):
        load_orchestrator_config(cfg_path)


def test_worker_retry_attempts_above_cap_rejected(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({"repair": {"worker_retry_attempts": 4}}))
    with pytest.raises(ConfigError, match="<= 3"):
        load_orchestrator_config(cfg_path)


def test_release_strict_policy_defaults_validator_strictness_and_handoff(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({
        "project": {"name": "x"},
        "policy": {"profile": "release-strict"},
    }))

    cfg = load_orchestrator_config(cfg_path)

    assert cfg.policy_profile == "release-strict"
    assert cfg.validation.strict is True
    assert cfg.validation.require_handoff is True
    assert cfg.effective_summary()["policy_profile"] == "release-strict"


def test_invalid_policy_profile_rejected(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({"policy": {"profile": "maximum"}}))

    with pytest.raises(ConfigError, match="policy.profile"):
        load_orchestrator_config(cfg_path)


def test_unquoted_prompt_command_template_warns(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({
        "project": {"name": "x"},
        "roles": {
            "worker.default": {
                "agent": "codex",
                "command_template": "codex exec --cd {workspace} {prompt}",
            }
        },
    }))

    cfg = load_orchestrator_config(cfg_path)

    assert cfg.warnings
    assert "unquoted {prompt}" in cfg.warnings[0]


def test_quoted_prompt_and_prompt_file_command_templates_do_not_warn(tmp_path: Path) -> None:
    cfg_path = tmp_path / "orchestrator.json"
    cfg_path.write_text(json.dumps({
        "project": {"name": "x"},
        "roles": {
            "worker.default": {
                "agent": "codex",
                "command_template": "codex exec --cd {workspace} '{prompt}'",
            },
            "validator.scrutiny": {
                "agent": "codex",
                "command_template": "codex exec --cd {workspace} {prompt_file}",
            },
        },
    }))

    assert load_orchestrator_config(cfg_path).warnings == ()
