"""Gating for tests that need the verified raw DICES files."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
RAW_DIR: Path = REPO_ROOT / "data" / "raw"
SKIP_REASON: str = "raw data is missing: data/raw/ does not exist"


def real_data_skip_reason(raw_dir: Path) -> str | None:
    """Return the skip reason when ``raw_dir`` does not exist, else ``None``.

    Only a missing folder skips. If the folder exists but a file is missing,
    the real-data test runs and fails.
    """
    return None if raw_dir.is_dir() else SKIP_REASON