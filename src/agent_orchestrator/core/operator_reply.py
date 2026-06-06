"""Non-interactive operator reply command support."""

from __future__ import annotations

import json
import os
import selectors
import shlex
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_orchestrator.core.mission.state import MissionStateError, MissionStateStore
from agent_orchestrator.core.operator_chat import (
    bundled_pi_operator_skill_path,
    bundled_pi_prompt_templates_path,
)
from agent_orchestrator.core.run_store import RunStore

DEFAULT_PI_REPLY_TIMEOUT_SECONDS = 180.0
DEFAULT_PI_REPLY_TOOLS = ("read", "grep", "find", "ls")
_CHAT_LOG_FILENAME = "operator-chat.jsonl"
_INACTIVE_ISSUE_STATUSES = {"resolved", "waived", "deferred", "duplicate"}


def build_operator_reply_callable(command: str | None) -> Callable[[str], str] | None:
    """Build a reply function that sends chat messages to a command on stdin."""

    if command is None:
        return None
    argv = shlex.split(command)
    if not argv:
        raise ValueError("--operator-reply-command must not be empty")

    def reply(message: str) -> str:
        try:
            completed = subprocess.run(
                argv,
                input=message,
                text=True,
                capture_output=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"operator reply command executable not found: {argv[0]}"
            ) from exc
        if completed.returncode != 0:
            details = (completed.stderr or completed.stdout).strip()
            if not details:
                details = f"exit {completed.returncode}"
            raise RuntimeError(f"operator reply command failed: {details}")
        return completed.stdout.strip()

    return reply


def build_operator_reply_from_config_or_default(
    *,
    command: str | None,
    operator_config: Any,
    mission_root: Path,
    mission_id: str | None,
    runs_db: Path | None = None,
    run_limit: int = 5,
    repo_path: Path | None = None,
    config_path: Path | None = None,
) -> Callable[[str], str]:
    """Build the Mission Control reply backend from CLI/config/defaults."""

    configured_command = command or getattr(operator_config, "reply_command", None)
    explicit = build_operator_reply_callable(configured_command)
    if explicit is not None:
        return explicit

    backend = str(getattr(operator_config, "reply_backend", "pi") or "pi")
    if backend == "local":
        return build_local_operator_reply_callable(
            mission_root=mission_root,
            mission_id=mission_id,
            runs_db=runs_db,
            run_limit=run_limit,
        )

    if backend == "pi":
        pi_reply = build_pi_operator_reply_callable(
            mission_root=mission_root,
            mission_id=mission_id,
            runs_db=runs_db,
            run_limit=run_limit,
            repo_path=repo_path,
            config_path=config_path,
            provider=getattr(operator_config, "reply_provider", None),
            model=getattr(operator_config, "reply_model", None),
            pi_executable=getattr(operator_config, "reply_executable", None) or "pi",
            timeout_seconds=getattr(
                operator_config,
                "reply_timeout_seconds",
                DEFAULT_PI_REPLY_TIMEOUT_SECONDS,
            ),
        )
        if pi_reply is not None:
            return pi_reply

    return build_local_operator_reply_callable(
        mission_root=mission_root,
        mission_id=mission_id,
        runs_db=runs_db,
        run_limit=run_limit,
    )


def build_pi_operator_reply_command(
    *,
    prompt: str,
    system_prompt: str,
    model: str | None,
    provider: str | None,
    toolsets: tuple[str, ...] = DEFAULT_PI_REPLY_TOOLS,
    pi_executable: str = "pi",
) -> list[str]:
    """Build the non-interactive Pi command for one TUI chat reply."""

    command = [pi_executable]
    if provider:
        command.extend(["--provider", provider])
    if model:
        command.extend(["--model", model])
    command.extend(
        [
            "--no-extensions",
            "--no-skills",
            "--no-session",
            "--append-system-prompt",
            system_prompt,
            "--prompt-template",
            str(bundled_pi_prompt_templates_path()),
            "--skill",
            str(bundled_pi_operator_skill_path()),
        ]
    )
    if toolsets:
        command.extend(["--tools", ",".join(toolsets)])
    else:
        command.append("--no-tools")
    command.extend(["--print", prompt])
    return command


def build_pi_operator_reply_callable(
    *,
    mission_root: Path,
    mission_id: str | None,
    runs_db: Path | None = None,
    run_limit: int = 5,
    repo_path: Path | None = None,
    config_path: Path | None = None,
    provider: str | None = None,
    model: str | None = None,
    pi_executable: str = "pi",
    timeout_seconds: float | None = DEFAULT_PI_REPLY_TIMEOUT_SECONDS,
) -> Callable[[str], str] | None:
    """Build an embedded Pi reply backend, returning None when Pi is unavailable."""

    resolved_executable = shutil.which(pi_executable)
    if resolved_executable is None:
        return None
    cwd = repo_path if repo_path is not None and repo_path.exists() else None

    def reply(message: str) -> str:
        selected_mission_id = _resolve_reply_mission_id(mission_root, mission_id)
        prompt = _build_pi_reply_prompt(
            message=message,
            mission_root=mission_root,
            mission_id=selected_mission_id,
            runs_db=runs_db,
            run_limit=run_limit,
            repo_path=repo_path,
            config_path=config_path,
        )
        command = build_pi_operator_reply_command(
            prompt=prompt,
            system_prompt=_pi_reply_system_prompt(),
            model=model,
            provider=provider,
            pi_executable=resolved_executable,
        )
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout_seconds,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"Pi reply backend executable not found: {resolved_executable}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"Pi reply backend timed out after {timeout_seconds:g} seconds"
            ) from exc
        if completed.returncode != 0:
            details = (completed.stderr or completed.stdout).strip()
            if not details:
                details = f"exit {completed.returncode}"
            raise RuntimeError(f"Pi reply backend failed: {details}")
        return completed.stdout.strip()

    def stream(message: str, on_delta: Callable[[str], None]) -> str:
        selected_mission_id = _resolve_reply_mission_id(mission_root, mission_id)
        prompt = _build_pi_reply_prompt(
            message=message,
            mission_root=mission_root,
            mission_id=selected_mission_id,
            runs_db=runs_db,
            run_limit=run_limit,
            repo_path=repo_path,
            config_path=config_path,
        )
        command = build_pi_operator_reply_command(
            prompt=prompt,
            system_prompt=_pi_reply_system_prompt(),
            model=model,
            provider=provider,
            pi_executable=resolved_executable,
        )
        return _stream_subprocess_stdout(
            command,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
            on_delta=on_delta,
            error_prefix="Pi reply backend",
        ).strip()

    reply.stream = stream  # type: ignore[attr-defined]
    return reply


def build_local_operator_reply_callable(
    *,
    mission_root: Path,
    mission_id: str | None,
    runs_db: Path | None = None,
    run_limit: int = 5,
) -> Callable[[str], str]:
    """Build the built-in Mission Control reply backend."""

    def reply(message: str) -> str:
        selected_mission_id = _resolve_reply_mission_id(mission_root, mission_id)
        if selected_mission_id is None:
            return (
                "I saved your message, but I need a mission selected before I can "
                "answer with mission context."
            )
        try:
            store = MissionStateStore(mission_root, selected_mission_id)
            mission = store.load_mission()
            state = store.load_mission_state()
            milestones = store.load_milestones()
            features = store.load_feature_tasks()
            issues = store.load_discovered_issues()
        except (MissionStateError, OSError, ValueError) as exc:
            return f"I could not load mission context for `{selected_mission_id}`: {exc}"

        status = str(state.get("status") or mission.get("status") or "planned")
        current_feature_id = str(state.get("current_feature_task_id") or "")
        current_feature = next(
            (feature for feature in features if feature.feature_task_id == current_feature_id),
            None,
        )
        if current_feature is None:
            current_feature = next(
                (
                    feature
                    for wanted in ("running", "needs_repair", "planned", "pending")
                    for feature in features
                    if feature.status == wanted
                ),
                None,
            )
        blocking_count = sum(
            1
            for issue in issues
            if issue.blocking and issue.status not in _INACTIVE_ISSUE_STATUSES
        )
        passed = sum(1 for feature in features if feature.status == "passed")
        latest_run = _latest_reply_run(runs_db, selected_mission_id, run_limit=run_limit)
        next_action = str(
            state.get("next_recommended_action")
            or mission.get("next_recommended_action")
            or "Continue from the first non-passed feature or resolve blocking issues."
        )

        lines = [
            f"Mission `{selected_mission_id}` is `{status}`.",
            f"Progress: {passed}/{len(features)} feature tasks passed; blockers: {blocking_count}.",
        ]
        if current_feature is not None:
            milestone = next(
                (item for item in milestones if item.milestone_id == current_feature.milestone_id),
                None,
            )
            milestone_text = f" in `{milestone.milestone_id}`" if milestone else ""
            lines.append(
                f"Current/next feature: `{current_feature.feature_task_id}` "
                f"`{current_feature.status}`{milestone_text} — {current_feature.title}"
            )
        if latest_run is not None:
            run_dir = latest_run.get("run_dir")
            lines.append(
                f"Latest run: `{latest_run.get('run_id')}` "
                f"`{latest_run.get('status')}` for "
                f"`{latest_run.get('feature_task_id') or latest_run.get('external_id')}`."
            )
            if _asks_about_logs(message) and run_dir:
                lines.append(f"Run logs: {run_dir}")
        lines.append(f"Next: {next_action}")
        return "\n".join(lines)

    return reply


def _stream_subprocess_stdout(
    command: list[str],
    *,
    cwd: Path | None,
    timeout_seconds: float | None,
    on_delta: Callable[[str], None],
    error_prefix: str,
) -> str:
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"{error_prefix} executable not found: {command[0]}") from exc

    assert process.stdout is not None
    assert process.stderr is not None
    selector = selectors.DefaultSelector()
    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []
    streams = {
        process.stdout.fileno(): ("stdout", stdout_chunks),
        process.stderr.fileno(): ("stderr", stderr_chunks),
    }
    for pipe in (process.stdout, process.stderr):
        os.set_blocking(pipe.fileno(), False)
        selector.register(pipe, selectors.EVENT_READ)

    deadline = time.monotonic() + timeout_seconds if timeout_seconds is not None else None
    timed_out = False
    try:
        while selector.get_map():
            if deadline is not None and time.monotonic() > deadline:
                timed_out = True
                process.kill()
            timeout = 0.1
            if deadline is not None:
                timeout = max(0.0, min(timeout, deadline - time.monotonic()))
            events = selector.select(timeout=timeout)
            if not events and timed_out:
                break
            for key, _mask in events:
                fd = key.fileobj.fileno()
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    continue
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                text = chunk.decode("utf-8", errors="replace")
                stream_name, bucket = streams[fd]
                bucket.append(text)
                if stream_name == "stdout":
                    on_delta(text)
    finally:
        selector.close()
    return_code = process.wait()
    stdout = "".join(stdout_chunks)
    stderr = "".join(stderr_chunks)
    if timed_out:
        raise RuntimeError(f"{error_prefix} timed out after {timeout_seconds:g} seconds")
    if return_code != 0:
        details = (stderr or stdout).strip() or f"exit {return_code}"
        raise RuntimeError(f"{error_prefix} failed: {details}")
    return stdout


def _pi_reply_system_prompt() -> str:
    return "\n".join(
        [
            "Act as the embedded Mission Control operator agent.",
            (
                "Answer the latest operator message using the supplied mission context, "
                "recent chat, recent run data, and read-only repository inspection when useful."
            ),
            (
                "Be direct, specific, and non-template. Prefer concrete commands, paths, "
                "IDs, and next steps."
            ),
            (
                "Do not edit files, approve plans, start workers, merge, commit, push, "
                "publish external updates, or run long-lived processes from chat."
            ),
            (
                "If the operator asks for an action that changes state, explain the exact "
                "command or TUI action and any preconditions instead of doing it."
            ),
            (
                "If context is missing, say what is missing and how to load it. Do not "
                "pretend a run, log, or approval exists."
            ),
        ]
    )


def _build_pi_reply_prompt(
    *,
    message: str,
    mission_root: Path,
    mission_id: str | None,
    runs_db: Path | None,
    run_limit: int,
    repo_path: Path | None,
    config_path: Path | None,
) -> str:
    lines = [
        "Latest operator message:",
        message.strip(),
        "",
        "Known paths:",
        f"- Repository: {repo_path if repo_path is not None else 'unknown'}",
        (
            "- Orchestrator config: "
            f"{config_path if config_path is not None else 'auto-detected or not loaded'}"
        ),
        f"- Mission root: {mission_root}",
        f"- Mission ID: {mission_id or 'not selected'}",
        "",
    ]
    if mission_id is None:
        lines.extend(
            [
                "Mission context:",
                (
                    "- No mission is selected. Help the operator select or create one "
                    "before making claims about state."
                ),
            ]
        )
        return "\n".join(lines)

    lines.extend(_pi_mission_context_lines(mission_root, mission_id, runs_db, run_limit))
    lines.extend(_pi_recent_chat_lines(mission_root, mission_id, limit=8))
    return "\n".join(lines)


def _pi_mission_context_lines(
    mission_root: Path,
    mission_id: str,
    runs_db: Path | None,
    run_limit: int,
) -> list[str]:
    try:
        store = MissionStateStore(mission_root, mission_id)
        mission = store.load_mission()
        state = store.load_mission_state()
        milestones = store.load_milestones()
        features = store.load_feature_tasks()
        issues = store.load_discovered_issues()
    except (MissionStateError, OSError, ValueError) as exc:
        return ["Mission context:", f"- Could not load mission context: {exc}", ""]

    status = str(state.get("status") or mission.get("status") or "planned")
    title = str(mission.get("title") or mission.get("goal") or mission_id)
    goal = str(mission.get("goal") or "")
    current_feature_id = str(state.get("current_feature_task_id") or "")
    current_milestone_id = str(state.get("current_milestone_id") or "")
    next_action = str(
        state.get("next_recommended_action")
        or mission.get("next_recommended_action")
        or "Continue from the first non-passed feature or resolve blocking issues."
    )
    passed = sum(1 for feature in features if feature.status == "passed")
    blockers = [
        issue
        for issue in issues
        if issue.blocking and issue.status not in _INACTIVE_ISSUE_STATUSES
    ]
    active_feature = next(
        (feature for feature in features if feature.feature_task_id == current_feature_id),
        None,
    )
    if active_feature is None:
        active_feature = next(
            (
                feature
                for wanted in ("running", "needs_repair", "planned", "pending")
                for feature in features
                if feature.status == wanted
            ),
            None,
        )
    milestone_lookup = {milestone.milestone_id: milestone for milestone in milestones}

    lines = [
        "Mission context:",
        f"- Title: {title}",
        f"- Status: {status}",
        f"- Current milestone: {current_milestone_id or '-'}",
        f"- Feature progress: {passed}/{len(features)} passed",
        f"- Active blockers: {len(blockers)}",
        f"- Next recommended action: {next_action}",
    ]
    if goal:
        lines.append(f"- Goal: {_clip_one_line(goal, 700)}")
    if active_feature is not None:
        milestone = milestone_lookup.get(active_feature.milestone_id)
        milestone_text = f" ({milestone.title})" if milestone else ""
        dependency_text = (
            ", ".join(active_feature.dependencies)
            if active_feature.dependencies
            else "none declared"
        )
        lines.extend(
            [
                "",
                "Active feature:",
                (
                    f"- {active_feature.feature_task_id} [{active_feature.status}] "
                    f"in {active_feature.milestone_id}{milestone_text}: "
                    f"{active_feature.title}"
                ),
                f"- Scope: {_clip_one_line(active_feature.scope, 700)}",
                f"- Dependencies: {dependency_text}",
            ]
        )
    if features:
        lines.append("")
        lines.append("Feature summary:")
        for feature in features[:15]:
            lines.append(
                f"- {feature.feature_task_id} [{feature.status}] {feature.title}"
            )
        if len(features) > 15:
            lines.append(f"- ... {len(features) - 15} more feature tasks")
    if blockers:
        lines.append("")
        lines.append("Blocking issues:")
        for issue in blockers[:8]:
            target = issue.feature_task_id or issue.milestone_id or issue.mission_id
            lines.append(
                f"- {issue.issue_id} [{issue.severity}/{issue.status}] "
                f"target={target}: {issue.title}"
            )
        if len(blockers) > 8:
            lines.append(f"- ... {len(blockers) - 8} more blockers")

    runs = _latest_reply_runs(runs_db, mission_id, run_limit=run_limit)
    if runs:
        lines.append("")
        lines.append("Recent runs:")
        for run in runs[:5]:
            lines.append(
                "- "
                f"{run.get('run_id')} [{run.get('status')}] "
                f"feature={run.get('feature_task_id') or run.get('external_id') or '-'} "
                f"agent={run.get('agent') or '-'}"
            )
        excerpt = _latest_run_log_excerpt(runs[0])
        if excerpt:
            lines.append("")
            lines.append("Latest run log excerpt:")
            lines.extend(excerpt)
    return lines + [""]


def _pi_recent_chat_lines(mission_root: Path, mission_id: str, *, limit: int) -> list[str]:
    path = mission_root / mission_id / _CHAT_LOG_FILENAME
    if not path.exists():
        return ["Recent TUI chat:", "- none", ""]
    try:
        raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ["Recent TUI chat:", "- unavailable", ""]
    messages: list[tuple[str, str]] = []
    for raw_line in raw_lines:
        if not raw_line.strip():
            continue
        try:
            payload = json.loads(raw_line)
        except json.JSONDecodeError:
            messages.append(("note", raw_line.strip()))
            continue
        if not isinstance(payload, dict):
            continue
        content = str(payload.get("content") or payload.get("message") or "").strip()
        if not content:
            continue
        role = str(payload.get("role") or "operator")
        messages.append((role, content))
    lines = ["Recent TUI chat:"]
    if not messages:
        lines.append("- none")
    else:
        for role, content in messages[-limit:]:
            lines.append(f"- {role}: {_clip_one_line(content, 500)}")
    return lines + [""]


def _latest_reply_runs(
    runs_db: Path | None,
    mission_id: str,
    *,
    run_limit: int,
) -> list[dict[str, object]]:
    if runs_db is None or not runs_db.exists():
        return []
    store = RunStore(runs_db)
    try:
        return store.list_runs_for_mission(mission_id, limit=run_limit)
    finally:
        store.close()


def _latest_run_log_excerpt(run: dict[str, object]) -> list[str]:
    raw_run_dir = run.get("run_dir")
    if not raw_run_dir:
        return []
    run_dir = Path(str(raw_run_dir))
    candidates = [
        *(sorted(run_dir.glob("agent-attempt-*.log"))[-2:] if run_dir.exists() else []),
        run_dir / "agent.log",
        run_dir / "validation.log",
        run_dir / "status.txt",
    ]
    excerpts: list[str] = []
    seen: set[Path] = set()
    for path in candidates:
        if path in seen or not path.exists() or not path.is_file():
            continue
        seen.add(path)
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        tail = lines[-25:]
        if not tail:
            continue
        excerpts.append(f"[{path.name}]")
        excerpts.extend(_clip_one_line(line, 220) for line in tail)
    return excerpts[-90:]


def _resolve_reply_mission_id(mission_root: Path, mission_id: str | None) -> str | None:
    if mission_id:
        return mission_id
    try:
        candidates = sorted(
            path.name
            for path in mission_root.iterdir()
            if path.is_dir() and (path / "mission.json").exists()
        )
    except OSError:
        return None
    if len(candidates) == 1:
        return candidates[0]
    return None


def _latest_reply_run(
    runs_db: Path | None,
    mission_id: str,
    *,
    run_limit: int,
) -> dict[str, object] | None:
    if runs_db is None or not runs_db.exists():
        return None
    store = RunStore(runs_db)
    try:
        runs = store.list_runs_for_mission(mission_id, limit=run_limit)
    finally:
        store.close()
    return runs[0] if runs else None


def _asks_about_logs(message: str) -> bool:
    lowered = message.lower()
    return any(word in lowered for word in ("log", "logs", "output", "trace", "artifact"))


def _clip_one_line(value: str, limit: int) -> str:
    normalized = " ".join(value.split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: max(0, limit - 3)] + "..."
