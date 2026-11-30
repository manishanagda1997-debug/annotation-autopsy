"""Evidence audit over the committed Evidence_Summaries (study task 22.2; R10.13, R10.14, R22.3, R25.9).

Every committed file in ``results/study_datasets_validation/`` holds no worker ID, row ID, row text
or demographic value, carries the dataset's required labels, and lists the ``reported_difference``
and ``not_verifiable`` checks on their own. The real values come from the local processed files;
a dataset whose processed files are absent is skipped with its reason.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "results" / "study_datasets_validation"
PROCESSED = ROOT / "data" / "processed"
DATASETS = sorted(p.name.removesuffix("_validation_evidence.json") for p in EVIDENCE.glob("*_validation_evidence.json"))
MIN_TEXT = 30  # shorter row text cannot be told apart from ordinary words of a report
csv.field_size_limit(10**9)


def _evidence(dataset_id: str) -> tuple[dict, str]:
    data = json.loads((EVIDENCE / f"{dataset_id}_validation_evidence.json").read_text(encoding="utf-8"))
    markdown = (EVIDENCE / f"{dataset_id}_validation_evidence.md").read_text(encoding="utf-8")
    return data, markdown


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _is_specific_id(value: str) -> bool:
    """An ID that cannot be mistaken for a count: at least 8 digits, or 6 characters with a letter."""
    return (value.isdigit() and len(value) >= 8) or (len(value) >= 6 and any(c.isalpha() for c in value))


def _real_values(dataset_id: str) -> dict[str, set[str]]:
    folder = PROCESSED / dataset_id
    shared = folder / "shared_table.csv"
    if not shared.is_file():
        pytest.skip(f"data/processed/{dataset_id}/shared_table.csv is absent: run the loader first")
    rows = _rows(shared)
    values: dict[str, set[str]] = {
        "worker ID": {r["worker_id"] for r in rows if _is_specific_id(r["worker_id"])},
        "row ID": {r["original_record_id"] for r in rows if r["original_record_id"]},
        "row text": {t for r in rows for t in (r["human_response"], r["reason"]) if len(t) >= MIN_TEXT},
        "demographic value": set(),
    }
    comments = folder / "linked_comment.csv"
    if comments.is_file():
        values["row text"] |= {v for r in _rows(comments) for k, v in r.items() if k not in ("dataset_id", "original_record_id") and len(v) >= MIN_TEXT}
    for attributes in folder.glob("*_attributes_research_only.csv"):
        for row in _rows(attributes):
            values["demographic value"] |= {
                v for k, v in row.items() if k not in ("dataset_id", "worker_id") and len(v) >= 4 and not re.fullmatch(r"[\d.\-]+|true|false", v)
            }
    return values


def _leaks(text: str, values: dict[str, set[str]]) -> list[str]:
    found: list[str] = []
    tokens = set(re.findall(r"[\w.#/-]+", text))
    for kind in ("worker ID", "row ID"):
        found += [f"{kind}: {v}" for v in values[kind] if v in tokens]
    found += [f"row text: {v[:20]}" for v in values["row text"] if v in text]
    found += [f"demographic value: {v}" for v in values["demographic value"] if re.search(rf"(?<![\w-]){re.escape(v)}(?![\w-])", text)]
    return found


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_no_real_value_in_the_committed_evidence(dataset_id: str) -> None:
    data, markdown = _evidence(dataset_id)
    values = _real_values(dataset_id)
    assert _leaks(json.dumps(data, ensure_ascii=False) + "\n" + markdown, values) == []


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_the_required_labels_are_carried(dataset_id: str) -> None:
    data, markdown = _evidence(dataset_id)
    record = json.loads((ROOT / "data" / "study_datasets" / dataset_id / "dataset_record.json").read_text(encoding="utf-8"))
    required = record.get("required_output_labels") or []
    assert data["required_output_labels"] == required
    flat = " ".join(markdown.split())
    assert all(" ".join(label.split()) in flat for label in required)


def test_privacyalign_gold_wording_is_present() -> None:
    data, markdown = _evidence("privacyalign")
    assert "gold according to the authors' definition" in data["required_output_labels"]
    assert "gold according to the authors' definition" in markdown


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_reported_differences_and_not_verifiable_are_listed_on_their_own(dataset_id: str) -> None:
    data, markdown = _evidence(dataset_id)
    by_status: dict[str, list[str]] = {}
    for check in data["checks"]:
        by_status.setdefault(check["status"], []).append(check["name"])
    assert sorted(data["reported_differences"]) == sorted(by_status.get("reported_difference", []))
    assert sorted(data["not_verifiable"]) == sorted(by_status.get("not_verifiable", []))
    for status in ("pass", "reported_difference", "not_verifiable", "fail"):
        assert data["summary"][status] == len(by_status.get(status, []))
    for name in [*data["reported_differences"], *data["not_verifiable"]]:
        assert name in markdown


def test_the_audit_finds_planted_values() -> None:
    values = {"worker ID": {"wk" + "9f3a2c"}, "row ID": {"file.csv#" + "12"}, "row text": {"planted " * 5}, "demographic value": {"Plan" + "ted Group"}}
    text = "x wk9f3a2c y file.csv#12 " + "planted " * 5 + " Planted Group"
    assert len(_leaks(text, values)) == 4
    assert _leaks("count 12 and wk9f3a2cx", values) == []
