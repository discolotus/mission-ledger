from __future__ import annotations

import os

import pytest

_LIVE_MARKER_GATES = {
    "live_pi": "AO_TEST_LIVE_PI",
    "live_linear": "AO_TEST_LIVE_LINEAR",
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Keep live external tests opt-in even when users select their markers."""

    for item in items:
        for marker_name, env_name in _LIVE_MARKER_GATES.items():
            if item.get_closest_marker(marker_name) and os.environ.get(env_name) != "1":
                item.add_marker(
                    pytest.mark.skip(
                        reason=f"set {env_name}=1 to run @{marker_name} tests"
                    )
                )
