"""Agent command adapters.

This module keeps coding-agent command construction explicit and testable.  The
runner deals in an ``AgentCommandContext`` and each adapter owns the argv shape
for one agent CLI.
"""

from __future__ import annotations

import re
import shlex
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.+")


@dataclass(frozen=True)
class AgentCommandContext:
    """Inputs every agent adapter needs to produce an executable argv."""

    workspace: Path
    prompt_file: Path
    max_turns: int
    toolsets: tuple[str, ...] = ("terminal", "file")

    @property
    def prompt_text(self) -> str:
        return f"Read and follow this task file exactly: {self.prompt_file}"

    def template_values(self) -> dict[str, object]:
        """Values exposed to repository-level command templates."""
        return {
            "workspace": str(self.workspace),
            "prompt": self.prompt_text,
            "prompt_file": str(self.prompt_file),
            "max_turns": self.max_turns,
            "toolsets": ",".join(self.toolsets),
        }


class AgentAdapter(ABC):
    """Base class for executable coding-agent CLI adapters."""

    agent_id: str
    display_name: str

    @abstractmethod
    def build_command(self, context: AgentCommandContext) -> list[str]:
        """Return an argv suitable for ``subprocess.run(..., shell=False)``."""


@dataclass(frozen=True)
class ClaudeCodeAdapter(AgentAdapter):
    agent_id: str = "claude"
    display_name: str = "Claude Code"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        allowed_tools = ",".join(
            [
                "Read",
                "LS",
                "Glob",
                "Grep",
                "Edit",
                "Write",
                "Bash(git status:*)",
                "Bash(git diff:*)",
                "Bash(python *)",
                "Bash(python3 *)",
                "Bash(uv run *)",
                "Bash(uv venv *)",
                "Bash(uv pip install *)",
                "Bash(pytest *)",
            ]
        )
        return [
            "claude",
            "-p",
            context.prompt_text,
            "--append-system-prompt-file",
            str(context.prompt_file),
            "--permission-mode",
            "acceptEdits",
            "--allowedTools",
            allowed_tools,
            "--max-turns",
            str(context.max_turns),
            "--output-format",
            "json",
        ]


@dataclass(frozen=True)
class CortexAdapter(AgentAdapter):
    agent_id: str = "cortex"
    display_name: str = "Cortex"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        return [
            "cortex",
            "-p",
            f"{context.prompt_text}\n\nTask file: {context.prompt_file}",
        ]


@dataclass(frozen=True)
class OpenCodeAdapter(AgentAdapter):
    agent_id: str = "opencode"
    display_name: str = "OpenCode"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        return [
            "opencode",
            "run",
            context.prompt_text,
            "--file",
            str(context.prompt_file),
            "--agent",
            "build",
        ]


@dataclass(frozen=True)
class PiAdapter(AgentAdapter):
    agent_id: str = "pi"
    display_name: str = "Pi Coding Agent"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        return [
            "pi",
            "--print",
            context.prompt_text,
            f"@{context.prompt_file}",
        ]


@dataclass(frozen=True)
class HermesAdapter(AgentAdapter):
    agent_id: str = "hermes"
    display_name: str = "Hermes Agent"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        toolsets = ",".join(context.toolsets)
        return [
            "hermes",
            "chat",
            "-Q",
            "--source",
            "agent-orchestrator",
            "--toolsets",
            toolsets,
            "-q",
            f"{context.prompt_text}\n\nTask file: {context.prompt_file}",
        ]


@dataclass(frozen=True)
class CodexAdapter(AgentAdapter):
    agent_id: str = "codex"
    display_name: str = "OpenAI Codex"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        return ["codex", "exec", "--cd", str(context.workspace), context.prompt_text]


@dataclass(frozen=True)
class NoopAdapter(AgentAdapter):
    agent_id: str = "noop"
    display_name: str = "No-op worker"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        return [
            "python3",
            "-c",
            "from pathlib import Path; print(Path('TASK.md').read_text()[:500])",
        ]


@dataclass(frozen=True)
class NoopValidatorAdapter(AgentAdapter):
    agent_id: str = "noop-validator"
    display_name: str = "No-op validator"

    def build_command(self, context: AgentCommandContext) -> list[str]:
        return [
            "python3",
            "-c",
            (
                "import json; "
                "open('validator.json','w').write(json.dumps({"
                "'summary':'noop validator',"
                "'verdicts':[],"
                "'repair_required':False,"
                "'repair_instructions':''}))"
            ),
        ]


_ADAPTERS: dict[str, AgentAdapter] = {
    adapter.agent_id: adapter
    for adapter in (
        ClaudeCodeAdapter(),
        CortexAdapter(),
        OpenCodeAdapter(),
        PiAdapter(),
        HermesAdapter(),
        CodexAdapter(),
        NoopAdapter(),
        NoopValidatorAdapter(),
    )
}


def supported_agent_ids() -> tuple[str, ...]:
    """Return supported adapter identifiers in stable display order."""
    return tuple(_ADAPTERS)


def get_agent_adapter(agent: str) -> AgentAdapter:
    """Return the adapter for ``agent`` or raise a helpful error."""
    try:
        return _ADAPTERS[agent]
    except KeyError as exc:
        supported = ", ".join(supported_agent_ids())
        raise ValueError(f"unsupported agent: {agent}; supported agents: {supported}") from exc


def _normalize_template_argv(argv: list[str]) -> list[str]:
    """Make shell-style leading env assignments executable with shell=False."""
    assignments: list[str] = []
    while argv and _ENV_ASSIGNMENT.match(argv[0]):
        assignments.append(argv.pop(0))
    if assignments:
        return ["env", *assignments, *argv]
    return argv


def build_agent_command(
    agent: str,
    workspace: Path,
    prompt_file: Path,
    *,
    max_turns: int,
    command_template: str | None = None,
    toolsets: tuple[str, ...] = ("terminal", "file"),
) -> list[str]:
    """Return argv for a supported coding-agent adapter.

    ``command_template`` remains the escape hatch for local installs whose CLI
    shape differs from the built-in adapter defaults.
    """
    context = AgentCommandContext(workspace=workspace, prompt_file=prompt_file, max_turns=max_turns, toolsets=toolsets)
    if command_template:
        argv = shlex.split(command_template.format(**context.template_values()))
        return _normalize_template_argv(argv)
    return get_agent_adapter(agent).build_command(context)
