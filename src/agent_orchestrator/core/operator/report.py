"""Read-only operator report rendering."""

from __future__ import annotations

from collections.abc import Iterable, Mapping


def render_operator_report(
    *,
    runs: Iterable[Mapping[str, object]],
    missions: Iterable[Mapping[str, object]] = (),
    conflicts: Mapping[str, list[str]] | None = None,
) -> str:
    """Render a deterministic markdown snapshot for mission control review."""

    lines = ["# Operator Report", ""]
    run_list = list(runs)
    lines.extend(["## Runs", ""])
    if run_list:
        for run in run_list:
            lines.append(
                f"- `{run.get('run_id')}` `{run.get('status')}` issue `{run.get('issue_id')}` "
                f"profile `{run.get('policy_profile', 'unknown')}` "
                f"validator `{run.get('validator_status', 'not_run')}` behavior `{run.get('behavior_status', 'not_available')}` "
                f"changed_files `{run.get('changed_file_count', 0)}` evidence `{run.get('evidence_path', '')}`"
            )
            lines.append(f"  - run dir: `{run.get('run_dir')}`")
    else:
        lines.append("No runs recorded.")

    mission_list = list(missions)
    lines.extend(["", "## Missions", ""])
    if mission_list:
        for mission in mission_list:
            lines.append(
                f"- `{mission.get('mission_id')}` `{mission.get('status', 'unknown')}` — "
                f"{mission.get('goal') or mission.get('title') or ''}"
            )
            if mission.get("next_action"):
                lines.append(f"  - next: {mission['next_action']}")
    else:
        lines.append("No mission summaries loaded.")

    conflict_map = conflicts or {}
    lines.extend(["", "## Conflicts", ""])
    if conflict_map:
        for path in sorted(conflict_map):
            lines.append(f"- `{path}` touched by {', '.join(f'`{run_id}`' for run_id in conflict_map[path])}")
            lines.append("  - merge attempt: not recorded")
            lines.append("  - repair packet: not recorded")
    else:
        lines.append("No changed-file conflicts detected.")

    failed_validator_runs = [run for run in run_list if run.get("validator_status") == "failed"]
    lines.extend(["", "## Failed validators", ""])
    if failed_validator_runs:
        for run in failed_validator_runs:
            lines.append(f"- `{run.get('run_id')}` issue `{run.get('issue_id')}` evidence `{run.get('evidence_path', '')}`")
    else:
        lines.append("No failed validators recorded.")

    failed_behavior_runs = [run for run in run_list if run.get("behavior_status") == "failed"]
    lines.extend(["", "## Failed behavior checks", ""])
    if failed_behavior_runs:
        for run in failed_behavior_runs:
            lines.append(f"- `{run.get('run_id')}` issue `{run.get('issue_id')}` run dir `{run.get('run_dir')}`")
    else:
        lines.append("No failed behavior checks recorded.")

    lines.extend(["", "## Blocked tracker mutations", "", "No blocked tracker mutations recorded."])

    lines.extend(["", "## Next commands", ""])
    lines.append("- `list-runs --runs-db <path>` for recent run status.")
    lines.append("- `show-run --run-id <id> --runs-db <path>` for one run and evidence paths.")
    lines.append("- `mission-summary --mission-id <id> --mission-root <path>` for mission progress.")
    lines.append("- `conflicts --runs-db <path>` for changed-file overlap.")
    return "\n".join(lines) + "\n"
