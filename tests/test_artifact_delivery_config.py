import pytest

from agent_orchestrator.core.config import ConfigError, load_orchestrator_config, parse_artifact_delivery_target


def test_delivery_config_defaults(tmp_path):
    config = tmp_path / "orchestrator.toml"
    config.write_text('[project]\nname = "demo"\n', encoding="utf-8")

    loaded = load_orchestrator_config(config)

    assert loaded.artifact_delivery.targets == ()
    assert loaded.effective_summary()["artifact_delivery_target_count"] == 0


def test_delivery_config_parses_required_target_limits(tmp_path):
    config = tmp_path / "orchestrator.toml"
    config.write_text(
        """
[artifact_delivery]
[[artifact_delivery.targets]]
name = "origin"
type = "telegram"
required = true
max_bytes = 1024
allowed_media_types = ["image", "video"]
redact_globs = ["*secret*"]
""".lstrip(),
        encoding="utf-8",
    )

    target = load_orchestrator_config(config).artifact_delivery.targets[0]

    assert target.name == "origin"
    assert target.type == "telegram"
    assert target.required is True
    assert target.max_bytes == 1024
    assert target.allowed_media_types == ("image", "video")
    assert target.redact_globs == ("*secret*",)


def test_delivery_cli_target_parse_rejects_unsafe_name():
    with pytest.raises(ConfigError):
        parse_artifact_delivery_target("telegram:../secret")
