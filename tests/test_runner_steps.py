from agent_orchestrator.core.runner_steps import worker_status


def test_worker_status_centralizes_timeout_validation_and_handoff_rules() -> None:
    assert worker_status(
        exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        require_handoff=True,
        handoff_valid=True,
    ) == "pass"
    assert worker_status(
        exit_code=0,
        timed_out=True,
        validation={"git diff --check": 0},
        require_handoff=False,
        handoff_valid=False,
    ) == "timeout"
    assert worker_status(
        exit_code=0,
        timed_out=False,
        validation={"pytest": 1},
        require_handoff=False,
        handoff_valid=False,
    ) == "failed"
    assert worker_status(
        exit_code=0,
        timed_out=False,
        validation={},
        require_handoff=True,
        handoff_valid=False,
    ) == "failed"


def test_capture_workspace_snapshot_includes_committed_work_with_base_ref(tmp_path) -> None:
    import subprocess

    from agent_orchestrator.core.runner_steps import capture_workspace_snapshot

    ws = tmp_path / "ws"
    ws.mkdir()
    git = ["git", "-c", "user.email=t@l", "-c", "user.name=t"]
    subprocess.run([*git, "init", "-b", "main"], cwd=ws, check=True, capture_output=True)
    (ws / "README.md").write_text("base\n")
    subprocess.run([*git, "add", "-A"], cwd=ws, check=True, capture_output=True)
    subprocess.run([*git, "commit", "-m", "base"], cwd=ws, check=True, capture_output=True)
    base_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ws, check=True, capture_output=True, text=True
    ).stdout.strip()

    # Agent writes a file AND commits it, like a well-behaved worker.
    (ws / "feature.py").write_text("X = 1\n")
    subprocess.run([*git, "add", "-A"], cwd=ws, check=True, capture_output=True)
    subprocess.run([*git, "commit", "-m", "feature"], cwd=ws, check=True, capture_output=True)

    run_dir = tmp_path / "run"
    run_dir.mkdir()

    without_base = capture_workspace_snapshot(workspace=ws, run_dir=run_dir)
    assert without_base.diff_path.read_text() == ""  # the old blind spot

    with_base = capture_workspace_snapshot(workspace=ws, run_dir=run_dir, base_ref=base_sha)
    assert "feature.py" in with_base.diff_path.read_text()
