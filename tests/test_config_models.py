from pathlib import Path

import pytest

from agent_orchestrator.core.config import (
    BehaviorConfig,
    ConfigError,
    MergeQueueConfig,
    OperatorConfig,
    OrchestratorConfig,
    RepairConfig,
    RoleConfig,
    ValidationConfig,
    load_orchestrator_config,
)


def test_config_models_serialize_defaults() -> None:
    cfg = OrchestratorConfig(
        project_name="demo",
        roles={"worker.default": RoleConfig(name="worker.default", agent="noop")},
        validation=ValidationConfig(commands=("git diff --check",)),
        behavior=BehaviorConfig(checks=({"name": "smoke", "command": "true"},)),
        repair=RepairConfig(enabled=True, role="repair.default", max_attempts=1),
        merge_queue=MergeQueueConfig(enabled=True, integration_root=Path("/tmp/integration"), base_branch="main"),
        operator=OperatorConfig(
            reply_command="python reply.py",
            reply_backend="pi",
            reply_executable="/usr/local/bin/pi",
            reply_provider="openai",
            reply_model="openai/gpt-4o",
            reply_timeout_seconds=30,
        ),
    )

    data = cfg.to_json()

    assert data["project_name"] == "demo"
    assert data["roles"]["worker.default"]["agent"] == "noop"
    assert data["validation"]["commands"] == ["git diff --check"]
    assert data["behavior"]["checks"] == [{"name": "smoke", "command": "true"}]
    assert data["repair"]["enabled"] is True
    assert data["merge_queue"]["enabled"] is True
    assert data["merge_queue"]["integration_root"] == "/tmp/integration"
    assert data["operator"]["reply_command"] == "python reply.py"
    assert data["operator"]["reply_backend"] == "pi"
    assert data["operator"]["reply_executable"] == "/usr/local/bin/pi"
    assert data["operator"]["reply_provider"] == "openai"
    assert data["operator"]["reply_model"] == "openai/gpt-4o"
    assert data["operator"]["reply_timeout_seconds"] == 30


def test_secret_looking_literal_values_are_rejected(tmp_path: Path) -> None:
    config = tmp_path / "orchestrator.json"
    config.write_text('{"project":{"name":"x"},"github":{"token":"fake-rejected-token-value"}}')

    with pytest.raises(ConfigError, match="github.token"):
        load_orchestrator_config(config)


def test_secret_environment_reference_is_allowed(tmp_path: Path) -> None:
    config = tmp_path / "orchestrator.json"
    config.write_text('{"project":{"name":"x"},"github":{"token":"env:GITHUB_TOKEN"}}')

    assert load_orchestrator_config(config).project_name == "x"
