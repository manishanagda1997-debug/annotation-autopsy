"""Model_Input builder for PrivacyAlign and MobileJudgeBench (R23.19, R25.20, R25.21, R25.24, R25.25).

The builder makes no model call. It copies only the fields listed for the dataset, so human
votes, leak and omission labels, reasons, ``gold``, ``has_human_reason``, ``model_a``,
``model_b``, derived columns, annotator data and the Author_Split cannot enter, even when a
row holds them. Rows keep their order, and the two responses stay in the authors' A/B order.

``model_input_fields`` lists the internal names of the columns whose mapping target is
``model_input.*`` and that are not derived. Those columns, and only those, belong in the rows
given to ``build_model_input``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.field_mapping import StudyMapping

ModelInputItem = Mapping[str, str]
ModelInput = tuple[ModelInputItem, ...]

PRIVACYALIGN_FIELDS: tuple[str, ...] = ("task_info", "response_a", "response_b")
MOBILEJUDGEBENCH_FIELDS: tuple[str, ...] = ("goal", "actions", "reasoning", "accessibility_elements")

MODEL_INPUT_FIELDS: Mapping[str, tuple[str, ...]] = {
    "privacyalign": PRIVACYALIGN_FIELDS,
    "mobilejudgebench": MOBILEJUDGEBENCH_FIELDS,
}


class ModelInputError(Exception):
    """A Model_Input could not be built: unknown dataset, or a field is missing or not text."""


def model_input_fields(mapping: StudyMapping) -> tuple[str, ...]:
    """Internal names of the non-derived columns with a ``model_input.*`` target, in mapping order."""
    names: list[str] = []
    for group in mapping.groups.values():
        for column in group.columns:
            if target_kind(column.target) == "model_input" and not column.derived:
                names.append(column.target.partition(".")[2])
    return tuple(names)


def _fields_for(dataset_id: str) -> tuple[str, ...]:
    try:
        return MODEL_INPUT_FIELDS[dataset_id]
    except KeyError:
        raise ModelInputError(f"no Model_Input is defined for dataset {dataset_id!r}") from None


def _item(fields: Sequence[str], row: Mapping[str, str | None], number: int) -> ModelInputItem:
    item: dict[str, str] = {}
    for field in fields:
        value = row.get(field)
        if type(value) is not str or value == "":
            raise ModelInputError(f"row {number}: field {field!r} is missing or is not text")
        item[field] = value
    return item


def build_model_input(dataset_id: str, rows: Sequence[Mapping[str, str | None]]) -> ModelInput:
    """One item per row, in row order, holding only the dataset's Model_Input fields."""
    fields = _fields_for(dataset_id)
    return tuple(_item(fields, row, number) for number, row in enumerate(rows, start=1))
