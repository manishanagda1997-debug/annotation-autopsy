"""Real_Data_Tests: need the verified raw DICES files in data/raw/.

Skipped only when data/raw/ does not exist. If the folder exists and a file is
missing, these tests fail.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import download_dices as dl
from annotation_autopsy.ingest.sources import ALL_SOURCES, SourceFile

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

pytestmark = pytest.mark.real_data


@pytest.mark.parametrize("source", ALL_SOURCES, ids=lambda s: s.name)
def test_raw_file_matches_pinned_size_and_hash(source: SourceFile) -> None:
    size, sha = dl.sha256_and_size(RAW_DIR / source.name)
    assert size == source.size
    assert sha == source.sha256


@pytest.mark.parametrize("source", ALL_SOURCES, ids=lambda s: s.name)
def test_provenance_record_verifies(source: SourceFile) -> None:
    record = dl.read_provenance(dl.provenance_path(RAW_DIR, source))
    assert record is not None, f"provenance record missing or malformed for {source.name}"
    dl.verify_provenance(record, source)
    assert record.retrieved_at_utc is not None