import json
import os
import select
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import FeatureTaskRecord, MilestoneRecord, ValidationAssertion
from agent_orchestrator.mcp_server import (
    MCPToolError,
    TOOL_DEFINITIONS,
    list_missions_tool,
    mission_summary_tool,
    operator_report_tool,
    plan_mission_tool,
    validate_config_tool,
)


def _seed_mission(root: Path, mission_id: str = "mission-1") -> None:
    store = MissionStateStore(root, mission_id)
    store.save_mission({"mission_id": mission_id, "title": "Export CSV", "goal": "ship export"})
    store.save_mission_state(
        {"mission_id": mission_id, "status": "running", "current_milestone_id": "M001"}
    )
    store.save_milestones(
        (
            MilestoneRecord(
                milestone_id="M001",
                title="MVP",
                objective="Export CSV",
                feature_task_ids=("F001",),
                validation_assertion_ids=("A001",),
            ),
        )
    )
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Endpoint",
                scope="CSV endpoint",
                validation_assertion_ids=("A001",),
            ),
        )
    )
    store.save_validation_contract(
        (ValidationAssertion(id="A001", statement="CSV downloads", source="plan"),)
    )
    store.save_discovered_issues(())


def test_mcp_tool_schemas_are_narrow() -> None:
    tools = {tool.name: tool.to_json() for tool in TOOL_DEFINITIONS}

    assert sorted(tools) == [
        "list_missions",
        "mission_summary",
        "operator_report",
        "plan_mission",
        "validate_config",
    ]
    assert tools["plan_mission"]["inputSchema"]["required"] == [
        "mission_root",
        "mission_id",
        "goal",
    ]
    assert tools["plan_mission"]["inputSchema"]["properties"]["write"]["default"] is False
    for tool in tools.values():
        assert tool["inputSchema"]["additionalProperties"] is False


def test_validate_config_handler_returns_structured_summary(tmp_path: Path) -> None:
    config = tmp_path / "orchestrator.json"
    config.write_text('{"project":{"name":"demo"},"agents":{"default":"noop"}}', encoding="utf-8")

    result = validate_config_tool({"config_path": str(config)})

    assert result["status"] == "valid"
    assert result["config"]["project_name"] == "demo"
    assert result["config"]["roles"] == ["worker.default"]


def test_mission_handlers_return_structured_results(tmp_path: Path) -> None:
    mission_root = tmp_path / "_missions"
    _seed_mission(mission_root)

    listed = list_missions_tool({"mission_root": str(mission_root)})
    summary = mission_summary_tool({"mission_root": str(mission_root), "mission_id": "mission-1"})
    report = operator_report_tool({"mission_root": str(mission_root), "mission_ids": ["mission-1"]})

    assert listed["missions"][0]["mission_id"] == "mission-1"
    assert summary["mission"]["status"] == "running"
    assert summary["mission"]["feature_count"] == 1
    assert "Mission Status" in summary["mission"]["markdown"]
    assert report["runs"] == []
    assert report["missions"][0]["mission_id"] == "mission-1"
    assert "Operator Report" in report["markdown"]


def test_mission_handler_errors_are_bounded(tmp_path: Path) -> None:
    with pytest.raises(MCPToolError, match="invalid mission_root"):
        list_missions_tool({"mission_root": str(tmp_path / "missing")})

    mission_root = tmp_path / "_missions"
    mission_root.mkdir()
    with pytest.raises(MCPToolError, match="mission not found or invalid"):
        mission_summary_tool({"mission_root": str(mission_root), "mission_id": "missing"})


def test_plan_mission_defaults_to_dry_run_and_requires_write_for_artifacts(tmp_path: Path) -> None:
    mission_root = tmp_path / "_missions"

    dry_run = plan_mission_tool(
        {
            "mission_root": str(mission_root),
            "mission_id": "export-csv-v1",
            "goal": "# Export CSV\n\n- [ ] Users can export filtered rows\n",
        }
    )

    assert dry_run["status"] == "dry_run"
    assert dry_run["write"] is False
    assert not mission_root.exists()

    written = plan_mission_tool(
        {
            "mission_root": str(mission_root),
            "mission_id": "export-csv-v1",
            "goal": "# Export CSV\n\n- [ ] Users can export filtered rows\n",
            "write": True,
        }
    )

    assert written["status"] == "written"
    assert Path(str(written["path"]), "mission.json").exists()


def test_mcp_stdio_smoke_discovers_and_calls_tool(tmp_path: Path) -> None:
    config = tmp_path / "orchestrator.json"
    config.write_text('{"project":{"name":"demo"},"agents":{"default":"noop"}}', encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = "src"
    proc = subprocess.Popen(
        [sys.executable, "-m", "agent_orchestrator.cli", "mcp-server"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _send(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        initialized = _receive(proc)
        assert initialized["result"]["serverInfo"]["name"] == "agent-orchestrator"

        _send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        _send(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        listed = _receive(proc)
        names = [tool["name"] for tool in listed["result"]["tools"]]
        assert "validate_config" in names
        assert "plan_mission" in names

        _send(
            proc,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "validate_config",
                    "arguments": {"config_path": str(config)},
                },
            },
        )
        called = _receive(proc)
        assert called["result"]["isError"] is False
        assert called["result"]["structuredContent"]["config"]["project_name"] == "demo"
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def _send(proc: subprocess.Popen[bytes], message: dict[str, Any]) -> None:
    assert proc.stdin is not None
    body = json.dumps(message).encode("utf-8")
    proc.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    proc.stdin.flush()


def _receive(proc: subprocess.Popen[bytes]) -> dict[str, Any]:
    assert proc.stdout is not None
    assert select.select([proc.stdout], [], [], 5)[0], _stderr(proc)
    headers: dict[str, str] = {}
    while True:
        line = proc.stdout.readline()
        if line in (b"\r\n", b"\n"):
            break
        key, value = line.decode("ascii").strip().split(":", 1)
        headers[key.lower()] = value.strip()
    body = proc.stdout.read(int(headers["content-length"]))
    return json.loads(body.decode("utf-8"))


def _stderr(proc: subprocess.Popen[bytes]) -> str:
    if proc.stderr is None or proc.poll() is None:
        return ""
    return proc.stderr.read().decode("utf-8", errors="replace")
