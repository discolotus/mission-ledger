"""SQLite persistence for orchestrator runs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from agent_orchestrator.core.models import NormalizedIssue
from agent_orchestrator.core.run.models import Artifact, RunResult, RunStarted

SCHEMA = """
CREATE TABLE IF NOT EXISTS issues (
  source TEXT NOT NULL,
  external_id TEXT NOT NULL,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  url TEXT,
  state TEXT,
  labels_json TEXT NOT NULL,
  priority INTEGER,
  repo TEXT,
  PRIMARY KEY (source, external_id)
);

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  external_id TEXT NOT NULL,
  agent TEXT NOT NULL,
  status TEXT NOT NULL,
  workspace TEXT NOT NULL,
  run_dir TEXT NOT NULL,
  branch TEXT NOT NULL,
  base_sha TEXT NOT NULL,
  head_sha TEXT,
  command_json TEXT NOT NULL,
  agent_exit_code INTEGER NOT NULL,
  timed_out INTEGER NOT NULL,
  validation_json TEXT NOT NULL,
  diff_stat TEXT NOT NULL,
  changed_files_json TEXT NOT NULL,
  notes TEXT NOT NULL,
  mission_id TEXT,
  milestone_id TEXT,
  feature_task_id TEXT,
  run_role TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (source, external_id) REFERENCES issues(source, external_id)
);

CREATE TABLE IF NOT EXISTS artifacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  type TEXT NOT NULL,
  label TEXT NOT NULL,
  path TEXT,
  url TEXT,
  mime_type TEXT,
  FOREIGN KEY (run_id) REFERENCES runs(run_id)
);
"""


class RunStore:
    """Small SQLite store for run manifests and merge orchestration metadata."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self._migrate_runs_table()
        self.conn.commit()

    def _migrate_runs_table(self) -> None:
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(runs)").fetchall()}
        for name in ("mission_id", "milestone_id", "feature_task_id", "run_role"):
            if name not in columns:
                self.conn.execute(f"ALTER TABLE runs ADD COLUMN {name} TEXT")

    def close(self) -> None:
        self.conn.close()

    def upsert_issue(self, issue: NormalizedIssue) -> None:
        self.conn.execute(
            """
            INSERT INTO issues(source, external_id, title, body, url, state, labels_json, priority, repo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source, external_id) DO UPDATE SET
              title=excluded.title,
              body=excluded.body,
              url=excluded.url,
              state=excluded.state,
              labels_json=excluded.labels_json,
              priority=excluded.priority,
              repo=excluded.repo
            """,
            (
                issue.source,
                issue.external_id,
                issue.title,
                issue.body,
                issue.url,
                issue.state,
                json.dumps(list(issue.labels)),
                issue.priority,
                issue.repo,
            ),
        )
        self.conn.commit()

    def record_run(self, run_id: str, result: RunResult) -> None:
        self.upsert_issue(result.issue)
        self.conn.execute(
            """
            INSERT OR REPLACE INTO runs(
              run_id, source, external_id, agent, status, workspace, run_dir, branch,
              base_sha, head_sha, command_json, agent_exit_code, timed_out,
              validation_json, diff_stat, changed_files_json, notes,
              mission_id, milestone_id, feature_task_id, run_role
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                result.issue.source,
                result.issue.external_id,
                result.agent,
                result.status,
                str(result.workspace),
                str(result.run_dir),
                result.branch,
                result.base_sha,
                result.head_sha,
                json.dumps(list(result.command)),
                result.agent_exit_code,
                int(result.timed_out),
                json.dumps(result.validation),
                result.diff_stat,
                json.dumps(list(result.changed_files)),
                result.notes,
                result.mission_id,
                result.milestone_id,
                result.feature_task_id,
                result.run_role,
            ),
        )
        self.conn.execute("DELETE FROM artifacts WHERE run_id = ?", (run_id,))
        self.conn.executemany(
            """
            INSERT INTO artifacts(run_id, type, label, path, url, mime_type)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id,
                    artifact.type,
                    artifact.label,
                    str(artifact.path) if artifact.path else None,
                    artifact.url,
                    artifact.mime_type,
                )
                for artifact in result.artifacts
            ],
        )
        self.conn.commit()

    def record_run_started(self, run_id: str, started: RunStarted) -> None:
        """Persist a live worker row before final result metadata is available."""

        self.upsert_issue(started.issue)
        self.conn.execute(
            """
            INSERT OR REPLACE INTO runs(
              run_id, source, external_id, agent, status, workspace, run_dir, branch,
              base_sha, head_sha, command_json, agent_exit_code, timed_out,
              validation_json, diff_stat, changed_files_json, notes,
              mission_id, milestone_id, feature_task_id, run_role
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                started.issue.source,
                started.issue.external_id,
                started.agent,
                "running",
                str(started.workspace),
                str(started.run_dir),
                started.branch,
                started.base_sha,
                None,
                json.dumps(list(started.command)),
                -1,
                0,
                json.dumps({}),
                "",
                json.dumps([]),
                "Worker is running; final result is pending.",
                started.mission_id,
                started.milestone_id,
                started.feature_task_id,
                started.run_role or "worker",
            ),
        )
        self.conn.execute("DELETE FROM artifacts WHERE run_id = ?", (run_id,))
        self.conn.commit()

    def list_runs(
        self,
        limit: int = 20,
        *,
        status: str | None = None,
        issue_id: str | None = None,
    ) -> list[dict[str, object]]:
        """Return recent run metadata for read-only operator surfaces."""

        clauses: list[str] = []
        values: list[object] = []
        if status:
            clauses.append("runs.status = ?")
            values.append(status)
        if issue_id:
            clauses.append("runs.external_id = ?")
            values.append(issue_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"""
            SELECT runs.run_id, runs.source, runs.external_id, issues.title, runs.agent,
                   runs.status, runs.run_role, runs.workspace, runs.run_dir, runs.branch,
                   runs.base_sha, runs.head_sha, runs.agent_exit_code, runs.timed_out,
                   runs.validation_json, runs.diff_stat, runs.changed_files_json, runs.notes,
                   runs.mission_id, runs.milestone_id, runs.feature_task_id, runs.created_at
            FROM runs
            LEFT JOIN issues ON runs.source = issues.source AND runs.external_id = issues.external_id
            {where}
            ORDER BY runs.created_at DESC, runs.rowid DESC
            LIMIT ?
            """,
            (*values, max(1, limit)),
        ).fetchall()
        return [self._with_evidence_path(self._run_row_to_dict(row)) for row in rows]

    def list_runs_for_mission(self, mission_id: str, limit: int = 50) -> list[dict[str, object]]:
        """Return recent runs for one mission, filtering before applying the limit."""

        rows = self.conn.execute(
            """
            SELECT runs.run_id, runs.source, runs.external_id, issues.title, runs.agent,
                   runs.status, runs.run_role, runs.workspace, runs.run_dir, runs.branch,
                   runs.base_sha, runs.head_sha, runs.agent_exit_code, runs.timed_out,
                   runs.validation_json, runs.diff_stat, runs.changed_files_json, runs.notes,
                   runs.mission_id, runs.milestone_id, runs.feature_task_id, runs.created_at
            FROM runs
            LEFT JOIN issues ON runs.source = issues.source AND runs.external_id = issues.external_id
            WHERE runs.mission_id = ?
            ORDER BY runs.created_at DESC, runs.rowid DESC
            LIMIT ?
            """,
            (mission_id, max(1, limit)),
        ).fetchall()
        return [self._with_evidence_path(self._run_row_to_dict(row)) for row in rows]

    def get_runs_by_ids(self, run_ids: set[str]) -> list[dict[str, object]]:
        """Return runs by ID using placeholders for safe batch lookup."""

        if not run_ids:
            return []
        ordered_ids = sorted(run_ids)
        placeholders = ", ".join("?" for _ in ordered_ids)
        rows = self.conn.execute(
            f"""
            SELECT runs.run_id, runs.source, runs.external_id, issues.title, runs.agent,
                   runs.status, runs.run_role, runs.workspace, runs.run_dir, runs.branch,
                   runs.base_sha, runs.head_sha, runs.agent_exit_code, runs.timed_out,
                   runs.validation_json, runs.diff_stat, runs.changed_files_json, runs.notes,
                   runs.mission_id, runs.milestone_id, runs.feature_task_id, runs.created_at
            FROM runs
            LEFT JOIN issues ON runs.source = issues.source AND runs.external_id = issues.external_id
            WHERE runs.run_id IN ({placeholders})
            ORDER BY runs.created_at DESC, runs.rowid DESC
            """,
            tuple(ordered_ids),
        ).fetchall()
        return [self._with_evidence_path(self._run_row_to_dict(row)) for row in rows]

    def get_run(self, run_id: str) -> dict[str, object] | None:
        """Return one run with artifact rows, or None if it does not exist."""

        row = self.conn.execute(
            """
            SELECT runs.run_id, runs.source, runs.external_id, issues.title, runs.agent,
                   runs.status, runs.run_role, runs.workspace, runs.run_dir, runs.branch,
                   runs.base_sha, runs.head_sha, runs.agent_exit_code, runs.timed_out,
                   runs.validation_json, runs.diff_stat, runs.changed_files_json, runs.notes,
                   runs.mission_id, runs.milestone_id, runs.feature_task_id, runs.created_at
            FROM runs
            LEFT JOIN issues ON runs.source = issues.source AND runs.external_id = issues.external_id
            WHERE runs.run_id = ?
            """,
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        data = self._run_row_to_dict(row)
        artifacts = self.conn.execute(
            """
            SELECT type, label, path, url, mime_type
            FROM artifacts
            WHERE run_id = ?
            ORDER BY id ASC
            """,
            (run_id,),
        ).fetchall()
        data["artifacts"] = [
            {
                "type": artifact_type,
                "label": label,
                "path": path,
                "url": url,
                "mime_type": mime_type,
            }
            for artifact_type, label, path, url, mime_type in artifacts
        ]
        data["evidence_path"] = _first_evidence_path(data["artifacts"])
        return data

    def latest_runs_by_issue(self, issue_id: str, limit: int = 5) -> list[dict[str, object]]:
        """Return recent runs for one external issue id."""

        return self.list_runs(limit=limit, issue_id=issue_id)

    def changed_file_index(self) -> dict[str, list[str]]:
        rows = self.conn.execute(
            "SELECT run_id, changed_files_json FROM runs WHERE status = 'pass'"
        ).fetchall()
        index: dict[str, list[str]] = {}
        for run_id, changed_json in rows:
            for path in json.loads(changed_json):
                index.setdefault(path, []).append(run_id)
        return index

    def _with_evidence_path(self, data: dict[str, object]) -> dict[str, object]:
        artifact = self.conn.execute(
            """
            SELECT path, url
            FROM artifacts
            WHERE run_id = ? AND type = 'evidence'
            ORDER BY id ASC
            LIMIT 1
            """,
            (data["run_id"],),
        ).fetchone()
        if artifact:
            path, url = artifact
            data["evidence_path"] = url or path or ""
        return data

    @staticmethod
    def _run_row_to_dict(row: sqlite3.Row | tuple[object, ...]) -> dict[str, object]:
        (
            run_id,
            source,
            external_id,
            issue_title,
            agent,
            status,
            run_role,
            workspace,
            run_dir,
            branch,
            base_sha,
            head_sha,
            agent_exit_code,
            timed_out,
            validation_json,
            diff_stat,
            changed_files_json,
            notes,
            mission_id,
            milestone_id,
            feature_task_id,
            created_at,
        ) = row
        validation = json.loads(str(validation_json))
        changed_files = json.loads(str(changed_files_json))
        return {
            "run_id": run_id,
            "source": source,
            "issue_id": external_id,
            "issue_title": issue_title or external_id,
            "agent": agent,
            "status": status,
            "run_role": run_role,
            "workspace": workspace,
            "run_dir": run_dir,
            "branch": branch,
            "base_sha": base_sha,
            "head_sha": head_sha,
            "agent_exit_code": agent_exit_code,
            "timed_out": bool(timed_out),
            "validation": validation,
            "validator_status": _validator_status(Path(str(run_dir))),
            "diff_stat": diff_stat,
            "changed_files": changed_files,
            "changed_file_count": len(changed_files),
            "notes": notes,
            "mission_id": mission_id,
            "milestone_id": milestone_id,
            "feature_task_id": feature_task_id,
            "created_at": created_at,
            "behavior_status": _behavior_status(Path(str(run_dir))),
            "policy_profile": _policy_profile(Path(str(run_dir))),
            "evidence_path": "",
        }


def _validator_status(run_dir: Path) -> str:
    run_json = run_dir / "run.json"
    try:
        data = json.loads(run_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "not_run"
    validator_run = data.get("validator_run")
    if not isinstance(validator_run, dict):
        return "not_run"
    return str(validator_run.get("status") or "unknown")


def _policy_profile(run_dir: Path) -> str:
    run_json = run_dir / "run.json"
    try:
        data = json.loads(run_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "unknown"
    effective = data.get("effective_config")
    if isinstance(effective, dict):
        return str(effective.get("policy_profile") or "standard")
    return "unknown"


def _behavior_status(run_dir: Path) -> str:
    manifest = run_dir / "behavior" / "behavior-artifacts.json"
    if not manifest.exists():
        manifest = run_dir / "behavior-artifacts.json"
    if not manifest.exists():
        return "not_available"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "failed"
    artifacts = data.get("artifacts", []) if isinstance(data, dict) else []
    if not artifacts:
        return "not_available"
    if any(isinstance(item, dict) and item.get("capture_status") in {"failed", "missing"} for item in artifacts):
        return "failed"
    return "available"


def _first_evidence_path(artifacts: object) -> str:
    if not isinstance(artifacts, list):
        return ""
    for artifact in artifacts:
        if isinstance(artifact, dict) and artifact.get("type") == "evidence":
            return str(artifact.get("url") or artifact.get("path") or "")
    return ""


def artifact_manifest_path(run_dir: Path) -> Path:
    return run_dir / "artifacts.json"


def write_artifact_manifest(run_dir: Path, artifacts: tuple[Artifact, ...]) -> Path:
    path = artifact_manifest_path(run_dir)
    path.write_text(json.dumps([artifact.to_json() for artifact in artifacts], indent=2))
    return path
