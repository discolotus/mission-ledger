"""Tests for mission-context fields on RunConfig, RunResult, and RunStore."""

from pathlib import Path

import pytest

from agent_orchestrator.core.models import (
    Artifact,
    Handoff,
    NormalizedIssue,
    RunConfig,
    RunResult,
)
from agent_orchestrator.core.run.models import RunStarted
from agent_orchestrator.core.run_store import RunStore


def _make_issue() -> NormalizedIssue:
    return NormalizedIssue(source="local", external_id="FEAT-1", title="Test", body="body")


def _make_result(tmp_path: Path, **overrides: object) -> RunResult:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    kwargs: dict[str, object] = {
        "issue": _make_issue(),
        "agent": "noop",
        "status": "pass",
        "workspace": workspace,
        "run_dir": run_dir,
        "branch": "runner/feat-1",
        "base_sha": "abc",
        "head_sha": "def",
        "command": ("python3", "-c", "pass"),
        "agent_exit_code": 0,
        "timed_out": False,
        "validation": {},
        "diff_stat": "",
        "changed_files": (),
        **overrides,
    }
    return RunResult(**kwargs)  # type: ignore[arg-type]


def test_run_config_accepts_mission_fields():
    issue = _make_issue()
    config = RunConfig(
        issue=issue,
        agent="noop",
        repo=Path("/tmp/repo"),
        workspace_root=Path("/tmp/ws"),
        mission_id="export-csv-v1",
        milestone_id="M001",
        feature_task_id="F001",
        run_role="worker",
    )
    assert config.mission_id == "export-csv-v1"
    assert config.milestone_id == "M001"
    assert config.feature_task_id == "F001"
    assert config.run_role == "worker"


def test_run_config_mission_fields_default_none():
    issue = _make_issue()
    config = RunConfig(
        issue=issue,
        agent="noop",
        repo=Path("/tmp/repo"),
        workspace_root=Path("/tmp/ws"),
    )
    assert config.mission_id is None
    assert config.milestone_id is None
    assert config.feature_task_id is None
    assert config.run_role is None


def test_run_result_mission_fields_in_to_json(tmp_path):
    result = _make_result(
        tmp_path,
        mission_id="export-csv-v1",
        milestone_id="M001",
        feature_task_id="F001",
        run_role="worker",
    )
    data = result.to_json()
    assert data["mission_id"] == "export-csv-v1"
    assert data["milestone_id"] == "M001"
    assert data["feature_task_id"] == "F001"
    assert data["run_role"] == "worker"


def test_run_result_mission_fields_default_none_in_json(tmp_path):
    result = _make_result(tmp_path)
    data = result.to_json()
    assert data["mission_id"] is None
    assert data["milestone_id"] is None
    assert data["feature_task_id"] is None
    assert data["run_role"] is None


def test_run_store_persists_mission_fields(tmp_path):
    store = RunStore(tmp_path / "runs.db")
    result = _make_result(
        tmp_path,
        mission_id="export-csv-v1",
        milestone_id="M001",
        feature_task_id="F001",
        run_role="worker",
    )
    store.record_run("RUN-001", result)
    row = store.conn.execute(
        "SELECT mission_id, milestone_id, feature_task_id, run_role FROM runs WHERE run_id = ?",
        ("RUN-001",),
    ).fetchone()
    store.close()
    assert row == ("export-csv-v1", "M001", "F001", "worker")


def test_run_store_records_live_run_start_and_replaces_with_final_result(tmp_path):
    store = RunStore(tmp_path / "runs.db")
    run_dir = tmp_path / "live-run"
    workspace = tmp_path / "live-ws"
    run_dir.mkdir()
    workspace.mkdir()
    started = RunStarted(
        issue=_make_issue(),
        agent="codex",
        workspace=workspace,
        run_dir=run_dir,
        branch="runner/feat-1",
        base_sha="abc",
        command=("codex", "exec"),
        mission_id="export-csv-v1",
        milestone_id="M001",
        feature_task_id="F001",
        run_role="worker",
    )
    store.record_run_started("RUN-001", started)
    live = store.get_run("RUN-001")
    assert live is not None
    assert live["status"] == "running"
    assert live["agent_exit_code"] == -1
    assert live["mission_id"] == "export-csv-v1"

    store.record_run(
        "RUN-001",
        _make_result(
            tmp_path,
            status="pass",
            mission_id="export-csv-v1",
            milestone_id="M001",
            feature_task_id="F001",
            run_role="worker",
        ),
    )
    final = store.get_run("RUN-001")
    store.close()
    assert final is not None
    assert final["status"] == "pass"
    assert final["agent_exit_code"] == 0


def test_run_store_persists_null_mission_fields(tmp_path):
    store = RunStore(tmp_path / "runs.db")
    result = _make_result(tmp_path)
    store.record_run("RUN-002", result)
    row = store.conn.execute(
        "SELECT mission_id, milestone_id, feature_task_id, run_role FROM runs WHERE run_id = ?",
        ("RUN-002",),
    ).fetchone()
    store.close()
    assert row == (None, None, None, None)


def test_run_store_migrates_existing_database(tmp_path):
    """Existing DBs without mission columns get them via ALTER TABLE migration."""
    import sqlite3

    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE runs (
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
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE issues (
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
        )
    """)
    conn.execute("""
        CREATE TABLE artifacts (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          run_id TEXT NOT NULL,
          type TEXT NOT NULL,
          label TEXT NOT NULL,
          path TEXT,
          url TEXT,
          mime_type TEXT
        )
    """)
    conn.commit()
    conn.close()

    store = RunStore(db_path)
    columns = {row[1] for row in store.conn.execute("PRAGMA table_info(runs)").fetchall()}
    store.close()
    assert "mission_id" in columns
    assert "milestone_id" in columns
    assert "feature_task_id" in columns
    assert "run_role" in columns
