# Behavior QA Lane Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Status:** Implemented in PR #19 (`feat/behavior-qa-lane`). This plan intentionally travels with the feature PR so reviewers can compare the proposed slice against the delivered behavior, tests, and evidence updates.

**Archive note:** Completed and merged to `main` in PR #19. Superseded as the active execution plan by behavior artifacts and user delivery.

**Goal:** Add a host-owned behavior QA lane that can run bounded end-to-end checks, collect user-visible artifacts, feed them to validators, and render them in evidence.

**Architecture:** Keep `run-local` as the worker-cell primitive. Add behavior checks as an optional post-worker, pre-validator phase. Behavior checks are host-owned command adapters first: they run bounded shell commands in the isolated workspace, collect declared artifacts into `_runs/<run_id>/behavior/`, attach structured results to `RunResult`, and expose those artifacts to the validator prompt and evidence renderer. Browser/computer-use automation stays behind an adapter boundary; this phase only needs deterministic command-based checks.

**Tech Stack:** Python dataclasses, stdlib `subprocess`/`json`/`shutil`, pytest, existing `RunConfig` / `RunResult` / validator / evidence pipeline.

**Related technical debt:** TD-008, TD-002, TD-003.  
**Related specs:** `specs/behavior-validation-system.md`, `specs/validator-system.md`, `specs/evidence-and-handoff-system.md`.

---

## Why this is next

The merged validator phase made validation contracts enforceable by a fresh-context reviewer. The next missing proof type is *behavioral evidence*: screenshots, traces, logs, or scripted end-to-end checks that show user-visible behavior, not just code/test claims.

This should come before the full mission state/control plane because mission orchestration needs trustworthy milestone evidence. Without a behavior QA lane, the validator can still only inspect static artifacts, logs, diffs, and handoffs.

## Discussion needed?

Default recommendation: proceed with this phase.

The only meaningful product decision is whether behavior QA should be limited to command-based checks first or jump directly to Playwright/browser/computer-use. I recommend command-based first because it gives the orchestrator the durable artifact model and evidence plumbing without coupling the repo to any one UI stack. Browser automation can plug into the same interface later.

## Current baseline on `main`

Already present:

- validation assertions and worker handoffs in `src/agent_orchestrator/core/models.py`;
- validation-contract extraction in `src/agent_orchestrator/core/validation_contracts.py`;
- validator output parsing and prompt rendering;
- optional `run-local --validator-agent ...`;
- strict validator gating;
- one bounded repair attempt;
- evidence rendering for validation contract, validator verdicts, handoff, and repair attempt;
- merge-queue landing support and CI.

Missing:

- no `BehaviorCheck` / `BehaviorResult` model;
- no `RunConfig` behavior-check fields;
- no behavior command runner;
- no behavior artifact copy policy;
- no behavior results in `run.json`;
- no behavior section in `evidence.md`;
- no behavior artifacts in validator context;
- no CLI flags for behavior checks.

## Scope

### In scope

- Add behavior-check and behavior-result models.
- Extend validation assertions with optional behavior expectations.
- Parse simple behavior hints from task markdown.
- Add a bounded command-based behavior runner.
- Add CLI flags for behavior checks and expected artifacts.
- Run behavior checks after worker host validation and before validator execution.
- Store behavior outputs under `_runs/<run_id>/behavior/`.
- Include behavior results in `run.json`, `artifacts.json`, and `evidence.md`.
- Include behavior artifacts/results in validator task packets.
- Add deterministic tests for pass/fail/missing-artifact/validator-context paths.

### Out of scope

- Browser automation implementation.
- Visual diffing.
- Multi-browser matrix.
- Long-lived app/server lifecycle management.
- Unbounded retries or flake quarantine.
- Making behavior checks mandatory for all runs.
- Mission-level aggregation of behavior QA.

## Target behavior

Given a task with one behavior-marked assertion:

```markdown
## Acceptance Criteria
- [ ] [behavior] Export button downloads a CSV file.
- [ ] Empty result sets still produce a header row.
```

and a run command:

```bash
python3 -m agent_orchestrator.cli run-local \
  --agent noop \
  --issue-id BEHAVIOR-1 \
  --repo /path/to/repo \
  --workspace-root /tmp/ao-workspaces \
  --task-file task.md \
  --behavior-check "python3 scripts/check_export.py --artifact out/export-check.json" \
  --behavior-artifact out/export-check.json \
  --validator-agent noop-validator
```

Expected outcome:

1. The worker runs normally.
2. Host validation commands run normally.
3. Behavior check command runs in the isolated workspace with a bounded timeout.
4. Declared artifacts are copied into `_runs/<run_id>/behavior/`.
5. `run.json` contains behavior result status, command, exit code, log path, artifact paths, and missing artifacts.
6. `evidence.md` contains a `## Behavior QA` section.
7. Validator `TASK.md` includes behavior result summaries and artifact paths.
8. A failing behavior check marks the run as failed before publishing pass evidence.
9. A missing declared behavior artifact is visible in evidence and fails behavior status.
10. If no behavior check is configured, behavior QA is `not run` and current behavior is unchanged.

---

## Task 1: Add behavior QA models

**Objective:** Represent configured behavior checks and their collected results without changing runner behavior.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Test: `tests/test_behavior_models.py`

**Step 1: Write failing tests**

Create `tests/test_behavior_models.py`:

```python
from pathlib import Path

from agent_orchestrator.core.models import BehaviorCheck, BehaviorResult, RunResult


def test_behavior_check_to_json() -> None:
    check = BehaviorCheck(
        name="export smoke",
        command="python3 scripts/export_smoke.py",
        expected_artifacts=("out/export.json", "out/export.png"),
        timeout_seconds=30,
    )

    assert check.to_json() == {
        "name": "export smoke",
        "command": "python3 scripts/export_smoke.py",
        "expected_artifacts": ["out/export.json", "out/export.png"],
        "timeout_seconds": 30,
    }


def test_behavior_result_to_json() -> None:
    result = BehaviorResult(
        name="export smoke",
        status="pass",
        command="python3 scripts/export_smoke.py",
        exit_code=0,
        timed_out=False,
        log_path=Path("/tmp/run/behavior/export-smoke.log"),
        artifacts=(Path("/tmp/run/behavior/export.json"),),
        missing_artifacts=(),
        notes="captured export artifact",
    )

    assert result.to_json() == {
        "name": "export smoke",
        "status": "pass",
        "command": "python3 scripts/export_smoke.py",
        "exit_code": 0,
        "timed_out": False,
        "log_path": "/tmp/run/behavior/export-smoke.log",
        "artifacts": ["/tmp/run/behavior/export.json"],
        "missing_artifacts": [],
        "notes": "captured export artifact",
    }
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_behavior_models.py -q
```

Expected: FAIL because `BehaviorCheck` and `BehaviorResult` do not exist.

**Step 3: Implement models**

In `src/agent_orchestrator/core/models.py`:

- Add `BehaviorStatus = Literal["pass", "failed", "timeout", "not_run"]`.
- Add frozen dataclass `BehaviorCheck`:
  - `name: str`
  - `command: str`
  - `expected_artifacts: tuple[str, ...] = ()`
  - `timeout_seconds: float = 120`
  - `to_json()` returning primitive values.
- Add frozen dataclass `BehaviorResult`:
  - `name: str`
  - `status: BehaviorStatus`
  - `command: str`
  - `exit_code: int | None = None`
  - `timed_out: bool = False`
  - `log_path: Path | None = None`
  - `artifacts: tuple[Path, ...] = ()`
  - `missing_artifacts: tuple[str, ...] = ()`
  - `notes: str = ""`
  - `to_json()` returning primitive values.
- Add `behavior_checks: tuple[BehaviorCheck, ...] = ()` to `RunConfig`.
- Add `behavior_results: tuple[BehaviorResult, ...] = ()` to `RunResult`.
- Add `behavior_results` serialization in `RunResult.to_json()`.

**Step 4: Run model tests**

Run:

```bash
python3 -m pytest tests/test_behavior_models.py -q
```

Expected: PASS.

---

## Task 2: Parse behavior hints in validation contracts

**Objective:** Let task authors mark assertions as behavior-oriented without changing existing checklist parsing.

**Files:**
- Modify: `src/agent_orchestrator/core/validation_contracts.py`
- Test: `tests/test_behavior_contract_parsing.py`

**Step 1: Write failing tests**

Create `tests/test_behavior_contract_parsing.py`:

```python
from agent_orchestrator.core.validation_contracts import extract_validation_contract


def test_behavior_marker_sets_behavior_method_and_cleans_statement() -> None:
    assertions = extract_validation_contract(
        """
# Task

## Acceptance Criteria
- [ ] [behavior] Export button downloads a CSV file.
- [ ] [screenshot] Preview page shows the generated chart.
- [ ] Unit parser handles empty rows.
""",
        source="task.md",
        title="CSV export",
    )

    assert assertions[0].method == "behavior"
    assert assertions[0].statement == "Export button downloads a CSV file."
    assert assertions[1].method == "behavior"
    assert assertions[1].statement == "Preview page shows the generated chart."
    assert assertions[2].method == "human_review"


def test_behavior_prefix_sets_behavior_method() -> None:
    assertions = extract_validation_contract(
        """
## Acceptance Criteria
- Behavior: User can create an account from the signup form.
""",
        source="issue.md",
    )

    assert assertions[0].method == "behavior"
    assert assertions[0].statement == "User can create an account from the signup form."
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_behavior_contract_parsing.py -q
```

Expected: FAIL because hints are not parsed.

**Step 3: Implement parsing**

In `validation_contracts.py`:

- Change the intermediate `statements` list to hold `(statement, method)` tuples.
- Add helper `_extract_method_and_statement(text: str) -> tuple[str, ValidationMethod]`.
- Behavior hints:
  - leading `[behavior]` → method `behavior`, strip marker;
  - leading `[screenshot]` → method `behavior`, strip marker;
  - leading `Behavior:` → method `behavior`, strip prefix;
  - otherwise method `human_review`.
- Keep fallback assertion method as `human_review`.

**Step 4: Run parser tests and existing contract tests**

Run:

```bash
python3 -m pytest tests/test_behavior_contract_parsing.py tests/test_models_validation_contract.py tests/test_task_prompt.py -q
```

Expected: PASS.

---

## Task 3: Add command-based behavior runner

**Objective:** Run bounded host-owned behavior checks and collect declared artifacts.

**Files:**
- Create: `src/agent_orchestrator/core/behavior.py`
- Test: `tests/test_behavior_runner.py`

**Step 1: Write failing tests**

Create `tests/test_behavior_runner.py` with temp workspace/run dirs:

```python
from pathlib import Path

from agent_orchestrator.core.behavior import run_behavior_checks
from agent_orchestrator.core.models import BehaviorCheck


def test_behavior_runner_collects_declared_artifacts(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    run_dir = tmp_path / "run"
    command = "python3 -c \"from pathlib import Path; Path('out').mkdir(); Path('out/report.json').write_text('{\\\"ok\\\": true}')\""

    results, artifacts = run_behavior_checks(
        checks=(BehaviorCheck(name="export smoke", command=command, expected_artifacts=("out/report.json",)),),
        workspace=workspace,
        run_dir=run_dir,
    )

    assert results[0].status == "pass"
    assert results[0].exit_code == 0
    assert (run_dir / "behavior" / "export-smoke" / "report.json").exists()
    assert len(artifacts) == 2  # behavior log + collected artifact


def test_behavior_runner_fails_missing_artifact(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    run_dir = tmp_path / "run"

    results, _ = run_behavior_checks(
        checks=(BehaviorCheck(name="missing", command="python3 -c 'print(123)'", expected_artifacts=("out/missing.png",)),),
        workspace=workspace,
        run_dir=run_dir,
    )

    assert results[0].status == "failed"
    assert results[0].missing_artifacts == ("out/missing.png",)


def test_behavior_runner_records_timeout(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    run_dir = tmp_path / "run"

    results, _ = run_behavior_checks(
        checks=(BehaviorCheck(name="slow", command="python3 -c 'import time; time.sleep(2)'", timeout_seconds=0.1),),
        workspace=workspace,
        run_dir=run_dir,
    )

    assert results[0].status == "timeout"
    assert results[0].timed_out is True
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_behavior_runner.py -q
```

Expected: FAIL because `core.behavior` does not exist.

**Step 3: Implement runner**

Create `src/agent_orchestrator/core/behavior.py`:

- Add `slugify_behavior_name(name: str) -> str`.
- Add `run_behavior_checks(checks, workspace, run_dir) -> tuple[tuple[BehaviorResult, ...], tuple[Artifact, ...]]`.
- For each check:
  - create `run_dir / "behavior" / slug`;
  - run `check.command` with `shell=True`, `cwd=workspace`, bounded by `check.timeout_seconds`;
  - write combined stdout/stderr to `behavior/<slug>/command.log`;
  - copy each declared relative artifact from workspace into `behavior/<slug>/` preserving basename;
  - status rules:
    - timeout → `timeout`;
    - non-zero exit → `failed`;
    - missing declared artifact → `failed`;
    - otherwise → `pass`;
  - return `Artifact("log", f"Behavior log: {name}", log_path, mime_type="text/plain")`;
  - return artifact entries for copied files using media-aware types:
    - `.png`, `.jpg`, `.jpeg`, `.webp` → `screenshot`;
    - `.mp4`, `.webm`, `.mov` → `video`;
    - `.zip`, `.trace` → `trace`;
    - `.json` → `json`;
    - otherwise `other`.

**Step 4: Run behavior runner tests**

Run:

```bash
python3 -m pytest tests/test_behavior_runner.py -q
```

Expected: PASS.

---

## Task 4: Wire behavior checks into `run-local`

**Objective:** Run behavior checks after host validation and before validator execution.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_behavior_runner_integration.py`

**Step 1: Write failing integration tests**

Create `tests/test_behavior_runner_integration.py`:

```python
import json
import subprocess
from pathlib import Path


def init_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    (path / "README.md").write_text("# repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)


def test_run_local_executes_behavior_check_before_validator(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)
    task = tmp_path / "task.md"
    task.write_text("## Acceptance Criteria\n- [ ] [behavior] command writes artifact\n")
    workspace_root = tmp_path / "workspaces"

    result = subprocess.run(
        [
            "python3", "-m", "agent_orchestrator.cli", "run-local",
            "--agent", "noop",
            "--issue-id", "BEHAVIOR-CLI",
            "--repo", str(repo),
            "--workspace-root", str(workspace_root),
            "--task-file", str(task),
            "--behavior-check", "python3 -c \"from pathlib import Path; Path('out').mkdir(); Path('out/report.json').write_text('ok')\"",
            "--behavior-artifact", "out/report.json",
            "--validator-agent", "noop-validator",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["behavior_results"][0]["status"] == "pass"
    assert data["validator_run"] is not None
```

**Step 2: Run test to verify failure**

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_behavior_runner_integration.py -q
```

Expected: FAIL because CLI flags and runner wiring do not exist.

**Step 3: Add CLI flags**

In `src/agent_orchestrator/cli.py` for `run-local`:

- Add `--behavior-check` with `action="append"`, default `None`.
- Add `--behavior-artifact` with `action="append"`, default `None`.
- Add `--behavior-timeout` with `type=float`, default `120`.

For this phase, use one artifact list shared by all behavior checks. If multiple checks are supplied, every check gets the same declared artifacts. This is intentionally simple and should be revisited when repo config lands.

Construct checks:

```python
from agent_orchestrator.core.models import BehaviorCheck

behavior_checks = tuple(
    BehaviorCheck(
        name=f"behavior-{index}",
        command=command,
        expected_artifacts=tuple(args.behavior_artifact or ()),
        timeout_seconds=args.behavior_timeout,
    )
    for index, command in enumerate(args.behavior_check or (), start=1)
)
```

Pass `behavior_checks=behavior_checks` into `RunConfig`.

**Step 4: Wire runner in `local_runner.py`**

- Import `run_behavior_checks`.
- After computing `worker_status` and initial artifacts, run behavior checks if `config.behavior_checks` is non-empty.
- Append returned behavior artifacts to `artifacts`.
- If any behavior result status is `failed` or `timeout`, set `worker_status = "failed"` unless the original status was `timeout` or `blocked`.
- Include `behavior_results=behavior_results` in the initial `RunResult` before validator execution so validators can inspect them.
- Preserve no-behavior default behavior.

**Step 5: Run integration test**

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_behavior_runner_integration.py -q
```

Expected: PASS.

---

## Task 5: Render behavior QA in evidence

**Objective:** Make behavior evidence human-inspectable in `evidence.md` and machine-inspectable in `run.json`.

**Files:**
- Modify: `src/agent_orchestrator/core/evidence.py`
- Test: `tests/test_behavior_evidence_rendering.py`

**Step 1: Write failing tests**

Create `tests/test_behavior_evidence_rendering.py` using a minimal `RunResult` fixture with one `BehaviorResult`.

Assert generated evidence contains:

- `## Behavior QA`
- behavior check name;
- status;
- log path;
- copied artifact path;
- missing artifact list when present.

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_behavior_evidence_rendering.py -q
```

Expected: FAIL because no behavior section exists.

**Step 3: Implement evidence section**

In `evidence.py`:

- Add `_behavior_section(result: RunResult) -> str`.
- Insert it after `## Validation` and before `## Validation contract`.
- Render `- not run` when `result.behavior_results` is empty.
- For each result, render:
  - name;
  - status;
  - command;
  - exit code;
  - timeout flag;
  - log path;
  - artifact paths;
  - missing artifacts;
  - notes.

**Step 4: Run evidence tests**

Run:

```bash
python3 -m pytest tests/test_behavior_evidence_rendering.py tests/test_integration_validator_repair_loop.py -q
```

Expected: PASS.

---

## Task 6: Add behavior artifacts to validator context

**Objective:** Let validators cite behavior QA output when producing assertion verdicts.

**Files:**
- Modify: `src/agent_orchestrator/core/validator_prompt.py`
- Test: `tests/test_behavior_validator_context.py`

**Step 1: Write failing tests**

Create `tests/test_behavior_validator_context.py`:

```python
from pathlib import Path

from agent_orchestrator.core.models import BehaviorResult
from agent_orchestrator.core.validator_prompt import build_validator_prompt

from tests.helpers import make_run_result  # create local helper if none exists


def test_validator_prompt_includes_behavior_results(tmp_path: Path) -> None:
    result = make_run_result(
        tmp_path,
        behavior_results=(
            BehaviorResult(
                name="export smoke",
                status="pass",
                command="python3 scripts/export_smoke.py",
                exit_code=0,
                log_path=tmp_path / "run" / "behavior" / "export-smoke" / "command.log",
                artifacts=(tmp_path / "run" / "behavior" / "export-smoke" / "report.json",),
            ),
        ),
    )

    prompt = build_validator_prompt(result, tmp_path / "run" / "validator")

    assert "## Behavior QA artifacts" in prompt
    assert "export smoke" in prompt
    assert "report.json" in prompt
```

If there is no reusable fixture helper, keep the fixture local to this test file rather than adding broad test infrastructure.

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_behavior_validator_context.py -q
```

Expected: FAIL because the prompt omits behavior QA.

**Step 3: Implement prompt rendering**

In `validator_prompt.py`:

- Add `_render_behavior_refs(result: RunResult) -> str`.
- Add a `## Behavior QA artifacts` section after worker artifacts.
- For empty results, render `- not run`.
- For each result, render status, command, log path, artifact paths, missing artifacts, and notes.
- Keep absolute paths in prompt text.

**Step 4: Run prompt tests**

Run:

```bash
python3 -m pytest tests/test_behavior_validator_context.py tests/test_validator_prompt.py -q
```

Expected: PASS.

---

## Task 7: Full deterministic behavior + validator proof

**Objective:** Prove the complete worker → behavior QA → validator → evidence path in one test.

**Files:**
- Test: `tests/test_integration_behavior_qa_lane.py`

**Step 1: Write integration test**

Create `tests/test_integration_behavior_qa_lane.py` that:

1. creates a temporary git repo;
2. writes a task file with one `[behavior]` assertion;
3. runs `run-local` with:
   - `--agent noop`,
   - one behavior check that writes `out/report.json`,
   - `--behavior-artifact out/report.json`,
   - `--validator-agent noop-validator`;
4. loads the JSON output;
5. asserts behavior status is `pass`;
6. asserts copied behavior artifact exists under `_runs/<run_id>/behavior/`;
7. reads `evidence.md` and asserts it contains `## Behavior QA` and the copied artifact path;
8. reads validator `TASK.md` and asserts it contains `## Behavior QA artifacts`.

**Step 2: Run test to verify pass**

Run:

```bash
PYTHONPATH=src python3 -m pytest tests/test_integration_behavior_qa_lane.py -q
```

Expected: PASS.

---

## Task 8: Documentation and examples

**Objective:** Document how repo operators should invoke behavior QA before config loading exists.

**Files:**
- Modify: `README.md`
- Modify: `specs/behavior-validation-system.md`
- Optional modify: `examples/tasks/noop.md` if a simple behavior example helps.

**Steps:**

1. Add a README subsection under usage explaining:
   - `--behavior-check`;
   - `--behavior-artifact`;
   - `--behavior-timeout`;
   - that this is command-based only for now.
2. Update `specs/behavior-validation-system.md` status from `Not implemented` to `Command-based behavior checks implemented; browser/computer-use adapters future`.
3. Add one example command that writes a JSON artifact.
4. Run markdown local-link validation if the repo has the existing script/snippet available.

---

## Final verification

Run:

```bash
python3 -m pytest
python3 -m compileall src tests
python3 - <<'PY'
from pathlib import Path
import re, sys
root = Path('.')
errors = []
for md in list(root.glob('*.md')) + list(root.glob('docs/**/*.md')) + list(root.glob('specs/**/*.md')):
    text = md.read_text()
    for match in re.finditer(r'\[[^\]]+\]\(([^)#][^)]+)\)', text):
        target = match.group(1)
        if '://' in target or target.startswith('mailto:'):
            continue
        path = (md.parent / target.split('#', 1)[0]).resolve()
        if target.split('#', 1)[0] and not path.exists():
            errors.append(f'{md}: missing link target {target}')
if errors:
    print('\n'.join(errors))
    sys.exit(1)
print('markdown local links ok')
PY
```

Expected:

- all tests pass;
- compileall passes;
- markdown local links are valid;
- an integration run can show behavior QA artifacts in `evidence.md` without opening raw logs.

## PR body checklist for implementation PR

When this plan is implemented, the PR body should include:

- exact behavior-check command used in the smoke proof;
- artifact tree excerpt under `_runs/<run_id>/behavior/`;
- `evidence.md` excerpt showing `## Behavior QA`;
- validator `TASK.md` excerpt showing behavior artifacts;
- local validation commands and results;
- CI status separately from local validation.
