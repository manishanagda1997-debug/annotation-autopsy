"""NOTICE names no dataset whose licence is not confirmed (R18.4 and its note of 2026-12-04, tasks 13.10, 18.14).

For every committed Dataset_Record whose collected files are not all covered by ``confirmed``
Licence_Entries, NOTICE holds no entry naming that dataset by Dataset_ID or name.

Which entries cover a collected file: the Licence_Entry IDs that the Scope_Decision lists for that
``collect`` file, plus every Licence_Entry whose ``covers`` list names the file's path exactly. A
dataset is eligible only when it collects at least one file and every entry covering a collected
file exists in the Dataset_Record and is ``confirmed``. An entry that covers no collected file (for
example one covering only excluded files) does not block the entry. A dataset with no collected file,
or an entry ID that the record does not hold, fails closed. The committed ``agentrewardbench``
record (``blocked``, nothing collected) never gets an entry.

The check is by dataset name text only. Names are compared case-insensitively with everything except
letters and digits removed, so ``AgentRewardBench``, ``agentrewardbench`` and ``Agent-Reward Bench``
all match. The test passes before any entry exists and is run again after every later NOTICE edit.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from annotation_autopsy.ingest.study.docs import DatasetRecord, ScopeDecision, read_document

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_FOLDER = REPO_ROOT / "data" / "study_datasets"
NOTICE_PATH = REPO_ROOT / "NOTICE"
_NON_ALNUM = re.compile(r"[^0-9a-z]+")


def normalise(text: str) -> str:
    return _NON_ALNUM.sub("", text.lower())


def is_confirmed(statuses: list[str]) -> bool:
    return bool(statuses) and all(status == "confirmed" for status in statuses)


def unconfirmed_dataset_ids(records: dict[str, list[str]]) -> list[str]:
    """``records`` maps a Dataset_ID to the statuses of its Licence_Entry items."""
    return sorted(dataset_id for dataset_id, statuses in records.items() if not is_confirmed(statuses))


def names_found_in_notice(names: list[str], notice_text: str) -> list[str]:
    haystack = normalise(notice_text)
    return [name for name in names if normalise(name) and normalise(name) in haystack]


_MISSING_ENTRY = "missing"


def collected_file_statuses(licence_entries: Sequence[Any], scope_files: Sequence[Any]) -> list[str]:
    """Statuses of every Licence_Entry covering a collected file; ``[]`` when nothing is collected.

    An entry ID listed for a collected file but absent from the record gives ``"missing"``, which is
    not ``confirmed``, so the dataset fails closed.
    """
    by_id = {entry.entry_id: entry for entry in licence_entries}
    collected = [f for f in scope_files if f.role == "collect"]
    covering: set[str] = set()
    statuses: list[str] = []
    for file in collected:
        for entry_id in file.licence_entries:
            if entry_id not in by_id:
                statuses.append(_MISSING_ENTRY)
            covering.add(entry_id)
        covering.update(entry.entry_id for entry in licence_entries if file.path in entry.covers)
    statuses.extend(by_id[entry_id].status for entry_id in sorted(covering) if entry_id in by_id)
    return statuses


def _committed_records() -> dict[str, list[str]]:
    records: dict[str, list[str]] = {}
    for path in sorted(STUDY_FOLDER.glob("*/dataset_record.json")):
        record = read_document(path, DatasetRecord)
        scope = read_document(path.parent / "scope_decision.json", ScopeDecision)
        records[record.dataset_id] = collected_file_statuses(record.licence_entries, scope.files)
    return records


def test_notice_names_no_dataset_whose_licence_is_not_confirmed() -> None:
    records = _committed_records()
    assert records, "no committed Dataset_Record found"
    notice = NOTICE_PATH.read_text(encoding="utf-8")
    found = names_found_in_notice(unconfirmed_dataset_ids(records), notice)
    assert found == [], f"NOTICE names datasets whose Licence_Status is not confirmed: {found}"


# ---- self-checks over synthetic records (no committed file is read) ----


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["confirmed"], True),
        (["confirmed", "confirmed"], True),
        (["unconfirmed"], False),
        (["blocked"], False),
        (["confirmed", "unconfirmed"], False),
        (["confirmed", "blocked"], False),
        ([], False),
    ],
)
def test_only_all_confirmed_records_count_as_confirmed(statuses: list[str], expected: bool) -> None:
    assert is_confirmed(statuses) is expected


def _entry(entry_id: str, status: str, covers: list[str]) -> SimpleNamespace:
    return SimpleNamespace(entry_id=entry_id, status=status, covers=covers)


def _file(path: str, role: str, licence_entries: list[str]) -> SimpleNamespace:
    return SimpleNamespace(path=path, role=role, licence_entries=licence_entries)


def test_unconfirmed_entry_covering_only_excluded_files_is_allowed() -> None:
    entries = [
        _entry("main", "confirmed", ["data/a.csv", "data/b.csv"]),
        _entry("excluded-part", "unconfirmed", ["data/excluded.tar"]),
    ]
    files = [
        _file("data/a.csv", "collect", ["main"]),
        _file("data/b.csv", "collect", ["main"]),
        _file("data/excluded.tar", "exclude", []),
    ]

    statuses = collected_file_statuses(entries, files)

    assert statuses == ["confirmed"]
    assert unconfirmed_dataset_ids({"synthetic": statuses}) == []


@pytest.mark.parametrize("status", ["unconfirmed", "blocked"])
@pytest.mark.parametrize("link", ["scope_reference", "covers_path", "both"])
def test_unconfirmed_or_blocked_entry_covering_a_collected_file_still_fails(status: str, link: str) -> None:
    covers = ["data/b.csv"] if link in ("covers_path", "both") else ["other text"]
    refs = ["main", "second"] if link in ("scope_reference", "both") else ["main"]
    entries = [_entry("main", "confirmed", ["data/a.csv", "data/b.csv"]), _entry("second", status, covers)]
    files = [_file("data/a.csv", "collect", ["main"]), _file("data/b.csv", "collect", refs)]

    statuses = collected_file_statuses(entries, files)

    assert status in statuses
    assert unconfirmed_dataset_ids({"synthetic": statuses}) == ["synthetic"]


def test_dataset_with_no_collected_file_or_an_unknown_entry_fails_closed() -> None:
    blocked_only = collected_file_statuses(
        [_entry("all", "blocked", ["data/a.csv"])], [_file("data/a.csv", "exclude", ["all"])]
    )
    unknown_entry = collected_file_statuses(
        [_entry("main", "confirmed", ["data/a.csv"])], [_file("data/a.csv", "collect", ["main", "not-in-record"])]
    )

    assert blocked_only == []
    assert "missing" in unknown_entry
    assert unconfirmed_dataset_ids({"blocked": blocked_only, "unknown": unknown_entry}) == ["blocked", "unknown"]


def test_committed_mobilejudgebench_counts_only_its_collected_entries() -> None:
    record = read_document(STUDY_FOLDER / "mobilejudgebench" / "dataset_record.json", DatasetRecord)
    scope = read_document(STUDY_FOLDER / "mobilejudgebench" / "scope_decision.json", ScopeDecision)

    assert "unconfirmed" in [entry.status for entry in record.licence_entries]  # the excluded AndroidArena entry
    assert collected_file_statuses(record.licence_entries, scope.files) == ["confirmed"]


def test_unconfirmed_ids_are_selected_from_synthetic_records() -> None:
    records = {"alpha": ["confirmed"], "beta": ["unconfirmed"], "gamma": ["blocked"], "delta": ["confirmed", "blocked"]}
    assert unconfirmed_dataset_ids(records) == ["beta", "delta", "gamma"]


@pytest.mark.parametrize(
    "text",
    [
        "Dataset: AgentRewardBench\n",
        "uses agentrewardbench data",
        "Agent-Reward Bench is credited here",
        "AGENT REWARD BENCH",
    ],
)
def test_name_check_detects_a_dataset_name_in_any_spelling(text: str) -> None:
    assert names_found_in_notice(["agentrewardbench"], text) == ["agentrewardbench"]


def test_name_check_ignores_notices_without_the_name() -> None:
    notice = "Dataset: DICES-350\nDataset: PrivacyAlign\n"
    assert names_found_in_notice(["agentrewardbench"], notice) == []
    assert names_found_in_notice(["privacyalign"], notice) == ["privacyalign"]
