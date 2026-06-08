# Mission Control UI Improvements

Follow-up to the React macOS Mission Control mirror slice. The mirror is a faithful
read-model viewer, but as an *operator console* it falls short on two axes: **clarity**
("what is the state, and what needs my attention?") and **agency** ("what can I do from
here?"). This doc ranks the highest-leverage improvements and sequences them into chunks.

Reviewed surfaces: all 7 core pages + Command Center prototype, against `AGENTS.md`,
the mirror execution plan, `apps/mission-control-desktop/src/types.ts`, and
`apps/mission-control-desktop/src/styles/mission-control.css`.

## Improvements, ranked by leverage

### 1. Traceability — make cross-reference IDs navigable
The ledger's whole value is the chain `task → assertion → evidence → run → merge`. Today
`RecordInspector` prints `related=run-1, M001, F001, ISSUE-1` as dead text
(`RecordInspector.tsx:55`). You cannot jump from a task to its run, or an assertion to its
evidence. Make related IDs clickable: clicking navigates to the owning record's page and
selects it. Turns a list into a ledger. **Highest clarity + agency win, self-contained.**

### 2. Attention / triage view
The single most actionable object — a blocker like `DI-001 "Behavior screenshot missing"`
— is scattered across the stat bar, Overview progress log, and Chat context. There is no
prioritized "what needs me now" surface. Add a triage view (or Overview band) that
collects blockers + failed/required-but-unmet assertions + stalled runs, ranked.

### 3. Evidence thumbnails
For a system whose core is *evidence capture*, the screenshot is never shown collapsed.
Plumbing already exists — `RecordInspector` renders `previewDataUrl` as `<img>` on expand
(`RecordInspector.tsx:70`). Gaps: (a) populate `previewDataUrl` in the snapshot/fixture,
(b) show a small thumbnail in the collapsed row, not only on expand.

### 4. Split prototype tabs out of the production rail
14 tabs ship in one rail: 7 real + 7 design experiments (Command Center, Run Focus,
Evidence Review, Mobile Triage, Timeline, Issue Board, Operator Inbox), appended in
`App.tsx` via `PROTOTYPE_PAGES`. Production + sketches are indistinguishable, and the rail
overflows/clips horizontally. Gate prototypes behind a dev flag or a separate gallery route;
add an overflow menu for the real tabs.

### 5. Density + sparse layout
Plan called for "dense tables/lists"; Milestones/Tasks render a single card in ~70% empty
space. Pack scannable rows; use the wide desktop canvas.

### 6. Aesthetic identity + confirmed layout bug
- **Font**: body is Inter (`mission-control.css:4`) — generic. Pair a distinctive
  display/grotesk for chrome with a quality mono (JetBrains/Berkeley/Commit Mono) for IDs,
  logs, paths.
- **Cyan overload**: every pane header is a solid saturated `#22d3ee` fill
  (`mission-control.css:416`) — the accent is used as the dominant, flattening hierarchy.
  Demote headers to dark surface + cyan text/underline; reserve solid cyan for active.
- **Bug**: Chat "Mission Context" column shows a giant empty cyan band + large field gaps.
  Root cause: `.chat-context { grid-template-rows: auto auto auto }` filling a tall column
  under default `align-content: stretch` (`mission-control.css:824`). Fix: `align-content: start`.

## Execution order

- **Chunk 1 — Traceability (clickable related IDs).** *(done)* `recordLinks.ts` resolver +
  clickable chips in `RecordInspector`, wired through Tasks/Validation/Runs/Artifacts to an
  App navigate handler. Clicking a related ID jumps to the owning page and selects the
  record. Verified: Tasks→run-1→Runs→A001→Validation chain navigates and selects.
- **Chunk 2 — Prototype split + tab overflow + Chat cyan-band fix.** *(done)* Prototypes
  pulled out of the production rail into a gated "Prototypes" dropdown (`PageTabs.tsx`),
  shown only when `import.meta.env.DEV` or `?prototypes=1` (`App.tsx`); arrow-key tab cycling
  now stays within the 7 core pages. Rail split into a scrollable `.tab-scroller` + a
  non-clipped dropdown so real tabs no longer clip. Chat "Mission Context" empty cyan band
  fixed via `align-content: start` on `.chat-context`. Verified in browser: 7 clean core
  tabs + Prototypes dropdown (lists all 7, navigates), Mission Context packs to top.
- **Chunk 3 — Attention/triage view.** *(done)* `triage.ts` builds a ranked "what needs me
  now" set — open blockers (by severity), unmet required assertions, stalled/failed runs
  (incl. validator-not-run / behavior-missing) — each resolved to a nav target via the
  Chunk 1 resolver. New `TriageBand` component renders a "Needs Attention" band atop the
  Overview page (operator landing surface) with an all-clear empty state; rows click through
  to the owning record. Verified: band shows DI-001 (high blocker) + run-1 (validator
  pending); clicking DI-001 jumps to Tasks and selects the F001 record.
- **Chunk 4 — Evidence thumbnails (collapsed + data).** *(done)* `RecordInspector` now shows
  a small clickable thumbnail in the collapsed row for any record with a `previewDataUrl`
  (click toggles expand); on expand it renders the large preview and the ASCII placeholder
  `<pre>` is suppressed when an image preview exists. Fixture `previewDataUrl` upgraded from a
  flat 4px PNG to an inline SVG screenshot mock so evidence reads as captured UI. Verified on
  Validation/Artifacts: CONTRACT A001 shows a wireframe thumbnail + full screenshot preview.
- **Chunk 5 — Typography + cyan-dominance pass.** *(done)* Pane headers (`.panel-header`,
  `.pane-title`) demoted from solid saturated cyan fill to dark surface + cyan text + cyan
  underline; the active Overview pane header switches to amber (matching its amber border),
  so solid cyan is now reserved for the active tab + primary buttons. Type system: `--font-sans`
  (Inter, body) + `--font-display` (Space Grotesk, applied to mission title, tabs, pane/section/
  triage headers) + `--font-mono` (JetBrains Mono, applied to IDs, refs, paths, log lines,
  record meta, summary numerals); web fonts loaded via @import with full system fallbacks for
  offline. Verified across Overview/Chat: no more cyan banding, active states still distinct,
  mono numerals (slashed zeros) + grotesk chrome render.
- **Chunk 6 — Density pass on sparse pages.** *(done)* Milestones converted from a stack of
  airy full-width cards to a dense, full-width `.ledger-table` (Milestone / Status / Tasks /
  Assertions / Runs columns, mono refs, display-font headers, row hover, section count chip) —
  scales with milestone count instead of leaving ~70% empty. Tasks card meta switched to the
  compact auto-fit `field-grid` so Milestone/Dependencies/Runs/Repairs pack onto one row.
  Verified: Milestones renders as a table; Tasks meta is single-row dense.

All six chunks complete.
