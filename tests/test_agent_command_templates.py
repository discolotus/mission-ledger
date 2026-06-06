from pathlib import Path
import shutil
import subprocess

import pytest

from agent_orchestrator.agents.adapters import (
    AgentAdapter,
    AgentCommandContext,
    build_agent_command,
    get_agent_adapter,
    supported_agent_ids,
)

pytestmark = pytest.mark.host_cli


def test_command_template_supports_leading_env_assignments(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    prompt = tmp_path / "TASK.md"
    workspace.mkdir()
    prompt.write_text("task")

    argv = build_agent_command(
        "codex",
        workspace,
        prompt,
        max_turns=6,
        command_template="CODEX_HOME=/tmp/codex codex exec --cd {workspace} {prompt_file}",
    )

    assert argv[:3] == ["env", "CODEX_HOME=/tmp/codex", "codex"]
    assert str(workspace) in argv
    assert str(prompt) in argv


def test_supported_agent_registry_includes_first_class_agent_adapters() -> None:
    assert {
        "claude",
        "cortex",
        "opencode",
        "pi",
        "hermes",
        "codex",
        "noop",
        "noop-validator",
    }.issubset(set(supported_agent_ids()))

    for agent_id in ("claude", "cortex", "opencode", "pi", "hermes"):
        adapter = get_agent_adapter(agent_id)
        assert isinstance(adapter, AgentAdapter)
        assert adapter.agent_id == agent_id
        assert adapter.display_name


def test_agent_command_context_exposes_stable_prompt_contract(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    prompt_file = workspace / "TASK.md"
    workspace.mkdir()
    prompt_file.write_text("do the thing")

    context = AgentCommandContext(workspace=workspace, prompt_file=prompt_file, max_turns=9)

    assert context.prompt_text == f"Read and follow this task file exactly: {prompt_file}"
    assert context.template_values() == {
        "workspace": str(workspace),
        "prompt": context.prompt_text,
        "prompt_file": str(prompt_file),
        "max_turns": 9,
        "toolsets": "terminal,file",
    }


def test_hermes_adapter_can_enable_browser_and_computer_use_for_validator(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    prompt_file = workspace / "VALIDATOR_TASK.md"
    workspace.mkdir()
    prompt_file.write_text("validate user-visible behavior")

    argv = build_agent_command(
        "hermes",
        workspace,
        prompt_file,
        max_turns=7,
        toolsets=("terminal", "file", "browser", "computer_use"),
    )

    assert "--toolsets" in argv
    assert argv[argv.index("--toolsets") + 1] == "terminal,file,browser,computer_use"


@pytest.mark.parametrize(
    ("agent", "expected_prefix"),
    [
        ("claude", ["claude", "-p"]),
        ("cortex", ["cortex", "-p"]),
        ("opencode", ["opencode", "run"]),
        ("pi", ["pi", "--print"]),
        ("hermes", ["hermes", "chat"]),
    ],
)
def test_first_class_agent_adapters_build_clear_command_argv(
    tmp_path: Path, agent: str, expected_prefix: list[str]
) -> None:
    workspace = tmp_path / "workspace"
    prompt_file = workspace / "TASK.md"
    workspace.mkdir()
    prompt_file.write_text("do the thing")

    argv = build_agent_command(agent, workspace, prompt_file, max_turns=7)

    assert argv[: len(expected_prefix)] == expected_prefix
    assert any(str(prompt_file) in part for part in argv)
    assert not any("{prompt" in part or "{workspace" in part for part in argv)


def test_unknown_agent_error_lists_supported_adapters(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    prompt_file = workspace / "TASK.md"
    workspace.mkdir()
    prompt_file.write_text("task")

    with pytest.raises(ValueError, match="unsupported agent: missing-agent") as exc:
        build_agent_command("missing-agent", workspace, prompt_file, max_turns=1)

    message = str(exc.value)
    assert "claude" in message
    assert "hermes" in message


@pytest.mark.parametrize(
    ("agent", "required_tokens", "forbidden_tokens"),
    [
        (
            "claude",
            [
                "-p",
                "--append-system-prompt-file",
                "--permission-mode",
                "acceptEdits",
                "--allowedTools",
                "--max-turns",
                "--output-format",
                "json",
            ],
            [],
        ),
        ("cortex", ["-p"], []),
        ("opencode", ["run", "--file", "--agent", "build"], []),
        ("pi", ["--print"], []),
        (
            "hermes",
            ["chat", "-Q", "--source", "agent-orchestrator", "--toolsets", "terminal,file", "-q"],
            [],
        ),
        ("codex", ["exec", "--cd"], []),
        ("noop", ["python3", "-c"], []),
        ("noop-validator", ["python3", "-c"], []),
    ],
)
def test_adapter_commands_keep_expected_cli_flags(
    tmp_path: Path, agent: str, required_tokens: list[str], forbidden_tokens: list[str]
) -> None:
    workspace = tmp_path / "workspace"
    prompt_file = workspace / "TASK.md"
    workspace.mkdir()
    prompt_file.write_text("do the thing")

    argv = build_agent_command(agent, workspace, prompt_file, max_turns=7)

    for token in required_tokens:
        assert token in argv
    for token in forbidden_tokens:
        assert token not in argv
    assert all(" " not in part for part in argv if part.startswith("--"))


def test_claude_adapter_allows_uv_venv_and_dependency_setup_commands(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    prompt_file = workspace / "TASK.md"
    workspace.mkdir()
    prompt_file.write_text("do the thing")

    argv = build_agent_command("claude", workspace, prompt_file, max_turns=7)
    allowed_tools = argv[argv.index("--allowedTools") + 1]

    assert "Bash(uv run *)" in allowed_tools
    assert "Bash(uv venv *)" in allowed_tools
    assert "Bash(uv pip install *)" in allowed_tools


def _skip_if_missing(binary: str) -> None:
    if shutil.which(binary) is None:
        pytest.skip(f"{binary} CLI is not installed")


def _assert_help_mentions(binary: str, args: list[str], expected_flags: list[str]) -> None:
    _skip_if_missing(binary)
    result = subprocess.run(
        [binary, *args, "--help"],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout
    for flag in expected_flags:
        assert flag in result.stdout


def test_codex_adapter_flags_are_supported_by_installed_cli() -> None:
    _assert_help_mentions("codex", ["exec"], ["--cd", "--sandbox"])


def test_opencode_adapter_flags_are_supported_by_installed_cli() -> None:
    _assert_help_mentions("opencode", ["run"], ["--file", "--agent"])


def test_pi_adapter_flags_are_supported_by_installed_cli() -> None:
    _assert_help_mentions("pi", [], ["--print"])


def test_hermes_adapter_flags_are_supported_by_installed_cli() -> None:
    _assert_help_mentions("hermes", ["chat"], ["--quiet", "--source", "--toolsets", "--query"])


def test_claude_adapter_flags_are_accepted_by_installed_cli_parser(tmp_path: Path) -> None:
    _skip_if_missing("claude")
    prompt_file = tmp_path / "TASK.md"
    prompt_file.write_text("task")

    # Claude Code's help omits some accepted long-form `*-file` aliases, so use
    # `--version` with the adapter-only options present. This validates option
    # parsing without starting an agent run.
    result = subprocess.run(
        [
            "claude",
            "--append-system-prompt-file",
            str(prompt_file),
            "--permission-mode",
            "acceptEdits",
            "--allowedTools",
            "Read,LS",
            "--max-turns",
            "1",
            "--output-format",
            "json",
            "--version",
        ],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout
