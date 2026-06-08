import json

from agent_orchestrator.cli import main
from agent_orchestrator_desktop import (
    append_mission_control_chat_json,
    discover_mission_roots,
    load_mission_control_json,
    rename_mission_title_json,
)
from agent_orchestrator_tui.mission_control import PAGES
from test_mission_control import seed_control_data


def test_mission_control_desktop_json_contract_contains_tui_mirror_data(tmp_path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    payload = load_mission_control_json(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )

    assert payload["schemaVersion"] == 1
    assert payload["mission"]["id"] == "mission-control-demo"
    assert payload["mission"]["title"] == "Mission Control Demo"
    assert [page["id"] for page in payload["pages"]] == list(PAGES)
    assert payload["summary"]["passedTasks"] == 0
    assert payload["summary"]["blockers"] == 1
    assert payload["overview"]["worker"]["title"].startswith("Latest Worker run-1")
    assert payload["overview"]["worker"]["toolCalls"] == ["$ pytest  exit=0"]
    assert payload["overview"]["activeFeature"]["id"] == "F001"
    assert payload["overview"]["features"][0]["isActive"] is True
    assert payload["tasks"][0]["assertions"][0]["id"] == "A001"
    assert payload["validation"][0]["statement"] == "Operator can inspect worker logs"
    assert payload["runs"][0]["logs"]["agent.log"]["preview"] == (
        "worker started worker completed handoff"
    )
    artifact_records = payload["recordsByPage"]["artifacts"]
    assert any(record["title"].endswith("TASK.md") for record in artifact_records)
    assert any(
        record["kind"] == "image" and "PNG preview" in record["content"]
        for record in artifact_records
    )
    assert any(
        record["kind"] == "image"
        and str(record.get("previewDataUrl", "")).startswith("data:image/png;base64,")
        for record in artifact_records
    )
    assert payload["capabilities"]["canAppendChat"] is True

    json.dumps(payload)


def test_mission_control_desktop_api_appends_local_chat_message(tmp_path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    payload = append_mission_control_chat_json(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        message="Please continue with the next checkpoint.",
        runs_db=runs_db,
    )

    latest = payload["chat"]["messages"][-1]
    assert latest["role"] == "operator"
    assert latest["content"] == "Please continue with the next checkpoint."


def test_mission_control_desktop_api_renames_mission_title(tmp_path) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    payload = rename_mission_title_json(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        title="Desktop Operator Mission",
        runs_db=runs_db,
    )

    assert payload["mission"]["title"] == "Desktop Operator Mission"
    assert load_mission_control_json(
        mission_root=mission_root,
        mission_id="mission-control-demo",
        runs_db=runs_db,
    )["mission"]["title"] == "Desktop Operator Mission"


def test_mission_control_json_cli_prints_desktop_contract(tmp_path, capsys) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    assert (
        main(
            [
                "mission-control-json",
                "--mission-id",
                "mission-control-demo",
                "--mission-root",
                str(mission_root),
                "--runs-db",
                str(runs_db),
            ]
        )
        == 0
    )

    payload = json.loads(capsys.readouterr().out)
    assert payload["mission"]["id"] == "mission-control-demo"
    assert payload["overview"]["activeFeature"]["id"] == "F001"
    assert len(payload["pages"]) == 7


def test_mission_control_rename_cli_updates_title(tmp_path, capsys) -> None:
    mission_root, runs_db = seed_control_data(tmp_path)

    assert (
        main(
            [
                "mission-control-rename",
                "--mission-id",
                "mission-control-demo",
                "--mission-root",
                str(mission_root),
                "--runs-db",
                str(runs_db),
                "--title",
                "Renamed From CLI",
            ]
        )
        == 0
    )

    payload = json.loads(capsys.readouterr().out)
    assert payload["mission"]["title"] == "Renamed From CLI"


def test_mission_control_discovery_finds_mission_roots(tmp_path) -> None:
    mission_root, _runs_db = seed_control_data(tmp_path)

    payload = discover_mission_roots([tmp_path], max_depth=3)

    assert payload["truncated"] is False
    assert payload["roots"][0]["root"] == str(mission_root.resolve())
    assert payload["roots"][0]["projectName"] == tmp_path.name
    assert payload["roots"][0]["projectPath"] == str(tmp_path.resolve())
    assert payload["roots"][0]["missions"][0]["mission_id"] == "mission-control-demo"


def test_mission_control_discover_cli_prints_roots(tmp_path, capsys) -> None:
    mission_root, _runs_db = seed_control_data(tmp_path)

    assert (
        main(
            [
                "mission-control-discover",
                "--scan-root",
                str(tmp_path),
                "--max-depth",
                "3",
            ]
        )
        == 0
    )

    payload = json.loads(capsys.readouterr().out)
    assert payload["roots"][0]["root"] == str(mission_root.resolve())
    assert payload["roots"][0]["missions"][0]["mission_id"] == "mission-control-demo"
