from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from agent_orchestrator.core.config import OperatorConfig
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import FeatureTaskRecord
from agent_orchestrator.core.operator_reply import (
    build_operator_reply_from_config_or_default,
    build_pi_operator_reply_callable,
    build_pi_operator_reply_command,
)

pytestmark = pytest.mark.host_cli


def test_build_pi_operator_reply_command_uses_print_and_read_only_tools() -> None:
    command = build_pi_operator_reply_command(
        prompt="reply prompt",
        system_prompt="system",
        model="openai/gpt-4o",
        provider="openai",
        pi_executable="pi",
    )

    assert command[:5] == ["pi", "--provider", "openai", "--model", "openai/gpt-4o"]
    assert "--print" in command
    assert command[-1] == "reply prompt"
    assert command[command.index("--tools") + 1] == "read,grep,find,ls"
    assert "--no-session" in command


def test_pi_operator_reply_callable_invokes_fake_pi_with_mission_context(tmp_path: Path) -> None:
    mission_root = _seed_reply_mission(tmp_path)
    fake_pi = _write_fake_pi(tmp_path / "fake_pi.py")

    reply = build_pi_operator_reply_callable(
        mission_root=mission_root,
        mission_id="m1",
        runs_db=None,
        repo_path=tmp_path,
        config_path=tmp_path / "orchestrator.yaml",
        provider="openai",
        model="openai/gpt-4o",
        pi_executable=str(fake_pi),
        timeout_seconds=5,
    )

    assert reply is not None
    assert reply("Why is worker paused?") == "PI_REPLY:Why is worker paused?"
    payload = json.loads(fake_pi.with_suffix(".json").read_text(encoding="utf-8"))
    argv = payload["argv"]
    prompt = argv[-1]
    assert "--print" in argv
    assert "--tools" in argv
    assert "Mission context:" in prompt
    assert "F001 [running] Build TUI" in prompt
    assert "Latest operator message:\nWhy is worker paused?" in prompt


def test_pi_operator_reply_callable_streams_fake_pi_stdout(tmp_path: Path) -> None:
    mission_root = _seed_reply_mission(tmp_path)
    fake_pi = _write_fake_pi(tmp_path / "fake_pi.py", streaming=True)

    reply = build_pi_operator_reply_callable(
        mission_root=mission_root,
        mission_id="m1",
        runs_db=None,
        repo_path=tmp_path,
        config_path=tmp_path / "orchestrator.yaml",
        provider="openai",
        model="openai/gpt-4o",
        pi_executable=str(fake_pi),
        timeout_seconds=5,
    )

    assert reply is not None
    deltas: list[str] = []
    stream = reply.stream  # type: ignore[attr-defined]
    final = stream("status?", deltas.append)

    assert final == "PI_REPLY:status?"
    assert "".join(deltas) == "PI_REPLY:status?"


def test_configured_reply_resolver_defaults_to_pi_when_available(tmp_path: Path) -> None:
    mission_root = _seed_reply_mission(tmp_path)
    fake_pi = _write_fake_pi(tmp_path / "fake_pi.py")

    reply = build_operator_reply_from_config_or_default(
        command=None,
        operator_config=OperatorConfig(reply_executable=str(fake_pi), reply_timeout_seconds=5),
        mission_root=mission_root,
        mission_id="m1",
        repo_path=tmp_path,
        config_path=tmp_path / "orchestrator.yaml",
    )

    assert reply("status?") == "PI_REPLY:status?"


def test_configured_reply_resolver_can_force_local_backend(tmp_path: Path) -> None:
    mission_root = _seed_reply_mission(tmp_path)

    reply = build_operator_reply_from_config_or_default(
        command=None,
        operator_config=OperatorConfig(reply_backend="local"),
        mission_root=mission_root,
        mission_id="m1",
    )

    assert "Mission `m1` is `running`." in reply("status")


def _seed_reply_mission(tmp_path: Path) -> Path:
    mission_root = tmp_path / "_missions"
    store = MissionStateStore(mission_root, "m1")
    store.save_mission({"title": "Demo", "goal": "Verify embedded Pi replies"})
    store.save_mission_state({"status": "running", "current_feature_task_id": "F001"})
    store.save_milestones(())
    store.save_feature_tasks(
        (
            FeatureTaskRecord(
                feature_task_id="F001",
                milestone_id="M001",
                title="Build TUI",
                scope="Show mission chat replies",
                status="running",
            ),
        )
    )
    store.save_validation_contract(())
    store.save_discovered_issues(())
    return mission_root


def _write_fake_pi(path: Path, *, streaming: bool = False) -> Path:
    output_lines = (
        [
            "import time",
            "sys.stdout.write('PI_')",
            "sys.stdout.flush()",
            "time.sleep(0.05)",
            "sys.stdout.write('REPLY:' + message)",
            "sys.stdout.flush()",
        ]
        if streaming
        else ["print('PI_REPLY:' + message)"]
    )
    path.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "from __future__ import annotations",
                "import json",
                "import pathlib",
                "import sys",
                "",
                "path = pathlib.Path(__file__).with_suffix('.json')",
                "path.write_text(json.dumps({'argv': sys.argv[1:]}), encoding='utf-8')",
                "prompt = sys.argv[-1]",
                "marker = 'Latest operator message:\\n'",
                "if marker in prompt:",
                "    message = prompt.split(marker, 1)[1].splitlines()[0]",
                "else:",
                "    message = prompt",
                *output_lines,
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path
