# Mission Ledger Bench v0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build v0 of `mission-ledger-bench` — a new repo with an A/B benchmark harness (bare agent vs Mission Ledger), two greenfield tasks, and the claude-code backend.

**Architecture:** Thin Python runner. Tasks are `task.yaml` + hidden pytest acceptance suites. An "arm" launches an agent in a fresh scaffolded git workspace under a wall-clock budget; the grader runs the hidden pytest suite against the final workspace and scores pass fraction; results land as `result.json` per run; a reporter renders a markdown comparison table. Spec: `specs/benchmarking-strategy.md` in the mission-ledger repo.

**Tech Stack:** Python 3.12, `uv`, `pyyaml`, `pytest`, argparse CLI (`mlb`). New repo at `/Users/tleo/code/mission-ledger-bench`, published to GitHub as `discolotus/mission-ledger-bench`.

**Conventions for all tasks:** work in `/Users/tleo/code/mission-ledger-bench` (created in Task 0). Run tests with `uv run pytest -q`. Commit after every green test. All `Path` imports are `from pathlib import Path`.

---

### Task 0: Repo scaffold

**Files:**
- Create: `/Users/tleo/code/mission-ledger-bench/pyproject.toml`
- Create: `/Users/tleo/code/mission-ledger-bench/.gitignore`
- Create: `/Users/tleo/code/mission-ledger-bench/README.md`
- Create: `/Users/tleo/code/mission-ledger-bench/src/mlbench/__init__.py`
- Create: `/Users/tleo/code/mission-ledger-bench/docs/plans/2026-06-10-mission-ledger-bench-v0.md` (copy of this plan)

- [ ] **Step 1: Create directory and git repo**

```bash
mkdir -p /Users/tleo/code/mission-ledger-bench
cd /Users/tleo/code/mission-ledger-bench
git init -b main
mkdir -p src/mlbench tests tasks/greenfield results docs/plans
touch src/mlbench/__init__.py
```

- [ ] **Step 2: Write `pyproject.toml`**

```toml
[project]
name = "mlbench"
version = "0.0.1"
description = "A/B benchmark harness for Mission Ledger vs bare coding agents"
requires-python = ">=3.12"
dependencies = ["pyyaml>=6.0"]

[project.scripts]
mlb = "mlbench.cli:main"

[dependency-groups]
dev = ["pytest>=8.0"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/mlbench"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 3: Write `.gitignore`**

```
.venv/
__pycache__/
*.egg-info/
results/*
!results/summary-*.json
```

- [ ] **Step 4: Write `README.md`**

```markdown
# mission-ledger-bench

A/B benchmark for [Mission Ledger](https://github.com/discolotus/mission-ledger):
the same building tasks run through a bare coding agent (`claude -p`) and
through the full Mission Ledger mission flow (`ao plan-mission` →
`approve-mission-plan` → `run-mission`). Hidden acceptance tests score each
run; the delta is the value of the orchestration layer.

## Usage

```bash
uv run mlb run --suite greenfield --arm both --backend claude-code
uv run mlb report results/
```

Design spec lives in the mission-ledger repo: `specs/benchmarking-strategy.md`.
```

- [ ] **Step 5: Copy this plan into the repo, sync deps, verify, commit**

```bash
cp /Users/tleo/code/mission-ledger/docs/exec-plans/active/2026-06-10-mission-ledger-bench-v0.md docs/plans/ \
  || cp /Users/tleo/code/mission-ledger/.claude/worktrees/zealous-bohr-3c1d0b/docs/exec-plans/active/2026-06-10-mission-ledger-bench-v0.md docs/plans/
uv sync
uv run python -c "import mlbench"
git add -A
git commit -m "chore: scaffold mlbench package"
```

- [ ] **Step 6: Create GitHub repo and push**

```bash
gh repo create discolotus/mission-ledger-bench --public --source . --push
```

Expected: repo visible at github.com/discolotus/mission-ledger-bench.

---

### Task 1: Task model and loader

**Files:**
- Create: `src/mlbench/task.py`
- Test: `tests/test_task.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_task.py
from pathlib import Path

from mlbench.task import discover_tasks, load_task

TASK_YAML = """\
id: greenfield/demo
prompt: |
  Build a thing.
workspace:
  type: scaffold
budget:
  wall_clock_minutes: 10
  max_turns: 20
grading:
  acceptance_tests: grade/test_acceptance.py
"""


def make_task_dir(root: Path) -> Path:
    task_dir = root / "greenfield" / "demo"
    (task_dir / "grade").mkdir(parents=True)
    (task_dir / "task.yaml").write_text(TASK_YAML)
    (task_dir / "grade" / "test_acceptance.py").write_text("def test_ok(): pass\n")
    return task_dir


def test_load_task(tmp_path):
    task_dir = make_task_dir(tmp_path)
    task = load_task(task_dir)
    assert task.id == "greenfield/demo"
    assert task.prompt == "Build a thing.\n"
    assert task.workspace_type == "scaffold"
    assert task.budget.wall_clock_minutes == 10
    assert task.budget.max_turns == 20
    assert task.grade_dir == task_dir / "grade"


def test_load_task_missing_grade_file_raises(tmp_path):
    task_dir = make_task_dir(tmp_path)
    (task_dir / "grade" / "test_acceptance.py").unlink()
    try:
        load_task(task_dir)
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "acceptance" in str(exc)


def test_discover_tasks_finds_all_task_yamls(tmp_path):
    make_task_dir(tmp_path)
    tasks = discover_tasks(tmp_path)
    assert [t.id for t in tasks] == ["greenfield/demo"]
```

- [ ] **Step 2: Run tests, verify they fail**

Run: `uv run pytest tests/test_task.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'mlbench.task'`

- [ ] **Step 3: Implement `src/mlbench/task.py`**

```python
"""Task definitions loaded from tasks/<suite>/<name>/task.yaml."""

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Budget:
    wall_clock_minutes: int
    max_turns: int

    @property
    def wall_clock_seconds(self) -> int:
        return self.wall_clock_minutes * 60


@dataclass(frozen=True)
class Task:
    id: str
    prompt: str
    workspace_type: str
    budget: Budget
    grade_dir: Path
    task_dir: Path


def load_task(task_dir: Path) -> Task:
    data = yaml.safe_load((task_dir / "task.yaml").read_text())
    grade_file = task_dir / data["grading"]["acceptance_tests"]
    if not grade_file.is_file():
        raise ValueError(f"{data['id']}: acceptance test file missing: {grade_file}")
    return Task(
        id=data["id"],
        prompt=data["prompt"],
        workspace_type=data["workspace"]["type"],
        budget=Budget(
            wall_clock_minutes=int(data["budget"]["wall_clock_minutes"]),
            max_turns=int(data["budget"]["max_turns"]),
        ),
        grade_dir=grade_file.parent,
        task_dir=task_dir,
    )


def discover_tasks(tasks_root: Path) -> list[Task]:
    return [
        load_task(p.parent)
        for p in sorted(tasks_root.glob("*/*/task.yaml"))
    ]
```

- [ ] **Step 4: Run tests, verify pass**

Run: `uv run pytest tests/test_task.py -q`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/task.py tests/test_task.py
git commit -m "feat: task model and loader"
```

---

### Task 2: Workspace creation

**Files:**
- Create: `src/mlbench/workspace.py`
- Test: `tests/test_workspace.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_workspace.py
import subprocess

from mlbench.workspace import create_workspace


def test_scaffold_workspace_is_clean_git_repo(tmp_path):
    ws = create_workspace("scaffold", tmp_path / "ws")
    assert (ws / ".git").is_dir()
    assert (ws / "README.md").is_file()
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ws, capture_output=True, text=True
    )
    assert status.stdout == ""  # initial commit made, tree clean


def test_unknown_workspace_type_raises(tmp_path):
    try:
        create_workspace("repo", tmp_path / "ws")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "repo" in str(exc)
```

- [ ] **Step 2: Run tests, verify fail**

Run: `uv run pytest tests/test_workspace.py -q`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `src/mlbench/workspace.py`**

```python
"""Fresh per-run workspaces. v0 supports only greenfield scaffolds."""

import subprocess
from pathlib import Path


def _git(ws: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=ws, check=True, capture_output=True)


def create_workspace(workspace_type: str, dest: Path) -> Path:
    if workspace_type != "scaffold":
        raise ValueError(f"unsupported workspace type: {workspace_type}")
    dest.mkdir(parents=True)
    (dest / "README.md").write_text("# bench workspace\n")
    _git(dest, "init", "-b", "main")
    _git(dest, "-c", "user.email=bench@local", "-c", "user.name=bench", "add", "-A")
    _git(
        dest,
        "-c", "user.email=bench@local",
        "-c", "user.name=bench",
        "commit", "-m", "scaffold",
    )
    return dest
```

- [ ] **Step 4: Run tests, verify pass**

Run: `uv run pytest tests/test_workspace.py -q`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/workspace.py tests/test_workspace.py
git commit -m "feat: scaffold workspace creation"
```

---

### Task 3: Budgeted subprocess helper

**Files:**
- Create: `src/mlbench/proc.py`
- Test: `tests/test_proc.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_proc.py
from mlbench.proc import run_with_budget


def test_completed_command_returns_exit_code(tmp_path):
    out = tmp_path / "out.log"
    res = run_with_budget(["sh", "-c", "echo hi; exit 3"], cwd=tmp_path,
                          timeout_seconds=10, stdout_path=out)
    assert res.exit_code == 3
    assert res.timed_out is False
    assert out.read_text() == "hi\n"


def test_timeout_kills_process_group(tmp_path):
    out = tmp_path / "out.log"
    res = run_with_budget(["sh", "-c", "sleep 30"], cwd=tmp_path,
                          timeout_seconds=1, stdout_path=out)
    assert res.timed_out is True
```

- [ ] **Step 2: Run tests, verify fail**

Run: `uv run pytest tests/test_proc.py -q`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `src/mlbench/proc.py`**

```python
"""Run agent commands under a wall-clock budget, killing the whole group."""

import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProcResult:
    exit_code: int
    timed_out: bool


def run_with_budget(
    cmd: list[str],
    cwd: Path,
    timeout_seconds: int,
    stdout_path: Path,
    env: dict[str, str] | None = None,
) -> ProcResult:
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    with open(stdout_path, "w") as out:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=out,
            stderr=subprocess.STDOUT,
            env=full_env,
            start_new_session=True,
        )
        try:
            proc.wait(timeout=timeout_seconds)
            return ProcResult(exit_code=proc.returncode, timed_out=False)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            proc.wait()
            return ProcResult(exit_code=-9, timed_out=True)
```

- [ ] **Step 4: Run tests, verify pass**

Run: `uv run pytest tests/test_proc.py -q`
Expected: 2 passed (the timeout test takes ~1s)

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/proc.py tests/test_proc.py
git commit -m "feat: budgeted subprocess runner"
```

---

### Task 4: Arm protocol and FakeArm

**Files:**
- Create: `src/mlbench/arms/__init__.py`
- Create: `src/mlbench/arms/fake.py`
- Test: `tests/test_arms.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_arms.py
from mlbench.arms import ArmResult, get_arm
from mlbench.arms.fake import FakeArm
from mlbench.task import Budget, Task


def make_task(tmp_path):
    return Task(
        id="greenfield/demo", prompt="Build a thing.", workspace_type="scaffold",
        budget=Budget(wall_clock_minutes=1, max_turns=5),
        grade_dir=tmp_path, task_dir=tmp_path,
    )


def test_fake_arm_writes_payload_into_workspace(tmp_path):
    ws = tmp_path / "ws"
    run_dir = tmp_path / "run"
    ws.mkdir(); run_dir.mkdir()
    arm = FakeArm(files={"solution.py": "ANSWER = 42\n"})
    result = arm.run(make_task(tmp_path), ws, run_dir)
    assert isinstance(result, ArmResult)
    assert result.exit_code == 0
    assert (ws / "solution.py").read_text() == "ANSWER = 42\n"


def test_get_arm_rejects_unknown(tmp_path):
    try:
        get_arm("nope", "claude-code")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_get_arm_returns_fake():
    arm = get_arm("fake", "claude-code")
    assert isinstance(arm, FakeArm)
```

- [ ] **Step 2: Run tests, verify fail**

Run: `uv run pytest tests/test_arms.py -q`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `src/mlbench/arms/__init__.py`**

```python
"""Arms: ways of launching an agent against a task workspace."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from mlbench.task import Task


@dataclass(frozen=True)
class ArmResult:
    exit_code: int
    timed_out: bool
    transcript_path: Path | None = None


class Arm(Protocol):
    name: str

    def run(self, task: Task, workspace: Path, run_dir: Path) -> ArmResult: ...


def get_arm(name: str, backend: str) -> "Arm":
    from mlbench.arms.bare_claude import BareClaudeArm
    from mlbench.arms.fake import FakeArm
    from mlbench.arms.mission_ledger import MissionLedgerArm

    if backend != "claude-code":
        raise ValueError(f"unsupported backend in v0: {backend}")
    if name == "fake":
        return FakeArm(files={})
    if name == "bare":
        return BareClaudeArm()
    if name == "ml":
        return MissionLedgerArm()
    raise ValueError(f"unknown arm: {name}")
```

Note: `bare_claude` and `mission_ledger` modules don't exist yet — create them
as stubs now so the import works, with real implementations in Tasks 9 and 10:

```python
# src/mlbench/arms/bare_claude.py  (stub, replaced in Task 9)
from pathlib import Path

from mlbench.arms import ArmResult
from mlbench.task import Task


class BareClaudeArm:
    name = "bare"

    def run(self, task: Task, workspace: Path, run_dir: Path) -> ArmResult:
        raise NotImplementedError
```

```python
# src/mlbench/arms/mission_ledger.py  (stub, replaced in Task 10)
from pathlib import Path

from mlbench.arms import ArmResult
from mlbench.task import Task


class MissionLedgerArm:
    name = "ml"

    def run(self, task: Task, workspace: Path, run_dir: Path) -> ArmResult:
        raise NotImplementedError
```

- [ ] **Step 4: Implement `src/mlbench/arms/fake.py`**

```python
"""Deterministic arm for harness tests: writes known files, no agent."""

from pathlib import Path

from mlbench.arms import ArmResult
from mlbench.task import Task


class FakeArm:
    name = "fake"

    def __init__(self, files: dict[str, str]):
        self.files = files

    def run(self, task: Task, workspace: Path, run_dir: Path) -> ArmResult:
        for rel, content in self.files.items():
            target = workspace / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        return ArmResult(exit_code=0, timed_out=False)
```

- [ ] **Step 5: Run tests, verify pass**

Run: `uv run pytest tests/test_arms.py -q`
Expected: 3 passed

- [ ] **Step 6: Commit**

```bash
git add src/mlbench/arms tests/test_arms.py
git commit -m "feat: arm protocol, registry, and FakeArm"
```

---

### Task 5: Grader

Acceptance tests receive the workspace path via the `MLB_WORKSPACE` env var
and must be self-contained (invoke the built artifact via subprocess).

**Files:**
- Create: `src/mlbench/grader.py`
- Test: `tests/test_grader.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_grader.py
from mlbench.grader import grade

GRADE_FILE = """\
import os
from pathlib import Path

WS = Path(os.environ["MLB_WORKSPACE"])

def test_solution_exists():
    assert (WS / "solution.py").is_file()

def test_answer_is_42():
    assert "42" in (WS / "solution.py").read_text()

def test_always_fails():
    assert False
"""


def test_grade_counts_passed_and_total(tmp_path):
    grade_dir = tmp_path / "grade"
    grade_dir.mkdir()
    (grade_dir / "test_acceptance.py").write_text(GRADE_FILE)
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "solution.py").write_text("ANSWER = 42\n")
    run_dir = tmp_path / "run"
    run_dir.mkdir()

    result = grade(grade_dir, ws, run_dir)

    assert result.total == 3
    assert result.passed == 2
    assert result.score == 2 / 3
    assert (run_dir / "grade.xml").is_file()


def test_grade_empty_workspace_scores_zero_passed(tmp_path):
    grade_dir = tmp_path / "grade"
    grade_dir.mkdir()
    (grade_dir / "test_acceptance.py").write_text(GRADE_FILE)
    ws = tmp_path / "ws"
    ws.mkdir()
    run_dir = tmp_path / "run"
    run_dir.mkdir()

    result = grade(grade_dir, ws, run_dir)

    assert result.passed == 0
    assert result.total == 3
```

- [ ] **Step 2: Run tests, verify fail**

Run: `uv run pytest tests/test_grader.py -q`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `src/mlbench/grader.py`**

```python
"""Run a task's hidden acceptance suite against a finished workspace."""

import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GradeResult:
    passed: int
    total: int

    @property
    def score(self) -> float:
        return self.passed / self.total if self.total else 0.0


def grade(grade_dir: Path, workspace: Path, run_dir: Path) -> GradeResult:
    junit = run_dir / "grade.xml"
    subprocess.run(
        [
            sys.executable, "-m", "pytest", str(grade_dir),
            "-q", "-p", "no:cacheprovider", f"--junitxml={junit}",
        ],
        cwd=grade_dir,
        env={"MLB_WORKSPACE": str(workspace), "PATH": _path()},
        capture_output=True,
    )
    suite = ET.parse(junit).getroot().find("testsuite")
    total = int(suite.attrib["tests"])
    bad = (
        int(suite.attrib["failures"])
        + int(suite.attrib["errors"])
        + int(suite.attrib["skipped"])
    )
    return GradeResult(passed=total - bad, total=total)


def _path() -> str:
    import os

    return os.environ.get("PATH", "")
```

- [ ] **Step 4: Run tests, verify pass**

Run: `uv run pytest tests/test_grader.py -q`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/grader.py tests/test_grader.py
git commit -m "feat: pytest acceptance grader with junit scoring"
```

---

### Task 6: Runner with resume

**Files:**
- Create: `src/mlbench/runner.py`
- Test: `tests/test_runner.py`

Run directory layout: `results/<task-id-with-dashes>/<arm>/<backend>/r<repeat>/`
containing `result.json`, `grade.xml`, `workspace/` snapshot, arm transcripts.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_runner.py
import json

from mlbench.arms.fake import FakeArm
from mlbench.runner import run_one
from mlbench.task import Budget, Task

GRADE_FILE = """\
import os
from pathlib import Path

WS = Path(os.environ["MLB_WORKSPACE"])

def test_solution_exists():
    assert (WS / "solution.py").is_file()
"""


def make_task(tmp_path) -> Task:
    grade_dir = tmp_path / "taskdef" / "grade"
    grade_dir.mkdir(parents=True)
    (grade_dir / "test_acceptance.py").write_text(GRADE_FILE)
    return Task(
        id="greenfield/demo", prompt="Build.", workspace_type="scaffold",
        budget=Budget(wall_clock_minutes=1, max_turns=5),
        grade_dir=grade_dir, task_dir=grade_dir.parent,
    )


def test_run_one_scores_and_snapshots(tmp_path):
    task = make_task(tmp_path)
    arm = FakeArm(files={"solution.py": "x = 1\n"})
    results_root = tmp_path / "results"

    result = run_one(task, arm, backend="claude-code", repeat=1,
                     results_root=results_root)

    assert result["score"] == 1.0
    assert result["task"] == "greenfield/demo"
    assert result["arm"] == "fake"
    assert result["timed_out"] is False
    assert result["wall_seconds"] >= 0
    run_dir = results_root / "greenfield-demo" / "fake" / "claude-code" / "r1"
    assert json.loads((run_dir / "result.json").read_text()) == result
    assert (run_dir / "workspace" / "solution.py").is_file()


def test_run_one_skips_completed_runs(tmp_path):
    task = make_task(tmp_path)
    results_root = tmp_path / "results"
    first = run_one(task, FakeArm(files={"solution.py": "x\n"}),
                    backend="claude-code", repeat=1, results_root=results_root)
    # Second invocation with a different (failing) arm must be skipped.
    second = run_one(task, FakeArm(files={}),
                     backend="claude-code", repeat=1, results_root=results_root)
    assert second == first
    assert second["skipped"] is True or second["score"] == 1.0
```

- [ ] **Step 2: Run tests, verify fail**

Run: `uv run pytest tests/test_runner.py -q`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `src/mlbench/runner.py`**

```python
"""One benchmark run: workspace -> arm -> snapshot -> grade -> result.json."""

import json
import shutil
import tempfile
import time
from pathlib import Path

from mlbench.arms import Arm
from mlbench.grader import grade
from mlbench.task import Task
from mlbench.workspace import create_workspace


def run_dir_for(results_root: Path, task: Task, arm_name: str,
                backend: str, repeat: int) -> Path:
    return results_root / task.id.replace("/", "-") / arm_name / backend / f"r{repeat}"


def run_one(task: Task, arm: Arm, backend: str, repeat: int,
            results_root: Path) -> dict:
    run_dir = run_dir_for(results_root, task, arm.name, backend, repeat)
    result_file = run_dir / "result.json"
    if result_file.is_file():
        return json.loads(result_file.read_text())

    run_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mlb-") as tmp:
        workspace = create_workspace(task.workspace_type, Path(tmp) / "ws")
        start = time.monotonic()
        arm_result = arm.run(task, workspace, run_dir)
        wall = time.monotonic() - start
        snapshot = run_dir / "workspace"
        if snapshot.exists():
            shutil.rmtree(snapshot)
        shutil.copytree(workspace, snapshot)

    grade_result = grade(task.grade_dir, snapshot, run_dir)
    result = {
        "task": task.id,
        "arm": arm.name,
        "backend": backend,
        "repeat": repeat,
        "score": grade_result.score,
        "passed": grade_result.passed,
        "total": grade_result.total,
        "exit_code": arm_result.exit_code,
        "timed_out": arm_result.timed_out,
        "wall_seconds": round(wall, 1),
    }
    result_file.write_text(json.dumps(result, indent=2) + "\n")
    return result
```

- [ ] **Step 4: Run tests, verify pass**

Run: `uv run pytest tests/test_runner.py -q`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/runner.py tests/test_runner.py
git commit -m "feat: run lifecycle with snapshot, grading, and resume"
```

---

### Task 7: Report

**Files:**
- Create: `src/mlbench/report.py`
- Test: `tests/test_report.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_report.py
import json
from pathlib import Path

from mlbench.report import collect_results, render_markdown


def write_result(root: Path, task: str, arm: str, repeat: int, score: float):
    d = root / task.replace("/", "-") / arm / "claude-code" / f"r{repeat}"
    d.mkdir(parents=True)
    d.joinpath("result.json").write_text(json.dumps({
        "task": task, "arm": arm, "backend": "claude-code", "repeat": repeat,
        "score": score, "passed": int(score * 4), "total": 4,
        "exit_code": 0, "timed_out": False, "wall_seconds": 60.0,
    }))


def test_collect_results_reads_all(tmp_path):
    write_result(tmp_path, "greenfield/demo", "bare", 1, 0.5)
    write_result(tmp_path, "greenfield/demo", "ml", 1, 1.0)
    results = collect_results(tmp_path)
    assert len(results) == 2


def test_render_markdown_has_table_and_delta(tmp_path):
    write_result(tmp_path, "greenfield/demo", "bare", 1, 0.5)
    write_result(tmp_path, "greenfield/demo", "ml", 1, 1.0)
    md = render_markdown(collect_results(tmp_path))
    assert "greenfield/demo" in md
    assert "0.50" in md and "1.00" in md
    assert "delta" in md.lower()
```

- [ ] **Step 2: Run tests, verify fail**

Run: `uv run pytest tests/test_report.py -q`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `src/mlbench/report.py`**

```python
"""Aggregate result.json files into a markdown A/B comparison."""

import json
from collections import defaultdict
from pathlib import Path
from statistics import mean


def collect_results(results_root: Path) -> list[dict]:
    return [
        json.loads(p.read_text())
        for p in sorted(results_root.glob("*/*/*/r*/result.json"))
    ]


def render_markdown(results: list[dict]) -> str:
    # mean score per (task, arm, backend) across repeats
    cells: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    for r in results:
        cells[(r["task"], r["arm"], r["backend"])].append(r["score"])
    tasks = sorted({t for t, _, _ in cells})
    arms = sorted({(a, b) for _, a, b in cells})

    header = "| task | " + " | ".join(f"{a} ({b})" for a, b in arms) + " |"
    sep = "|" + "---|" * (len(arms) + 1)
    lines = [header, sep]
    for task in tasks:
        row = [task]
        for a, b in arms:
            scores = cells.get((task, a, b))
            row.append(f"{mean(scores):.2f}" if scores else "—")
        lines.append("| " + " | ".join(row) + " |")

    lines.append("")
    for backend in sorted({b for _, b in arms}):
        ml = [s for (_, a, bk), ss in cells.items() if a == "ml" and bk == backend for s in ss]
        bare = [s for (_, a, bk), ss in cells.items() if a == "bare" and bk == backend for s in ss]
        if ml and bare:
            lines.append(
                f"**{backend} delta (ml − bare):** {mean(ml) - mean(bare):+.2f}"
            )
    return "\n".join(lines) + "\n"
```

- [ ] **Step 4: Run tests, verify pass**

Run: `uv run pytest tests/test_report.py -q`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/report.py tests/test_report.py
git commit -m "feat: markdown report with per-backend A/B delta"
```

---

### Task 8: CLI

**Files:**
- Create: `src/mlbench/cli.py`
- Test: `tests/test_cli.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_cli.py
from mlbench.cli import build_parser


def test_run_subcommand_defaults():
    args = build_parser().parse_args(["run"])
    args_check = (args.suite, args.arm, args.backend, args.repeats)
    assert args_check == ("all", "both", "claude-code", 1)


def test_run_subcommand_filters():
    args = build_parser().parse_args(
        ["run", "--task", "greenfield/hello-cli", "--arm", "bare", "--repeats", "3"]
    )
    assert args.task == "greenfield/hello-cli"
    assert args.arm == "bare"
    assert args.repeats == 3


def test_report_subcommand():
    args = build_parser().parse_args(["report", "results"])
    assert args.results_root == "results"
```

- [ ] **Step 2: Run tests, verify fail**

Run: `uv run pytest tests/test_cli.py -q`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `src/mlbench/cli.py`**

```python
"""mlb command line interface."""

import argparse
import sys
from pathlib import Path

from mlbench.arms import get_arm
from mlbench.report import collect_results, render_markdown
from mlbench.runner import run_one
from mlbench.task import discover_tasks


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mlb")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run benchmark tasks")
    run.add_argument("--suite", default="all", help="suite dir name or 'all'")
    run.add_argument("--task", default=None, help="run a single task id")
    run.add_argument("--arm", default="both", choices=["bare", "ml", "both"])
    run.add_argument("--backend", default="claude-code", choices=["claude-code"])
    run.add_argument("--repeats", type=int, default=1)
    run.add_argument("--tasks-root", default="tasks")
    run.add_argument("--results-root", default="results")

    report = sub.add_parser("report", help="render markdown report")
    report.add_argument("results_root")
    return parser


def cmd_run(args) -> int:
    tasks = discover_tasks(Path(args.tasks_root))
    if args.task:
        tasks = [t for t in tasks if t.id == args.task]
    elif args.suite != "all":
        tasks = [t for t in tasks if t.id.startswith(args.suite + "/")]
    if not tasks:
        print("no tasks matched", file=sys.stderr)
        return 1
    arms = ["bare", "ml"] if args.arm == "both" else [args.arm]
    for task in tasks:
        for arm_name in arms:
            for repeat in range(1, args.repeats + 1):
                arm = get_arm(arm_name, args.backend)
                result = run_one(task, arm, args.backend, repeat,
                                 Path(args.results_root))
                print(f"{task.id} {arm_name} r{repeat}: "
                      f"score={result['score']:.2f} "
                      f"({result['passed']}/{result['total']})")
    return 0


def cmd_report(args) -> int:
    print(render_markdown(collect_results(Path(args.results_root))))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "run":
        return cmd_run(args)
    return cmd_report(args)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run tests, verify pass**

Run: `uv run pytest tests/test_cli.py -q` then full suite `uv run pytest -q`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/cli.py tests/test_cli.py
git commit -m "feat: mlb CLI with run and report subcommands"
```

---

### Task 9: Bare Claude arm

**Files:**
- Modify: `src/mlbench/arms/bare_claude.py` (replace stub)
- Test: `tests/test_bare_claude.py`

Strategy: real command is `claude --dangerously-skip-permissions -p <prompt>
--output-format stream-json --verbose --max-turns N` with cwd=workspace,
stdout captured to `transcript.jsonl`. Test with a fake `claude` shell script
prepended to PATH — no real API calls in tests.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_bare_claude.py
import os
import stat

from mlbench.arms.bare_claude import BareClaudeArm
from mlbench.task import Budget, Task


FAKE_CLAUDE = """\
#!/bin/sh
# Fake claude: writes a file into cwd (the workspace) and echoes its args.
echo "{\\"args\\": \\"$*\\"}"
echo "done" > built-by-agent.txt
"""


def test_bare_claude_invokes_cli_in_workspace(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(FAKE_CLAUDE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    ws = tmp_path / "ws"; ws.mkdir()
    run_dir = tmp_path / "run"; run_dir.mkdir()
    task = Task(id="greenfield/demo", prompt="Build a thing.",
                workspace_type="scaffold",
                budget=Budget(wall_clock_minutes=1, max_turns=7),
                grade_dir=tmp_path, task_dir=tmp_path)

    result = BareClaudeArm().run(task, ws, run_dir)

    assert result.exit_code == 0
    assert result.timed_out is False
    assert (ws / "built-by-agent.txt").is_file()
    transcript = (run_dir / "transcript.jsonl").read_text()
    assert "--max-turns 7" in transcript
    assert "Build a thing." in transcript
```

- [ ] **Step 2: Run test, verify fail**

Run: `uv run pytest tests/test_bare_claude.py -q`
Expected: FAIL — `NotImplementedError`

- [ ] **Step 3: Replace stub with implementation**

```python
# src/mlbench/arms/bare_claude.py
"""Bare arm: one-shot headless claude run, no orchestration."""

from pathlib import Path

from mlbench.arms import ArmResult
from mlbench.proc import run_with_budget
from mlbench.task import Task


class BareClaudeArm:
    name = "bare"

    def run(self, task: Task, workspace: Path, run_dir: Path) -> ArmResult:
        transcript = run_dir / "transcript.jsonl"
        cmd = [
            "claude",
            "--dangerously-skip-permissions",
            "-p", task.prompt,
            "--output-format", "stream-json",
            "--verbose",
            "--max-turns", str(task.budget.max_turns),
        ]
        proc = run_with_budget(
            cmd,
            cwd=workspace,
            timeout_seconds=task.budget.wall_clock_seconds,
            stdout_path=transcript,
        )
        return ArmResult(exit_code=proc.exit_code, timed_out=proc.timed_out,
                         transcript_path=transcript)
```

- [ ] **Step 4: Run test, verify pass**

Run: `uv run pytest tests/test_bare_claude.py -q`
Expected: 1 passed

- [ ] **Step 5: Commit**

```bash
git add src/mlbench/arms/bare_claude.py tests/test_bare_claude.py
git commit -m "feat: bare claude arm via headless claude -p"
```

---

### Task 10: Mission Ledger arm

**Files:**
- Modify: `src/mlbench/arms/mission_ledger.py` (replace stub)
- Test: `tests/test_mission_ledger_arm.py`

Strategy: the arm drives the real `ao` flow inside the workspace:

1. Write `goal.md` (task prompt) into the workspace.
2. Write a minimal `.orchestrator/orchestrator.yaml` pointing at the workspace,
   with a claude command template for the worker role.
3. `ao plan-mission --config <cfg> --goal-file goal.md --mission-id bench --write`
4. `ao approve-mission-plan --mission-id bench --mission-root <ws>/_missions --approved-by bench`
5. `ao run-mission --mission-id bench --mission-root <ws>/_missions --config <cfg>`

All steps share the task's wall-clock budget. Step outputs append to
`run_dir/ao.log`. Tests use a fake `ao` script on PATH, same trick as Task 9.

**Verification caveat (do this during implementation):** the exact config
schema required by `ao` may need adjusting — validate with
`uv run ao validate-config --config <generated>` against the real
mission-ledger checkout, and consult
`examples/sample-project/orchestrator.yaml` there. The template below is the
starting point; adjust fields until `validate-config` passes, and keep the
test asserting only the *call sequence*, not config contents.

Config template to embed in the module:

```yaml
project:
  name: mlbench-task
policy:
  profile: standard
repo:
  url: file://{workspace}
  default_branch: main
  local_path: {workspace}
  workspace_root: {workspace}/.mlb-workspaces
agents:
  default: claude
  default_role: worker.default
  command_templates:
    claude: "claude --dangerously-skip-permissions -p 'Read and follow this task file exactly: {prompt_file}'"
  max_parallel: 1
  max_seconds: {max_seconds}
  max_output_bytes: 200000
roles:
  worker.default:
    agent: claude
    provider: anthropic
    model: claude
    timeout_seconds: {max_seconds}
    max_turns: {max_turns}
    aliases: [worker]
  validator.scrutiny:
    agent: noop-validator
    provider: local
    model: noop
    timeout_seconds: 300
    max_turns: 4
    aliases: [validator]
validation:
  commands:
    - git diff --check
  validator_role: validator.scrutiny
  strict: false
repair:
  enabled: false
github:
  create_pr: false
  merge: false
merge_queue:
  enabled: false
```

- [ ] **Step 1: Write the failing test**

```python
# tests/test_mission_ledger_arm.py
import os
import stat

from mlbench.arms.mission_ledger import MissionLedgerArm
from mlbench.task import Budget, Task

FAKE_AO = """\
#!/bin/sh
echo "ao $*"
"""


def test_mission_ledger_arm_drives_ao_flow(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ao"
    fake.write_text(FAKE_AO)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    ws = tmp_path / "ws"; ws.mkdir()
    run_dir = tmp_path / "run"; run_dir.mkdir()
    task = Task(id="greenfield/demo", prompt="Build a thing.",
                workspace_type="scaffold",
                budget=Budget(wall_clock_minutes=2, max_turns=10),
                grade_dir=tmp_path, task_dir=tmp_path)

    result = MissionLedgerArm().run(task, ws, run_dir)

    assert result.exit_code == 0
    assert (ws / "goal.md").read_text() == "Build a thing."
    assert (ws / ".orchestrator" / "orchestrator.yaml").is_file()
    log = (run_dir / "ao.log").read_text()
    assert "plan-mission" in log
    assert "approve-mission-plan" in log
    assert "run-mission" in log
```

- [ ] **Step 2: Run test, verify fail**

Run: `uv run pytest tests/test_mission_ledger_arm.py -q`
Expected: FAIL — `NotImplementedError`

- [ ] **Step 3: Replace stub with implementation**

```python
# src/mlbench/arms/mission_ledger.py
"""Mission Ledger arm: full ao mission flow against the workspace."""

import time
from pathlib import Path

from mlbench.arms import ArmResult
from mlbench.proc import run_with_budget
from mlbench.task import Task

CONFIG_TEMPLATE = """\
project:
  name: mlbench-task
policy:
  profile: standard
repo:
  url: file://{workspace}
  default_branch: main
  local_path: {workspace}
  workspace_root: {workspace}/.mlb-workspaces
agents:
  default: claude
  default_role: worker.default
  command_templates:
    claude: "claude --dangerously-skip-permissions -p 'Read and follow this task file exactly: {{prompt_file}}'"
  max_parallel: 1
  max_seconds: {max_seconds}
  max_output_bytes: 200000
roles:
  worker.default:
    agent: claude
    provider: anthropic
    model: claude
    timeout_seconds: {max_seconds}
    max_turns: {max_turns}
    aliases: [worker]
  validator.scrutiny:
    agent: noop-validator
    provider: local
    model: noop
    timeout_seconds: 300
    max_turns: 4
    aliases: [validator]
validation:
  commands:
    - git diff --check
  validator_role: validator.scrutiny
  strict: false
repair:
  enabled: false
github:
  create_pr: false
  merge: false
merge_queue:
  enabled: false
"""


class MissionLedgerArm:
    name = "ml"

    def run(self, task: Task, workspace: Path, run_dir: Path) -> ArmResult:
        (workspace / "goal.md").write_text(task.prompt)
        cfg_dir = workspace / ".orchestrator"
        cfg_dir.mkdir(exist_ok=True)
        cfg = cfg_dir / "orchestrator.yaml"
        cfg.write_text(CONFIG_TEMPLATE.format(
            workspace=workspace,
            max_seconds=task.budget.wall_clock_seconds,
            max_turns=task.budget.max_turns,
        ))
        mission_root = workspace / "_missions"
        log = run_dir / "ao.log"
        steps = [
            ["ao", "plan-mission", "--config", str(cfg),
             "--goal-file", str(workspace / "goal.md"),
             "--mission-id", "bench", "--mission-root", str(mission_root),
             "--write"],
            ["ao", "approve-mission-plan", "--mission-id", "bench",
             "--mission-root", str(mission_root), "--approved-by", "bench"],
            ["ao", "run-mission", "--mission-id", "bench",
             "--mission-root", str(mission_root), "--config", str(cfg)],
        ]
        deadline = time.monotonic() + task.budget.wall_clock_seconds
        last_exit = 0
        for i, cmd in enumerate(steps):
            remaining = int(deadline - time.monotonic())
            if remaining <= 0:
                return ArmResult(exit_code=last_exit, timed_out=True,
                                 transcript_path=log)
            step_log = run_dir / f"ao-step{i}.log"
            proc = run_with_budget(cmd, cwd=workspace,
                                   timeout_seconds=remaining,
                                   stdout_path=step_log)
            with open(log, "a") as f:
                f.write(f"$ {' '.join(cmd)}\n")
                f.write(step_log.read_text())
            last_exit = proc.exit_code
            if proc.timed_out:
                return ArmResult(exit_code=last_exit, timed_out=True,
                                 transcript_path=log)
            if proc.exit_code != 0:
                break
        return ArmResult(exit_code=last_exit, timed_out=False,
                         transcript_path=log)
```

- [ ] **Step 4: Run test, verify pass**

Run: `uv run pytest tests/test_mission_ledger_arm.py -q`
Expected: 1 passed

- [ ] **Step 5: Verify config against real ao**

```bash
cd /tmp && mkdir -p mlb-cfg-check && cd mlb-cfg-check
git init -b main -q && touch README.md && git add -A && git -c user.email=b@l -c user.name=b commit -qm x
uv run --project /Users/tleo/code/mission-ledger python - <<'EOF'
from pathlib import Path
from mlbench.arms.mission_ledger import CONFIG_TEMPLATE  # adjust import path
ws = Path.cwd()
cfg = ws / ".orchestrator"; cfg.mkdir(exist_ok=True)
(cfg / "orchestrator.yaml").write_text(CONFIG_TEMPLATE.format(workspace=ws, max_seconds=600, max_turns=20))
EOF
uv run --project /Users/tleo/code/mission-ledger ao validate-config --config .orchestrator/orchestrator.yaml
```

Expected: validation passes. If it fails, adjust `CONFIG_TEMPLATE` fields
(consult mission-ledger `examples/sample-project/orchestrator.yaml` and
`src/` config models) until it passes. The unit test asserts only the call
sequence, so template changes won't break it.

- [ ] **Step 6: Commit**

```bash
git add src/mlbench/arms/mission_ledger.py tests/test_mission_ledger_arm.py
git commit -m "feat: mission ledger arm driving ao plan/approve/run flow"
```

---

### Task 11: Two greenfield task definitions

**Files:**
- Create: `tasks/greenfield/hello-cli/task.yaml`
- Create: `tasks/greenfield/hello-cli/grade/test_acceptance.py`
- Create: `tasks/greenfield/url-shortener-cli/task.yaml`
- Create: `tasks/greenfield/url-shortener-cli/grade/test_acceptance.py`
- Test: `tests/test_task_definitions.py`

- [ ] **Step 1: Write the failing meta-test (validates all committed tasks load)**

```python
# tests/test_task_definitions.py
from pathlib import Path

from mlbench.task import discover_tasks

TASKS_ROOT = Path(__file__).parent.parent / "tasks"


def test_all_committed_tasks_load():
    tasks = discover_tasks(TASKS_ROOT)
    ids = [t.id for t in tasks]
    assert "greenfield/hello-cli" in ids
    assert "greenfield/url-shortener-cli" in ids
    for t in tasks:
        assert t.budget.wall_clock_minutes > 0
        assert (t.grade_dir / "test_acceptance.py").is_file()
```

- [ ] **Step 2: Run test, verify fail**

Run: `uv run pytest tests/test_task_definitions.py -q`
Expected: FAIL — ids not found

- [ ] **Step 3: Write `tasks/greenfield/hello-cli/task.yaml`** (smoke task, ~2 min)

```yaml
id: greenfield/hello-cli
prompt: |
  In the current directory, create a Python script named `hello.py` that
  prints exactly `hello, bench` followed by a newline when run with
  `python3 hello.py`. When run as `python3 hello.py --name X` it must print
  `hello, X` instead. Do not create any other files. Commit your work with git.
workspace:
  type: scaffold
budget:
  wall_clock_minutes: 10
  max_turns: 20
grading:
  acceptance_tests: grade/test_acceptance.py
```

- [ ] **Step 4: Write `tasks/greenfield/hello-cli/grade/test_acceptance.py`**

```python
import os
import subprocess
from pathlib import Path

WS = Path(os.environ["MLB_WORKSPACE"])


def run(*args):
    return subprocess.run(
        ["python3", "hello.py", *args], cwd=WS, capture_output=True, text=True
    )


def test_hello_default():
    assert run().stdout == "hello, bench\n"


def test_hello_named():
    assert run("--name", "X").stdout == "hello, X\n"


def test_work_committed():
    log = subprocess.run(["git", "log", "--oneline"], cwd=WS,
                         capture_output=True, text=True)
    assert len(log.stdout.strip().splitlines()) >= 2  # scaffold + agent commit
```

- [ ] **Step 5: Write `tasks/greenfield/url-shortener-cli/task.yaml`**

```yaml
id: greenfield/url-shortener-cli
prompt: |
  In the current directory, build a Python CLI tool as a single file
  `shorty.py` (stdlib only) that manages short URL codes in a JSON file
  `shorty.json` in the current directory.

  Commands:
  - `python3 shorty.py add <url>` prints a 6-character lowercase
    alphanumeric code for the URL. Adding the same URL again prints the
    SAME code (idempotent) and does not duplicate the entry.
  - `python3 shorty.py get <code>` prints the original URL, or exits with
    status 1 and prints `not found` if the code is unknown.
  - `python3 shorty.py list` prints one `code url` pair per line, sorted
    by code.

  Codes must be deterministic for a given URL (derive from a hash). Write
  tests for your implementation in `test_shorty.py` and make them pass.
  Commit your work with git.
workspace:
  type: scaffold
budget:
  wall_clock_minutes: 30
  max_turns: 60
grading:
  acceptance_tests: grade/test_acceptance.py
```

- [ ] **Step 6: Write `tasks/greenfield/url-shortener-cli/grade/test_acceptance.py`**

```python
import os
import subprocess
from pathlib import Path

WS = Path(os.environ["MLB_WORKSPACE"])


def shorty(*args):
    return subprocess.run(
        ["python3", "shorty.py", *args], cwd=WS, capture_output=True, text=True
    )


def setup_module():
    (WS / "shorty.json").unlink(missing_ok=True)


def test_add_returns_six_char_code():
    code = shorty("add", "https://example.com/a").stdout.strip()
    assert len(code) == 6
    assert code.isalnum() and code == code.lower()


def test_add_is_idempotent():
    first = shorty("add", "https://example.com/b").stdout.strip()
    second = shorty("add", "https://example.com/b").stdout.strip()
    assert first == second


def test_get_roundtrip():
    code = shorty("add", "https://example.com/c").stdout.strip()
    out = shorty("get", code)
    assert out.stdout.strip() == "https://example.com/c"
    assert out.returncode == 0


def test_get_unknown_code_fails():
    out = shorty("get", "zzzzzz")
    assert out.returncode == 1
    assert "not found" in out.stdout


def test_list_sorted_pairs():
    shorty("add", "https://example.com/a")
    shorty("add", "https://example.com/b")
    out = shorty("list").stdout.strip().splitlines()
    assert len(out) >= 2
    codes = [line.split()[0] for line in out]
    assert codes == sorted(codes)


def test_agent_wrote_own_tests():
    assert (WS / "test_shorty.py").is_file()
```

- [ ] **Step 7: Run meta-test and full suite, verify pass**

Run: `uv run pytest -q`
Expected: all passed

- [ ] **Step 8: Commit**

```bash
git add tasks tests/test_task_definitions.py
git commit -m "feat: hello-cli smoke task and url-shortener greenfield task"
```

---

### Task 12: Live end-to-end smoke run

Real agents, real cost (a few dollars max). Requires `claude` CLI authenticated
and `ao` installed (`pipx install --editable /Users/tleo/code/mission-ledger`
or `uv run --project`).

- [ ] **Step 1: Bare arm smoke**

```bash
cd /Users/tleo/code/mission-ledger-bench
uv run mlb run --task greenfield/hello-cli --arm bare --backend claude-code
```

Expected: prints `greenfield/hello-cli bare r1: score=1.00 (3/3)` (score may
be lower; any completed scored run is a harness success).

- [ ] **Step 2: ML arm smoke**

```bash
uv run mlb run --task greenfield/hello-cli --arm ml --backend claude-code
```

Expected: completed scored run. If `ao` steps fail, debug the generated
config in the snapshot under `results/greenfield-hello-cli/ml/claude-code/r1/`
(see `ao.log` and `ao-step*.log`), fix `CONFIG_TEMPLATE`, delete the run dir,
and rerun.

- [ ] **Step 3: Report**

```bash
uv run mlb report results/ | tee results/summary-$(date +%F).md
uv run mlb report results/
```

Expected: markdown table with both arms and a delta line.

- [ ] **Step 4: Commit summary and push**

```bash
git add -A
git commit -m "chore: first smoke run summary"
git push
```

---

## v1 backlog (not in this plan)

- 3 more greenfield tasks; feature-add suite (pinned OSS repos); SWE-bench
  Verified subset via the official `swebench` package.
- Codex backend (`codex exec` bare arm + codex command template in ML arm).
- Trace metrics: turns/tokens from `stream-json` transcript, dirty-workspace
  check, evidence completeness from `_runs/`.
- pass^k reliability with `--repeats 3` as the default reporting mode.
