import tomllib
from pathlib import Path


def test_package_exposes_mission_ledger_cli_entrypoints() -> None:
    pyproject = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())

    scripts = pyproject["project"]["scripts"]
    assert scripts["agent-orchestrator"] == "agent_orchestrator.cli:main"
    assert scripts["ao"] == "agent_orchestrator.cli:main"
    assert scripts["ml"] == "agent_orchestrator.cli:main"
