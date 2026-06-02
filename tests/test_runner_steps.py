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
