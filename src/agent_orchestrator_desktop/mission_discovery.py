"""Mission discovery helpers for the desktop UI."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from agent_orchestrator.commands.mission import list_mission_summaries
from agent_orchestrator.core.mission.state import MissionStateError

_PRUNED_DIR_NAMES = {
    ".cache",
    ".git",
    ".hg",
    ".svn",
    ".Trash",
    "__pycache__",
    "Library",
    "node_modules",
    "target",
}
_PRUNED_ABSOLUTE_PATHS = {
    Path("/Applications"),
    Path("/Library"),
    Path("/Network"),
    Path("/System"),
    Path("/Volumes"),
    Path("/bin"),
    Path("/cores"),
    Path("/dev"),
    Path("/etc"),
    Path("/opt"),
    Path("/private"),
    Path("/sbin"),
    Path("/tmp"),
    Path("/usr"),
    Path("/var"),
}


def discover_mission_roots(
    scan_roots: Iterable[Path] | None = None,
    *,
    max_depth: int = 9,
    max_roots: int = 200,
) -> dict[str, object]:
    """Find `_missions` directories and summarize their missions."""

    roots = list(scan_roots or _default_scan_roots())
    seen_roots: set[Path] = set()
    discovered: list[dict[str, object]] = []
    skipped: list[dict[str, str]] = []

    for root in roots:
        for mission_root in _iter_mission_roots(root.expanduser(), max_depth=max_depth):
            resolved = mission_root.resolve()
            if resolved in seen_roots:
                continue
            seen_roots.add(resolved)
            try:
                missions = list_mission_summaries(resolved)
            except (MissionStateError, OSError, ValueError) as exc:
                skipped.append({"root": str(resolved), "reason": str(exc)})
                continue
            if not missions:
                continue
            discovered.append(
                {
                    "root": str(resolved),
                    "projectPath": str(resolved.parent),
                    "projectName": resolved.parent.name,
                    "missionCount": len(missions),
                    "missions": missions,
                }
            )
            if len(discovered) >= max_roots:
                return {
                    "roots": discovered,
                    "skipped": skipped,
                    "truncated": True,
                    "scanRoots": [str(path) for path in roots],
                }

    return {
        "roots": discovered,
        "skipped": skipped,
        "truncated": False,
        "scanRoots": [str(path) for path in roots],
    }


def _default_scan_roots() -> tuple[Path, ...]:
    if Path("/").exists():
        return (Path("/"),)
    return (Path.home(),)


def _iter_mission_roots(root: Path, *, max_depth: int) -> Iterable[Path]:
    try:
        resolved_root = root.resolve()
    except OSError:
        return
    if _should_prune(resolved_root):
        return
    stack: list[tuple[Path, int]] = [(resolved_root, 0)]
    while stack:
        current, depth = stack.pop()
        if current.name == "_missions":
            yield current
            continue
        if depth >= max_depth:
            continue
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in reversed(entries):
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            path = Path(entry.path)
            if _should_prune(path):
                continue
            stack.append((path, depth + 1))


def _should_prune(path: Path) -> bool:
    if path.name in _PRUNED_DIR_NAMES:
        return True
    return path in _PRUNED_ABSOLUTE_PATHS
