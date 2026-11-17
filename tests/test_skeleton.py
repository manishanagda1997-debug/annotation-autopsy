"""Skeleton checks for task 1: package layout, test settings and real-data gating."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from hypothesis import settings

from tests.support.real_data import SKIP_REASON, real_data_skip_reason

PACKAGES = (
    "annotation_autopsy",
    "annotation_autopsy.ingest",
    "annotation_autopsy.ingest.checks",
    "annotation_autopsy.reference",
    "annotation_autopsy.research",
)


@pytest.mark.parametrize("name", PACKAGES)
def test_package_imports(name: str) -> None:
    assert importlib.import_module(name) is not None


def test_hypothesis_profile_is_fixed() -> None:
    current = settings()
    assert current.derandomize is True
    assert current.max_examples == 100
    assert current.deadline is None


def test_missing_raw_dir_gives_skip_reason(tmp_path: Path) -> None:
    assert real_data_skip_reason(tmp_path / "raw") == SKIP_REASON


def test_existing_raw_dir_does_not_skip(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    assert real_data_skip_reason(raw) is None


@pytest.mark.real_data
def test_real_data_marker_is_gated() -> None:
    """Runs only when data/raw/ exists; otherwise skipped with the reason above."""
    assert real_data_skip_reason(Path(__file__).resolve().parents[1] / "data" / "raw") is None