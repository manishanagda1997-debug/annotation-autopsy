"""HelpSteer3 checks (design C7, task 17.1; R22.1 to R22.4, R10.1).

The dataset is identified but not collected, so no loader table exists. The one check reads only the
Dataset_Record. It reads no Raw_File, no loader table and no worker ID.

* ``helpsteer3.released_subset_label``: the released judgements of HelpSteer3 are a subset selected by the
  authors by agreement. Each sample first receives judgements from three to five annotators, and only the most
  agreeing ones are released, so they do not represent the full original disagreement. The check passes only
  when ``required_output_labels`` carries the label "released subset selected by the authors" and the
  ``released_subset`` statement exists with an Author_Source and names the same limitation.

The check says nothing about individual annotators. The samples carry no annotator ID, so the released
judgements support no analysis at the level of one annotator. The details hold counts and fixed texts only.
"""
from __future__ import annotations

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, StudyStatus
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.docs import DatasetRecord

NAME_RELEASED_SUBSET = "helpsteer3.released_subset_label"
REQUIREMENTS_RELEASED_SUBSET: tuple[str, ...] = ("22.2", "22.3", "22.4", "10.1")
RELEASED_SUBSET_LABEL = "released subset selected by the authors"
DISAGREEMENT_WORDING = "do not represent the full original disagreement"
MEANING = (
    "The released judgements are a subset selected by the authors by agreement. They do not represent the full "
    "original disagreement, and their number is not the number of annotators."
)


def label_problems(record: DatasetRecord) -> list[str]:
    """Problems with the subset label in ``required_output_labels``."""
    labels = list(record.required_output_labels)
    if not any(RELEASED_SUBSET_LABEL in label for label in labels):
        return [f"required_output_labels lacks the label {RELEASED_SUBSET_LABEL!r}"]
    if not any(DISAGREEMENT_WORDING in label for label in labels):
        return [f"required_output_labels does not say that the released judgements {DISAGREEMENT_WORDING}"]
    return []


def statement_problems(record: DatasetRecord) -> list[str]:
    """Problems with the ``released_subset`` statement of the Dataset_Record."""
    statement = record.released_subset
    if statement is None:
        return ["the Dataset_Record has no released_subset statement"]
    problems: list[str] = []
    if not statement.author_source.strip():
        problems.append("the released_subset statement has no Author_Source")
    if "subset selected by the authors" not in statement.text:
        problems.append("the released_subset statement does not call the judgements a subset selected by the authors")
    if DISAGREEMENT_WORDING not in statement.text:
        problems.append(f"the released_subset statement does not say that the judgements {DISAGREEMENT_WORDING}")
    return problems


def check_released_subset_label(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems = [*label_problems(ctx.record), *statement_problems(ctx.record)]
    status: StudyStatus = "fail" if problems else "pass"
    details: dict[str, JsonValue] = {
        "problems": list(problems),
        "required_output_labels": len(ctx.record.required_output_labels),
        "meaning": MEANING,
    }
    return [
        StudyCheckResult(NAME_RELEASED_SUBSET, REQUIREMENTS_RELEASED_SUBSET, status, 0, len(problems), details, ())
    ]


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """The HelpSteer3 checks, in report order."""
    return (StudyCheckSpec((NAME_RELEASED_SUBSET,), REQUIREMENTS_RELEASED_SUBSET, check_released_subset_label),)
