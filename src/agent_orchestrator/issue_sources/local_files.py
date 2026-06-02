"""Local file issue source and dry/write tracker lifecycle."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_orchestrator.core.models import NormalizedIssue
from agent_orchestrator.core.validation_contracts import extract_validation_contract
from agent_orchestrator.issue_sources.lifecycle import TrackerMutationResult


def issue_from_task_file(issue_id: str, task_file: Path, *, repo: str | None = None) -> NormalizedIssue:
    body = task_file.read_text()
    title = body.strip().splitlines()[0].lstrip("# ").strip() if body.strip() else issue_id
    return NormalizedIssue(
        source="local",
        external_id=issue_id,
        title=title,
        body=body,
        repo=repo,
        validation_contract=extract_validation_contract(body, source=task_file.name, title=title),
    )


@dataclass(frozen=True)
class LocalTrackerLifecycle:
    """No-network lifecycle for local tasks.

    By default this is dry-run only. Set ``write=True`` to persist state under
    ``_runs/<run_id>/tracker`` or next to the task when no run id is available.
    """

    task_file: Path
    issue_id: str
    repo: str | None = None
    write: bool = False
    run_id: str | None = None
    run_root: Path | None = None

    def fetch(self, issue_id: str | None = None) -> NormalizedIssue:
        return issue_from_task_file(issue_id or self.issue_id, self.task_file, repo=self.repo)

    def claim(self, issue_id: str | None = None, *, assignee: str | None = None) -> TrackerMutationResult:
        return self._record("claim", {"assignee": assignee})

    def publish_evidence(self, issue_id: str | None, evidence: str, *, run_result: Any | None = None) -> TrackerMutationResult:
        payload: dict[str, object] = {"evidence": evidence}
        if run_result is not None:
            payload["run_id"] = run_result.run_dir.name
        return self._record("publish_evidence", payload)

    def move_to_review(self, issue_id: str | None = None, *, run_result: Any | None = None) -> TrackerMutationResult:
        return self._record("move_to_review", {"run_id": run_result.run_dir.name if run_result else None})

    def close_done(self, issue_id: str | None = None, *, run_result: Any | None = None) -> TrackerMutationResult:
        return self._record("close_done", {"run_id": run_result.run_dir.name if run_result else None})

    def _record(self, action: str, payload: dict[str, object]) -> TrackerMutationResult:
        if not self.write:
            return TrackerMutationResult(status="skipped", action=action, message="local tracker state dry-run; pass write=True to persist")
        path = self._state_path()
        state = self._load_state(path)
        state[action] = {"at": _now(), **{k: v for k, v in payload.items() if v is not None}}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        return TrackerMutationResult(status="success", action=action, external_url=str(path), message=f"wrote local tracker state to {path}")

    def _state_path(self) -> Path:
        if self.run_id:
            root = self.run_root or self.task_file.parent
            return root / "_runs" / self.run_id / "tracker" / f"{self.issue_id}.json"
        return self.task_file.with_suffix(self.task_file.suffix + ".tracker.json")

    @staticmethod
    def _load_state(path: Path) -> dict[str, object]:
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
