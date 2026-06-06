# Testing Mission Ledger

The default test suite is deterministic and local-only. It must not call model
providers, mutate Linear/GitHub, or publish external artifacts.

## Required Local Gates

Run these before claiming a code change is complete:

```bash
uv run pytest -q
uv run python -m compileall -q src tests
```

For release or host compatibility checks, run the marked smoke suite:

```bash
uv run pytest -q -m "host_cli or tui or dogfood"
```

## Pytest Markers

- `tui` - Textual Mission Control snapshot and interaction coverage.
- `host_cli` - host CLI compatibility and subprocess-boundary smoke tests.
- `dogfood` - local end-to-end mission lifecycle coverage.
- `slow` - slower end-to-end or external smoke coverage.
- `live_pi` - live PI Coding Agent tests. Skipped unless `AO_TEST_LIVE_PI=1`.
- `live_linear` - live Linear GraphQL tests. Skipped unless `AO_TEST_LIVE_LINEAR=1`.

## Live PI Smoke

Live PI tests run against scratch repositories under pytest temp directories.
They never target the user's primary checkout.

```bash
AO_TEST_LIVE_PI=1 \
AO_TEST_PI_PROVIDER=<provider> \
AO_TEST_PI_MODEL=<model> \
uv run pytest -q -m live_pi
```

## Live Linear Smoke

Live Linear tests require a pre-created scratch issue. They may publish an
evidence comment to that issue. State transitions are disabled unless explicitly
allowed.

```bash
AO_TEST_LIVE_LINEAR=1 \
LINEAR_API_KEY=... \
AO_TEST_LINEAR_ISSUE_ID=ENG-123 \
uv run pytest -q -m live_linear
```

To also test review/done transitions on that scratch issue:

```bash
AO_TEST_ALLOW_LINEAR_STATE_MUTATION=1
```

Only use the state-mutation gate with a disposable issue whose Linear workflow
has the states expected by the configured lifecycle.
