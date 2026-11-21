"""R3.42 limitation: documented, and every check still runs and fails closed.

Deliberately NO test here simulates a race or asserts preservation outcomes under a race:
R3.42 says those outcomes hold only while no other process changes a relevant path.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.study import snapshot
from annotation_autopsy.ingest.study.snapshot import (
    Inspection,
    UnsafeDestinationError,
    safe_destination,
    safe_snapshot_rename,
)


def test_module_docstring_names_the_limitation() -> None:
    doc = snapshot.__doc__ or ""
    assert "R3.42" in doc
    assert "race" in doc


def test_download_module_docstring_names_the_limitation() -> None:
    from annotation_autopsy.ingest.study import download

    doc = download.__doc__ or ""
    assert "R3.42" in doc
    assert "race" in doc
    assert "still runs and fails closed" in doc
    assert "platform-specific no-follow handling" in doc


def _failing(path: Path) -> Inspection:
    raise PermissionError("injected")


def test_checks_still_fail_closed_and_write_nothing(tmp_path: Path) -> None:
    anchor = tmp_path / "raw"
    with pytest.raises(UnsafeDestinationError):
        safe_destination(anchor, anchor / "ds", "f.csv", _failing)
    with pytest.raises(UnsafeDestinationError):
        safe_snapshot_rename(anchor, anchor / "p", anchor / "f", _failing)
    assert list(tmp_path.iterdir()) == []
