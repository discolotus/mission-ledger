from pathlib import Path


def test_mission_source_uses_nested_package_layout():
    core_dir = Path(__file__).resolve().parents[1] / "src" / "agent_orchestrator" / "core"
    forbidden_flat_mission_modules = sorted(
        path.name
        for pattern in ("mission_*.py", "missions.py")
        for path in core_dir.glob(pattern)
        if path.name not in {"__init__.py"}
    )

    assert forbidden_flat_mission_modules == []


def test_cli_uses_nested_mission_runner_import():
    cli_source = (Path(__file__).resolve().parents[1] / "src" / "agent_orchestrator" / "cli.py").read_text()

    assert "agent_orchestrator.core.mission.runner" in cli_source
    assert "agent_orchestrator.core.mission_runner" not in cli_source


def test_operator_source_uses_nested_package_layout():
    core_dir = Path(__file__).resolve().parents[1] / "src" / "agent_orchestrator" / "core"

    assert not (core_dir / "operator_report.py").exists()
    assert (core_dir / "operator" / "report.py").exists()
