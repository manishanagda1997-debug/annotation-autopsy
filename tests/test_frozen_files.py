"""The frozen guideline and field mapping must match the hashes recorded in benchmark/protocol.md."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = REPO_ROOT / "benchmark" / "protocol.md"
ROW = re.compile(r"^\|[^|]*\|\s*`(data/demo_guideline/[^`]+)`\s*\|\s*`([0-9a-f]{64})`\s*\|", re.MULTILINE)


def recorded_hashes() -> dict[str, str]:
    return dict(ROW.findall(PROTOCOL.read_text(encoding="utf-8")))


def lf_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_protocol_records_both_frozen_files() -> None:
    assert set(recorded_hashes()) == {
        "data/demo_guideline/demo_safety_guideline_v1.md",
        "data/demo_guideline/dices_field_mapping.md",
    }


@pytest.mark.parametrize("relative", sorted(recorded_hashes()))
def test_frozen_file_hash_matches_protocol(relative: str) -> None:
    assert lf_sha256(REPO_ROOT / relative) == recorded_hashes()[relative]