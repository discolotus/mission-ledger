"""Minimal stdio MCP bridge for read-only operator integration."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from agent_orchestrator.core.config import ConfigError, load_orchestrator_config
from agent_orchestrator.core.mission.artifacts import MissionArtifactError, write_mission_artifacts
from agent_orchestrator.core.mission.report import render_status_markdown
from agent_orchestrator.core.mission.state import MissionStateError, MissionStateStore
from agent_orchestrator.core.operator.report import render_operator_report
from agent_orchestrator.core.planning import (
    build_deterministic_plan,
    render_plan_markdown,
)
from agent_orchestrator.core.prompt_bundle import load_prompt_provenance
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.merge.queue import detect_conflict_sets

SERVER_NAME = "agent-orchestrator"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"


class MCPToolError(ValueError):
    """Bounded user-facing MCP tool error."""


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, object]
    handler: Callable[[Mapping[str, object]], dict[str, object]]

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


def validate_config_tool(arguments: Mapping[str, object]) -> dict[str, object]:
    config_path = _required_path(arguments, "config_path")
    if not config_path.exists():
        raise MCPToolError(f"missing config: {config_path}")
    try:
        loaded = load_orchestrator_config(config_path)
    except ConfigError as exc:
        raise MCPToolError(f"invalid config: {exc}") from exc
    summary = loaded.effective_summary()
    summary["config_path"] = str(loaded.path)
    summary["warnings"] = list(loaded.warnings)
    return {"status": "valid", "config": summary}


def list_missions_tool(arguments: Mapping[str, object]) -> dict[str, object]:
    mission_root = _required_directory(arguments, "mission_root")
    missions = [_mission_summary(mission_root, path.name) for path in _mission_dirs(mission_root)]
    return {"mission_root": str(mission_root), "missions": missions}


def mission_summary_tool(arguments: Mapping[str, object]) -> dict[str, object]:
    mission_root = _required_directory(arguments, "mission_root")
    mission_id = _required_string(arguments, "mission_id")
    return {"mission": _mission_summary(mission_root, mission_id)}


def operator_report_tool(arguments: Mapping[str, object]) -> dict[str, object]:
    mission_root = _required_directory(arguments, "mission_root")
    mission_ids = _optional_string_list(arguments, "mission_ids")
    if mission_ids is None:
        mission_ids = [path.name for path in _mission_dirs(mission_root)]
    missions = [_mission_summary(mission_root, mission_id) for mission_id in mission_ids]

    runs: list[dict[str, object]] = []
    conflicts: dict[str, list[str]] = {}
    runs_db = _optional_path(arguments, "runs_db")
    if runs_db is not None:
        if not runs_db.exists():
            raise MCPToolError(f"runs DB does not exist: {runs_db}")
        store = RunStore(runs_db)
        try:
            runs = store.list_runs(limit=20)
            conflicts = detect_conflict_sets(store.changed_file_index())
        finally:
            store.close()

    markdown = render_operator_report(runs=runs, missions=missions, conflicts=conflicts)
    return {
        "mission_root": str(mission_root),
        "runs_db": str(runs_db) if runs_db else None,
        "runs": runs,
        "missions": missions,
        "conflicts": conflicts,
        "markdown": markdown,
    }


def plan_mission_tool(arguments: Mapping[str, object]) -> dict[str, object]:
    mission_root = _required_path(arguments, "mission_root")
    mission_id = _required_string(arguments, "mission_id")
    goal = _required_string(arguments, "goal")
    write = bool(arguments.get("write", False))
    config_path = _optional_path(arguments, "config_path")

    prompt_provenance: dict[str, object] | None = None
    if config_path is not None:
        if not config_path.exists():
            raise MCPToolError(f"missing config: {config_path}")
        try:
            config = load_orchestrator_config(config_path)
            prompt_provenance = load_prompt_provenance(config.prompt_bundle)
        except (ConfigError, ValueError, OSError) as exc:
            raise MCPToolError(f"invalid config: {exc}") from exc

    try:
        planned = build_deterministic_plan(
            goal,
            mission_id=mission_id,
            source="mcp:plan_mission",
            prompt_provenance=prompt_provenance,
        )
    except ValueError as exc:
        raise MCPToolError(f"invalid plan args: {exc}") from exc

    result: dict[str, object] = {
        "mission_id": mission_id,
        "status": "dry_run",
        "write": False,
        "plan": planned.plan.to_json(),
        "milestones": [milestone.to_json() for milestone in planned.milestones],
        "feature_tasks": [task.to_json() for task in planned.feature_tasks],
        "validation_assertions": [assertion.to_json() for assertion in planned.assertions],
        "markdown": render_plan_markdown(planned),
    }
    if write:
        try:
            mission_dir = write_mission_artifacts(mission_root, planned)
        except (MissionArtifactError, OSError) as exc:
            raise MCPToolError(f"plan write failed: {exc}") from exc
        result["status"] = "written"
        result["write"] = True
        result["path"] = str(mission_dir)
    return result


TOOL_DEFINITIONS: tuple[ToolDefinition, ...] = (
    ToolDefinition(
        name="validate_config",
        description="Validate an agent-orchestrator config file and return its effective summary.",
        input_schema={
            "type": "object",
            "properties": {
                "config_path": {
                    "type": "string",
                    "description": "Path to orchestrator JSON/TOML/YAML config.",
                },
            },
            "required": ["config_path"],
            "additionalProperties": False,
        },
        handler=validate_config_tool,
    ),
    ToolDefinition(
        name="list_missions",
        description="List canonical local missions under a mission root.",
        input_schema={
            "type": "object",
            "properties": {
                "mission_root": {
                    "type": "string",
                    "description": "Directory containing mission subdirectories.",
                },
            },
            "required": ["mission_root"],
            "additionalProperties": False,
        },
        handler=list_missions_tool,
    ),
    ToolDefinition(
        name="mission_summary",
        description="Load one mission summary from canonical mission artifacts.",
        input_schema={
            "type": "object",
            "properties": {
                "mission_id": {"type": "string"},
                "mission_root": {"type": "string"},
            },
            "required": ["mission_id", "mission_root"],
            "additionalProperties": False,
        },
        handler=mission_summary_tool,
    ),
    ToolDefinition(
        name="operator_report",
        description=(
            "Return a read-only operator snapshot across missions, runs, and "
            "changed-file conflicts."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "mission_root": {"type": "string"},
                "runs_db": {
                    "type": "string",
                    "description": "Optional existing run-store SQLite DB.",
                },
                "mission_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["mission_root"],
            "additionalProperties": False,
        },
        handler=operator_report_tool,
    ),
    ToolDefinition(
        name="plan_mission",
        description="Dry-run or explicitly write a deterministic mission plan from a goal.",
        input_schema={
            "type": "object",
            "properties": {
                "config_path": {"type": "string"},
                "mission_root": {"type": "string"},
                "mission_id": {"type": "string"},
                "goal": {"type": "string"},
                "write": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "Must be true to write mission artifacts; omitted or false "
                        "is dry-run only."
                    ),
                },
            },
            "required": ["mission_root", "mission_id", "goal"],
            "additionalProperties": False,
        },
        handler=plan_mission_tool,
    ),
)

TOOLS = {tool.name: tool for tool in TOOL_DEFINITIONS}


def run_stdio_server(
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
) -> int:
    """Run the MCP JSON-RPC server over Content-Length framed stdio."""

    input_stream = stdin or sys.stdin.buffer
    output_stream = stdout or sys.stdout.buffer
    while True:
        request = _read_message(input_stream)
        if request is None:
            return 0
        response = _handle_json_rpc(request)
        if response is not None:
            _write_message(output_stream, response)


def _handle_json_rpc(request: Mapping[str, object]) -> dict[str, object] | None:
    request_id = request.get("id")
    method = request.get("method")
    if request_id is None:
        return None
    try:
        if method == "initialize":
            return _response(
                request_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            )
        if method == "ping":
            return _response(request_id, {})
        if method == "tools/list":
            return _response(request_id, {"tools": [tool.to_json() for tool in TOOL_DEFINITIONS]})
        if method == "tools/call":
            params = _as_mapping(request.get("params"), "params")
            tool_name = _required_string(params, "name")
            tool = TOOLS.get(tool_name)
            if tool is None:
                raise MCPToolError(f"unknown tool: {tool_name}")
            arguments = _as_mapping(params.get("arguments", {}), "arguments")
            try:
                result = tool.handler(arguments)
            except MCPToolError as exc:
                return _response(request_id, _tool_error(str(exc)))
            return _response(request_id, _tool_success(result))
        return _error_response(request_id, -32601, f"method not found: {method}")
    except (MCPToolError, ValueError) as exc:
        return _error_response(request_id, -32602, str(exc))


def _tool_success(result: dict[str, object]) -> dict[str, object]:
    return {
        "content": [{"type": "text", "text": json.dumps(result, sort_keys=True)}],
        "structuredContent": result,
        "isError": False,
    }


def _tool_error(message: str) -> dict[str, object]:
    payload = {"error": message}
    return {
        "content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}],
        "structuredContent": payload,
        "isError": True,
    }


def _response(request_id: object, result: Mapping[str, object]) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": request_id, "result": dict(result)}


def _error_response(request_id: object, code: int, message: str) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _read_message(stream: BinaryIO) -> dict[str, object] | None:
    headers: dict[str, str] = {}
    while True:
        line = stream.readline()
        if line == b"":
            return None
        if line in (b"\r\n", b"\n"):
            break
        text = line.decode("ascii").strip()
        if ":" not in text:
            raise MCPToolError(f"malformed MCP header: {text}")
        name, value = text.split(":", 1)
        headers[name.lower()] = value.strip()
    length_text = headers.get("content-length")
    if length_text is None:
        raise MCPToolError("missing Content-Length header")
    body = stream.read(int(length_text))
    return json.loads(body.decode("utf-8"))


def _write_message(stream: BinaryIO, message: Mapping[str, object]) -> None:
    body = json.dumps(message, separators=(",", ":")).encode("utf-8")
    stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    stream.flush()


def _mission_summary(mission_root: Path, mission_id: str) -> dict[str, object]:
    try:
        store = MissionStateStore(mission_root, mission_id)
        mission = store.load_mission()
        state = store.load_mission_state()
        milestones = store.load_milestones()
        features = store.load_feature_tasks()
        assertions = store.load_validation_contract()
        issues = store.load_discovered_issues()
    except MissionStateError as exc:
        raise MCPToolError(f"mission not found or invalid: {mission_id}: {exc}") from exc
    combined: dict[str, object] = {**mission, **state}
    blocking = [
        issue
        for issue in issues
        if issue.blocking and issue.status not in {"resolved", "waived", "deferred", "duplicate"}
    ]
    return {
        "mission_id": mission_id,
        "status": combined.get("status", "planned"),
        "goal": combined.get("goal", mission.get("goal", "")),
        "current_milestone_id": combined.get("current_milestone_id"),
        "milestone_count": len(milestones),
        "feature_count": len(features),
        "blocking_issue_count": len(blocking),
        "path": str(mission_root / mission_id),
        "markdown": render_status_markdown(combined, milestones, features, assertions, issues),
    }


def _mission_dirs(mission_root: Path) -> list[Path]:
    return sorted(
        (
            path
            for path in mission_root.iterdir()
            if path.is_dir() and (path / "mission.json").exists()
        ),
        key=lambda path: path.name,
    )


def _required_directory(arguments: Mapping[str, object], name: str) -> Path:
    path = _required_path(arguments, name)
    if not path.exists():
        raise MCPToolError(f"invalid {name}: directory does not exist: {path}")
    if not path.is_dir():
        raise MCPToolError(f"invalid {name}: not a directory: {path}")
    return path


def _required_path(arguments: Mapping[str, object], name: str) -> Path:
    return Path(_required_string(arguments, name)).expanduser().resolve()


def _optional_path(arguments: Mapping[str, object], name: str) -> Path | None:
    value = arguments.get(name)
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise MCPToolError(f"{name} must be a string path")
    return Path(value).expanduser().resolve()


def _required_string(arguments: Mapping[str, object], name: str) -> str:
    value = arguments.get(name)
    if not isinstance(value, str) or not value.strip():
        raise MCPToolError(f"{name} must be a non-empty string")
    return value


def _optional_string_list(arguments: Mapping[str, object], name: str) -> list[str] | None:
    value = arguments.get(name)
    if value is None:
        return None
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise MCPToolError(f"{name} must be a list of non-empty strings")
    return list(value)


def _as_mapping(value: object, name: str) -> Mapping[str, object]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise MCPToolError(f"{name} must be an object")
    return value
