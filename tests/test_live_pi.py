from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent_orchestrator.core.local_runner import run_local
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, ValidationAssertion
from agent_orchestrator.core.operator_reply import build_operator_reply_callable
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator_tui.mission_control.terminal.textual_app import MissionControlTextualApp

PROJECT_ROOT = Path(__file__).parent.parent
STANDARD_PROJECT = PROJECT_ROOT / "tests" / "fixtures" / "standard_python_project"

pytestmark = [pytest.mark.live_pi, pytest.mark.host_cli, pytest.mark.slow]


def _required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.skip(f"{name} is required for live PI tests")
    return value


def _require_pi_cli() -> None:
    if shutil.which("pi") is None:
        pytest.skip("pi CLI is not installed")


def _materialize_standard_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "standard-python-project"
    shutil.copytree(STANDARD_PROJECT, repo)
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "pi-smoke@example.test"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "PI Smoke"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "fixture"], cwd=repo, check=True)
    return repo


def _pi_worker_command_template() -> str:
    provider = _required_env("AO_TEST_PI_PROVIDER")
    model = _required_env("AO_TEST_PI_MODEL")
    return " ".join(
        [
            "pi",
            "--provider",
            shlex.quote(provider),
            "--model",
            shlex.quote(model),
            "--no-extensions",
            "--no-skills",
            "--tools",
            "read,bash,edit,write,grep,find,ls",
            "--print",
            shlex.quote("Read and follow this task file exactly: {prompt_file}"),
            shlex.quote("@{prompt_file}"),
        ]
    )


def test_live_pi_agent_fixes_standard_project_and_writes_handoff(tmp_path: Path) -> None:
    _require_pi_cli()
    repo = _materialize_standard_repo(tmp_path)
    original_calculator = repo / "src" / "sample_app" / "calculator.py"

    result = run_local(
        RunConfig(
            issue=NormalizedIssue(
                source="local",
                external_id="LIVE-PI-001",
                title="Fix calculator subtract",
                body=(
                    "Fix only src/sample_app/calculator.py so subtract(7, 3) returns 4. "
                    "Run the Python test suite and write handoff.json with the required "
                    "schema before finishing."
                ),
                validation_contract=(
                    ValidationAssertion(
                        id="AC-001",
                        statement="subtract(7, 3) returns 4 and the pytest suite passes.",
                        source="live-pi",
                        required=True,
                    ),
                ),
            ),
            agent="pi",
            repo=repo,
            workspace_root=tmp_path / "workspaces",
            max_seconds=float(os.environ.get("AO_TEST_PI_TIMEOUT_SECONDS", "300")),
            validation_commands=(
                f"{shlex.quote(sys.executable)} -m pytest -q",
                "git diff --check",
            ),
            require_handoff=True,
            agent_command_template=_pi_worker_command_template(),
        )
    )

    agent_log = (result.run_dir / "agent.log").read_text(encoding="utf-8", errors="replace")
    validation_log = (result.run_dir / "validation.log").read_text(
        encoding="utf-8",
        errors="replace",
    )
    assert result.status == "pass", f"agent log:\n{agent_log}\n\nvalidation:\n{validation_log}"
    assert "src/sample_app/calculator.py" in result.changed_files
    assert "return left - right" in (
        result.workspace / "src" / "sample_app" / "calculator.py"
    ).read_text(encoding="utf-8")
    assert "return left + right" in original_calculator.read_text(encoding="utf-8")
    assert result.handoff is not None
    assert result.handoff.present is True
    assert result.handoff.valid is True
    assert (result.run_dir / "TASK.md").exists()
    assert (result.run_dir / "agent.log").exists()
    assert (result.run_dir / "validation.log").exists()
    assert (result.run_dir / "evidence.md").exists()
    assert (result.run_dir / "run.json").exists()


def _seed_minimal_mission(tmp_path: Path) -> tuple[Path, Path, str]:
    mission_root = tmp_path / "_missions"
    mission_id = "live-pi-chat"
    store = MissionStateStore(mission_root, mission_id)
    store.save_mission({"title": "Live PI Chat", "goal": "Verify TUI operator chat"})
    store.save_mission_state({"status": "running"})
    store.save_milestones(())
    store.save_feature_tasks(())
    store.save_validation_contract(())
    store.save_discovered_issues(())
    runs_db = tmp_path / "runs.db"
    RunStore(runs_db).close()
    return mission_root, runs_db, mission_id


def _write_pi_reply_wrapper(path: Path) -> None:
    provider = _required_env("AO_TEST_PI_PROVIDER")
    model = _required_env("AO_TEST_PI_MODEL")
    path.write_text(
        "\n".join(
            [
                "from __future__ import annotations",
                "import subprocess",
                "import sys",
                "",
                "message = sys.stdin.read().strip()",
                "prompt = (",
                "    'Print exactly AO_REPLY_OK and nothing else.\\n'",
                "    'Operator message:\\n' + message",
                ")",
                "completed = subprocess.run(",
                "    [",
                "        'pi',",
                f"        '--provider', {json.dumps(provider)},",
                f"        '--model', {json.dumps(model)},",
                "        '--no-extensions',",
                "        '--no-skills',",
                "        '--no-tools',",
                "        '--print',",
                "        prompt,",
                "    ],",
                "    text=True,",
                "    capture_output=True,",
                "    check=False,",
                ")",
                "sys.stdout.write(completed.stdout.strip())",
                "if completed.returncode != 0:",
                "    sys.stderr.write(completed.stderr or completed.stdout)",
                "    raise SystemExit(completed.returncode)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def test_live_pi_operator_reply_command_persists_tui_chat_reply(tmp_path: Path) -> None:
    _require_pi_cli()
    mission_root, runs_db, mission_id = _seed_minimal_mission(tmp_path)
    wrapper = tmp_path / "pi_reply.py"
    _write_pi_reply_wrapper(wrapper)
    operator_reply = build_operator_reply_callable(
        f"{shlex.quote(sys.executable)} {shlex.quote(str(wrapper))}"
    )
    assert operator_reply is not None

    app = MissionControlTextualApp(
        mission_root=mission_root,
        mission_id=mission_id,
        runs_db=runs_db,
        refresh_seconds=60,
        operator_reply=operator_reply,
    )

    async def exercise_app() -> None:
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("7", "c")
            await pilot.press("h", "i", "enter")
            chat_log = mission_root / mission_id / "operator-chat.jsonl"
            deadline = int(os.environ.get("AO_TEST_PI_REPLY_TIMEOUT_SECONDS", "120"))
            for _ in range(deadline):
                await pilot.pause(1)
                if chat_log.exists() and "AO_REPLY_OK" in chat_log.read_text(
                    encoding="utf-8"
                ):
                    return
            text = chat_log.read_text(encoding="utf-8") if chat_log.exists() else ""
            raise AssertionError(text)

    asyncio.run(exercise_app())
