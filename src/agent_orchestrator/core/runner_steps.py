"""Private runner lifecycle steps shared by worker and repair passes."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WorkspaceSnapshot:
    diff_stat: str
    changed_files: tuple[str, ...]
    diff_path: Path
    status_path: Path
    head_sha: str


def run_validation_commands(commands: tuple[str, ...], *, workspace: Path, log_file: Path) -> dict[str, int]:
    """Run host-owned validation commands and return command exit codes."""

    validation: dict[str, int] = {}
    with log_file.open("w") as validation_log:
        for validation_command in commands:
            validation_log.write(f"$ {validation_command}\n")
            completed = subprocess.run(
                validation_command,
                cwd=workspace,
                shell=True,
                text=True,
                stdout=validation_log,
                stderr=subprocess.STDOUT,
                check=False,
            )
            validation[validation_command] = completed.returncode
            validation_log.write(f"\n(exit {completed.returncode})\n\n")
    return validation


def capture_workspace_snapshot(
    *,
    workspace: Path,
    run_dir: Path,
    diff_name: str = "diff.patch",
    status_name: str = "status.txt",
    base_ref: str | None = None,
) -> WorkspaceSnapshot:
    """Capture diff, status, changed-file list, and current HEAD.

    Diff against ``base_ref`` when given so work the agent committed still
    appears in the product diff; a bare ``git diff`` only sees the working
    tree and records an empty patch for committed changes.
    """

    diff_base = [base_ref] if base_ref else []
    subprocess.run(["git", "add", "-N", "."], cwd=workspace, text=True, capture_output=True, check=False)
    diff_stat = _run_capture(["git", "diff", *diff_base, "--stat"], cwd=workspace)
    changed_raw = _run_capture(["git", "status", "--short"], cwd=workspace)
    changed_files = tuple(line[3:] for line in changed_raw.splitlines() if line.strip())
    diff_path = run_dir / diff_name
    status_path = run_dir / status_name
    diff_path.write_text(_run_capture(["git", "diff", *diff_base], cwd=workspace))
    status_path.write_text(changed_raw)
    head_sha = _run_capture(["git", "rev-parse", "HEAD"], cwd=workspace).strip()
    return WorkspaceSnapshot(
        diff_stat=diff_stat,
        changed_files=changed_files,
        diff_path=diff_path,
        status_path=status_path,
        head_sha=head_sha,
    )


def worker_status(
    *,
    exit_code: int,
    timed_out: bool,
    validation: dict[str, int],
    require_handoff: bool,
    handoff_valid: bool,
) -> str:
    """Return the host-owned worker status before optional validator gating."""

    if timed_out:
        return "timeout"
    if exit_code != 0 or not all(code == 0 for code in validation.values()):
        return "failed"
    if require_handoff and not handoff_valid:
        return "failed"
    return "pass"


def _run_capture(args: list[str], cwd: Path) -> str:
    completed = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=False)
    return completed.stdout + completed.stderr
