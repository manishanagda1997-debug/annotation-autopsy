"""Model_Input builder (R5.18, R23.19, R25.20, R25.21, R25.24, R25.25, R25.28; design C13, D29).

The builder makes no model call and names no dataset. It copies only the fields the caller passes,
and the caller passes ``model_input_fields(mapping)``: the fields the dataset's own Field_Mapping
declares as ``model_input.*`` targets. Human votes, leak and omission labels, reasons, ``gold``,
``has_human_reason``, ``model_a``, ``model_b``, derived columns, annotator data and the Author_Split
cannot enter, even when a row holds them. Rows keep their order, and the two responses stay in the
authors' A/B order.

``model_input_fields`` lists the field names of the columns whose mapping target is
``model_input.*`` and that are not derived, in the order the mapping declares them. The rows given
to ``build_model_input`` come from the ``model_input`` table of the loader, one per task ID.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.field_mapping import StudyMapping

ModelInputItem = Mapping[str, str]
ModelInput = tuple[ModelInputItem, ...]


class ModelInputError(Exception):
    """A Model_Input could not be built: a field is missing, empty or not text."""


def model_input_fields(mapping: StudyMapping) -> tuple[str, ...]:
    """Ordered union of the field names of the non-derived ``model_input.*`` columns of all groups.

    Mapping order is kept and a name declared in several groups keeps its first position, so the
    ``model_input`` table has one column per field.
    """
    names: dict[str, None] = {}
    for group in mapping.groups.values():
        for column in group.columns:
            if target_kind(column.target) == "model_input" and not column.derived:
                names.setdefault(column.target.partition(".")[2])
    return tuple(names)


def _item(fields: Sequence[str], row: Mapping[str, str | None], number: int) -> ModelInputItem:
    item: dict[str, str] = {}
    for field in fields:
        value = row.get(field)
        if type(value) is not str or value == "":
            raise ModelInputError(f"row {number}: field {field!r} is missing or is not text")
        item[field] = value
    return item


def build_model_input(fields: Sequence[str], rows: Sequence[Mapping[str, str | None]]) -> ModelInput:
    """One item per row, in row order, holding only the declared fields in their declared order."""
    return tuple(_item(fields, row, number) for number, row in enumerate(rows, start=1))
