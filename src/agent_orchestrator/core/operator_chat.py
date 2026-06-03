"""Conversational operator shortcuts for agent-orchestrator."""

from __future__ import annotations

import shlex
import subprocess
from importlib import resources
from pathlib import Path
from typing import Literal

Backend = Literal["pi", "hermes"]

DEFAULT_PI_TOOLS = ("read", "bash", "edit", "write", "grep", "find", "ls")
DEFAULT_HERMES_TOOLSETS = ("terminal", "file", "skills", "session_search", "todo")
DEFAULT_OPERATOR_SOURCE = "agent-orchestrator-operator"


def bundled_pi_prompt_templates_path() -> Path:
    """Return the bundled Pi prompt-template directory."""

    return Path(str(resources.files("agent_orchestrator").joinpath("pi_resources/prompts")))


def bundled_pi_operator_skill_path() -> Path:
    """Return the bundled Pi operator skill directory."""

    return Path(str(resources.files("agent_orchestrator").joinpath("pi_resources/skills/ao-mission-operator")))


def default_tools_for_backend(backend: Backend) -> tuple[str, ...]:
    """Return safe operator defaults for the selected chat backend."""

    if backend == "pi":
        return DEFAULT_PI_TOOLS
    if backend == "hermes":
        return DEFAULT_HERMES_TOOLSETS
    raise ValueError(f"unsupported operator chat backend: {backend}")


def build_operator_prompt(
    *,
    config_path: Path | None,
    repo_path: Path | None,
    mission_root: Path,
    mission_id: str | None = None,
) -> str:
    """Render the bootstrap prompt for a chat-based orchestrator operator."""

    if config_path:
        config_text = str(config_path)
    else:
        config_text = (
            "auto-detect .orchestrator/orchestrator.yaml, .agent-orchestrator.yaml, "
            "or ask before creating one"
        )
    repo_text = str(repo_path) if repo_path else "the current working directory"
    mission_text = mission_id or "not selected yet; help the user choose or create one"

    return "\n".join(
        [
            "Act as the agent-orchestrator operator for this repository.",
            "",
            "Context:",
            f"- Repository: {repo_text}",
            f"- Orchestrator config: {config_text}",
            f"- Mission root: {mission_root}",
            f"- Current mission ID: {mission_text}",
            "",
            "Operating contract:",
            "- Prefer conversation-first mission intake: clarify goal, constraints, "
            "acceptance criteria, and evidence expectations.",
            "- For new mission planning, write a structured discussion packet first "
            "(`discussion.json`) with goal, context_summary, constraints, non_goals, "
            "acceptance_criteria_candidates, open_questions, assumptions, "
            "publication_intent, and provenance.",
            "- Before writing mission artifacts, run a clarification pass: ask the "
            "human to confirm or correct assumptions, answer blocking open questions, "
            "and state hard requirements for stack, persistence, background runtime, "
            "platform scope, notifications, packaging, and validation evidence.",
            "- If important questions remain unanswered, keep them in open_questions "
            "and tell the human the generated plan will be marked needs_clarification.",
            "- Use agent-orchestrator validate-config before trusting a config.",
            "- Use agent-orchestrator start for guided intake. Use start --quick only "
            "after the human has explicitly approved a specific mission shape.",
            "- Use agent-orchestrator plan-mission with --discussion-file to create "
            "reviewable mission artifacts from chat intake.",
            "- Do not run workers until the user explicitly approves the mission plan.",
            "- When approved, advance at most one feature slice at a time unless the user "
            "asks otherwise.",
            "- Keep workers in isolated orchestrator workspaces; do not mutate a dirty "
            "primary checkout.",
            "- Separate product validation, worker process health, and integration/delivery "
            "status in summaries.",
            "- Stop before external side effects such as creating PRs, publishing tracker "
            "updates, or merging unless explicitly approved.",
            "",
            "Useful commands:",
            "- agent-orchestrator start",
            "- agent-orchestrator start \"<goal>\" --mission-id <id>",
            "- agent-orchestrator start --quick \"<goal>\" --mission-id <id> --no-run",
            "- agent-orchestrator validate-config --config <config>",
            "- agent-orchestrator plan-mission --config <config> --discussion-file <discussion.json> "
            "--mission-id <id> --mission-root <root> --write",
            "- agent-orchestrator approve-mission-plan --mission-id <id> "
            "--mission-root <root> --approved-by <name>",
            "- agent-orchestrator run-mission --mission-id <id> --mission-root <root> "
            "--max-feature-runs 1",
            "- agent-orchestrator run-mission --mission-id <id> --mission-root <root> "
            "--tui",
            "- agent-orchestrator mission-summary --mission-id <id> --mission-root <root>",
        ]
    )


def build_start_operator_prompt(
    *,
    config_path: Path | None,
    repo_path: Path | None,
    mission_root: Path,
    mission_id: str | None = None,
) -> str:
    """Render the stricter guided-start prompt for new mission intake."""

    base = build_operator_prompt(
        config_path=config_path,
        repo_path=repo_path,
        mission_root=mission_root,
        mission_id=mission_id,
    )
    return "\n".join(
        [
            base,
            "",
            "Guided start contract:",
            "- Treat this as an intake interview, not a one-shot planning command.",
            "- First confirm the project folder and orchestrator config. If either is "
            "wrong or missing, help the human choose or initialize the right project.",
            "- Push back on vague goals. Ask concrete follow-up questions about the "
            "user experience, scope boundaries, data/storage, platform/runtime, "
            "failure modes, and what polished means for this project.",
            "- Require an explicit definition of done before creating mission artifacts: "
            "acceptance criteria, validation commands, behavior evidence, and non-goals.",
            "- Prefer 3-6 sharp questions over a long form. If the user gives a thin "
            "answer, name the risk and ask for the missing decision.",
            "- Do not treat the first goal text as enough to run agents. Create or update "
            "a discussion packet only after the requirements are specific enough to test.",
            "- When the packet is ready, show a short summary and ask for explicit "
            "approval before running plan-mission, approve-mission-plan, or run-mission.",
        ]
    )


def _prompt_with_query(prompt: str, query: str | None) -> str:
    return prompt if not query else f"{prompt}\n\nUser request:\n{query}"


def build_operator_chat_command(
    *,
    backend: Backend,
    prompt: str,
    model: str | None,
    provider: str | None,
    profile: str | None,
    toolsets: tuple[str, ...],
    source: str,
    query: str | None,
    executable: str | None,
) -> list[str]:
    """Build the requested operator chat backend command."""

    if backend == "pi":
        return build_pi_chat_command(
            prompt=prompt,
            model=model,
            provider=provider,
            toolsets=toolsets,
            query=query,
            pi_executable=executable or "pi",
        )
    if backend == "hermes":
        return build_hermes_chat_command(
            prompt=prompt,
            model=model,
            provider=provider,
            profile=profile,
            toolsets=toolsets,
            source=source,
            query=query,
            hermes_executable=executable or "hermes",
        )
    raise ValueError(f"unsupported operator chat backend: {backend}")


def build_pi_chat_command(
    *,
    prompt: str,
    model: str | None,
    provider: str | None,
    toolsets: tuple[str, ...],
    query: str | None,
    pi_executable: str = "pi",
) -> list[str]:
    """Build a persistent, pre-seeded Pi Coding Agent chat command."""

    command = [pi_executable]
    if provider:
        command.extend(["--provider", provider])
    if model:
        command.extend(["--model", model])
    command.append("--no-extensions")
    command.append("--no-skills")
    command.extend(["--append-system-prompt", prompt])
    command.extend(["--prompt-template", str(bundled_pi_prompt_templates_path())])
    command.extend(["--skill", str(bundled_pi_operator_skill_path())])
    if toolsets:
        command.extend(["--tools", ",".join(toolsets)])
    if query:
        command.append(f"User request:\n{query}")
    return command


def build_hermes_chat_command(
    *,
    prompt: str,
    model: str | None,
    provider: str | None,
    profile: str | None,
    toolsets: tuple[str, ...],
    source: str,
    query: str | None,
    hermes_executable: str = "hermes",
) -> list[str]:
    """Build the Hermes CLI command used for operator chat.

    Hermes currently receives the bootstrap prompt through its single-query path;
    use the Pi backend for a persistent pre-seeded interactive session.
    """

    command = [
        hermes_executable,
        "chat",
        "--source",
        source,
        "--toolsets",
        ",".join(toolsets),
    ]
    if provider:
        command.extend(["--provider", provider])
    if model:
        command.extend(["--model", model])
    if profile:
        command.extend(["--profile", profile])
    command.extend(["-q", _prompt_with_query(prompt, query)])
    return command


def shell_quote_command(command: list[str]) -> str:
    """Return a copy/paste-safe shell rendering of a command."""

    return " ".join(shlex.quote(part) for part in command)


def run_operator_chat(command: list[str]) -> int:
    """Launch the chat subprocess and return its exit code."""

    try:
        return subprocess.run(command, check=False).returncode
    except FileNotFoundError as exc:
        raise RuntimeError(
            "chat backend executable not found; install it or pass --executable"
        ) from exc
