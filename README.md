# Mission Ledger

Local-first mission control for coding agents.

Mission Ledger turns a human-approved plan into milestones, feature tasks,
validation contracts, isolated agent runs, evidence, and proof-gated integration
commits. It is built for teams that want agents to move quickly without letting
the important parts disappear into chat logs.

![Mission Ledger Mission Control TUI](docs/assets/mission-control/textual-evidence/01-overview.png)

Mission Control shows the live state of a mission: what is approved, which task
is running, what evidence exists, what the validator saw, and what still needs
human attention.

## Why Mission Ledger

Most coding-agent tools optimize for starting work. Mission Ledger focuses on
finishing work safely.

- **Local-first by design:** `_missions/` and `_runs/` are the durable source of
  truth. GitHub, Linear, Telegram, and dashboards are projections.
- **Human approval gates:** planning can be automated, but worker execution
  starts only after an operator approves the mission.
- **Isolated workspaces:** workers run in clean workspaces so the user's primary
  checkout stays untouched.
- **Independent validation:** validators inspect diffs, logs, handoffs,
  behavior artifacts, and assertion-level evidence.
- **Proof-gated landing:** passed slices can enter a host-owned merge queue
  instead of letting agents merge directly.
- **Readable artifacts:** every run leaves behind logs, diffs, handoff data,
  validator verdicts, behavior evidence, and status reports.

## The Three Body Solution

Mission Ledger keeps agentic work stable by separating three roles: the
orchestrator decides what should happen next, the worker implements one bounded
slice, and the validator independently checks whether the proof is good enough.

![The Three Body Solution](docs/assets/mission-ledger-three-body-solution.png)

The mission hierarchy gives those roles a shared contract:

- **Mission:** the approved objective and canonical status record.
- **Milestones:** phases that make larger work visible and reviewable.
- **Feature tasks:** small implementation slices that one worker can complete in
  one isolated workspace.
- **Validation contracts:** concrete assertions, evidence expectations, and
  required checks that the worker and validator must satisfy.
- **Evidence:** run records, diffs, logs, behavior artifacts, handoffs, and
  validator verdicts preserved for review.

## Quickstart

Install from a local checkout while the project is young:

```bash
pipx install --editable /path/to/mission-ledger
ao --help
```

For repo-local development, use `uv`:

```bash
uv run ao --help
```

Initialize a target repository:

```bash
cd /path/to/your/project
ao init --config .orchestrator/orchestrator.yaml
ao validate-config --config .orchestrator/orchestrator.yaml
```

Create and approve a mission:

```bash
ao chat \
  --config .orchestrator/orchestrator.yaml \
  --repo "$PWD" \
  --provider openai \
  --model openai/gpt-4o

ao approve-mission-plan \
  --mission-id <mission-id> \
  --mission-root _missions \
  --approved-by "$USER"
```

Run one feature slice and watch it in Mission Control:

```bash
ao run-mission \
  --mission-root _missions \
  --max-feature-runs 1 \
  --tui
```

Inspect status and evidence:

```bash
ao mission-summary --mission-id <mission-id> --mission-root _missions
ao mission-control --mission-id <mission-id> --mission-root _missions
ao list-runs
ao show-run <run-id>
```

## Tactical Runs

Mission Ledger can also run one local task without creating a full mission:

```bash
ao run-local \
  --agent noop \
  --issue-id LOCAL-001 \
  --repo /path/to/project \
  --workspace-root /tmp/ao-workspaces \
  --task-file examples/tasks/noop.md
```

Repository config can provide defaults for the repo path, workspace root, worker
role, validation commands, behavior checks, repair policy, and security policy:

```bash
ao validate-config --config examples/sample-project/orchestrator.yaml

ao run-local \
  --config examples/sample-project/orchestrator.yaml \
  --issue-id LOCAL-001 \
  --task-file examples/tasks/noop.md
```

## Core Commands

- `ao init` creates a starter orchestrator config.
- `ao chat` opens a pre-seeded operator chat for planning and mission steering.
- `ao plan-mission` writes deterministic mission artifacts from a goal or
  discussion packet.
- `ao approve-mission-plan` records explicit human approval.
- `ao run-mission` advances approved mission work one slice at a time.
- `ao mission-control` opens the terminal dashboard.
- `ao validate-run` runs an independent validator against an existing run.
- `ao land-run` and `ao land-batch` apply passed runs to an integration branch.
- `ao operator-report` renders a read-only mission snapshot.

## Project Map

- [docs/architecture.md](docs/architecture.md) explains package layout and
  component responsibilities.
- [docs/issue-lifecycle.md](docs/issue-lifecycle.md) follows issues from intake
  to proof-gated completion.
- [docs/evidence-model.md](docs/evidence-model.md) defines behavior artifacts,
  manifests, and publisher contracts.
- [docs/merge-queue.md](docs/merge-queue.md) describes integration branches and
  conflict handling.
- [docs/TECHNICAL_DEBT.md](docs/TECHNICAL_DEBT.md) tracks remaining production
  hardening work.
- [specs/README.md](specs/README.md) indexes subsystem specifications.
- [examples/sample-project/orchestrator.yaml](examples/sample-project/orchestrator.yaml)
  is a neutral sample target config.

## Development

```bash
uv run pytest -q
uv run python -m compileall -q src tests
```

The project currently publishes the CLI as `ao` and `agent-orchestrator`; the
public name is moving toward Mission Ledger.
