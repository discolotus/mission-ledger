"""Git merge queue primitives."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from agent_orchestrator.merge.repair import write_conflict_packet


@dataclass(frozen=True)
class MergeAttempt:
    run_id: str
    status: str
    conflict_files: tuple[str, ...] = ()
    validation: dict[str, int] = field(default_factory=dict)
    notes: str = ""
    base_ref: str = ""
    integration_branch: str = ""
    started_at: str = ""
    completed_at: str = ""
    changed_files: tuple[str, ...] = ()
    patch_path: Path | None = None
    merge_dir: Path | None = None
    validation_status: str = "not_run"
    conflict_packet_path: Path | None = None
    repair_task_path: Path | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "status": self.status,
            "base_ref": self.base_ref,
            "integration_branch": self.integration_branch,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "changed_files": list(self.changed_files),
            "conflict_files": list(self.conflict_files),
            "validation": self.validation,
            "validation_status": self.validation_status,
            "notes": self.notes,
            "patch_path": str(self.patch_path) if self.patch_path else None,
            "merge_dir": str(self.merge_dir) if self.merge_dir else None,
            "conflict_packet_path": str(self.conflict_packet_path) if self.conflict_packet_path else None,
            "repair_task_path": str(self.repair_task_path) if self.repair_task_path else None,
        }


@dataclass(frozen=True)
class IntegrationCandidate:
    """One passed run ready to be applied to an integration branch."""

    run_id: str
    patch_path: Path
    run_dir: Path | None = None
    status: str = "pass"
    changed_files: tuple[str, ...] = ()


def detect_conflict_sets(changed_file_index: dict[str, list[str]]) -> dict[str, list[str]]:
    """Return only files touched by more than one passed run."""

    return {path: run_ids for path, run_ids in changed_file_index.items() if len(run_ids) > 1}


def prepare_integration_workspace(
    *,
    repo: Path,
    integration_root: Path,
    base_ref: str,
    integration_branch: str | None = None,
    reset_integration: bool = False,
) -> Path:
    """Prepare a clean clone/workspace on an integration branch."""

    integration_root = integration_root.resolve()
    branch = integration_branch or f"ao/integration/{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    if integration_root.exists():
        if reset_integration:
            shutil.rmtree(integration_root)
        else:
            status = _git(integration_root, "status", "--porcelain") if (integration_root / ".git").exists() else None
            if status is None:
                raise ValueError(f"integration root exists and is not a git repository: {integration_root}")
            if status.stdout.strip():
                raise ValueError(f"refusing dirty integration workspace: {integration_root}")
    if not integration_root.exists():
        clone = _run(("git", "clone", str(repo.resolve()), str(integration_root)), cwd=repo.parent)
        if clone.returncode != 0:
            raise ValueError(clone.stderr.strip() or clone.stdout.strip())
    checkout = _git(integration_root, "checkout", "-B", branch, base_ref)
    if checkout.returncode != 0:
        raise ValueError(checkout.stderr.strip() or checkout.stdout.strip())
    return integration_root


def run_validation(commands: tuple[str, ...], cwd: Path, output_dir: Path | None = None) -> dict[str, int]:
    results: dict[str, int] = {}
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
    for index, command in enumerate(commands, start=1):
        completed = subprocess.run(command, cwd=cwd, shell=True, text=True, capture_output=True, check=False)
        if output_dir:
            prefix = output_dir / f"{index:02d}"
            prefix.with_suffix(".stdout.txt").write_text(completed.stdout, encoding="utf-8")
            prefix.with_suffix(".stderr.txt").write_text(completed.stderr, encoding="utf-8")
        results[command] = completed.returncode
        if completed.returncode != 0:
            break
    return results


def land_integration_branch(
    *,
    repo: Path,
    base_branch: str,
    integration_branch: str,
    candidates: tuple[IntegrationCandidate, ...],
    validation_commands: tuple[str, ...],
    reset_integration: bool = False,
    allow_non_passing: bool = False,
) -> tuple[MergeAttempt, ...]:
    """Apply candidates one at a time to an integration branch with validation gates."""

    if _git(repo, "rev-parse", "--is-inside-work-tree").returncode != 0:
        raise ValueError(f"not a git repository: {repo}")
    status = _git(repo, "status", "--porcelain").stdout.strip()
    if status and not reset_integration:
        raise ValueError(f"refusing dirty integration workspace: {repo}")
    checkout = _git(repo, "checkout", "-B", integration_branch, base_branch)
    if checkout.returncode != 0:
        raise ValueError(checkout.stderr.strip() or checkout.stdout.strip())
    attempts: list[MergeAttempt] = []

    for candidate in candidates:
        started = _now()
        before_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
        merge_dir = (candidate.run_dir / "merge") if candidate.run_dir else None
        if merge_dir:
            merge_dir.mkdir(parents=True, exist_ok=True)
        if candidate.status != "pass" and not allow_non_passing:
            attempts.append(
                _attempt(
                    candidate=candidate,
                    status="blocked_by_policy",
                    base_ref=base_branch,
                    integration_branch=integration_branch,
                    started_at=started,
                    validation_status="not_run",
                    notes="refusing non-passing run",
                )
            )
            continue
        apply_result = _apply_patch(repo, candidate.patch_path)
        if apply_result.returncode != 0:
            conflict_files = _conflict_files(repo) or tuple(candidate.changed_files)
            notes = "Patch failed: " + (apply_result.stdout + apply_result.stderr).strip()
            packet_path = repair_path = None
            attempt = _attempt(
                candidate=candidate,
                status="conflicted",
                base_ref=base_branch,
                integration_branch=integration_branch,
                started_at=started,
                conflict_files=conflict_files,
                validation_status="not_run",
                notes=notes,
            )
            if merge_dir:
                packet_path, repair_path = write_conflict_packet(
                    merge_dir=merge_dir,
                    run_id=candidate.run_id,
                    base_ref=base_branch,
                    patch_path=candidate.patch_path,
                    conflict_files=conflict_files,
                    git_status=_git(repo, "status", "--short").stdout,
                    command_output=notes,
                )
                attempt = _attempt(
                    candidate=candidate,
                    status="conflicted",
                    base_ref=base_branch,
                    integration_branch=integration_branch,
                    started_at=started,
                    conflict_files=conflict_files,
                    validation_status="not_run",
                    notes=notes,
                    conflict_packet_path=packet_path,
                    repair_task_path=repair_path,
                )
                _write_attempt_json(merge_dir, attempt.to_json())
            _abort_apply(repo)
            _git(repo, "reset", "--hard", before_sha)
            attempts.append(attempt)
            continue

        if not _has_commit(repo, before_sha):
            commit = _git_commit(repo, "-m", f"Integrate orchestrator run {candidate.run_id}")
            if commit.returncode != 0:
                _git(repo, "reset", "--hard", before_sha)
                attempt = _attempt(
                    candidate=candidate,
                    status="commit_failed",
                    base_ref=base_branch,
                    integration_branch=integration_branch,
                    started_at=started,
                    validation_status="not_run",
                    notes=(commit.stdout + commit.stderr).strip(),
                )
                if merge_dir:
                    _write_attempt_json(merge_dir, attempt.to_json())
                attempts.append(attempt)
                continue
        validation_dir = merge_dir / "validation" if merge_dir else None
        validation = run_validation(validation_commands, repo, validation_dir)
        validation_status = "pass" if all(return_code == 0 for return_code in validation.values()) else "fail"
        if validation_status == "fail":
            _git(repo, "reset", "--hard", before_sha)
            attempt = _attempt(
                candidate=candidate,
                status="validation_failed",
                base_ref=base_branch,
                integration_branch=integration_branch,
                started_at=started,
                validation=validation,
                validation_status=validation_status,
                notes="validation failed; candidate rolled back",
            )
            if merge_dir:
                _write_attempt_json(merge_dir, attempt.to_json())
            attempts.append(attempt)
            continue

        attempt = _attempt(
            candidate=candidate,
            status="landed",
            base_ref=base_branch,
            integration_branch=integration_branch,
            started_at=started,
            validation=validation,
            validation_status=validation_status,
            notes="candidate applied and validated",
        )
        if merge_dir:
            _write_attempt_json(merge_dir, attempt.to_json())
        attempts.append(attempt)

    return tuple(attempts)


def candidate_from_run(run: dict[str, object]) -> IntegrationCandidate:
    """Build an integration candidate from RunStore row JSON."""

    run_dir = Path(str(run["run_dir"]))
    patch_path = run_dir / "diff.patch"
    return IntegrationCandidate(
        run_id=str(run["run_id"]),
        patch_path=patch_path,
        run_dir=run_dir,
        status=str(run["status"]),
        changed_files=tuple(str(path) for path in run.get("changed_files", ())),
    )


def _attempt(
    *,
    candidate: IntegrationCandidate,
    status: str,
    base_ref: str,
    integration_branch: str,
    started_at: str,
    conflict_files: tuple[str, ...] = (),
    validation: dict[str, int] | None = None,
    validation_status: str = "not_run",
    notes: str = "",
    conflict_packet_path: Path | None = None,
    repair_task_path: Path | None = None,
) -> MergeAttempt:
    return MergeAttempt(
        run_id=candidate.run_id,
        status=status,
        conflict_files=conflict_files,
        validation=validation or {},
        notes=notes,
        base_ref=base_ref,
        integration_branch=integration_branch,
        started_at=started_at,
        completed_at=_now(),
        changed_files=candidate.changed_files,
        patch_path=candidate.patch_path,
        merge_dir=(candidate.run_dir / "merge") if candidate.run_dir else None,
        validation_status=validation_status,
        conflict_packet_path=conflict_packet_path,
        repair_task_path=repair_task_path,
    )


def _apply_patch(repo: Path, patch_path: Path) -> subprocess.CompletedProcess[str]:
    result = _git(repo, "apply", "--3way", "--index", str(patch_path))
    if result.returncode == 0:
        return result
    try:
        patch_text = patch_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    if patch_text.lstrip().startswith("diff --git"):
        return result
    return _git(repo, "am", "--3way", str(patch_path))


def _abort_apply(repo: Path) -> None:
    _git(repo, "am", "--abort")
    _git(repo, "apply", "--abort")


def _has_commit(repo: Path, before_sha: str) -> bool:
    return _git(repo, "rev-parse", "HEAD").stdout.strip() != before_sha


def _write_attempt_json(merge_dir: Path, data: dict[str, object]) -> None:
    merge_dir.mkdir(parents=True, exist_ok=True)
    (merge_dir / "attempt.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return _run(("git", *args), cwd=repo)


def _git_commit(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Create an integration commit even in minimal CI environments.

    CI runners and disposable integration clones often lack global git identity.
    The merge queue owns these host-side bookkeeping commits, so provide a
    deterministic fallback identity instead of treating missing user.name/email as
    a candidate failure.
    """

    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "Agent Orchestrator")
    env.setdefault("GIT_AUTHOR_EMAIL", "agent-orchestrator@example.invalid")
    env.setdefault("GIT_COMMITTER_NAME", env["GIT_AUTHOR_NAME"])
    env.setdefault("GIT_COMMITTER_EMAIL", env["GIT_AUTHOR_EMAIL"])
    return _run(("git", "commit", *args), cwd=repo, env=env)


def _run(
    command: tuple[str, ...],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True, check=False)


def _conflict_files(repo: Path) -> tuple[str, ...]:
    result = _git(repo, "diff", "--name-only", "--diff-filter=U")
    return tuple(line for line in result.stdout.splitlines() if line)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
