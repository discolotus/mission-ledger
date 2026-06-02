"""Merge-conflict repair packet rendering."""

from __future__ import annotations

import json
from pathlib import Path


def write_conflict_packet(
    *,
    merge_dir: Path,
    run_id: str,
    base_ref: str,
    patch_path: Path,
    conflict_files: tuple[str, ...],
    git_status: str,
    command_output: str,
) -> tuple[Path, Path]:
    """Write machine- and human-readable repair instructions for a failed landing."""

    merge_dir.mkdir(parents=True, exist_ok=True)
    packet = {
        "run_id": run_id,
        "base_ref": base_ref,
        "patch_path": str(patch_path),
        "conflict_files": list(conflict_files),
        "git_status": git_status,
        "command_output": command_output,
    }
    packet_path = merge_dir / "conflict-packet.json"
    packet_path.write_text(json.dumps(packet, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    repair_path = merge_dir / "REPAIR_TASK.md"
    repair_path.write_text(
        "\n".join(
            [
                f"# Repair merge conflict for {run_id}",
                "",
                f"Base ref: `{base_ref}`",
                f"Patch: `{patch_path}`",
                "",
                "## Conflict files",
                *(f"- `{path}`" for path in conflict_files),
                "",
                "## Instructions",
                "1. Start from the integration workspace and inspect the conflict files above.",
                "2. Repair only conflict-related files unless the operator explicitly expands scope.",
                "3. Re-run the landing validation commands after the repair.",
                "4. Record the repair proof next to this packet before asking the merge queue to continue.",
                "",
                "## Git status",
                "```text",
                git_status.strip(),
                "```",
                "",
                "## Command output",
                "```text",
                command_output.strip(),
                "```",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return packet_path, repair_path
