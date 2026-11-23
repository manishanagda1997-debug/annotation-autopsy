"""Synthetic_Fixture shaped like JudgmentBench (CRLF CSV, human and autograder files).

The twelve files have the paths of the collected JudgmentBench files and the column lists of the
README Table Schema. Every file uses CRLF line endings. Two quoted cells hold an embedded CRLF: a
human rubric comment and a GPT-5.4 autograder comment on option A. Every optional comment column has at\nleast one blank cell in the files that declare it (a blank comment is an absent comment). No value is copied from the real
data. Every text value starts with ``synthetic`` or ``synjb``, and the four annotator IDs and the one
reference-only ID are unique: none is a substring of another value, so a test can look for each one
anywhere in an output.

``REFERENCE_ONLY_ID`` appears only as a ``corresponding_annotator_id`` of one GPT-5.4-mini rubric row.
It is a probe: a value that exists only as an annotator reference must never become a Worker_Key.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence

DATASET_ID = "judgmentbench"
ALPHA, BRAVO, CHARLIE, DELTA = "synjb-ann-alpha", "synjb-ann-bravo", "synjb-ann-charlie", "synjb-ann-delta"
ANNOTATOR_IDS: tuple[str, ...] = (ALPHA, BRAVO, CHARLIE, DELTA)
REFERENCE_ONLY_ID = "synjb-ref-echo"
EMBEDDED_HUMAN_COMMENT = "synthetic human note line one\r\nsynthetic human note line two"
EMBEDDED_MODEL_COMMENT = "synthetic model note A line one\r\nsynthetic model note A line two"
NOT_REPORTED = "Not reported"

ANNOTATORS = "human/annotators.csv"
ASSIGNMENTS = "human/assignment_records.csv"
HUMAN_RUBRIC = "human/annotations_rubric.csv"
HUMAN_COMPARATIVE = "human/annotations_comparative_judgment.csv"
HUMAN_ITEMS = "human/rubric_item_scores.csv"
OUTPUTS = "outputs/outputs.csv"
GPT_RUBRIC = "autograders/gpt_5_4/annotations_rubric.csv"
GPT_COMPARATIVE = "autograders/gpt_5_4/annotations_comparative_judgment.csv"
GPT_ITEMS = "autograders/gpt_5_4/rubric_item_scores.csv"
MINI_RUBRIC = "autograders/gpt_5_4_mini/annotations_rubric.csv"
MINI_COMPARATIVE = "autograders/gpt_5_4_mini/annotations_comparative_judgment.csv"
MINI_ITEMS = "autograders/gpt_5_4_mini/rubric_item_scores.csv"

HUMAN_RATING_FILES: tuple[str, ...] = (HUMAN_RUBRIC, HUMAN_COMPARATIVE)
AUTOGRADER_FILES: tuple[str, ...] = (GPT_RUBRIC, GPT_COMPARATIVE, GPT_ITEMS, MINI_RUBRIC, MINI_COMPARATIVE, MINI_ITEMS)

ANNOTATOR_HEADER = ("annotator_id", "organization_type", "title", "years_experience", "practice_areas")
ASSIGNMENT_HEADER = (
    "assignment_record_id", "annotator_id", "assignment_order", "task_id", "task_slot_order", "method_step_order",
    "method", "status", "output_id", "option_a_output_id", "option_b_output_id", "time_spent_seconds",
    "is_completed", "is_skipped", "is_incomplete",
)
HUMAN_RUBRIC_HEADER = (
    "annotation_id", "annotator_id", "annotation_order", "task_id", "task_slot_order", "method_step_order",
    "output_id", "output_quality_level", "output_quality_level_order", "rubric_total_points", "rubric_max_points",
    "time_spent_seconds", "comment",
)
HUMAN_COMPARATIVE_HEADER = (
    "annotation_id", "annotator_id", "annotation_order", "task_id", "task_slot_order", "method_step_order",
    "option_a_output_id", "option_a_quality_level", "option_a_quality_level_order", "option_b_output_id",
    "option_b_quality_level", "option_b_quality_level_order", "preferred_output_id", "preferred_option",
    "time_spent_seconds", "comment_a", "comment_b",
)
ITEM_HEADER = ("annotation_id", "rubric_item_id", "score_order", "raw_value", "awarded_points")
OUTPUT_HEADER = ("output_id", "task_id", "quality_level", "quality_level_order", "version_number", "output_text")
AUTOGRADER_RUBRIC_HEADER = (
    "annotation_id", "corresponding_annotator_id", "annotation_order", "task_id", "task_slot_order",
    "method_step_order", "output_id", "output_quality_level", "output_quality_level_order", "rubric_total_points",
    "rubric_max_points", "comment",
)
AUTOGRADER_COMPARATIVE_HEADER = (
    "annotation_id", "corresponding_annotator_id", "annotation_order", "task_id", "task_slot_order",
    "method_step_order", "option_a_output_id", "option_a_quality_level", "option_a_quality_level_order",
    "option_b_output_id", "option_b_quality_level", "option_b_quality_level_order", "preferred_output_id",
    "preferred_option", "comment_a", "comment_b",
)

Row = Sequence[str]


def crlf_csv(header: Row, rows: Sequence[Row]) -> str:
    """CSV text with CRLF record endings; a cell with a comma, quote or line break is quoted."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()


ANNOTATOR_ROWS: tuple[Row, ...] = (
    (ALPHA, "synthetic-org-1", "synthetic-title-1", "synthetic-band-1", "synthetic-area-1; synthetic-area-2"),
    (BRAVO, "synthetic-org-2", NOT_REPORTED, NOT_REPORTED, NOT_REPORTED),
    (CHARLIE, "synthetic-org-1", "synthetic-title-2", "synthetic-band-2", "synthetic-area-3"),
    (DELTA, "synthetic-org-2", "synthetic-title-3", "synthetic-band-3", "synthetic-area-1"),
)
ASSIGNMENT_ROWS: tuple[Row, ...] = (
    ("synjb-asg-1", ALPHA, "1", "synjb-task-1", "1", "1", "rubric", "completed", "synjb-out-1", "", "", "61", "true", "false", "false"),
    ("synjb-asg-2", ALPHA, "2", "synjb-task-1", "1", "2", "preference", "completed", "", "synjb-out-1", "synjb-out-2", "75", "true", "false", "false"),
    ("synjb-asg-3", BRAVO, "1", "synjb-task-1", "1", "1", "rubric", "completed", "synjb-out-2", "", "", "", "true", "false", "false"),
    ("synjb-asg-4", DELTA, "1", "synjb-task-2", "1", "1", "rubric", "skipped", "", "", "", "12", "false", "true", "false"),
)
HUMAN_RUBRIC_ROWS: tuple[Row, ...] = (
    ("synjb-hr-1", ALPHA, "1", "synjb-task-1", "1", "1", "synjb-out-1", "good", "2", "7", "10", "61", EMBEDDED_HUMAN_COMMENT),
    ("synjb-hr-2", BRAVO, "1", "synjb-task-1", "1", "1", "synjb-out-2", "excellent", "3", "9", "10", "88", "synthetic, quoted note"),
    ("synjb-hr-3", CHARLIE, "1", "synjb-task-2", "1", "1", "synjb-out-3", "intermediate", "1", "4", "8", "4000", ""),
)
HUMAN_COMPARATIVE_ROWS: tuple[Row, ...] = (
    ("synjb-hc-1", ALPHA, "2", "synjb-task-1", "1", "2", "synjb-out-1", "good", "2", "synjb-out-2", "excellent", "3",
     "synjb-out-2", "B", "75", "synthetic note a1", ""),
    ("synjb-hc-2", CHARLIE, "2", "synjb-task-2", "1", "2", "synjb-out-3", "intermediate", "1", "synjb-out-1", "good", "2",
     "synjb-out-1", "B", "90", "", "synthetic note b2"),
)
HUMAN_ITEM_ROWS: tuple[Row, ...] = (
    ("synjb-hr-1", "synjb-item-1", "1", "1", "4"),
    ("synjb-hr-1", "synjb-item-2", "2", "0.5", "3"),
    ("synjb-hr-2", "synjb-item-1", "1", "1", "4"),
)
OUTPUT_ROWS: tuple[Row, ...] = (
    ("synjb-out-1", "synjb-task-1", "good", "2", "1", "synthetic output text, one"),
    ("synjb-out-2", "synjb-task-1", "excellent", "3", "1", "synthetic output \"two\""),
    ("synjb-out-3", "synjb-task-2", "intermediate", "1", "2", "synthetic output three"),
)
GPT_RUBRIC_ROWS: tuple[Row, ...] = (
    ("synjb-gr-1", ALPHA, "1", "synjb-task-1", "1", "1", "synjb-out-1", "good", "2", "8", "10", "synthetic gpt rubric note 1"),
    ("synjb-gr-2", BRAVO, "1", "synjb-task-1", "1", "1", "synjb-out-2", "excellent", "3", "9", "10", ""),
)
MINI_RUBRIC_ROWS: tuple[Row, ...] = (
    ("synjb-mr-1", CHARLIE, "1", "synjb-task-2", "1", "1", "synjb-out-3", "intermediate", "1", "5", "8", "synthetic mini rubric note 1"),
    ("synjb-mr-2", REFERENCE_ONLY_ID, "1", "synjb-task-2", "1", "1", "synjb-out-3", "intermediate", "1", "3", "8", "synthetic mini rubric note 2"),
)
GPT_COMPARATIVE_ROWS: tuple[Row, ...] = (
    ("synjb-gc-1", ALPHA, "2", "synjb-task-1", "1", "2", "synjb-out-1", "good", "2", "synjb-out-2", "excellent", "3",
     "synjb-out-2", "B", EMBEDDED_MODEL_COMMENT, ""),
)
MINI_COMPARATIVE_ROWS: tuple[Row, ...] = (
    ("synjb-mc-1", CHARLIE, "2", "synjb-task-2", "1", "2", "synjb-out-3", "intermediate", "1", "synjb-out-1", "good", "2",
     "synjb-out-3", "A", "", "synthetic mini note B1"),
)
GPT_ITEM_ROWS: tuple[Row, ...] = (
    ("synjb-gr-1", "synjb-item-1", "1", "1", "4"),
    ("synjb-gr-2", "synjb-item-1", "1", "1", "4"),
)
MINI_ITEM_ROWS: tuple[Row, ...] = (
    ("synjb-mr-1", "synjb-item-3", "1", "0", "0"),
)

FILES: dict[str, str] = {
    ANNOTATORS: crlf_csv(ANNOTATOR_HEADER, ANNOTATOR_ROWS),
    ASSIGNMENTS: crlf_csv(ASSIGNMENT_HEADER, ASSIGNMENT_ROWS),
    HUMAN_RUBRIC: crlf_csv(HUMAN_RUBRIC_HEADER, HUMAN_RUBRIC_ROWS),
    HUMAN_COMPARATIVE: crlf_csv(HUMAN_COMPARATIVE_HEADER, HUMAN_COMPARATIVE_ROWS),
    HUMAN_ITEMS: crlf_csv(ITEM_HEADER, HUMAN_ITEM_ROWS),
    OUTPUTS: crlf_csv(OUTPUT_HEADER, OUTPUT_ROWS),
    GPT_RUBRIC: crlf_csv(AUTOGRADER_RUBRIC_HEADER, GPT_RUBRIC_ROWS),
    GPT_COMPARATIVE: crlf_csv(AUTOGRADER_COMPARATIVE_HEADER, GPT_COMPARATIVE_ROWS),
    GPT_ITEMS: crlf_csv(ITEM_HEADER, GPT_ITEM_ROWS),
    MINI_RUBRIC: crlf_csv(AUTOGRADER_RUBRIC_HEADER, MINI_RUBRIC_ROWS),
    MINI_COMPARATIVE: crlf_csv(AUTOGRADER_COMPARATIVE_HEADER, MINI_COMPARATIVE_ROWS),
    MINI_ITEMS: crlf_csv(ITEM_HEADER, MINI_ITEM_ROWS),
}
