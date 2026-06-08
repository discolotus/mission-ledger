# React macOS Mission Control Execution Plan

**Goal:** Add a React Mission Control frontend that can run as a macOS app and mirrors the current Textual TUI before adding new desktop-only workflows.

**Recommendation:** Use Tauri v2 with a React/Vite frontend and a small Python-backed command bridge. Tauri packages a web frontend as a macOS `.app`/DMG, keeps the desktop shell thin, and supports external helper binaries through sidecars. Electron remains the fallback if Tauri IPC or sidecar packaging becomes too costly, but it is heavier and would add a larger Node/Electron runtime surface to a Python-first repo.

**Sources checked (2026-06-07):**

- Tauri macOS bundle docs: https://v2.tauri.app/distribute/macos-application-bundle/
- Tauri sidecar docs: https://v2.tauri.app/develop/sidecar/
- Tauri Node sidecar guide: https://v2.tauri.app/learn/sidecar-nodejs/
- Electron application packaging docs: https://www.electronjs.org/docs/latest/tutorial/application-distribution/
- Electron distribution overview: https://www.electronjs.org/docs/latest/tutorial/distribution-overview

---

## Current TUI Surface To Mirror

The current operator UI is `MissionControlTextualApp` in `src/agent_orchestrator_tui/mission_control/terminal/textual_app.py`. It loads `MissionControlSnapshot` through `load_mission_control_snapshot()` and renders seven pages:

| TUI page | React/macOS mirror |
| --- | --- |
| Overview | Header summary, page tabs, 2x2 pane grid: worker activity, active/selected feature, feature list, progress log |
| Milestones | Milestone list with objective, linked tasks, linked validation assertions, and run refs |
| Tasks | Feature task list with shared mission context, dependencies, validation assertions, runs, repairs, and discovered issues |
| Validation | Validation assertions plus linked handoff, validator, and evidence records |
| Runs | Structured run files and live run/log previews |
| Artifacts | Structured data browser grouped by mission object, issue/task, validation contract, milestone, and run |
| Chat | Operator guidance transcript, mission context, guidance contract, and compose input |

The first React app should keep the same behavior:

- Poll the same snapshot source every two seconds.
- Preserve page shortcuts `1` through `7`, tab navigation, refresh, record selection, record expansion, and overview feature selection.
- Keep chat local persistence through `operator-chat.jsonl`.
- Show `Start` as unavailable unless the app was launched with a live runner bridge.
- Treat the Textual renderer as behavioral parity reference, not as code to reuse in the browser.

---

## Framework Decision

Use Tauri v2 for the first macOS app.

Why Tauri:

- The repo is Python-first and already keeps UI surfaces outside the harness core. Tauri lets the React UI stay separate while Rust owns only the desktop bridge.
- Tauri has a native macOS bundle path through `tauri build` and supports `.app`/DMG distribution.
- Tauri sidecars provide a clear path for a packaged Python helper when the app must run from Finder without assuming `uv`, a shell profile, or `ml` on `PATH`.
- The app can run the same React code in browser/dev fixture mode and in the Tauri WebView.

Why not Electron first:

- Electron is mature and packaging is well documented, but it adds a much larger runtime and a Node main process for a UI that mostly reads local JSON/log state.
- Electron is a reasonable fallback if Tauri sidecar packaging becomes a blocker, especially if Node-based agent integrations become the desktop control plane.

Do not use an automatic Textual-to-React translation layer. The stable translation boundary should be the mission-control read model and JSON contract.

---

## Target Package Shape

Keep the harness core untouched. Add the desktop surface as a peer interface.

```text
apps/
  mission-control-desktop/
    package.json
    pnpm-lock.yaml
    index.html
    src/
      App.tsx
      main.tsx
      api/
        missionControlClient.ts
        fixtureClient.ts
        tauriClient.ts
      components/
        AppShell.tsx
        StatusHeader.tsx
        PageTabs.tsx
        RecordInspector.tsx
      pages/
        OverviewPage.tsx
        MilestonesPage.tsx
        TasksPage.tsx
        ValidationPage.tsx
        RunsPage.tsx
        ArtifactsPage.tsx
        ChatPage.tsx
      styles/
        mission-control.css
      test-fixtures/
        mission-control-demo.snapshot.json
    src-tauri/
      Cargo.toml
      tauri.conf.json
      capabilities/
        default.json
      src/
        main.rs
        commands.rs

src/
  agent_orchestrator_desktop/
    __init__.py
    mission_control_api.py
    mission_control_serialization.py
```

The Python package name is intentionally not `agent_orchestrator_tui`. The first version may import the existing TUI snapshot loader, but the public desktop API should be named around Mission Control rather than Textual.

---

## Backend Contract

Add a serializable Mission Control contract before building the UI.

Proposed Python entrypoint:

```bash
ml mission-control-json \
  --mission-root _missions \
  --mission-id <mission-id> \
  --runs-db <workspace-root>/runs.db \
  --run-limit 50
```

Proposed Python functions:

```python
def load_mission_control_json(
    *,
    mission_root: Path,
    mission_id: str,
    runs_db: Path | None,
    run_limit: int = 50,
    include_logs: bool = True,
) -> dict[str, object]:
    ...

def append_mission_control_chat_json(
    *,
    mission_root: Path,
    mission_id: str,
    message: str,
) -> dict[str, object]:
    ...
```

The JSON should be view-oriented rather than a raw dataclass dump:

- `mission`: id, title, status, display status, goal, next action.
- `summary`: passed milestone count, total milestone count, passed task count, total task count, blocker count, run counts, artifact count.
- `pages`: ordered page ids and display labels.
- `overview`: worker panel, active feature panel, features list, progress events.
- `milestones`, `tasks`, `validation`, `runs`, `artifacts`, `chat`: arrays of display records with stable ids.
- `structuredRecords`: record id, group, owner, kind, title, related ids, fields, path, preview content, expanded content.
- `capabilities`: booleans for `canStartMission`, `canChatReply`, `canRevealFile`, and `canOpenWorkspace`.

Keep paths as strings, but mark local file operations as capability-gated. Do not let the React app directly mutate mission files except through explicit Tauri/Python commands.

---

## Tauri Bridge

The Tauri shell should expose a tiny command API:

```rust
#[tauri::command]
async fn load_snapshot(args: LoadSnapshotArgs) -> Result<MissionControlJson, String>;

#[tauri::command]
async fn append_chat(args: AppendChatArgs) -> Result<MissionControlJson, String>;

#[tauri::command]
async fn list_missions(args: ListMissionsArgs) -> Result<Vec<MissionChoice>, String>;
```

For the first development slice, the command can call an installed local `ml` command from the worktree. For packaged builds, switch to a bundled helper binary and invoke it as a Tauri sidecar. The packaged app should not depend on shell startup files, `uv`, or developer `PATH`.

Use Tauri capabilities to allow only the specific helper command and the exact argument shapes needed for mission snapshots and chat appends. Defer broad shell access, workspace opens, and file reveal actions.

---

## React UI Direction

The UI should feel like a desktop operator console, not a marketing page.

Layout:

- Full-window application shell with compact status header, tab rail, content region, and footer/status line.
- Overview page uses a fixed responsive 2x2 grid on desktop. On narrow widths, stack panes in this order: worker, active feature, features, progress.
- Non-overview pages use dense tables/lists with an inspector-style expansion row.
- Chat page uses a transcript column and a mission-context column on desktop, stacked on narrow widths.

Visual style:

- Keep the TUI's dark operational palette, but use restrained macOS controls and better spacing.
- Use status colors consistently: pass/available/resolved green, active/running cyan, pending amber, failed/blocking red, paused muted.
- Use icons only for familiar commands such as refresh, start, search, expand, collapse, reveal, and send.
- Avoid cards inside cards. Panes are framed tool surfaces; page sections should be unframed or full-width bands.

Interactions:

- `Cmd+R` and `r`: refresh.
- `1` to `7`: switch pages.
- Arrow keys and `j/k`: move selected record.
- `Enter`: expand/collapse or jump to artifact record, matching TUI behavior.
- `Tab` and `Shift+Tab`: cycle overview panes.
- `c` or `i`: focus chat compose on chat page.
- `Esc`: clear compose or close expanded inspector focus.

---

## Implementation Slices

### Slice 1: JSON contract and fixture

Add `agent_orchestrator_desktop.mission_control_api` and tests seeded from `tests/test_mission_control.py::seed_control_data`.

Acceptance:

- `load_mission_control_json()` returns all seven pages and stable record ids.
- The contract includes enough data to render the current TUI pages without string-parsing Textual output.
- Golden fixture `mission-control-demo.snapshot.json` is written from the test seed or an explicit fixture generator.
- Existing TUI tests still pass.

Proof:

```bash
uv run pytest tests/test_mission_control.py -q
uv run pytest tests/test_mission_control_desktop_api.py -q
uv run python -m compileall -q src tests
```

### Slice 2: Tauri/React scaffold

Add `apps/mission-control-desktop` with React, TypeScript, Vite, Tauri v2, and fixture mode.

Acceptance:

- `pnpm dev` renders the fixture snapshot in a browser.
- `pnpm tauri dev` renders the same UI in the macOS app shell.
- No live mission mutation exists yet.
- App shell, status header, tabs, and loading/error states are present.

Proof:

```bash
cd apps/mission-control-desktop
pnpm install
pnpm lint
pnpm test
pnpm tauri dev
```

### Slice 3: Overview parity

Build the overview page first because it is the operator's primary live view.

Acceptance:

- Worker Activity shows active/latest run metadata, tool calls, and log tail.
- Active Feature shows task title, status, milestone, scope, dependencies, validation assertions, evidence, and next action.
- Features list supports selected-vs-active distinction.
- Progress Log shows recent runs and active blockers.
- Keyboard pane cycling and feature selection match the TUI.

Proof:

```bash
cd apps/mission-control-desktop
pnpm test
pnpm playwright test overview.spec.ts
```

### Slice 4: Remaining read-only pages

Implement milestones, tasks, validation, runs, artifacts, and chat read-only transcript.

Acceptance:

- Every TUI page has a React equivalent using the JSON contract.
- Structured records expand/collapse by stable id.
- Artifact image previews use existing PNG preview content first; real image thumbnails can be added later.
- Empty states match the TUI's information hierarchy.

Proof:

```bash
cd apps/mission-control-desktop
pnpm test
pnpm playwright test mission-control-pages.spec.ts
```

### Slice 5: Local chat append

Add `append_chat` through Tauri command and Python API.

Acceptance:

- Chat compose writes to `operator-chat.jsonl`.
- Snapshot refresh shows the new message.
- If no live reply backend is configured, the UI states that the message was saved locally.
- Live reply streaming remains out of scope for this slice.

Proof:

```bash
uv run pytest tests/test_mission_control_desktop_api.py -q
cd apps/mission-control-desktop
pnpm test
pnpm playwright test chat.spec.ts
```

### Slice 6: Developer macOS package

Package a developer-only `.app` that runs against an explicit mission root and installed helper command.

Acceptance:

- `pnpm tauri build` creates a macOS app bundle on a Mac.
- The app opens without a terminal.
- The app can load a selected local mission when given a mission root and runs DB path.
- Production signing, notarization, auto-update, and bundled Python helper are documented as follow-up work.

Proof:

```bash
cd apps/mission-control-desktop
pnpm tauri build
open src-tauri/target/release/bundle/macos/Mission\\ Control.app
```

---

## Open Decisions

1. **Helper packaging:** Decide whether production should bundle a self-contained Python helper binary, require a separately installed `ml`, or move snapshot serialization into Rust. The recommended production path is a bundled helper because Mission Ledger's mission parsing is already Python.
2. **Shared package rename:** Decide whether Mission Control read-model loading should stay in `agent_orchestrator_tui` for now or move to a neutral `agent_orchestrator_interfaces` package before desktop work grows.
3. **Runner control:** Keep `start mission slice` disabled in the first desktop app unless the app is launched by `ml run-mission --desktop` with a live runner bridge.
4. **File access:** Defer file reveal/open-in-editor actions until Tauri capabilities and path allowlists are explicit.
5. **Distribution target:** Developer `.app` comes first. Signed/notarized DMG and auto-update should be separate production hardening plans.

---

## Non-Goals For The Mirror Slice

- Do not replace the Textual TUI.
- Do not change mission execution, validation, merge queue, or tracker publication behavior.
- Do not add a local HTTP server unless Tauri IPC proves insufficient.
- Do not invent a new mission state store for the frontend.
- Do not add live reply streaming until local chat append and snapshot refresh are stable.

