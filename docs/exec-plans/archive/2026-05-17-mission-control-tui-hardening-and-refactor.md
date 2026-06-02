# Mission Control TUI Hardening and Refactor Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Harden PR #42's Mission Control TUI so mission-specific runs/evidence never disappear behind unrelated run DB recency, bad PNG evidence degrades gracefully, CLI/TUI options behave consistently, and the new interface package is split into deeply nested focused modules.

**Architecture:** Keep `agent_orchestrator` as the harness and CLI owner, and keep `agent_orchestrator_tui` as a separate interface/read-model package. Refactor the current monolithic `src/agent_orchestrator_tui/mission_control/app.py` into nested subpackages for read models, rendering, terminal/curses, chat, artifacts, evidence previews, and run lookup. Do not introduce new runtime dependencies; keep PNG preview stdlib-only.

**Tech Stack:** Python 3.11+, argparse, curses, sqlite-backed `RunStore`, pytest, ruff, setuptools package discovery.

**Status note (2026-05-18):** Completed and archived after PR #42 landed on `main`. The landed slice covers mission run lookup past unrelated recent rows, live `--run-limit` propagation, malformed PNG preview safety, lazy CLI TUI import behavior, and modular Mission Control package boundaries.

---

## Current Problems to Fix

1. **Mission runs disappear after enough unrelated recent runs.** `load_mission_control_snapshot()` currently calls `RunStore.list_runs(limit=run_limit)` before filtering by mission. If 50 newer unrelated runs exist, an older but referenced mission run is omitted from Mission Control.
2. **`--run-limit` is ignored in live TUI mode.** The CLI parses it, snapshot mode passes it, but `run_mission_control_tui()` has no `run_limit` parameter.
3. **Malformed PNG evidence can crash Mission Control.** `_render_png_preview()` catches `OSError`, `ValueError`, and `zlib.error`, but `_read_png_pixels()` can raise `IndexError`/`struct.error` on truncated/corrupt PNGs.
4. **CLI imports the TUI eagerly.** `agent_orchestrator.cli` imports `agent_orchestrator_tui` at module import time, weakening the intended package boundary.
5. **`app.py` is too large.** It combines read-model loading, artifact discovery, PNG parsing, rendering, curses input, and chat persistence.

## Target Package Shape

Prefer deep, explicit nesting:

```text
src/agent_orchestrator_tui/
  __init__.py
  mission_control/
    __init__.py
    app.py                         # compatibility facade/re-exports only, or tiny orchestration wrappers
    domain/
      __init__.py
      models.py                    # MissionControlSnapshot, StructuredRecord, ChatMessage, page literals
    data/
      __init__.py
      snapshot_loader.py           # load_mission_control_snapshot
      runs/
        __init__.py
        lookup.py                  # mission/referenced run retrieval helpers
      artifacts/
        __init__.py
        discovery.py               # artifact manifest + structured records
        evidence.py                # evidence ref resolution
      chat/
        __init__.py
        store.py                   # load/append operator chat
    rendering/
      __init__.py
      snapshot.py                  # render_mission_control_snapshot
      sections/
        __init__.py
        overview.py
        milestones.py
        tasks.py
        validation.py
        runs.py
        artifacts.py
        chat.py
      layout/
        __init__.py
        boxes.py
        text.py
      evidence/
        __init__.py
        png.py                     # stdlib PNG preview parser/renderer
    terminal/
      __init__.py
      curses_app.py                # run_mission_control_tui
      input.py                     # optional keyboard helpers if useful
      screen.py                    # draw_screen/screen metrics/border/attrs
```

This exact tree is a target, not a straitjacket. Preserve existing public imports from `agent_orchestrator_tui.mission_control`.

---

### Task 1: Add failing tests for mission-specific run lookup and live `--run-limit`

**Objective:** Prove the run lookup and live-TUI option bugs before fixing them.

**Files:**
- Modify: `tests/test_mission_control.py`
- May import: `sqlite3`, `unittest.mock.patch`, `agent_orchestrator_tui.mission_control.run_mission_control_tui`

**Step 1: Add a helper or inline setup for stale mission run lookup**

Create a test that:

1. Seeds mission `mission-control-demo` with milestone/task `run_refs` / `latest_run_refs` containing `target-run`.
2. Creates a `RunStore` DB.
3. Inserts `target-run` with `mission_id="mission-control-demo"` and an older `created_at`.
4. Inserts at least 50 newer unrelated runs for another mission.
5. Calls `load_mission_control_snapshot(... run_limit=50, include_logs=False)`.
6. Asserts `target-run` is present.

Expected current failure: `snapshot.runs` is empty or missing `target-run`.

**Step 2: Add a CLI/live TUI option propagation test**

Patch the TUI runner from the CLI module after lazy loading is implemented, or patch `agent_orchestrator_tui.mission_control.run_mission_control_tui` if still eager while writing the failing test. The test should call:

```python
main([
    "mission-control",
    "--mission-id", "mission-control-demo",
    "--mission-root", str(mission_root),
    "--runs-db", str(runs_db),
    "--run-limit", "7",
])
```

Assert the runner receives `run_limit=7`.

Expected current failure: `run_limit` is not passed.

**Step 3: Run the focused tests and confirm failure**

Run:

```bash
uv run --with pytest python -m pytest tests/test_mission_control.py -q
```

Expected: the new tests fail for the reasons above.

---

### Task 2: Fix run lookup so mission and referenced runs are fetched before limiting

**Objective:** Mission Control should show the relevant mission runs regardless of unrelated DB recency.

**Files:**
- Modify: `src/agent_orchestrator/core/run_store.py` or add read-only helper methods used by the TUI
- Modify/Create under: `src/agent_orchestrator_tui/mission_control/data/runs/lookup.py`
- Modify: `src/agent_orchestrator_tui/mission_control/data/snapshot_loader.py` or current loader location before refactor
- Test: `tests/test_mission_control.py`

**Implementation guidance:**

Prefer adding read-only `RunStore` methods rather than loading all rows in the TUI:

```python
def list_runs_for_mission(self, mission_id: str, limit: int = 50) -> list[dict[str, object]]:
    # WHERE runs.mission_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?
```

For referenced run IDs, use existing `get_run(run_id)` or add a batch method:

```python
def get_runs_by_ids(self, run_ids: set[str]) -> list[dict[str, object]]:
    # safe placeholders, no SQL string interpolation of values
```

Then TUI lookup should:

1. Load mission runs with SQL-level `mission_id` filter and `run_limit`.
2. Compute referenced run IDs from milestones/tasks.
3. Fetch missing referenced runs directly.
4. Merge/dedupe by run ID while preserving mission/recent ordering.

Do not let a referenced mission run disappear because of unrelated rows.

**Verification:**

Run:

```bash
uv run --with pytest python -m pytest tests/test_mission_control.py::test_mission_control_includes_referenced_run_beyond_recent_limit -q
```

Expected: pass.

---

### Task 3: Propagate `run_limit` through live TUI mode

**Objective:** `agent-orchestrator mission-control --run-limit N` should affect both snapshot and interactive modes.

**Files:**
- Modify: `src/agent_orchestrator_tui/mission_control/terminal/curses_app.py` or current `run_mission_control_tui` location
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_mission_control.py`

**Implementation guidance:**

Change the public function signature:

```python
def run_mission_control_tui(
    *,
    mission_root: Path,
    mission_id: str,
    runs_db: Path | None = None,
    run_limit: int = 50,
    refresh_seconds: float = 2.0,
) -> None:
```

Pass `run_limit=run_limit` to each `load_mission_control_snapshot()` refresh.

In `cli.py`, pass `args.run_limit` in the non-snapshot branch.

**Verification:**

Run:

```bash
uv run --with pytest python -m pytest tests/test_mission_control.py::test_mission_control_cli_live_passes_run_limit -q
```

Expected: pass.

---

### Task 4: Make malformed PNG evidence safe

**Objective:** A corrupt/truncated PNG artifact should render an “unavailable” preview record instead of crashing snapshot loading or the TUI.

**Files:**
- Move/Modify: `src/agent_orchestrator_tui/mission_control/rendering/evidence/png.py`
- Test: `tests/test_mission_control.py`

**Step 1: Add regression test**

Create a test that writes a structurally plausible but truncated PNG. Example pattern:

```python
def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", 0)

png = (
    b"\x89PNG\r\n\x1a\n"
    + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
    + _png_chunk(b"IDAT", zlib.compress(b"\x00"))
    + _png_chunk(b"IEND", b"")
)
```

Then call the public/smallest accessible preview path and assert it returns text containing `Unable to render PNG preview` rather than raising.

**Step 2: Harden parser/renderer**

- Validate chunk boundaries before unpacking chunk data.
- Validate `IHDR` length before `struct.unpack`.
- Validate decompressed data has enough bytes for each row before indexing.
- Catch/convert `IndexError`, `struct.error`, and `zlib.error` to preview-unavailable output.
- Keep unsupported PNG formats as graceful `ValueError` messages.

**Verification:**

Run:

```bash
uv run --with pytest python -m pytest tests/test_mission_control.py::test_mission_control_malformed_png_preview_does_not_crash -q
```

Expected: pass.

---

### Task 5: Lazy-load the TUI package from the CLI

**Objective:** Importing `agent_orchestrator.cli` should not import `agent_orchestrator_tui` until the `mission-control` command runs.

**Files:**
- Modify: `src/agent_orchestrator/cli.py`
- Test: `tests/test_mission_control.py` or `tests/test_source_layout.py`

**Implementation guidance:**

Remove top-level import:

```python
from agent_orchestrator_tui.mission_control import (...)
```

Avoid using imported `PAGES` at parse time. Define the choices locally in CLI, or import lazily inside `parse_args` with a helper that does not import curses-heavy modules. Prefer a simple local tuple:

```python
_MISSION_CONTROL_PAGES = (
    "overview", "milestones", "tasks", "validation", "runs", "artifacts", "chat"
)
```

Inside `main()` only in the `mission-control` branch:

```python
from agent_orchestrator_tui.mission_control import (
    load_mission_control_snapshot,
    render_mission_control_snapshot,
    run_mission_control_tui,
)
```

Add a test if practical:

```python
import importlib
import sys
sys.modules.pop("agent_orchestrator_tui", None)
sys.modules.pop("agent_orchestrator_tui.mission_control", None)
import agent_orchestrator.cli
assert "agent_orchestrator_tui" not in sys.modules
```

If existing tests already import `main` before this assertion, isolate carefully with `importlib.reload` or place this in a separate test file.

**Verification:**

Run:

```bash
uv run --with pytest python -m pytest tests/test_mission_control.py tests/test_source_layout.py -q
```

Expected: pass.

---

### Task 6: Refactor `app.py` into deeply nested focused modules while preserving public API

**Objective:** Split the monolith without changing behavior.

**Files:**
- Create nested modules listed in “Target Package Shape” above.
- Keep/Modify: `src/agent_orchestrator_tui/mission_control/app.py`
- Keep/Modify: `src/agent_orchestrator_tui/mission_control/__init__.py`
- Test: `tests/test_mission_control.py`

**Implementation guidance:**

Do this mechanically and safely:

1. Move dataclasses/page constants to `domain/models.py`.
2. Move snapshot loading and run/artifact helpers under `data/`.
3. Move render-section functions under `rendering/`.
4. Move PNG preview to `rendering/evidence/png.py`.
5. Move curses loop/screen helpers to `terminal/`.
6. Keep `app.py` as a compatibility facade that re-exports:
   - `PAGES`
   - `ChatMessage`
   - `MissionControlPage`
   - `MissionControlSnapshot`
   - `StructuredRecord`
   - `load_mission_control_snapshot`
   - `render_mission_control_snapshot`
   - `run_mission_control_tui`

Avoid broad circular imports: lower-level modules should import domain models, not the facade.

**Verification:**

Run after each chunk:

```bash
uv run --with pytest python -m pytest tests/test_mission_control.py -q
uv run python -m compileall src tests
```

Expected: pass.

---

### Task 7: Update docs/exec-plan index and final proof notes

**Objective:** Keep repository execution-plan state accurate for this hardening slice.

**Files:**
- Modify: `docs/exec-plans/README.md`
- Modify: this plan file as needed with a short status/proof note once complete.

**Implementation guidance:**

- Update Current ordering to say this Mission Control TUI hardening/refactor plan is active.
- Do not claim completion until all verification commands pass.
- If implementation fully lands in PR #42, either keep the plan active until merge or add a status note that it is implemented in the PR and should move to archive when merged.

**Verification:**

Run:

```bash
python3 -m compileall src tests
uv run --with pytest python -m pytest -q
uv run --with ruff ruff check src/agent_orchestrator_tui tests/test_mission_control.py
```

Expected: all pass.

---

## Final Validation Checklist

Before reporting done:

- [ ] `git diff --check`
- [ ] `uv run --with pytest python -m pytest tests/test_mission_control.py -q`
- [ ] `uv run --with pytest python -m pytest -q`
- [ ] `uv run python -m compileall src tests`
- [ ] `uv run --with ruff ruff check src/agent_orchestrator_tui tests/test_mission_control.py`
- [ ] `uv build` if package layout changed substantially
- [ ] Verify `agent_orchestrator_tui.mission_control` public imports still work
- [ ] Verify `agent-orchestrator mission-control --snapshot --page runs ...` still works against seeded test data or an existing mission
- [ ] Verify PR #42 branch is pushed and the PR still targets `main`

## Commit Guidance

Use small commits if possible:

```bash
git add tests/test_mission_control.py src/agent_orchestrator/core/run_store.py src/agent_orchestrator_tui/mission_control docs/exec-plans
 git commit -m "fix: harden mission control run and evidence loading"

git add src/agent_orchestrator_tui/mission_control src/agent_orchestrator/cli.py tests/test_mission_control.py
 git commit -m "refactor: split mission control tui modules"
```

If the implementation is easier as one commit, use:

```bash
git commit -m "fix: harden and refactor mission control tui"
```
