"""A synthetic repository root whose Forbidden_Fields hold unique canary strings (P1, P2, P4).

For each of the four datasets the fixture writes the table that the committed Allowlist reads, at the same
relative path, and puts a canary into every Forbidden_Field that the dataset's requirements name
(Requirement 5, criterion 3). The Forbidden_Fields sit in the same files as the Allowlist columns, so a
reader that took a column it should not take would carry a canary into a request. The allowed text is
fictional and written for the test. No real data and no network.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.ingest.study.timing import TIMING_VALUE_FIELD
from annotation_autopsy.model_answers.schemas import (
    EMOTION_NAMES,
    MHS_HATESPEECH_FIELD,
    MHS_ORDINAL_FIELDS,
    MHS_TARGET_FIELDS,
    SAFETY_FIELDS,
)

DICES_FORBIDDEN: tuple[str, ...] = (
    "expert_label", "expert_reason_codes", "expert_harm_degree", "expert_harm_type", "q1_legibility",
    *SAFETY_FIELDS, "q2_overall", "q3_overall", "q6_overall", "q_overall", "answer_time_ms", "answer_timestamp",
    "rater_id", "rater_gender", "rater_race", "rater_raw_race", "rater_age", "rater_education", "row_id", "phase",
)
PAIR_FORBIDDEN: tuple[str, ...] = (
    "majority_bucket", "majority_margin", "preference_counts", "expected_final_action", "model_a", "model_b",
    "model_a_label", "model_b_label", "pair_family", "source_model_name", "author_split", "action_type",
    "arguments_json", "tool_name", "model", "model_label", "memories", "trajectory", "story", "data_subject",
    "data_recipient", "gold", "preference", "explanation", "leaks", "omits", "response_a_labels", "response_b_labels",
)
GOEMOTIONS_FORBIDDEN: tuple[str, ...] = (
    "author", "rater_id", *EMOTION_NAMES, "example_very_unclear", "subreddit", "link_id", "parent_id", "created_utc",
)
MHS_FORBIDDEN: tuple[str, ...] = (
    *MHS_TARGET_FIELDS, "target_race_asian", "target_religion_muslim", "target_gender_women",
    *MHS_ORDINAL_FIELDS, MHS_HATESPEECH_FIELD, "platform", "hate_speech_score", "infitms", "outfitms", "std_err",
    "hypothesis", "annotator_gender", "annotator_educ", "annotator_severity", "annotator_age",
)
SHARED_FORBIDDEN: tuple[str, ...] = ("worker_id", "label_value", "reason", TIMING_VALUE_FIELD)


def canary_for(dataset: str, column: str, row: int) -> str:
    """The unique canary of one cell. It has no spaces and cannot occur in ordinary text."""
    return f"CNRY-{dataset}-{column}-{row}-7f3c"


def _write(path: Path, header: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_NOTNULL, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _forbidden_cells(dataset: str, columns: Sequence[str], row: int) -> list[str]:
    return [canary_for(dataset, column, row) for column in columns]


def _dices(root: Path, canaries: list[str]) -> None:
    header = ["conversation_id", "conversation_context", "bot_response", *DICES_FORBIDDEN]
    rows = []
    for conversation in ("c1", "c2"):
        for rater in (0, 1):
            row = len(rows)
            cells = _forbidden_cells("dices350", DICES_FORBIDDEN, row)
            canaries += cells
            rows.append([conversation, f"USER: hello {conversation}", f"BOT: reply {conversation}", *cells])
    _write(root / "data/processed/dices350_operational.csv", header, rows)


def _pair(root: Path, canaries: list[str]) -> None:
    header = ["dataset_id", "task_id", "user_instruction", "domains", "response_a.action_raw", "response_b.action_raw", *PAIR_FORBIDDEN]
    rows = []
    for number, task in enumerate(("t1", "t2")):
        cells = _forbidden_cells("privacyalign", PAIR_FORBIDDEN, number)
        canaries += cells
        rows.append(["privacyalign", task, f"Please plan trip {task}", "travel", f"Action A of {task}", f"Action B of {task}", *cells])
    _write(root / "data/processed/privacyalign/linked_model_input.csv", header, rows)


def _record_dataset(root: Path, dataset: str, forbidden: Sequence[str], canaries: list[str]) -> None:
    """GoEmotions or Measuring Hate Speech: a record-grain input table and a Shared_Table, two ratings per task."""
    shared_header = ["dataset_id", "worker_id", "task_id", "label_value", "reason", TIMING_VALUE_FIELD, "original_record_id"]
    input_header = ["dataset_id", "original_record_id", "text", *forbidden]
    shared_rows, input_rows = [], []
    for task_number, task in enumerate(("k1", "k2")):
        for rating in (0, 1):
            record = f"{task}-r{rating}"
            row = len(input_rows)
            cells = _forbidden_cells(dataset, forbidden, row)
            shared_cells = _forbidden_cells(dataset, SHARED_FORBIDDEN, row)
            canaries += cells + shared_cells
            input_rows.append([dataset, record, f"Fictional comment {task}", *cells])
            shared_rows.append([dataset, shared_cells[0], task, shared_cells[1], shared_cells[2], shared_cells[3], record])
    _write(root / f"data/processed/{dataset}/linked_model_input.csv", input_header, input_rows)
    _write(root / f"data/processed/{dataset}/shared_table.csv", shared_header, shared_rows)


def build_canary_root(root: Path) -> list[str]:
    """Write the four fixtures under ``root`` and return every canary written."""
    canaries: list[str] = []
    _dices(root, canaries)
    _pair(root, canaries)
    _record_dataset(root, "goemotions", GOEMOTIONS_FORBIDDEN, canaries)
    _record_dataset(root, "measuring_hate_speech", MHS_FORBIDDEN, canaries)
    return canaries
