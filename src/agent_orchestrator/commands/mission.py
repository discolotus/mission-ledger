"""Command handlers for mission-oriented CLI commands."""

from __future__ import annotations

import datetime
import json
import os
import queue
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, TextIO

from agent_orchestrator.core.config import ConfigError, load_orchestrator_config
from agent_orchestrator.core.mission.artifacts import (
    MissionArtifactError,
    approve_mission_plan,
    write_mission_artifacts,
)
from agent_orchestrator.core.mission.report import render_status_markdown
from agent_orchestrator.core.mission.runner import MissionRunSummary
from agent_orchestrator.core.mission.state import MissionStateError, MissionStateStore
from agent_orchestrator.core.models import MissionDiscussionPacket
from agent_orchestrator.core.operator.report import render_operator_report
from agent_orchestrator.core.operator_reply import build_operator_reply_callable
from agent_orchestrator.core.planning import (
    build_deterministic_plan,
    build_goal_from_discussion,
    render_plan_markdown,
)
from agent_orchestrator.core.prompt_bundle import load_prompt_provenance
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.github import GitHubError
from agent_orchestrator.issue_sources.linear import LinearError
from agent_orchestrator.issue_sources.mission_mirror import build_mission_tracker_mirrors
from agent_orchestrator.merge.queue import detect_conflict_sets

RunMissionCallable = Callable[..., MissionRunSummary]

_DEFAULT_CONFIG_CANDIDATES = (
    Path(".orchestrator/orchestrator.yaml"),
    Path(".orchestrator/orchestrator.yml"),
    Path(".orchestrator/orchestrator.json"),
    Path("orchestrator.yaml"),
    Path("orchestrator.yml"),
    Path("orchestrator.json"),
    Path(".orchestrator.yaml"),
    Path(".orchestrator.yml"),
    Path(".orchestrator.json"),
    Path(".agent-orchestrator.yaml"),
    Path(".agent-orchestrator.yml"),
    Path(".agent-orchestrator.json"),
)
_CANONICAL_MISSION_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def plan_mission_command(
    args: Any,
    *,
    github_client_cls: type[Any],
    linear_client_cls: type[Any],
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """Create or render a mission plan from a local or tracker-backed source."""

    if args.mode == "agent":
        print("agent planner mode is not wired yet; use --mode deterministic", file=stderr)
        return 2
    try:
        loaded_config = load_orchestrator_config(args.config) if args.config else None
        prompt_provenance = (
            load_prompt_provenance(loaded_config.prompt_bundle) if loaded_config else None
        )
        discussion = None
        mission_id = args.mission_id
        if args.goal_file:
            goal = args.goal_file.read_text(encoding="utf-8")
            mission_id = _resolve_plan_mission_id(mission_id, goal, source_path=args.goal_file)
            source_ref = str(args.goal_file)
        elif args.discussion_file:
            discussion = MissionDiscussionPacket.from_json(
                json.loads(args.discussion_file.read_text(encoding="utf-8"))
            )
            mission_id = _resolve_plan_mission_id(
                mission_id,
                build_goal_from_discussion(discussion),
                discussion_id=discussion.mission_id,
            )
            if discussion.mission_id != mission_id:
                raise ValueError("discussion_file mission_id must match --mission-id")
            goal = build_goal_from_discussion(discussion)
            source_ref = f"discussion:{args.discussion_file}"
        elif args.github_issue:
            repo, number = _parse_github_issue_ref(args.github_issue)
            mission_id = _resolve_plan_mission_id(
                mission_id,
                f"{repo} issue {number}",
                source_hint=f"{repo}-{number}",
            )
            discussion = github_client_cls(repo).get_issue_discussion(
                number,
                mission_id=mission_id,
            )
            goal = build_goal_from_discussion(discussion)
            source_ref = f"github_import:{repo}#{number}"
        else:
            mission_id = _resolve_plan_mission_id(
                mission_id,
                str(args.linear_issue),
                source_hint=str(args.linear_issue),
            )
            discussion = linear_client_cls.from_env().get_issue_discussion(
                args.linear_issue,
                mission_id=mission_id,
            )
            goal = build_goal_from_discussion(discussion)
            source_ref = f"linear_import:{args.linear_issue}"
        planned = build_deterministic_plan(
            goal,
            mission_id=mission_id,
            source=source_ref,
            discussion=discussion,
            prompt_provenance=prompt_provenance,
        )
        if args.write:
            path = write_mission_artifacts(args.mission_root, planned, force=args.force)
            status = (
                "needs_clarification"
                if planned.plan.status == "needs_clarification"
                else "planned"
            )
            print(
                json.dumps({"mission_id": mission_id, "path": str(path), "status": status}),
                file=stdout,
            )
        else:
            print(render_plan_markdown(planned), file=stdout)
        return 0
    except (
        OSError,
        MissionArtifactError,
        ValueError,
        ConfigError,
        GitHubError,
        LinearError,
    ) as exc:
        print(f"plan-mission error: {exc}", file=stderr)
        return 2


def approve_mission_plan_command(args: Any, *, stdout: TextIO, stderr: TextIO) -> int:
    """Record explicit approval for a mission plan."""

    try:
        approval = approve_mission_plan(
            args.mission_root,
            args.mission_id,
            approved_by=args.approved_by,
            notes=args.notes,
            allow_empty_contract=args.allow_empty_contract,
        )
    except (MissionArtifactError, ValueError) as exc:
        print(f"approve-mission-plan error: {exc}", file=stderr)
        return 2
    print(json.dumps({"mission_id": args.mission_id, "approval": approval.to_json()}), file=stdout)
    return 0


def publish_mission_trackers_command(args: Any, *, stdout: TextIO, stderr: TextIO) -> int:
    """Plan or persist tracker mirror records for an approved mission."""

    try:
        store = MissionStateStore(args.mission_root, args.mission_id)
        mission = store.load_mission()
        if not mission.get("approved") and mission.get("status") != "approved":
            raise MissionStateError("tracker mirror publication requires an approved mission")
        mirrors = build_mission_tracker_mirrors(
            mission,
            store.load_milestones(),
            store.load_feature_tasks(),
            store.load_validation_contract(),
            target=args.target,
            discovered_issues=store.load_discovered_issues(),
        )
        status = "dry_run"
        if not args.dry_run:
            mission["tracker_mirrors"] = [mirror.to_json() for mirror in mirrors]
            store.save_mission(mission)
            status = "recorded"
    except (MissionStateError, ValueError) as exc:
        print(f"publish-mission-trackers error: {exc}", file=stderr)
        return 2
    print(
        json.dumps(
            {
                "mission_id": args.mission_id,
                "status": status,
                "tracker_mirrors": [m.to_json() for m in mirrors],
            },
            indent=2,
        ),
        file=stdout,
    )
    return 0


def start_mission_command(
    args: Any,
    *,
    runner: RunMissionCallable,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """Plan, approve, and optionally run a new mission from one short command."""

    try:
        goal, mission_id, source_ref, discussion = _resolve_start_source(args)
        config_path = _resolve_optional_config_arg(args.config)
        loaded_for_run = None
        if args.run:
            config_path = _resolve_config_arg(args.config)
            loaded_for_run = load_orchestrator_config(config_path)
        loaded_for_plan = loaded_for_run
        if loaded_for_plan is None and config_path is not None:
            loaded_for_plan = load_orchestrator_config(config_path)
        prompt_provenance = (
            load_prompt_provenance(loaded_for_plan.prompt_bundle)
            if loaded_for_plan
            else None
        )
        planned = build_deterministic_plan(
            goal,
            mission_id=mission_id,
            source=source_ref,
            discussion=discussion,
            prompt_provenance=prompt_provenance,
        )
        mission_dir = write_mission_artifacts(
            args.mission_root,
            planned,
            force=args.force,
        )
        approved_by = args.approved_by or os.environ.get("USER") or "operator"
        approval = approve_mission_plan(
            args.mission_root,
            mission_id,
            approved_by=approved_by,
            notes=args.notes,
            allow_empty_contract=args.allow_empty_contract,
        )
        run_summary = None
        if args.run:
            if loaded_for_run is None:
                raise ValueError("start run requires an orchestrator config")
            loaded = loaded_for_run
            runs_db = args.runs_db or (_default_mission_runs_db(loaded) if args.tui else None)
            run_recorder = _run_store_recorder(runs_db) if runs_db is not None else None
            if args.tui:
                run_summary = _run_mission_with_tui(
                    mission_root=args.mission_root,
                    mission_id=mission_id,
                    config=loaded,
                    max_feature_runs=args.max_feature_runs,
                    dry_run=False,
                    runs_db=runs_db,
                    run_recorder=run_recorder,
                    runner=runner,
                    operator_reply=build_operator_reply_callable(args.operator_reply_command),
                )
            else:
                run_summary = runner(
                    mission_root=args.mission_root,
                    mission_id=mission_id,
                    config=loaded,
                    max_feature_runs=args.max_feature_runs,
                    dry_run=False,
                    run_recorder=run_recorder,
                )
        payload: dict[str, object] = {
            "mission_id": mission_id,
            "status": "started" if run_summary is not None else "approved",
            "path": str(mission_dir),
            "approval": approval.to_json(),
        }
        if run_summary is not None:
            payload["run"] = run_summary.to_json()
        else:
            payload["next"] = (
                "ao run-mission "
                f"--mission-id {mission_id} "
                f"--mission-root {args.mission_root} "
                "--tui"
            )
        print(json.dumps(payload, indent=2), file=stdout)
        return 0
    except (
        OSError,
        MissionArtifactError,
        MissionStateError,
        ValueError,
        ConfigError,
    ) as exc:
        print(f"start error: {exc}", file=stderr)
        return 2


def run_mission_command(
    args: Any,
    *,
    runner: RunMissionCallable,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """Advance an approved mission by delegating to the mission runner."""

    try:
        config_path = _resolve_config_arg(args.config)
        loaded = load_orchestrator_config(config_path)
        runs_db = args.runs_db or (_default_mission_runs_db(loaded) if args.tui else None)
        run_recorder = _run_store_recorder(runs_db) if runs_db is not None else None
        mission_id = _resolve_mission_id_arg(args.mission_root, args.mission_id)
        if args.tui:
            summary = _run_mission_with_tui(
                mission_root=args.mission_root,
                mission_id=mission_id,
                config=loaded,
                max_feature_runs=args.max_feature_runs,
                dry_run=args.dry_run,
                runs_db=runs_db,
                run_recorder=run_recorder,
                runner=runner,
                operator_reply=build_operator_reply_callable(args.operator_reply_command),
            )
        else:
            summary = runner(
                mission_root=args.mission_root,
                mission_id=mission_id,
                config=loaded,
                max_feature_runs=args.max_feature_runs,
                dry_run=args.dry_run,
                run_recorder=run_recorder,
            )
    except (ConfigError, MissionArtifactError, ValueError, OSError) as exc:
        print(f"run-mission error: {exc}", file=stderr)
        return 2
    print(json.dumps(summary.to_json(), indent=2), file=stdout)
    return 2 if summary.message.startswith("mission is not approved") else 0


def mission_summary_command(args: Any, *, stdout: TextIO, stderr: TextIO) -> int:
    """Render a single mission summary."""

    try:
        summary = load_mission_summary(args.mission_root, args.mission_id)
    except MissionStateError as exc:
        print(f"mission-summary error: {exc}", file=stderr)
        return 2
    if args.json:
        print(json.dumps(summary, indent=2), file=stdout)
    else:
        print(summary["markdown"], file=stdout)
    return 0


def list_missions_command(args: Any, *, stdout: TextIO, stderr: TextIO) -> int:
    """List canonical local missions."""

    try:
        missions = list_mission_summaries(args.mission_root)
    except (MissionStateError, OSError) as exc:
        print(f"list-missions error: {exc}", file=stderr)
        return 2
    if args.json:
        print(json.dumps({"missions": missions}, indent=2), file=stdout)
    else:
        print(format_mission_list(missions), file=stdout)
    return 0


def operator_report_command(args: Any, *, stdout: TextIO, stderr: TextIO) -> int:
    """Render a read-only operator markdown snapshot."""

    try:
        store = _open_existing_run_store(args.runs_db)
    except FileNotFoundError as exc:
        print(str(exc), file=stderr)
        return 2
    try:
        runs = store.list_runs(limit=20)
        conflicts = detect_conflict_sets(store.changed_file_index())
    finally:
        store.close()
    missions = []
    try:
        for mission_id in args.mission_id:
            missions.append(load_mission_summary(args.mission_root, mission_id))
    except MissionStateError as exc:
        print(f"operator-report error: {exc}", file=stderr)
        return 2
    report = render_operator_report(runs=runs, missions=missions, conflicts=conflicts)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
        print(str(args.output), file=stdout)
    else:
        print(report, file=stdout)
    return 0


def load_mission_summary(mission_root: Path, mission_id: str) -> dict[str, object]:
    """Load the shared operator-facing read model for one mission."""

    store = MissionStateStore(mission_root, mission_id)
    mission = store.load_mission()
    state = store.load_mission_state()
    milestones = store.load_milestones()
    features = store.load_feature_tasks()
    assertions = store.load_validation_contract()
    issues = store.load_discovered_issues()
    combined: dict[str, Any] = {**mission, **state}
    markdown = render_status_markdown(combined, milestones, features, assertions, issues)
    return {
        "mission_id": mission_id,
        "status": combined.get("status", "planned"),
        "goal": combined.get("goal", mission.get("goal", "")),
        "current_milestone_id": combined.get("current_milestone_id"),
        "milestone_count": len(milestones),
        "feature_count": len(features),
        "blocking_issue_count": len(
            [
                i
                for i in issues
                if i.blocking and i.status not in {"resolved", "waived", "deferred", "duplicate"}
            ]
        ),
        "markdown": markdown,
    }


def list_mission_summaries(mission_root: Path) -> list[dict[str, object]]:
    """Load summaries for every canonical mission under a mission root."""

    if not mission_root.exists():
        return []
    missions: list[dict[str, object]] = []
    for mission_dir in sorted(
        (p for p in mission_root.iterdir() if p.is_dir()),
        key=lambda p: p.name,
    ):
        mission_json = mission_dir / "mission.json"
        if not mission_json.exists():
            continue
        summary = load_mission_summary(mission_root, mission_dir.name)
        state_path = mission_dir / "mission_state.json"
        status_path = mission_dir / "status.md"
        summary["path"] = str(mission_dir)
        summary["updated_at"] = _latest_mtime_iso([mission_json, state_path, status_path])
        missions.append(summary)
    return missions


def format_mission_list(missions: list[dict[str, object]]) -> str:
    """Render the compact mission list table used by CLI output."""

    if not missions:
        return "No missions found."
    lines = ["MISSION  STATUS  BLOCKERS  MILESTONES  FEATURES  UPDATED  PATH"]
    for mission in missions:
        lines.append(
            f"{mission['mission_id']}  {mission.get('status', '-')}  "
            f"{mission.get('blocking_issue_count', 0)}  {mission.get('milestone_count', 0)}  "
            f"{mission.get('feature_count', 0)}  {mission.get('updated_at') or '-'}  "
            f"{mission.get('path', '')}"
        )
    return "\n".join(lines)


def _resolve_start_source(
    args: Any,
) -> tuple[str, str, str, MissionDiscussionPacket | None]:
    source_count = sum(
        1
        for present in (
            bool(getattr(args, "goal", None)),
            bool(args.goal_file),
            bool(args.discussion_file),
        )
        if present
    )
    if source_count != 1:
        raise ValueError(
            "provide exactly one mission source: goal text, --goal-file, or --discussion-file"
        )
    if args.goal_file:
        goal = args.goal_file.read_text(encoding="utf-8")
        mission_id = _resolve_plan_mission_id(args.mission_id, goal, source_path=args.goal_file)
        return goal, mission_id, str(args.goal_file), None
    if args.discussion_file:
        discussion = MissionDiscussionPacket.from_json(
            json.loads(args.discussion_file.read_text(encoding="utf-8"))
        )
        mission_id = _resolve_plan_mission_id(
            args.mission_id,
            build_goal_from_discussion(discussion),
            discussion_id=discussion.mission_id,
        )
        if discussion.mission_id != mission_id:
            raise ValueError("discussion_file mission_id must match --mission-id")
        return (
            build_goal_from_discussion(discussion),
            mission_id,
            f"discussion:{args.discussion_file}",
            discussion,
        )
    goal_text = " ".join(args.goal).strip()
    if not goal_text:
        raise ValueError("goal text cannot be empty")
    goal = _goal_markdown_from_text(goal_text)
    mission_id = _resolve_plan_mission_id(args.mission_id, goal)
    return goal, mission_id, "start:cli-goal", None


def _goal_markdown_from_text(goal_text: str) -> str:
    if "\n" in goal_text or goal_text.lstrip().startswith("#"):
        return goal_text
    return f"# {goal_text}\n\n- [ ] {goal_text}\n"


def _resolve_plan_mission_id(
    mission_id: str | None,
    goal: str,
    *,
    source_path: Path | None = None,
    source_hint: str | None = None,
    discussion_id: str | None = None,
) -> str:
    """Return a canonical mission folder name for a new mission plan."""

    if mission_id:
        _validate_canonical_mission_id(mission_id)
        return mission_id
    if discussion_id:
        _validate_canonical_mission_id(discussion_id)
        return discussion_id
    default = _default_mission_id_from_text(goal, source_path=source_path, source_hint=source_hint)
    if not default:
        raise ValueError(
            "--mission-id is required because no default mission name could be inferred"
        )
    return default


def _validate_canonical_mission_id(mission_id: str) -> None:
    if not _CANONICAL_MISSION_ID_RE.match(mission_id):
        suggestion = _slug_text(mission_id)
        suffix = f"; suggested: {suggestion}" if suggestion else ""
        raise ValueError(
            "mission_id must be a lowercase folder-safe slug using only a-z, 0-9, and '-'"
            f"{suffix}"
        )


def _default_mission_id_from_text(
    text: str,
    *,
    source_path: Path | None = None,
    source_hint: str | None = None,
) -> str:
    candidates: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            if heading:
                candidates.append(heading)
                break
    if source_hint:
        candidates.append(source_hint)
    if source_path is not None:
        candidates.append(source_path.stem)
    candidates.append(text[:80])
    for candidate in candidates:
        slug = _slug_text(candidate)
        if slug:
            return slug
    return ""


def _slug_text(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    slug = re.sub(r"-+", "-", slug)
    return slug[:80].strip("-")


def _parse_github_issue_ref(value: str) -> tuple[str, int]:
    """Parse owner/repo#number for explicit tracker import planning."""

    if "#" not in value:
        raise ValueError("--github-issue must use owner/repo#number")
    repo, number_text = value.rsplit("#", 1)
    repo = repo.strip()
    number_text = number_text.strip()
    if not repo or "/" not in repo or not number_text.isdigit():
        raise ValueError("--github-issue must use owner/repo#number")
    return repo, int(number_text)


def _mission_id_candidates(mission_root: Path) -> list[str]:
    if not mission_root.exists():
        return []
    return sorted(
        path.name
        for path in mission_root.iterdir()
        if path.is_dir() and (path / "mission.json").exists()
    )


def _resolve_mission_id_arg(mission_root: Path, mission_id: str | None) -> str:
    """Return explicit mission_id, or infer it when mission_root has exactly one mission."""

    if mission_id:
        return mission_id
    if not mission_root.exists():
        raise ValueError(
            f"--mission-id is required because mission root does not exist: {mission_root}"
        )
    candidates = _mission_id_candidates(mission_root)
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ValueError(
            f"--mission-id is required because no missions were found in {mission_root}"
        )
    raise ValueError(
        "--mission-id is required because multiple missions were found in "
        f"{mission_root}: {', '.join(candidates)}"
    )


def _resolve_config_arg(config_path: Path | None) -> Path:
    """Return explicit config path, or infer a standard config path from cwd."""

    resolved = _resolve_optional_config_arg(config_path)
    if resolved is not None:
        return resolved
    searched = ", ".join(str(path) for path in _DEFAULT_CONFIG_CANDIDATES)
    raise ValueError(
        f"--config is required because no orchestrator config was found; searched: {searched}"
    )


def _resolve_optional_config_arg(config_path: Path | None) -> Path | None:
    """Return explicit/auto-detected config path, or None when no standard config exists."""

    if config_path is not None:
        return config_path
    for candidate in _DEFAULT_CONFIG_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def _default_mission_runs_db(config: Any) -> Path | None:
    workspace_root = getattr(getattr(config, "repo", None), "workspace_root", None)
    if workspace_root is None:
        return None
    return Path(workspace_root) / "runs.db"


def _run_store_recorder(runs_db: Path) -> Callable[[Any], None]:
    def _record(result: Any) -> None:
        store = RunStore(runs_db.resolve())
        try:
            store.record_run(result.run_dir.name, result)
        finally:
            store.close()

    return _record


def _run_mission_with_tui(
    *,
    mission_root: Path,
    mission_id: str,
    config: Any,
    max_feature_runs: int,
    dry_run: bool,
    runs_db: Path | None,
    run_recorder: Any,
    runner: RunMissionCallable,
    operator_reply: Callable[[str], str] | None = None,
) -> Any:
    """Run mission execution in the background while Mission Control owns the terminal."""

    result_queue: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=1)
    run_lock = threading.Lock()

    def _invoke_runner() -> Any:
        return runner(
            mission_root=mission_root,
            mission_id=mission_id,
            config=config,
            max_feature_runs=max_feature_runs,
            dry_run=dry_run,
            run_recorder=run_recorder,
        )

    def _run_initial_slice() -> Any:
        with run_lock:
            return _invoke_runner()

    def _start_next_slice() -> str:
        if not run_lock.acquire(blocking=False):
            return "Mission runner is already active."
        try:
            summary = _invoke_runner()
        finally:
            run_lock.release()
        status = getattr(summary, "status", "")
        message = getattr(summary, "message", "")
        if status and message:
            return f"{status}: {message}"
        return str(message or status or "Mission slice finished.")

    def _worker() -> None:
        try:
            result_queue.put(("ok", _run_initial_slice()))
        except BaseException as exc:  # pragma: no cover - re-raised in caller thread.
            result_queue.put(("error", exc))

    thread = threading.Thread(target=_worker, name=f"ao-run-mission-{mission_id}", daemon=False)
    thread.start()
    try:
        from agent_orchestrator_tui import mission_control as mission_control_tui

        tui_kwargs = {
            "mission_root": mission_root,
            "mission_id": mission_id,
            "runs_db": runs_db,
        }
        if operator_reply is not None:
            tui_kwargs["operator_reply"] = operator_reply
        tui_kwargs["start_mission"] = _start_next_slice
        mission_control_tui.run_mission_control_tui(**tui_kwargs)
    finally:
        thread.join()

    status, value = result_queue.get()
    if status == "error":
        raise value
    return value


def _latest_mtime_iso(paths: list[Path]) -> str | None:
    existing = [path for path in paths if path.exists()]
    if not existing:
        return None
    latest = max(path.stat().st_mtime for path in existing)
    return datetime.datetime.fromtimestamp(latest, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _open_existing_run_store(path: Path) -> RunStore:
    resolved = path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"runs DB does not exist: {resolved}")
    return RunStore(resolved)
