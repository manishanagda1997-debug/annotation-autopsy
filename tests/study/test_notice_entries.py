"""NOTICE names no dataset whose licence is not confirmed (R18.4, task 13.10).

For every committed Dataset_Record whose covering Licence_Entry is not ``confirmed``, NOTICE holds no
entry naming that dataset by Dataset_ID or name. A record counts as confirmed only when it has at
least one Licence_Entry and every one of its Licence_Entry items is ``confirmed``. A mixed record
fails closed. The committed ``agentrewardbench`` record (``blocked``) never gets an entry.

The check is by dataset name text only. Names are compared case-insensitively with everything except
letters and digits removed, so ``AgentRewardBench``, ``agentrewardbench`` and ``Agent-Reward Bench``
all match. The test passes before any entry exists and is run again after every later NOTICE edit.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.docs import DatasetRecord, read_document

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


def _committed_records() -> dict[str, list[str]]:
    records: dict[str, list[str]] = {}
    for path in sorted(STUDY_FOLDER.glob("*/dataset_record.json")):
        record = read_document(path, DatasetRecord)
        records[record.dataset_id] = [entry.status for entry in record.licence_entries]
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
