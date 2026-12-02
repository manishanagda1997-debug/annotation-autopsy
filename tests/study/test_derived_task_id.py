"""Derived_Task_ID and the jsonl.gz format (task 17, HelpSteer3 collection).

No real data, no network. The Judgement list key ``task_id_basis`` with the value ``record_position`` gives every
parent record the task ID ``<canonical_path>#<1-based record number>``. The value counts the records of the file in
their original order from 1, as the JSON readers number them (a blank line is not a record), and it is valid only
within one Revision. The JSON readers read ``jsonl.gz`` through gzip under the same rules as ``jsonl``, and a damaged
gzip stream is a ``LoadError``.
"""
from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.field_mapping import (
    TASK_ID_BASIS_RECORD_POSITION,
    TASK_ID_BASIS_SOURCE,
    StudyMappingError,
    parse_study_mapping,
)
from annotation_autopsy.ingest.study.loader import derived_task_id
from annotation_autopsy.ingest.study.tabular import json_kind, read_json_objects, read_json_records

ROOT = Path(__file__).resolve().parents[2]
COMMITTED = ROOT / "data" / "study_datasets" / "helpsteer3" / "field_mapping.md"
BASIS_ROW = "| task_id_basis | record_position | | |\n"
TASK_ROW = "| task_id_field | | | |\n"
LINES = '{"a": 1, "b": "x"}\n\n{"a": 2.50, "b": null}\n{"a": -3, "b": "café"}\n'


def _mapping_text() -> str:
    return COMMITTED.read_text(encoding="utf-8")


def _problems(text: str) -> str:
    with pytest.raises(StudyMappingError) as caught:
        parse_study_mapping(text)
    return " ".join(caught.value.problems)


# ------------------------------------------------------------------ the Derived_Task_ID


def test_the_derived_task_id_is_path_hash_and_record_number() -> None:
    assert derived_task_id("preference/train.jsonl.gz", 12) == "preference/train.jsonl.gz#12"
    assert derived_task_id("a#b.jsonl", 1) == "a#b.jsonl#1"
    with pytest.raises(ValueError):
        derived_task_id("x.jsonl", 0)


def test_a_mapping_without_the_basis_row_keeps_the_source_basis() -> None:
    text = _mapping_text().replace(BASIS_ROW, "")
    with pytest.raises(StudyMappingError):  # no task_id_field and no basis row: the source basis needs a column
        parse_study_mapping(text)
    assert TASK_ID_BASIS_SOURCE == "source"


def test_the_record_position_basis_parses() -> None:
    judgement = parse_study_mapping(_mapping_text()).groups["preference"].judgement_list
    assert judgement is not None and judgement.task_id_basis == TASK_ID_BASIS_RECORD_POSITION


def test_an_unknown_basis_is_refused() -> None:
    text = _mapping_text().replace(BASIS_ROW, "| task_id_basis | position | | |\n")
    assert "must be one of ['source', 'record_position']" in _problems(text)


def test_the_basis_takes_a_value_only() -> None:
    text = _mapping_text().replace(BASIS_ROW, "| task_id_basis | record_position | synthetic-source | synthetic-place |\n")
    assert "takes a value only" in _problems(text)


def test_the_record_position_basis_refuses_a_task_id_field() -> None:
    text = _mapping_text().replace(TASK_ROW, "| task_id_field | domain | | |\n")
    assert "task_id_field must be empty" in _problems(text)


def test_the_record_position_basis_refuses_a_shared_task_id_column() -> None:
    text = _mapping_text().replace("| domain | domain | linked | linked.sample |", "| domain | domain | shared | shared.task_id |")
    assert "cannot target shared.task_id" in _problems(text)


def test_a_repeated_basis_row_is_refused() -> None:
    text = _mapping_text().replace(BASIS_ROW, BASIS_ROW * 2)
    assert "appears twice" in _problems(text)


# ------------------------------------------------------------------ the jsonl.gz readers


def test_the_format_names_the_reader_kind() -> None:
    assert (json_kind("json"), json_kind("jsonl"), json_kind("jsonl.gz")) == ("json", "jsonl", "jsonl.gz")


def test_jsonl_gz_reads_exactly_like_jsonl(tmp_path: Path) -> None:
    plain, packed = tmp_path / "f.jsonl", tmp_path / "f.jsonl.gz"
    plain.write_bytes(LINES.encode("utf-8"))
    packed.write_bytes(gzip.compress(LINES.encode("utf-8"), mtime=0))
    assert list(read_json_records(packed, "jsonl.gz")) == list(read_json_records(plain, "jsonl"))
    assert list(read_json_objects(packed, "jsonl.gz")) == list(read_json_objects(plain, "jsonl"))
    assert [r["a"] for r in read_json_records(packed, "jsonl.gz")] == ["1", "2.50", "-3"]  # exact number text


@pytest.mark.parametrize(
    ("name", "body", "reason"),
    [
        ("not gzip", b"plain text\n", "not a valid gzip stream"),
        ("truncated", gzip.compress(LINES.encode("utf-8"), mtime=0)[:20], "not a valid gzip stream"),
        ("bad utf-8", gzip.compress(b'{"a": "\xff"}\n', mtime=0), "not valid UTF-8"),
        ("malformed json", gzip.compress(b'{"a": \n', mtime=0), "not valid JSON"),
        ("no records", gzip.compress(b"\n\n", mtime=0), "has no records"),
    ],
)
def test_a_damaged_or_empty_gzip_file_is_a_load_error(tmp_path: Path, name: str, body: bytes, reason: str) -> None:
    path = tmp_path / "f.jsonl.gz"
    path.write_bytes(body)
    for reader in (read_json_records, read_json_objects):
        with pytest.raises(LoadError, match=reason):
            list(reader(path, "jsonl.gz"))


def test_a_bad_crc_is_a_load_error(tmp_path: Path) -> None:
    good = gzip.compress(LINES.encode("utf-8"), mtime=0)
    path = tmp_path / "f.jsonl.gz"
    path.write_bytes(good[:-8] + bytes(b ^ 0xFF for b in good[-8:-4]) + good[-4:])
    with pytest.raises(LoadError, match="not a valid gzip stream"):
        list(read_json_records(path, "jsonl.gz"))


def test_an_unknown_kind_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        list(read_json_records(tmp_path / "f", "gz"))  # type: ignore[arg-type]


# ------------------------------------------------------------------ the Content_Task_ID (### Task ID rule)

SFF_MAPPING = ROOT / "data" / "study_datasets" / "summarize_from_feedback" / "field_mapping.md"
FIELDS_ROW = "| fields | info.id; info.post; summaries[0].text; summaries[1].text | | |\n"


def _sff_text() -> str:
    return SFF_MAPPING.read_text(encoding="utf-8")


def test_the_content_task_id_is_the_first_value_and_a_sha256_of_all_values() -> None:
    from annotation_autopsy.ingest.study.loader import content_task_id

    one = content_task_id(["p1", "a", "b"])
    assert one.startswith("p1#") and len(one.rpartition("#")[2]) == 64
    assert one == content_task_id(["p1", "a", "b"])  # equal values, one ID
    assert one != content_task_id(["p1", "b", "a"])  # the order of the values counts
    assert content_task_id(["p1", "a,b", ""]) != content_task_id(["p1", "a", "b"])  # values are not joined as text
    with pytest.raises(ValueError):
        content_task_id([" ", "a"])


def test_the_committed_task_id_rule_parses() -> None:
    rule = parse_study_mapping(_sff_text()).groups["comparisons"].task_id_rule
    assert rule is not None and rule.fields == ("info.id", "info.post", "summaries[0].text", "summaries[1].text")


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("| basis | content_hash | | |\n", "| basis | position | | |\n", "basis must be 'content_hash'"),
        (FIELDS_ROW, "| fields | info.id; info.id | | |\n", "must not repeat"),
        (FIELDS_ROW, "| fields | info..id | | |\n", "must be paths"),
        (FIELDS_ROW, "| fields | worker | | |\n", "must name a value inside an object or list column"),
        (FIELDS_ROW, "| fields | unknown.id | | |\n", "does not start with a mapped source column"),
        (FIELDS_ROW, "| fields | info.id | synthetic-source | |\n", "takes a value only"),
        (FIELDS_ROW, FIELDS_ROW * 2, "appears twice"),
        ("| choice | choice | shared | shared.label_value |", "| choice | choice | shared | shared.task_id |",
         "cannot target shared.task_id"),
    ],
)
def test_a_wrong_task_id_rule_is_refused(old: str, new: str, problem: str) -> None:
    text = _sff_text()
    assert old in text
    assert problem in _problems(text.replace(old, new, 1))
