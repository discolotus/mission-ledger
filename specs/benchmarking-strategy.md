# Mission Ledger Benchmarking Strategy

Status: approved design, 2026-06-10
Owner: tleo

## Goal

Measure whether Mission Ledger's orchestration layer (plan → milestones →
slices → validation → merge queue) actually improves outcomes versus running
the same coding agent bare. The benchmark is an A/B comparison on real
building tasks, run from a dedicated repository:
`github.com/discolotus/mission-ledger-bench`.

Secondary goal: the committed result summaries form a regression record across
Mission Ledger releases.

## What we measure

Per task, per arm, per backend:

- **Task success** — fraction of hidden acceptance tests passing (primary).
- **Reliability** — pass^k over 3 repeats per task (all repeats must pass),
  borrowed from clawbench-style reliability scoring. Catches flaky wins.
- **Cost/effort** — wall-clock time, turns/tool calls, tokens or dollar cost.
- **Process quality (trace metrics)** — workspace left dirty, tests run before
  claiming done, evidence completeness. For the Mission Ledger arm these come
  from `_runs/` artifacts; for the bare arm from the
  `claude -p --output-format stream-json` transcript (Codex equivalent).

Headline: A/B delta (Mission Ledger − bare) per backend on success,
reliability, and cost.

## Run matrix

- **Arms:** `bare` (one-shot `claude -p` or `codex exec` with the task prompt)
  and `ml` (`ao` mission flow end-to-end: plan → auto-approve flag → workers →
  validator → merge queue). Both arms receive identical prompt text and
  identical budgets.
- **Backends:** `claude-code`, `codex`. The ML arm uses the same backend as
  its paired bare run so the orchestration layer is the only variable.
- **Scale:** ~13 tasks × 2 arms × 2 backends × 3 repeats, sliceable via CLI
  flags (`--backend`, `--arm`, `--suite`, `--repeats`).

## Task suites (~13 tasks)

1. **Greenfield builds (5)** — hand-authored "build X from scratch" tasks
   (CLI tool, small API, TUI) with hidden pytest acceptance suites. Best match
   for Mission Ledger's multi-slice flow.
2. **Feature-add (3)** — mid-size features against pinned (URL + SHA)
   open-source repos, also graded by hidden acceptance tests.
3. **SWE-bench Verified subset (5)** — official instance IDs, graded with the
   official `swebench` package (golden tests in Docker). Comparable to
   published numbers.

### Task definition format

```yaml
id: greenfield/url-shortener-cli
prompt: |
  Build a CLI tool `shorty` that ...
workspace:
  type: scaffold            # empty dir + pyproject; or type: repo with url+sha
budget:
  wall_clock_minutes: 45
  max_turns: 100
grading:
  acceptance_tests: grade/test_acceptance.py   # hidden from the agent
  required_behaviors:                          # optional LLM-judge rubric items
    - "handles duplicate URLs idempotently"
```

## Harness architecture (Approach A: thin runner)

Own task format + small Python runner + graders. Reuse the `swebench` package
for SWE-bench grading. Borrow metric ideas from
[openclaw/clawbench](https://github.com/openclaw/clawbench) (full-stack
scoring, reliability, trace-based metrics) without depending on it.

```
mission-ledger-bench/
  tasks/
    greenfield/        # task.yaml + grade/ per task
    feature-add/
    swebench/          # manifest of instance IDs
  src/mlbench/
    runner.py          # orchestrates one (task, arm, backend, repeat) run
    arms/              # bare_claude.py, bare_codex.py, mission_ledger.py
    graders/           # acceptance-test grader, swebench grader
    metrics.py
    report.py
  results/             # raw runs gitignored; summary JSONs committed
```

### CLI

```bash
mlb run --suite all --arm both --backend claude-code --repeats 3
mlb grade results/<run-dir>/
mlb report results/ --format markdown
```

### Run lifecycle

Create fresh workspace (clone or scaffold in temp dir) → launch arm under
budget → on exit or budget kill, snapshot workspace + transcript → grade →
write `result.json` (task, arm, backend, repeat, score, metrics, artifact
paths). Resumable: completed (task, arm, backend, repeat) tuples are skipped.

### Error handling

- Agent crash or timeout = a scored run (score 0, failure reason recorded),
  never a harness error.
- Harness preconditions (Docker, auth, `ao` installed) checked up front; their
  absence aborts loudly.
- Budgets enforced by killing the process group at the wall-clock limit.

## Reporting

Markdown table: rows = tasks, columns = arm × backend, cells = pass^k and mean
score, plus summary deltas per backend. `results/summary-<date>.json` is
committed and tracked across Mission Ledger versions as the regression record.

## Testing the harness

- Unit tests with a `FakeArm` (writes known files) covering grading, budget
  enforcement, and resume logic.
- One always-on smoke task (`hello-cli`, ~2 min) for end-to-end CI.

## Phasing

- **v0:** harness, 2 greenfield tasks, claude-code backend, both arms.
- **v1:** full task set, codex backend, SWE-bench wiring.
- **v2:** report polish, more repeats, additional tasks.

## Non-goals

- Forking or depending on clawbench's harness.
- Full SWE-bench Verified (500 instances) until the harness is proven.
- Browser/web-agent tasks (ClawBench's actual domain) — out of scope.
