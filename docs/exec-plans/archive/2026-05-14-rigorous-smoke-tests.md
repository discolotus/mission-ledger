# Rigorous Smoke Tests Execution Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Status:** archived — completed on `test/rigorous-smoke-tests`; adds high-signal subprocess smoke coverage for the already-landed mission-control flow.

**Goal:** Add rigorous smoke tests that exercise the real CLI entrypoints and artifact contracts across the mission lifecycle, without using live GitHub/Linear mutation or real autonomous agents.

**Architecture:** Keep smoke tests deterministic, CI-portable, and subprocess-based so they catch parser/module/import/output regressions that direct `main([...])` unit tests can miss. Use temporary git repos, `sys.executable -m agent_orchestrator.cli`, noop/scripted command templates, and temp mission roots/workspaces. The tests should prove local mission artifacts remain canonical while trackers are projection/import surfaces.

**Tech Stack:** Python 3.11+, pytest, stdlib subprocess/json/pathlib, local git.

---

## Scope

Add one focused smoke-test module, tentatively `tests/test_smoke_mission_lifecycle_cli.py`, that covers:

1. conversation-first discussion packet → `plan-mission --discussion-file --write`;
2. approval gate → `approve-mission-plan`;
3. tracker mirror dry-run/write-records → `publish-mission-trackers` without external mutation;
4. serial mission execution → `run-mission --write` against a temp repo using a deterministic local command template;
5. artifact/status inspection → generated mission and run artifacts contain validation contract, handoff, evidence, and mission run refs.

Do not add real network calls. Do not depend on absolute local paths or Tanner's machine-specific environment beyond Python, pytest, and git.

---

### Task 1: Add a subprocess mission lifecycle smoke test

**Objective:** Create a single end-to-end smoke test that runs real CLI subprocesses through the mission lifecycle and validates the durable artifacts.

**Files:**
- Create: `tests/test_smoke_mission_lifecycle_cli.py`

**Step 1: Write failing test**

Create helpers:

- `PROJECT_ROOT = Path(__file__).parent.parent`
- `_run_cli(*args, cwd=PROJECT_ROOT) -> subprocess.CompletedProcess[str]` using `[sys.executable, "-m", "agent_orchestrator.cli", *args]`, `text=True`, `capture_output=True`, `cwd=PROJECT_ROOT`, and `check=False`.
- `_init_repo(repo: Path)` that initializes a temp git repo, configures user identity, writes `README.md`, commits it.
- `_write_scripted_worker(path: Path)` that writes a Python script. The script must run in the cloned workspace, write a small file such as `mission_result.txt`, and write a valid `handoff.json` with at least one passed acceptance criterion id (`A001`) and a changed-file list.
- `_write_config(path, repo, workspace_root, scripted_worker)` that writes JSON config with:
  - `project.name`
  - `repo.local_path`
  - `repo.workspace_root`
  - `agents.default`
  - `roles.worker.agent = "scripted-worker"`
  - `roles.worker.command_template = f"{sys.executable} {scripted_worker}"`
  - validation command such as `python3 -c "from pathlib import Path; assert Path('mission_result.txt').read_text().strip() == 'done'"`

Then implement `test_smoke_conversation_first_mission_lifecycle_cli(tmp_path)`:

1. Write `discussion.json` with a compact mission discussion packet:
   - `mission_goal`: `Ship a deterministic smoke-test mission`
   - `user_context_summary`: mentions no live external tracker mutation
   - `constraints`: deterministic, local-only
   - `acceptance_criteria_candidates`: at least one item, e.g. `Mission execution produces evidence and handoff artifacts`
   - `open_questions`: empty list
   - `desired_tracker_publication_behavior`: `dry_run_only`
   - `provenance`: `chat`
2. Run:
   - `plan-mission --discussion-file <discussion> --mission-id smoke-mission --mission-root <root> --write`
3. Assert return code `0`, JSON status `planned`, and these files exist:
   - `<root>/smoke-mission/discussion.json`
   - `<root>/smoke-mission/discussion.md`
   - `<root>/smoke-mission/mission.json`
   - `<root>/smoke-mission/validation_contract.json`
   - at least one feature-task markdown file.
4. Run:
   - `approve-mission-plan --mission-id smoke-mission --mission-root <root> --approved-by smoke-test`
5. Assert return code `0`, mission JSON has `approved: true`, and approval metadata exists.
6. Run a dry-run tracker mirror:
   - `publish-mission-trackers --mission-id smoke-mission --mission-root <root> --target noop:smoke --dry-run`
7. Assert return code `0`, output status `dry_run`, tracker mirror records are present, and mission JSON was not mutated with persistent mirror records.
8. Run persisted pending mirror records:
   - `publish-mission-trackers --mission-id smoke-mission --mission-root <root> --target noop:smoke --write-records`
9. Assert return code `0`, mission JSON has pending `tracker_mirrors`, and no external URL/remote mutation is required.
10. Run:
    - `run-mission --mission-id smoke-mission --mission-root <root> --config <config> --write`
11. Assert return code `0`, output status is not an error, `run_ids` contains one run id, and mission state progressed to a terminal/passed or no-longer-planned state appropriate to the existing runner behavior.
12. Locate the generated run directory under the configured workspace root and assert it contains:
    - `TASK.md`
    - `agent.log`
    - `validation.log`
    - `handoff.json`
    - `evidence.md`
    - `run.json`
    - `artifacts.json`
13. Assert artifact contents include:
    - `TASK.md` contains `## Validation contract` and the feature-task body.
    - `handoff.json` is valid JSON and includes passed acceptance criteria status.
    - `evidence.md` contains `## Validation contract`, `## Worker handoff`, and the scripted worker completion text.
    - `run.json` contains `mission_id`, `feature_task_id`, `status == "pass"`, validation command results, and handoff data.
    - `artifacts.json` includes an evidence or worker handoff entry.

**Step 2: Run test to verify RED**

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_smoke_mission_lifecycle_cli.py::test_smoke_conversation_first_mission_lifecycle_cli -vv
```

Expected: initially fails because the file/test does not exist, then after writing only the test may expose current implementation gaps. If the implementation already supports the flow, the test may pass after creation; in that case record the green result and avoid production changes.

**Step 3: Minimal implementation**

Prefer no production code changes. If the smoke test reveals a real artifact/CLI gap, make only the smallest targeted fix and keep it within the same PR.

**Step 4: Verify pass**

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_smoke_mission_lifecycle_cli.py -vv
PYTHONPATH=src python3 -m pytest tests/test_plan_mission_cli.py tests/test_run_mission_cli.py tests/test_publish_mission_trackers_cli.py -q
```

---

### Task 2: Add a smoke guard for CLI help/import surface

**Objective:** Add a cheap smoke test that proves the installed module entrypoint exposes the mission-control commands that the lifecycle test depends on.

**Files:**
- Modify: `tests/test_smoke_mission_lifecycle_cli.py`

**Step 1: Write failing test**

Add `test_smoke_cli_help_lists_mission_control_commands()` that runs:

```python
result = _run_cli("--help")
```

Assert return code `0` and stdout includes:

- `plan-mission`
- `approve-mission-plan`
- `publish-mission-trackers`
- `run-mission`
- `operator-report`

**Step 2: Run test to verify pass/failure**

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_smoke_mission_lifecycle_cli.py::test_smoke_cli_help_lists_mission_control_commands -vv
```

This is expected to pass if the CLI surface is currently healthy.

---

### Task 3: Update execution-plan status and README ordering

**Objective:** Keep the repo planning surface accurate for this smoke-test slice.

**Files:**
- Modify: `docs/exec-plans/active/2026-05-14-rigorous-smoke-tests.md`
- Modify: `docs/exec-plans/README.md`

**Steps:**

1. Add a `## Progress / proof` section to this plan after implementation with exact commands and results.
2. Update `docs/exec-plans/README.md` current ordering to show this plan as the active slice and leave no other active plan selected.
3. Do not archive this plan unless the smoke-test slice is fully implemented and verified in the same PR; if fully complete, archive it with a concrete status line and set active back to none.

---

## Progress / proof

Implemented `tests/test_smoke_mission_lifecycle_cli.py` with subprocess-based CLI smoke coverage for:

- `python -m agent_orchestrator.cli --help` mission-control command surface;
- discussion packet planning with `plan-mission --discussion-file --write`;
- approval via `approve-mission-plan`;
- noop tracker mirror dry-run and persisted pending mirror records;
- `run-mission --write` using a temporary git repo and deterministic scripted worker command template;
- generated run artifact contracts: `TASK.md`, `agent.log`, `validation.log`, `handoff.json`, `evidence.md`, `run.json`, and `artifacts.json`.

The smoke intentionally records the current runner behavior for a discussion packet that expands to two feature tasks in one milestone: the first worker run passes and produces full evidence, then mission state becomes `blocked` because the remaining feature task has not produced required assertion evidence yet. That makes the test strict about current behavior without pretending a partial milestone is a completed mission.

Commands/results run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_smoke_mission_lifecycle_cli.py::test_smoke_conversation_first_mission_lifecycle_cli -vv
# RED before test existed: ERROR file or directory not found; 0 items collected.
```

```bash
PYTHONPATH=src python3 -m pytest tests/test_smoke_mission_lifecycle_cli.py -vv
# PASS: 2 passed in 0.58s.
```

```bash
PYTHONPATH=src python3 -m pytest tests/test_plan_mission_cli.py tests/test_run_mission_cli.py tests/test_publish_mission_trackers_cli.py -q
# PASS: 8 passed in 0.06s.
```

```bash
python3 -m ruff check tests/test_smoke_mission_lifecycle_cli.py
# PASS: All checks passed.
```

```bash
git diff --check --cached
# PASS: no whitespace errors.
```

```bash
PYTHONPATH=src python3 -m pytest -q && PYTHONPATH=src python3 -m compileall -q src tests
# PASS: 282 passed in 8.28s; compileall completed with exit code 0.
```

```bash
rm -rf /tmp/agent-orchestrator-smoke-pr && mkdir -p /tmp/agent-orchestrator-smoke-pr && PYTHONPATH=src python3 -m pytest tests/test_smoke_mission_lifecycle_cli.py::test_smoke_conversation_first_mission_lifecycle_cli --basetemp=/tmp/agent-orchestrator-smoke-pr/pytest-tmp -vv
# PASS: 1 passed in 0.51s.
```

Representative artifact inventory from that smoke run:

- `_missions/smoke-mission/discussion.json`
- `_missions/smoke-mission/discussion.md`
- `_missions/smoke-mission/mission.json`
- `_missions/smoke-mission/mission_state.json`
- `_missions/smoke-mission/plan.md`
- `_missions/smoke-mission/status.md`
- `_missions/smoke-mission/validation_contract.json`
- `_missions/smoke-mission/feature-tasks/F001-context.md`
- `_missions/smoke-mission/feature-tasks/F002-constraints.md`
- `workspaces/_runs/<run_id>/TASK.md`
- `workspaces/_runs/<run_id>/agent.log`
- `workspaces/_runs/<run_id>/validation.log`
- `workspaces/_runs/<run_id>/handoff.json`
- `workspaces/_runs/<run_id>/evidence.md`
- `workspaces/_runs/<run_id>/run.json`
- `workspaces/_runs/<run_id>/artifacts.json`

No production code changes were required. Tracker publication remains local/noop only: dry-run output plus pending mirror records, with no live GitHub/Linear mutation.

## Final verification

Run:

```bash
git diff --check
PYTHONPATH=src python3 -m pytest tests/test_smoke_mission_lifecycle_cli.py -vv
PYTHONPATH=src python3 -m pytest -q
PYTHONPATH=src python3 -m compileall -q src tests
```

Also inspect:

```bash
git diff --stat origin/main...HEAD
git status --short --branch
```

## PR proof expectations

The PR body should include:

- exact smoke-test command;
- full-suite/compileall results;
- generated artifact inventory from the smoke flow, if captured during local validation;
- note that tracker publishing is exercised through noop dry-run/pending records only, not live mutation.
