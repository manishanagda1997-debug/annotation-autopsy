"""Shared test configuration: fixed hypothesis settings and real-data gating."""

from __future__ import annotations

import pytest
from hypothesis import settings

from tests.support.real_data import RAW_DIR, real_data_skip_reason

DEFAULT_PROFILE = "dices"
HOOK_PROFILE = "hook"

# Reproducible examples (derandomize=True) in both profiles. The full suite uses
# 100 examples. The save hook selects the lighter profile with
# --hypothesis-profile=hook, which the Hypothesis pytest plugin loads after this file.
settings.register_profile(DEFAULT_PROFILE, max_examples=100, derandomize=True, deadline=None)
settings.register_profile(HOOK_PROFILE, max_examples=25, derandomize=True, deadline=None)
settings.load_profile(DEFAULT_PROFILE)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip every ``real_data`` test when ``data/raw/`` does not exist."""
    reason = real_data_skip_reason(RAW_DIR)
    if reason is None:
        return
    marker = pytest.mark.skip(reason=reason)
    for item in items:
        if item.get_closest_marker("real_data") is not None:
            item.add_marker(marker)