from agent_orchestrator.merge.queue import detect_conflict_sets


def test_detect_conflict_sets() -> None:
    conflicts = detect_conflict_sets({"a.py": ["run-1"], "shared.py": ["run-1", "run-2"]})
    assert conflicts == {"shared.py": ["run-1", "run-2"]}
