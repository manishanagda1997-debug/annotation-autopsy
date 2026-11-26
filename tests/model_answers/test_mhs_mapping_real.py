"""The mapping record against the pinned Measuring Hate Speech file (Requirement 4, criterion 6).

Needs ``data/raw/measuring_hate_speech/``; skipped when the pinned file is absent. The file is read only
through the project's Parquet reader (``ingest/study/parquet.py``), the one module that imports pyarrow.
No network. The test recomputes the row count and the mean score of every item and level, compares them
with the committed record, and checks one rule: for every item, the lowest level has a lower mean than
the highest level. It does not require every step between neighbouring levels to rise. Assertion
messages carry counts and item names only.
"""

from __future__ import annotations

import math
from functools import lru_cache

import pytest

from tests.model_answers import mhs_evidence as evidence
from annotation_autopsy.model_answers.mhs_mapping import ITEM_NAMES, load_mapping_record

pytestmark = [
    pytest.mark.real_data,
    pytest.mark.skipif(not evidence.raw_file().is_file(), reason="raw data is missing: the pinned Parquet file is absent"),
]


@lru_cache(maxsize=1)
def _recomputed() -> evidence.DatasetEvidence:
    return evidence.compute_dataset_evidence(evidence.raw_file())


def _recorded() -> dict[str, object]:
    return load_mapping_record().dataset_evidence


def test_the_pinned_file_is_the_one_the_record_describes() -> None:
    recorded = _recorded()
    assert _recomputed().file_sha256 == evidence.pinned_sha256() == recorded["file_sha256"]
    assert recorded["pinned_file"] == evidence.RAW_PATH
    assert recorded["pinned_revision"] == evidence.pin_file().revision
    assert _recomputed().total_rows == recorded["total_rows"]


def test_the_record_lists_the_ten_items_with_their_recorded_levels() -> None:
    items = _recorded()["items"]
    assert [i["item"] for i in items] == list(ITEM_NAMES)  # type: ignore[index]
    codes = {i.name: [c.code for c in i.codes] for i in load_mapping_record().author_evidence.items}
    for entry in items:  # type: ignore[attr-defined]
        assert [lv["level"] for lv in entry["levels"]] == codes[entry["item"]], entry["item"]


def test_the_pinned_file_holds_exactly_the_coded_levels_of_every_item() -> None:
    codes = {i.name: [c.code for c in i.codes] for i in load_mapping_record().author_evidence.items}
    for item, levels in _recomputed().levels.items():
        assert list(levels) == codes[item], item


def test_row_counts_and_mean_scores_match_the_record() -> None:
    mismatched: list[str] = []
    digits = int(_recorded()["mean_digits"])  # type: ignore[call-overload]
    for entry in _recorded()["items"]:  # type: ignore[attr-defined]
        for level in entry["levels"]:
            found = _recomputed().levels[entry["item"]][level["level"]]
            same_mean = math.isclose(found.mean, level["mean_hate_speech_score"], abs_tol=10 ** -(digits + 3))
            if found.rows != level["rows"] or not same_mean:
                mismatched.append(f"{entry['item']}:{level['level']}")
    assert mismatched == []


def test_each_item_row_total_is_the_file_row_total() -> None:
    total = _recomputed().total_rows
    assert [item for item, levels in _recomputed().levels.items() if sum(s.rows for s in levels.values()) != total] == []


def test_for_every_item_the_lowest_level_has_a_lower_mean_than_the_highest() -> None:
    failing = [
        item for item, levels in _recomputed().levels.items() if not levels[min(levels)].mean < levels[max(levels)].mean
    ]
    assert failing == []


def test_the_recorded_reversals_are_exactly_the_observed_ones() -> None:
    observed = {(item, a, b) for item, levels in _recomputed().levels.items() for a, b in evidence.adjacent_reversals(levels)}
    recorded = {(r["item"], r["from_level"], r["to_level"]) for r in _recorded()["observed_reversals"]}  # type: ignore[attr-defined]
    assert recorded == observed
    assert ("status", 0, 1) in recorded


def test_the_unclear_level_of_hatespeech_lies_between_no_and_yes() -> None:
    levels = _recomputed().levels["hatespeech"]
    assert levels[0].mean < levels[1].mean < levels[2].mean
