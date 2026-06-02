# Validation Contract and Handoff Foundation Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Make every worker run carry an explicit validation contract and produce a structured handoff artifact, so later validator agents can judge work against pre-declared assertions instead of inferred summaries.

**Architecture:** Add first-class validation assertion and worker handoff models in `core.models`, extract assertions from task/issue markdown before agent execution, inject the contract and required handoff schema into `TASK.md`, collect `handoff.json` after execution, and render assertion/handoff status in evidence. This is the highest-return implementation step because it unlocks TD-002, supports TD-003 validators, and reduces TD-004 handoff ambiguity without requiring the full mission planner yet.

**Tech Stack:** Python dataclasses, stdlib `json`/`re`, pytest, existing `run-local` / `run-github` flow.

**Archive status:** Completed on 2026-05-13 by PR #12. Follow-up schema hardening continues in PR #13.

---

## Why this is the next step

The current runner already creates isolated workspaces, captures diffs/logs, runs host validation commands, writes evidence, and proof-gates tracker closure. The biggest missing leverage point is *pre-implementation correctness*: workers need a declared contract before they start, and later validators need structured claims to compare against.

This plan deliberately avoids building the mission planner first. A mission planner without contracts just decomposes ambiguity faster. Contract + handoff support makes the existing worker cell safer immediately and becomes the substrate for:

- independent validator agents;
- milestone repair loops;
- behavior QA evidence;
- tracker close/merge proof gates;
- mission-level status summaries.

## Scope

### In scope

- Add lightweight validation assertion models.
- Parse acceptance criteria/checklists from local task files and GitHub issue bodies.
- Preserve assertions on `NormalizedIssue` and `RunResult` JSON.
- Inject assertions into worker `TASK.md`.
- Require/instruct workers to write `handoff.json`.
- Copy/validate `handoff.json` into `_runs/<run_id>/handoff.json` when present.
- Mark missing handoff visibly in evidence.
- Add pytest coverage for parsing, prompt rendering, evidence JSON, and missing/present handoff handling.

### Out of scope

- Full mission model/planner.
- Fresh-context validator agents.
- Browser/computer-use QA lane.
- Automatic repair loops.
- Hard-failing missing handoffs for all agents. For the first implementation, missing handoff should be a visible warning/artifact state. Once real agents are adapted, it can become a blocking failure except for `noop` tests.

## Target behavior

Given a task file:

```markdown
# Add CSV export

## Acceptance Criteria
- [ ] Export button downloads a CSV file.
- [ ] CSV includes name, email, and created_at columns.
- [ ] Empty result sets still produce a header row.
```

`run-local` should:

1. parse three required validation assertions;
2. include them in `TASK.md` under `## Validation contract`;
3. tell the worker to write `handoff.json` at the workspace root;
4. copy that file into the run directory if present;
5. include contract and handoff status in `run.json` and `evidence.md`;
6. return a non-pass status only when agent/host validation fails for this first pass, not merely because handoff is missing.

---

## Task 1: Add validation and handoff data models

**Objective:** Represent validation assertions and worker handoffs without changing runner behavior yet.

**Files:**
- Modify: `src/agent_orchestrator/core/models.py`
- Test: `tests/test_models_validation_contract.py`

**Step 1: Write failing tests**

Create `tests/test_models_validation_contract.py`:

```python
from pathlib import Path

from agent_orchestrator.core.models import (
    Handoff,
    NormalizedIssue,
    ValidationAssertion,
)


def test_validation_assertion_to_json() -> None:
    assertion = ValidationAssertion(
        id="AC-001",
        statement="Export button downloads a CSV file.",
        source="task.md:acceptance-criteria",
        required=True,
        method="behavior",
        status="untested",
    )

    assert assertion.to_json() == {
        "id": "AC-001",
        "statement": "Export button downloads a CSV file.",
        "source": "task.md:acceptance-criteria",
        "required": True,
        "method": "behavior",
        "status": "untested",
        "evidence": [],
    }


def test_normalized_issue_serializes_validation_contract() -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="LOCAL-1",
        title="Export CSV",
        body="Body",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="Exports CSV", source="task", required=True),
        ),
    )

    data = issue.to_json()

    assert data["validation_contract"] == [
        {
            "id": "AC-001",
            "statement": "Exports CSV",
            "source": "task",
            "required": True,
            "method": "human_review",
            "status": "untested",
            "evidence": [],
        }
    ]


def test_handoff_to_json() -> None:
    handoff = Handoff(
        path=Path("/tmp/run/handoff.json"),
        present=True,
        valid=True,
        data={"completed": ["Added export"]},
        errors=(),
    )

    assert handoff.to_json()["present"] is True
    assert handoff.to_json()["valid"] is True
    assert handoff.to_json()["data"] == {"completed": ["Added export"]}
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_models_validation_contract.py -q
```

Expected: FAIL because the model classes/fields do not exist.

**Step 3: Implement models**

In `src/agent_orchestrator/core/models.py`:

```python
AssertionStatus = Literal["untested", "pass", "fail", "unknown", "waived"]
ValidationMethod = Literal["static", "scrutiny", "behavior", "human_review"]


@dataclass(frozen=True)
class ValidationAssertion:
    """One pre-implementation claim that must be checked later."""

    id: str
    statement: str
    source: str
    required: bool = True
    method: ValidationMethod = "human_review"
    status: AssertionStatus = "untested"
    evidence: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "statement": self.statement,
            "source": self.source,
            "required": self.required,
            "method": self.method,
            "status": self.status,
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True)
class Handoff:
    """Structured worker-authored handoff collected after a run."""

    path: Path | None
    present: bool
    valid: bool
    data: dict[str, object] | None = None
    errors: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "path": str(self.path) if self.path else None,
            "present": self.present,
            "valid": self.valid,
            "data": self.data,
            "errors": list(self.errors),
        }
```

Then update `NormalizedIssue`:

```python
validation_contract: tuple[ValidationAssertion, ...] = ()
```

Keep the existing `acceptance_criteria: tuple[str, ...] = ()` for compatibility during the transition.

Add `NormalizedIssue.to_json()` and update `RunResult.to_json()` to call it rather than hand-building a partial issue object. Add an optional handoff field to `RunResult`:

```python
handoff: Handoff | None = None
```

Include it in `RunResult.to_json()`:

```python
"handoff": self.handoff.to_json() if self.handoff else None,
```

**Step 4: Run tests**

Run:

```bash
python3 -m pytest tests/test_models_validation_contract.py tests/test_run_store.py tests/test_publishers.py -q
```

Expected: PASS.

**Step 5: Commit**

```bash
git add src/agent_orchestrator/core/models.py tests/test_models_validation_contract.py
git commit -m "feat: add validation contract and handoff models"
```

---

## Task 2: Parse acceptance criteria from markdown tasks/issues

**Objective:** Extract validation assertions from common markdown forms before the worker runs.

**Files:**
- Create: `src/agent_orchestrator/core/validation_contracts.py`
- Modify: `src/agent_orchestrator/issue_sources/local_files.py`
- Modify: `src/agent_orchestrator/issue_sources/github.py`
- Test: `tests/test_validation_contracts.py`

**Step 1: Write failing parser tests**

Create `tests/test_validation_contracts.py`:

```python
from agent_orchestrator.core.validation_contracts import extract_validation_contract


def test_extracts_acceptance_criteria_checklist() -> None:
    body = """
# Feature

## Acceptance Criteria
- [ ] Export button downloads CSV.
- [x] CSV includes headers.

## Notes
- Not a criterion.
"""

    assertions = extract_validation_contract(body, source="task.md")

    assert [item.id for item in assertions] == ["AC-001", "AC-002"]
    assert [item.statement for item in assertions] == [
        "Export button downloads CSV.",
        "CSV includes headers.",
    ]
    assert all(item.required for item in assertions)


def test_extracts_bullets_under_requirements_heading() -> None:
    body = """
## Requirements
- Must support JSON output.
- Must preserve existing text output.
"""

    assertions = extract_validation_contract(body, source="issue")

    assert [item.statement for item in assertions] == [
        "Must support JSON output.",
        "Must preserve existing text output.",
    ]


def test_falls_back_to_draft_assertion_when_no_criteria() -> None:
    body = "Fix the login redirect bug."

    assertions = extract_validation_contract(body, source="issue", title="Login redirect")

    assert len(assertions) == 1
    assert assertions[0].id == "AC-001"
    assert assertions[0].statement == "Complete the requested work: Login redirect"
    assert assertions[0].source == "issue:fallback"
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_validation_contracts.py -q
```

Expected: FAIL because the module does not exist.

**Step 3: Implement parser**

Create `src/agent_orchestrator/core/validation_contracts.py` with stdlib-only parsing:

```python
"""Validation contract extraction helpers."""

from __future__ import annotations

import re

from agent_orchestrator.core.models import ValidationAssertion

CONTRACT_HEADINGS = {
    "acceptance criteria",
    "definition of done",
    "requirements",
}

CHECKBOX_RE = re.compile(r"^\s*[-*]\s*\[[ xX]\]\s+(?P<text>.+?)\s*$")
BULLET_RE = re.compile(r"^\s*[-*]\s+(?P<text>.+?)\s*$")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(?P<title>.+?)\s*$")


def extract_validation_contract(
    body: str,
    *,
    source: str,
    title: str | None = None,
) -> tuple[ValidationAssertion, ...]:
    """Extract assertions from markdown acceptance criteria sections."""

    statements: list[str] = []
    in_contract_section = False

    for line in body.splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            normalized = heading.group("title").strip().rstrip(":").lower()
            in_contract_section = normalized in CONTRACT_HEADINGS
            continue

        checkbox = CHECKBOX_RE.match(line)
        if checkbox:
            statements.append(_clean_statement(checkbox.group("text")))
            continue

        if in_contract_section:
            bullet = BULLET_RE.match(line)
            if bullet:
                statements.append(_clean_statement(bullet.group("text")))

    statements = [statement for statement in statements if statement]
    if not statements:
        fallback = title or _first_nonempty_line(body) or "unspecified task"
        statements = [f"Complete the requested work: {fallback}"]
        source = f"{source}:fallback"

    return tuple(
        ValidationAssertion(
            id=f"AC-{index:03d}",
            statement=statement,
            source=source,
            required=True,
        )
        for index, statement in enumerate(statements, start=1)
    )


def _clean_statement(text: str) -> str:
    return text.strip().rstrip()


def _first_nonempty_line(body: str) -> str | None:
    for line in body.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return stripped
    return None
```

Update issue adapters so each created `NormalizedIssue` has `validation_contract=extract_validation_contract(...)`.

For local task files, parse the task file body and source as `task_file.name`.

For GitHub, parse the issue body and source as `github:<owner/repo>#<number>`.

**Step 4: Run tests**

Run:

```bash
python3 -m pytest tests/test_validation_contracts.py tests/test_github_client.py -q
```

Expected: PASS.

**Step 5: Commit**

```bash
git add src/agent_orchestrator/core/validation_contracts.py src/agent_orchestrator/issue_sources/local_files.py src/agent_orchestrator/issue_sources/github.py tests/test_validation_contracts.py
git commit -m "feat: extract validation contracts from issue markdown"
```

---

## Task 3: Render validation contracts and handoff schema in `TASK.md`

**Objective:** Tell workers exactly what correctness assertions they must satisfy and what handoff JSON they must write.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Test: `tests/test_task_prompt.py`

**Step 1: Write failing prompt tests**

Create `tests/test_task_prompt.py`:

```python
from pathlib import Path

from agent_orchestrator.core.local_runner import build_task_prompt
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, ValidationAssertion


def test_task_prompt_includes_validation_contract(tmp_path: Path) -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="LOCAL-1",
        title="Export CSV",
        body="Body",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="CSV has headers", source="task"),
        ),
    )
    config = RunConfig(issue=issue, agent="noop", repo=tmp_path, workspace_root=tmp_path)

    prompt = build_task_prompt(config, tmp_path / "workspace")

    assert "## Validation contract" in prompt
    assert "AC-001" in prompt
    assert "CSV has headers" in prompt


def test_task_prompt_requires_handoff_json(tmp_path: Path) -> None:
    issue = NormalizedIssue(source="local", external_id="LOCAL-1", title="Task", body="Body")
    config = RunConfig(issue=issue, agent="noop", repo=tmp_path, workspace_root=tmp_path)

    prompt = build_task_prompt(config, tmp_path / "workspace")

    assert "handoff.json" in prompt
    assert '"acceptance_criteria_status"' in prompt
    assert '"commands_run"' in prompt
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_task_prompt.py -q
```

Expected: FAIL because prompt does not include these sections.

**Step 3: Implement rendering helpers**

In `local_runner.py`, add helpers:

```python
def render_validation_contract(config: RunConfig) -> str:
    assertions = config.issue.validation_contract
    if not assertions:
        return "- AC-001: Complete the requested work."
    return "\n".join(
        f"- {item.id} ({'required' if item.required else 'optional'}): {item.statement}"
        for item in assertions
    )


def handoff_schema_text() -> str:
    return '''Write a JSON file named `handoff.json` at the workspace root before finishing.
It must use this shape:

```json
{
  "schema_version": "1",
  "completed": ["short description of completed work"],
  "not_completed": [],
  "commands_run": [{"command": "pytest", "exit_code": 0}],
  "files_changed": ["relative/path.py"],
  "acceptance_criteria_status": [{"id": "AC-001", "status": "pass", "evidence": "what proves it"}],
  "risks": [],
  "followups": [],
  "procedure_compliance": {"stayed_in_workspace": true, "no_secret_access": true}
}
```
'''
```

Then add sections to `build_task_prompt()` after the task body:

```markdown
## Validation contract

{render_validation_contract(config)}

## Required handoff

{handoff_schema_text()}
```

**Step 4: Run tests**

Run:

```bash
python3 -m pytest tests/test_task_prompt.py -q
```

Expected: PASS.

**Step 5: Commit**

```bash
git add src/agent_orchestrator/core/local_runner.py tests/test_task_prompt.py
git commit -m "feat: render validation contract and handoff instructions"
```

---

## Task 4: Collect and validate `handoff.json` after worker execution

**Objective:** Copy worker-authored handoff into the run directory and expose missing/invalid state in `RunResult`.

**Files:**
- Modify: `src/agent_orchestrator/core/local_runner.py`
- Test: `tests/test_handoff_collection.py`

**Step 1: Write failing unit tests for collection helper**

Create `tests/test_handoff_collection.py`:

```python
import json
from pathlib import Path

from agent_orchestrator.core.local_runner import collect_handoff


def test_collect_handoff_missing(tmp_path: Path) -> None:
    handoff = collect_handoff(tmp_path / "workspace", tmp_path / "run")

    assert handoff.present is False
    assert handoff.valid is False
    assert "missing" in handoff.errors[0].lower()


def test_collect_handoff_valid(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    run_dir = tmp_path / "run"
    workspace.mkdir()
    (workspace / "handoff.json").write_text(json.dumps({"completed": ["Done"]}))

    handoff = collect_handoff(workspace, run_dir)

    assert handoff.present is True
    assert handoff.valid is True
    assert handoff.path == run_dir / "handoff.json"
    assert handoff.data == {"completed": ["Done"]}
    assert (run_dir / "handoff.json").exists()


def test_collect_handoff_invalid_json(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    run_dir = tmp_path / "run"
    workspace.mkdir()
    (workspace / "handoff.json").write_text("not-json")

    handoff = collect_handoff(workspace, run_dir)

    assert handoff.present is True
    assert handoff.valid is False
    assert "json" in handoff.errors[0].lower()
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_handoff_collection.py -q
```

Expected: FAIL because `collect_handoff` does not exist.

**Step 3: Implement collection**

In `local_runner.py`:

```python
import json
import shutil

from agent_orchestrator.core.models import Handoff


def collect_handoff(workspace: Path, run_dir: Path) -> Handoff:
    source = workspace / "handoff.json"
    target = run_dir / "handoff.json"
    if not source.exists():
        return Handoff(path=target, present=False, valid=False, errors=("handoff.json missing",))

    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    try:
        data = json.loads(target.read_text())
    except json.JSONDecodeError as exc:
        return Handoff(path=target, present=True, valid=False, errors=(f"invalid JSON: {exc}",))

    if not isinstance(data, dict):
        return Handoff(path=target, present=True, valid=False, errors=("handoff.json root must be an object",))

    return Handoff(path=target, present=True, valid=True, data=data)
```

In `run_local()`, call after validation/diff capture and before constructing `RunResult`:

```python
handoff = collect_handoff(workspace, run_dir)
```

Pass `handoff=handoff` into `RunResult`.

Do **not** fail the run solely for missing/invalid handoff yet. Let evidence surface it first.

**Step 4: Run tests**

Run:

```bash
python3 -m pytest tests/test_handoff_collection.py -q
```

Expected: PASS.

**Step 5: Commit**

```bash
git add src/agent_orchestrator/core/local_runner.py tests/test_handoff_collection.py
git commit -m "feat: collect worker handoff artifact"
```

---

## Task 5: Render contract and handoff status in evidence artifacts

**Objective:** Make contract/handoff state obvious in `evidence.md`, `run.json`, and tracker comments.

**Files:**
- Modify: `src/agent_orchestrator/core/evidence.py`
- Modify: `src/agent_orchestrator/publishers/markdown.py`
- Test: `tests/test_evidence_validation_contract.py`
- Test: `tests/test_publishers.py`

**Step 1: Write failing evidence tests**

Create `tests/test_evidence_validation_contract.py`:

```python
from pathlib import Path

from agent_orchestrator.core.evidence import generate_evidence
from agent_orchestrator.core.models import Handoff, NormalizedIssue, RunResult, ValidationAssertion


def make_result(tmp_path: Path) -> RunResult:
    issue = NormalizedIssue(
        source="local",
        external_id="LOCAL-1",
        title="Export CSV",
        body="Body",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="CSV has headers", source="task"),
        ),
    )
    return RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=tmp_path / "workspace",
        run_dir=tmp_path / "run",
        branch="runner/local-1-noop",
        base_sha="abc",
        head_sha="def",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        diff_stat="",
        changed_files=(),
        handoff=Handoff(path=tmp_path / "run" / "handoff.json", present=False, valid=False, errors=("handoff.json missing",)),
    )


def test_evidence_includes_validation_contract(tmp_path: Path) -> None:
    evidence = generate_evidence(make_result(tmp_path))

    assert "## Validation contract" in evidence
    assert "AC-001" in evidence
    assert "CSV has headers" in evidence


def test_evidence_includes_handoff_status(tmp_path: Path) -> None:
    evidence = generate_evidence(make_result(tmp_path))

    assert "## Handoff" in evidence
    assert "handoff.json missing" in evidence
```

**Step 2: Run test to verify failure**

Run:

```bash
python3 -m pytest tests/test_evidence_validation_contract.py -q
```

Expected: FAIL.

**Step 3: Implement rendering**

In `evidence.py`, add helpers:

```python
def _validation_contract_lines(result: RunResult) -> str:
    if not result.issue.validation_contract:
        return "- none"
    return "\n".join(
        f"- `{item.id}` ({'required' if item.required else 'optional'}, {item.status}): {item.statement}"
        for item in result.issue.validation_contract
    )


def _handoff_lines(result: RunResult) -> str:
    if not result.handoff:
        return "- not collected"
    lines = [
        f"- Present: `{result.handoff.present}`",
        f"- Valid: `{result.handoff.valid}`",
        f"- Path: `{result.handoff.path or 'n/a'}`",
    ]
    for error in result.handoff.errors:
        lines.append(f"- Error: {error}")
    return "\n".join(lines)
```

Add sections to `generate_evidence()` after host validation:

```markdown
## Validation contract

{_validation_contract_lines(result)}

## Handoff

{_handoff_lines(result)}
```

Update `evidence_comment()` to include a compact contract/handoff summary:

```markdown
Validation contract: N assertion(s)  
Handoff: present/valid or missing/invalid
```

**Step 4: Run tests**

Run:

```bash
python3 -m pytest tests/test_evidence_validation_contract.py tests/test_publishers.py -q
```

Expected: PASS.

**Step 5: Commit**

```bash
git add src/agent_orchestrator/core/evidence.py src/agent_orchestrator/publishers/markdown.py tests/test_evidence_validation_contract.py tests/test_publishers.py
git commit -m "feat: include validation contract and handoff in evidence"
```

---

## Task 6: Add a smoke test for `run-local` contract/handoff flow

**Objective:** Prove the CLI flow extracts a contract, runs an agent, and emits contract/handoff metadata in run output.

**Files:**
- Create: `tests/test_run_local_contract_flow.py`

**Step 1: Write smoke test**

Create `tests/test_run_local_contract_flow.py`:

```python
import json
from pathlib import Path

from agent_orchestrator.cli import main


def test_run_local_emits_contract_and_handoff_warning(tmp_path: Path, capsys) -> None:
    repo = tmp_path / "repo"
    workspace_root = tmp_path / "workspaces"
    repo.mkdir()
    (repo / "README.md").write_text("# repo\n")

    # Minimal git repo for local runner clone/diff commands.
    import subprocess

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    task_file = tmp_path / "task.md"
    task_file.write_text(
        """# Update README

## Acceptance Criteria
- [ ] README mentions contract smoke test.
"""
    )

    code = main(
        [
            "run-local",
            "--agent",
            "noop",
            "--issue-id",
            "LOCAL-1",
            "--repo",
            str(repo),
            "--workspace-root",
            str(workspace_root),
            "--task-file",
            str(task_file),
        ]
    )

    assert code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["issue"]["validation_contract"][0]["statement"] == "README mentions contract smoke test."
    assert output["handoff"]["present"] is False
    assert output["handoff"]["valid"] is False
```

**Step 2: Run test to verify behavior**

Run:

```bash
python3 -m pytest tests/test_run_local_contract_flow.py -q
```

Expected: PASS after earlier tasks.

**Step 3: Commit**

```bash
git add tests/test_run_local_contract_flow.py
git commit -m "test: cover run-local validation contract flow"
```

---

## Task 7: Documentation and final verification

**Objective:** Update docs to mark TD-002/TD-004 partially addressed and verify the repo.

**Files:**
- Modify: `docs/TECHNICAL_DEBT.md`
- Modify: `specs/validation-contract-system.md`
- Modify: `specs/evidence-and-handoff-system.md`
- Possibly modify: `README.md` if command behavior changes need mention.

**Step 1: Update docs**

In `docs/TECHNICAL_DEBT.md`:

- Change TD-002 status from `open` to `partial`.
- Change TD-004 status from `open` to `partial`.
- Add a note that first-pass implementation extracts/renders contracts and collects handoffs but does not yet assign independent validator verdicts or hard-fail missing handoffs.

In relevant specs, update current implementation status consistently.

**Step 2: Run full verification**

Run:

```bash
python3 -m pytest
python3 -m compileall src tests
python3 - <<'PY'
from pathlib import Path
import re

root = Path('.')
missing = []
for path in list(root.glob('*.md')) + list((root / 'docs').rglob('*.md')) + list((root / 'specs').rglob('*.md')):
    text = path.read_text()
    for match in re.finditer(r'\[[^\]]+\]\(([^)#][^)]+)\)', text):
        target = match.group(1)
        if '://' in target or target.startswith('mailto:'):
            continue
        target_path = (path.parent / target.split('#', 1)[0]).resolve()
        if not target_path.exists():
            missing.append((str(path), target))
if missing:
    for item in missing:
        print(f'missing link: {item[0]} -> {item[1]}')
    raise SystemExit(1)
print('markdown local links ok')
PY
```

Expected:

- all tests pass;
- compileall passes;
- markdown local links ok.

**Step 3: Commit**

```bash
git add docs/TECHNICAL_DEBT.md specs/validation-contract-system.md specs/evidence-and-handoff-system.md README.md
 git commit -m "docs: update validation contract implementation status"
```

Remove `README.md` from the `git add` command if it was not changed.

---

## Acceptance criteria for this implementation plan

- `NormalizedIssue.to_json()` includes `validation_contract`.
- `RunResult.to_json()` includes `handoff`.
- Local task files with acceptance criteria produce assertions.
- GitHub issues with acceptance criteria produce assertions.
- Worker `TASK.md` includes validation contract and handoff schema.
- `run-local` copies valid `handoff.json` into the run directory.
- Missing or invalid handoff appears in evidence and JSON.
- Evidence packet includes validation contract and handoff status.
- Tracker evidence comments include compact contract/handoff status.
- Existing tests keep passing.
- Full verification commands pass.

## Recommended PR

Branch name:

```text
feat/validation-contract-handoff-foundation
```

PR title:

```text
feat: add validation contract and handoff foundation
```

PR body summary:

```markdown
## Summary
- Adds first-class validation assertions extracted from issue/task markdown.
- Renders validation contracts into worker prompts before implementation.
- Requires and collects worker-authored `handoff.json` artifacts.
- Surfaces contract and handoff state in run JSON, evidence packets, and tracker comments.

## Test Plan
- [ ] `python3 -m pytest`
- [ ] `python3 -m compileall src tests`
- [ ] markdown local link check
```

## Follow-up after this plan

Once this lands, the next implementation plan should add independent validator agents (`validate-run`) that consume:

- `TASK.md`;
- `diff.patch`;
- `run.json`;
- `handoff.json`;
- validation contract assertions.

That validator PR should be able to fail/downgrade runs based on assertion-level verdicts.
