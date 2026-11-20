"""Gating for tests marked ``study_dataset("<id>")``."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import pytest


class _Item(Protocol):
    def get_closest_marker(self, name: str) -> pytest.Mark | None: ...


def study_dataset_skip_reason(raw_root: Path, dataset_id: str) -> str | None:
    """Return the skip reason when ``raw_root/<dataset_id>/`` is missing, else ``None``."""
    if (raw_root / dataset_id).is_dir():
        return None
    return f"raw data is missing: data/raw/{dataset_id}/ does not exist"


def item_skip_reason(item: _Item, raw_root: Path) -> str | None:
    """Skip reason for one test item, or ``None`` when it needs no study data or has it."""
    marker = item.get_closest_marker("study_dataset")
    if marker is None:
        return None
    if len(marker.args) != 1 or not isinstance(marker.args[0], str):
        raise pytest.UsageError('study_dataset marker needs one dataset id: study_dataset("<id>")')
    return study_dataset_skip_reason(raw_root, marker.args[0])
