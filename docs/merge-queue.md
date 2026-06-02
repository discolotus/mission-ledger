# Merge queue

Parallel implementation is safe; parallel merging is not automatically safe.

The merge queue owns integration.

## Flow

1. Start from fresh `origin/main` or configured base.
2. Create/update an integration clone and branch.
3. Run each feature in its own worker branch cloned from the current integration branch.
4. After the feature and validator pass, apply the product diff to the integration branch.
5. Run validation after each landed feature.
6. Keep passing changes so the next feature builds on them; rollback failed/conflicted changes.
7. Send conflict repair tasks only with precise conflict context.
8. Escalate to human review after retry cap.

## Conflict prediction

Use changed-file indexes from the run database. Files touched by more than one passed run are likely conflict zones and should be serialized or grouped.

High-risk files include:

- `pyproject.toml`
- `AGENTS.md`
- `WORKFLOW.md`
- lockfiles
- migrations/schema snapshots
- shared interfaces
- generated artifacts

## Policy

- Default mission runs use a host-owned integration clone under the workspace root, not the user's dirty primary checkout.
- Default mission runs land passed feature diffs onto the configured default branch in that integration clone before selecting the next feature.
- Default: no automatic push unless configured.
- Agents can repair conflicts, but host-side code decides whether the repair lands.
