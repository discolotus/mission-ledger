from pathlib import Path

from agent_orchestrator.cli import main, parse_args
from agent_orchestrator.core.operator_chat import (
    build_operator_chat_command,
    build_operator_prompt,
    build_start_operator_prompt,
    bundled_pi_operator_skill_path,
    bundled_pi_prompt_templates_path,
)


def test_parse_chat_shortcut_accepts_backend_model_provider_and_query():
    args = parse_args([
        "chat",
        "--backend",
        "pi",
        "--config",
        "orchestrator.yaml",
        "--repo",
        "/tmp/project",
        "--model",
        "openai/gpt-4o",
        "--provider",
        "openai",
        "--query",
        "Plan a mission for tests.",
    ])

    assert args.command == "chat"
    assert args.backend == "pi"
    assert args.config == Path("orchestrator.yaml")
    assert args.repo == Path("/tmp/project")
    assert args.model == "openai/gpt-4o"
    assert args.provider == "openai"
    assert args.query == "Plan a mission for tests."


def test_operator_prompt_points_agent_at_orchestrator_contract():
    prompt = build_operator_prompt(
        config_path=Path(".orchestrator/orchestrator.yaml"),
        repo_path=Path("/tmp/project"),
        mission_root=Path(".orchestrator/missions"),
        mission_id="project-v1",
    )

    assert "agent-orchestrator operator" in prompt
    assert "agent-orchestrator validate-config" in prompt
    assert "--discussion-file <discussion.json>" in prompt
    assert "clarification pass" in prompt
    assert "Do not run workers until the user explicitly approves" in prompt
    assert ".orchestrator/orchestrator.yaml" in prompt
    assert "/tmp/project" in prompt
    assert "project-v1" in prompt


def test_start_operator_prompt_requires_requirements_pushback():
    prompt = build_start_operator_prompt(
        config_path=None,
        repo_path=Path("/tmp/project"),
        mission_root=Path("_missions"),
        mission_id=None,
    )

    assert "Guided start contract" in prompt
    assert "confirm the project folder and orchestrator config" in prompt
    assert "Push back on vague goals" in prompt
    assert "Require an explicit definition of done" in prompt
    assert "Do not treat the first goal text as enough to run agents" in prompt


def test_bundled_pi_operator_resources_exist():
    prompt_template = bundled_pi_prompt_templates_path() / "plan-mission.md"
    skill = bundled_pi_operator_skill_path() / "SKILL.md"

    assert prompt_template.exists()
    assert "/plan-mission" in prompt_template.read_text(encoding="utf-8")
    assert "--discussion-file <discussion.json>" in prompt_template.read_text(encoding="utf-8")
    assert "clarification pass" in prompt_template.read_text(encoding="utf-8")
    assert skill.exists()
    assert "Agent Orchestrator Mission Operator" in skill.read_text(encoding="utf-8")
    assert "Clarification pass" in skill.read_text(encoding="utf-8")


def test_build_pi_operator_chat_command_starts_persistent_preseeded_session():
    command = build_operator_chat_command(
        backend="pi",
        prompt="operator prompt",
        model="openai/gpt-4o",
        provider="openai",
        profile="ignored-for-pi",
        toolsets=("read", "bash"),
        source="ignored-for-pi",
        query=None,
        executable=None,
    )

    assert command == [
        "pi",
        "--provider",
        "openai",
        "--model",
        "openai/gpt-4o",
        "--no-extensions",
        "--no-skills",
        "--append-system-prompt",
        "operator prompt",
        "--prompt-template",
        str(bundled_pi_prompt_templates_path()),
        "--skill",
        str(bundled_pi_operator_skill_path()),
        "--tools",
        "read,bash",
    ]
    assert "--print" not in command
    assert "-p" not in command


def test_build_pi_operator_chat_command_appends_user_query_to_operator_prompt():
    command = build_operator_chat_command(
        backend="pi",
        prompt="operator prompt",
        model=None,
        provider=None,
        profile=None,
        toolsets=("read", "bash", "edit", "write"),
        source="agent-orchestrator-operator",
        query="Create a mission for flaky tests.",
        executable=None,
    )

    assert command[-1] == "User request:\nCreate a mission for flaky tests."
    assert "--model" not in command
    assert "--provider" not in command
    assert command[command.index("--append-system-prompt") + 1] == "operator prompt"


def test_build_hermes_operator_chat_command_supports_provider_and_model():
    command = build_operator_chat_command(
        backend="hermes",
        prompt="operator prompt",
        model="gpt-5.5",
        provider="openai-codex",
        profile="ao-lab",
        toolsets=("terminal", "file"),
        source="ao-chat",
        query=None,
        executable=None,
    )

    assert command == [
        "hermes",
        "chat",
        "--source",
        "ao-chat",
        "--toolsets",
        "terminal,file",
        "--provider",
        "openai-codex",
        "--model",
        "gpt-5.5",
        "--profile",
        "ao-lab",
        "-q",
        "operator prompt",
    ]


def test_chat_print_command_renders_copy_pasteable_pi_command(capsys):
    exit_code = main([
        "chat",
        "--backend",
        "pi",
        "--config",
        ".orchestrator/orchestrator.yaml",
        "--repo",
        "/tmp/project",
        "--model",
        "openai/gpt-4o",
        "--provider",
        "openai",
        "--query",
        "Plan a mission.",
        "--print-command",
    ])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert output.startswith("pi --provider openai --model openai/gpt-4o")
    assert "--no-extensions" in output
    assert "--no-skills" in output
    assert "--append-system-prompt" in output
    assert "--prompt-template" in output
    assert "pi_resources/prompts" in output
    assert "--skill" in output
    assert "ao-mission-operator" in output
    assert "--tools read,bash,edit,write,grep,find,ls" in output
    assert "Plan a mission." in output
