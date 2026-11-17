"""Skeleton checks for task 1: package layout, test settings and real-data gating."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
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


def test_hypothesis_profiles_are_registered() -> None:
    full, hook = settings.get_profile("dices"), settings.get_profile("hook")
    assert (full.max_examples, hook.max_examples) == (100, 25)
    for profile in (full, hook):
        assert profile.derandomize is True and profile.deadline is None
    assert settings().derandomize is True


def test_active_profile_matches_request() -> None:
    """Checked by the subprocess test below through EXPECTED_MAX_EXAMPLES."""
    expected = os.environ.get("EXPECTED_MAX_EXAMPLES")
    if expected is not None:
        assert settings().max_examples == int(expected)


@pytest.mark.parametrize(("extra", "expected"), [([], "100"), (["--hypothesis-profile=hook"], "25")])
def test_profile_selection_from_command_line(extra: list[str], expected: str) -> None:
    repo = Path(__file__).resolve().parents[1]
    env = {**os.environ, "EXPECTED_MAX_EXAMPLES": expected}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *extra,
         "tests/test_skeleton.py::test_active_profile_matches_request"],
        cwd=repo, env=env, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 passed" in done.stdout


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