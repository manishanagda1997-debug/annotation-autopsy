"""No test or fixture text is copied from a raw file (study task 22.6; R14.3, R14.6).

Every string literal that contains whitespace, in the study tests, the study test helpers and the
study fixtures, is trimmed of the whitespace at its ends; when the trimmed text has at least
``MIN_RAW_TEXT_LENGTH`` characters it is searched for in every raw file of each dataset whose
``data/raw/<id>/`` is present (exact substring over the stored text and over the decoded values of
CSV, TSV, JSON, JSON lines and Parquet files, streamed; see
``tests.support.study_fixture_scan.raw_texts``). A dataset without raw files is skipped with a
visible reason. A literal without any whitespace (a column name, file name, pinned revision or
other identifier) is not compared.

Two kinds of text are not counted as a copy:

* a literal exactly equal to a missing code documented in the committed Field_Mapping of the dataset
  being compared (for example ``Not reported`` for JudgmentBench), read from the mapping at run time,
  because it is a value of that dataset's own schema; a code of one dataset exempts nothing in another;
* a literal listed in ``RAW_COLLISIONS_EXPLAINED``: each entry is one exact literal, the datasets
  in which it was found, and the reason it is not copied data. Every entry was checked against the
  raw text around the match and against the test that holds the literal. An entry that no longer
  matches a literal, or no longer occurs in a listed dataset, fails the test, so the list cannot
  hide a later change.

Any other match fails the test and must be investigated before it is explained here.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

from tests.support.study_fixture_scan import (
    CELL_SEPARATOR,
    TextFinder,
    documented_missing_codes,
    found_in_raw,
    long_literals,
    scan_files,
)

ROOT = Path(__file__).resolve().parents[2]
MIN_RAW_TEXT_LENGTH = 12
DATASETS = sorted(p.parent.name for p in (ROOT / "data" / "study_datasets").glob("*/pin_file.json"))

CS, GE, JB, MHS, PA = "crowdspeech", "goemotions", "judgmentbench", "measuring_hate_speech", "privacyalign"
SF = "summarize_from_feedback"
MJB = "mobilejudgebench"
_PHRASE = "a common English phrase; in the raw files it sits inside longer, unrelated free text"
RAW_COLLISIONS_EXPLAINED: dict[str, tuple[tuple[str, ...], str]] = {
    "cannot reach": ((JB, SF), f"first part of a planted network error in test_error_text.py; {_PHRASE}"),
    "cannot resolve": ((JB,), f"message of a planted path error in the path-safety tests; {_PHRASE}"),
    "failed verification": ((PA,), f"expected wording of the project's own verification error; {_PHRASE}"),
    "source unavailable": ((PA,), f"message of a planted timeout in test_content_pinned_download.py; {_PHRASE}"),
    "user information": ((PA,), f"expected wording of the project's URL rule (a URL with user information); {_PHRASE}"),
    "has no effect": ((GE, SF), f"expected wording of the project's opt-in check message; {_PHRASE}"),
    "more than once": ((CS, GE, JB, MHS, PA, SF), f"expected wording of the project's file-order check message; {_PHRASE}"),
    "does not follow": ((CS, GE, JB, PA, SF), f"expected wording of the project's file-order check message; {_PHRASE}"),
    "different order": ((CS, SF), f"expected wording of the project's file-order check message; {_PHRASE}"),
    "no statement": ((JB, SF), f"name of a parametrize case in test_helpsteer3.py; {_PHRASE}"),
    "single entry": ((JB,), f"name of a parametrize case in test_summarize_from_feedback.py; {_PHRASE}"),
    "table header": ((JB,), f"expected wording of the project's mapping-parser error; {_PHRASE}"),
    "code repository": ((PA,), f"expected wording of the project's licence-record check message; {_PHRASE}"),
    "specific reason": ((GE, JB, PA, SF), f"placeholder justification text in the route tests; {_PHRASE}"),
    "not collected": ((PA,), f"placeholder reason value in the evidence and check tests; {_PHRASE}"),
    "integrity check": ((PA,), f"expected wording of the download script's module docstring; {_PHRASE}"),
    "elapsed time": ((JB, MJB), f"part of the project's recorded timing meaning for JudgmentBench; {_PHRASE}"),
    "one to three": ((CS, GE), f"expected wording of the released-subset statement in the project's HelpSteer3 record; {_PHRASE}"),
    "is fictional": ((MHS,), f"expected wording of the project's demonstration-guideline notice; {_PHRASE}"),
    "evaluation b": ((JB, PA), f"a spelling variant in the held-out-name word list of the separation test; {_PHRASE}"),
    "import pandas": ((PA,), "a planted source line for the import scan in test_static_scans.py; in the raw files it is "
                             "a line of a code sample inside a conversation"),
    "-" * 72: ((PA, SF), "a separator line of 72 hyphens in the notice text that test_notice_and_docs_unchanged.py "
                      "expects; in the raw files it is part of a longer separator line in a table inside free text"),
    "three to five": ((SF,), f"expected wording of the released-subset statement in the project's HelpSteer3 record; {_PHRASE}"),
    "the text read": ((SF,), f"expected wording in test_privacyalign.py about the text the project reads; {_PHRASE}"),
    "network used": ((SF,), f"expected wording of the download script's report in test_download_study.py; {_PHRASE}"),
    "in a different order": ((SF,), f"wording of a scan message in the study scan helpers; {_PHRASE}"),
    "very long text": ((SF,), f"name of the very-long-text rule of the Dataset_Record harness; {_PHRASE}"),
    "file is missing": ((MJB,), f"wording of a scan message in the study scan helpers; {_PHRASE}"),
    "Copyright 2025": ((MJB,), "expected wording of a copyright line in the notice test; in the raw files it is part of an unrelated copyright line"),
    "Data subject": ((PA,), "a role name of the PrivacyAlign task, quoted from its public documentation in the project's record; "
                            "in the raw files it is the same role name inside free text"),
}


def _texts() -> dict[str, set[str]]:
    return long_literals(scan_files(ROOT), MIN_RAW_TEXT_LENGTH)


@pytest.mark.parametrize(
    "dataset_id",
    [pytest.param(d, marks=[pytest.mark.real_data, pytest.mark.study_dataset(d)], id=d) for d in DATASETS],
)
def test_no_test_or_fixture_text_occurs_in_the_raw_files(dataset_id: str) -> None:
    texts = _texts()
    codes = documented_missing_codes(ROOT, [dataset_id])
    found = found_in_raw(ROOT / "data" / "raw" / dataset_id, TextFinder(set(texts) - codes))
    unexplained = {
        text: (sorted(texts[text]), sorted(files)[:3])
        for text, files in found.items()
        if dataset_id not in RAW_COLLISIONS_EXPLAINED.get(text, ((), ""))[0]
    }
    assert not unexplained, f"test text found in data/raw/{dataset_id}/ (investigate, then explain or replace): {unexplained}"
    stale = sorted(t for t, (datasets, _) in RAW_COLLISIONS_EXPLAINED.items() if dataset_id in datasets and t not in found)
    assert not stale, f"explained collisions no longer found in data/raw/{dataset_id}/: {stale}"


def test_every_explained_collision_is_a_current_literal_with_a_reason() -> None:
    texts = _texts()
    for text, (datasets, reason) in RAW_COLLISIONS_EXPLAINED.items():
        assert text in texts, f"stale entry: {text!r} is no longer a literal of the scanned files"
        assert datasets and set(datasets) <= set(DATASETS), text
        assert reason.strip(), text


def test_no_searched_literal_contains_the_cell_separator() -> None:
    """The separator keeps decoded values apart only while no searched literal holds it."""
    texts = _texts()
    assert texts, "no literal was collected"
    assert not [t for t in texts if CELL_SEPARATOR in t]


def test_the_missing_code_exemption_is_read_from_the_committed_mapping_per_dataset() -> None:
    code = "Not " + "reported"
    assert code in documented_missing_codes(ROOT, [JB])
    assert all(code not in documented_missing_codes(ROOT, [d]) for d in DATASETS if d != JB)


def _planted_copy() -> str:
    return "zq kw" + " jb xv" + " qq vk"


def test_the_search_finds_a_planted_copy_in_every_file_form(tmp_path: Path) -> None:
    import json

    from tests.study.test_parquet import write_strings

    copy = _planted_copy()
    quoted = 'zq "kw"' + " jb xv"
    folder = tmp_path / "raw"
    folder.mkdir()
    (folder / "a.csv").write_text("id,text\n1,x " + copy + " y\n", encoding="utf-8")
    (folder / "b.jsonl").write_text(json.dumps({"t": "x " + quoted}) + "\n", encoding="utf-8")
    (folder / "c.json").write_text(json.dumps({"rows": [{"t": quoted}]}), encoding="utf-8")
    write_strings(folder / "d.parquet", {"t": ["x " + copy]})
    found = found_in_raw(folder, TextFinder({copy, quoted}))
    assert found == {copy: {"a.csv", "d.parquet"}, quoted: {"b.jsonl", "c.json"}}


@pytest.mark.parametrize(("suffix", "delimiter"), [(".csv", ","), (".tsv", "\t")])
def test_a_copy_with_quotes_stored_doubled_in_a_quoted_cell_is_found(tmp_path: Path, suffix: str, delimiter: str) -> None:
    decoded = 'zq says "kw' + ' jb" here'
    stored = '"' + decoded.replace('"', '""') + '"'
    (tmp_path / f"a{suffix}").write_text(f"id{delimiter}text\n1{delimiter}{stored}\n", encoding="utf-8")
    assert decoded not in (tmp_path / f"a{suffix}").read_text(encoding="utf-8")
    assert found_in_raw(tmp_path, TextFinder({decoded})) == {decoded: {f"a{suffix}"}}


def test_a_copy_inside_a_multiline_quoted_cell_is_found(tmp_path: Path) -> None:
    decoded = 'zq "kw"\r\njb' + " xv qq"
    stored = '"' + decoded.replace('"', '""') + '"'
    (tmp_path / "a.csv").write_bytes(f"id,text,n\r\n1,{stored},2\r\n".encode())
    assert found_in_raw(tmp_path, TextFinder({decoded})) == {decoded: {"a.csv"}}


@pytest.mark.real_data
@pytest.mark.study_dataset("judgmentbench")
def test_the_judgmentbench_outputs_file_holds_multiline_quoted_cells_so_the_case_is_real() -> None:
    csv.field_size_limit(sys.maxsize)
    with (ROOT / "data" / "raw" / JB / "outputs" / "outputs.csv").open(encoding="utf-8", newline="") as handle:
        assert any("\n" in cell for row in csv.reader(handle) for cell in row)


def test_literals_are_trimmed_before_the_length_threshold(tmp_path: Path) -> None:
    short, long_word = "annota" + "tion", "representa" + "tions"
    path = tmp_path / "test_x.py"
    path.write_text(f'A = " {short} "\nB = "  {long_word}  "\nC = "{long_word}"\n', encoding="utf-8")
    assert long_literals([path], MIN_RAW_TEXT_LENGTH) == {long_word: {"test_x.py"}}


def test_overlapping_copies_are_all_found(tmp_path: Path) -> None:
    first, second = "zq kw jb " + "xv qq", "jb xv qq " + "vk zz"
    (tmp_path / "a.txt").write_text("x zq kw jb xv qq vk zz y", encoding="utf-8")
    assert found_in_raw(tmp_path, TextFinder({first, second})) == {first: {"a.txt"}, second: {"a.txt"}}


@pytest.mark.parametrize("cell_before", [5, 15, 40])
def test_decoded_chunks_end_only_between_cells_so_no_cell_is_split(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cell_before: int
) -> None:
    """Parquet and CSV values are joined whole, one cell per line, and a chunk ends only after a whole
    cell, so text inside a cell is never cut at a chunk boundary; an overlap is not needed there."""
    from tests.study.test_parquet import write_strings
    from tests.support import study_fixture_scan

    monkeypatch.setattr(study_fixture_scan, "CHUNK_CHARACTERS", 16)
    copy = _planted_copy()
    quoted = 'zq "kw"' + " jb xv"
    cells = ["x" * cell_before, "y " + copy + " y", "z" * 30, "w " + quoted + " w", "v" * 30]
    write_strings(tmp_path / "a.parquet", {"t": cells})
    stored = "\n".join('"' + c.replace('"', '""') + '"' for c in cells)
    (tmp_path / "b.csv").write_text("t\n" + stored + "\n", encoding="utf-8")
    found = found_in_raw(tmp_path, TextFinder({copy, quoted}))
    assert found == {copy: {"a.parquet", "b.csv"}, quoted: {"a.parquet", "b.csv"}}
    pieces = list(study_fixture_scan.raw_texts(tmp_path / "a.parquet", 0))
    assert len(pieces) > 1 and sorted(c for piece in pieces for c in piece.split(study_fixture_scan.CELL_SEPARATOR)) == sorted(cells)


def test_a_match_never_runs_from_one_decoded_value_into_the_next(tmp_path: Path) -> None:
    import json

    from tests.study.test_parquet import write_strings

    first, second = "zq kw jb" + " xv", "qq vk zz" + " ww yy"
    across = first + "\n" + second
    write_strings(tmp_path / "a.parquet", {"t": [first, second]})
    (tmp_path / "b.json").write_text(json.dumps([first, second]), encoding="utf-8")
    (tmp_path / "c.jsonl").write_text(json.dumps({"a": first, "b": second}) + "\n", encoding="utf-8")
    assert found_in_raw(tmp_path, TextFinder({across, second})) == {second: {"a.parquet", "b.json", "c.jsonl"}}


def test_a_literal_holding_the_separator_is_searched_piece_by_piece(tmp_path: Path) -> None:
    path = tmp_path / "test_x.py"
    path.write_text('A = "zq kw jb xv ab\\x00qq vk zz ww cd\\x00short a"\n', encoding="utf-8")
    assert long_literals([path], MIN_RAW_TEXT_LENGTH) == {"zq kw jb xv ab": {"test_x.py"}, "qq vk zz ww cd": {"test_x.py"}}


def test_a_copy_across_a_chunk_boundary_is_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.support import study_fixture_scan

    monkeypatch.setattr(study_fixture_scan, "CHUNK_CHARACTERS", 16)
    copy = _planted_copy()
    (tmp_path / "a.txt").write_text("x" * 10 + copy + "y" * 40, encoding="utf-8")
    assert found_in_raw(tmp_path, TextFinder({copy})) == {copy: {"a.txt"}}
