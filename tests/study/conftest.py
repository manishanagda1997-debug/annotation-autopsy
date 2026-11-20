"""Skip ``study_dataset("<id>")`` tests when ``data/raw/<id>/`` is missing."""

from __future__ import annotations

import pytest

from tests.support.real_data import RAW_DIR
from tests.support.study_skip import item_skip_reason


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        reason = item_skip_reason(item, RAW_DIR)
        if reason is not None:
            item.add_marker(pytest.mark.skip(reason=reason))
