# Mission intake examples

This folder contains compact discussion packets that can be fed to the conversation-first mission planner without using a live chat transcript or external tracker.

## Terminal Pomodoro MVP

```bash
SIM=/tmp/agent-orchestrator-pomodoro-sim
rm -rf "$SIM"
mkdir -p "$SIM"
uv run python -m agent_orchestrator.cli plan-mission \
  --discussion-file examples/mission-intake/terminal-pomodoro-v1.discussion.json \
  --mission-id terminal-pomodoro-v1 \
  --mission-root "$SIM/_missions" \
  --write
uv run python -m agent_orchestrator.cli approve-mission-plan \
  --mission-id terminal-pomodoro-v1 \
  --mission-root "$SIM/_missions" \
  --approved-by simulated-human \
  --notes "Simulation approval for Pomodoro intake smoke."
uv run python -m agent_orchestrator.cli publish-mission-trackers \
  --mission-id terminal-pomodoro-v1 \
  --mission-root "$SIM/_missions" \
  --target noop:pomodoro \
  --dry-run
```

Expected shape:

- `discussion.json` and `discussion.md` preserve the conversation packet.
- `validation_contract.json` contains one assertion per acceptance criterion.
- `milestones.json` groups acceptance-driven feature tasks into milestone slices:
  - `M001` Timer CLI foundation: `F001`, `F002`
  - `M002` Terminal user experience: `F003`, `F004`
  - `M003` Quality and documentation: `F005`, `F006`
- `feature-tasks/*.md` contains product work slices from acceptance criteria, not meta sections like context/constraints/non-goals.
- tracker publication stays a dry-run mirror until a human chooses a real target.
