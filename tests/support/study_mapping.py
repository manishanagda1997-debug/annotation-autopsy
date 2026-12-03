"""Render and parse helpers for the study Field_Mapping file (design "Field_Mapping file format").

``render_mapping`` does not validate, so tests can write broken mappings and check that the
reader refuses them.
"""

from __future__ import annotations

from collections.abc import Iterable

from annotation_autopsy.ingest.study.classes import NONE_DOCUMENTED, derived_text
from annotation_autopsy.ingest.study.field_mapping import (
    GROUP_PREFIX,
    JUDGEMENT_COLUMNS,
    JUDGEMENT_HEADING,
    MAPPING_COLUMNS,
    MODEL_INPUT_COLUMNS,
    MODEL_INPUT_HEADING,
    SHARED_ROWS_COLUMNS,
    SHARED_ROWS_HEADING,
    SHARED_ROWS_KEY,
    SHARED_ROWS_VALUE,
    TABLES_COLUMNS,
    TABLES_HEADING,
    TITLE_PREFIX,
    AllowedCase,
    GroupMapping,
    JudgementList,
    LinkedTableSpec,
    MappedColumn,
    ModelInputDeclaration,
    SharedRows,
    StudyMapping,
    codes_cell,
    parse_study_mapping,
)


def make_column(
    source_column: str,
    *,
    field_class: str = "shared",
    target: str | None = None,
    derived: bool = False,
    internal_name: str | None = None,
    source_location: str = "paper section 3",
    missing_codes: tuple[object, ...] = (),
    missing_code_source: str | None = None,
    marker: str = "",
    note: str = "",
) -> MappedColumn:
    """A column with sensible defaults: research_only targets ``research``, dropped needs a note."""
    if target is None:
        target = {"research_only": "research", "dropped": "dropped"}.get(field_class, f"shared.{source_column.lower().replace(':', '_')}")
    if field_class == "dropped" and not note:
        note = "not needed"
    if missing_code_source is None:
        missing_code_source = "paper table 2" if missing_codes else NONE_DOCUMENTED
    return MappedColumn(
        source_column=source_column,
        internal_name=internal_name or source_column.lower().replace(":", "_"),
        field_class=field_class,
        target=target,
        derived=derived,
        source_location=source_location,
        missing_codes=missing_codes,  # type: ignore[arg-type]
        missing_code_source=missing_code_source,
        marker=marker,
        note=note,
    )


def make_mapping(
    columns: Iterable[MappedColumn],
    *,
    dataset_id: str = "synthetic",
    group_id: str = "main",
    tables: Iterable[LinkedTableSpec] = (),
    judgement_list: JudgementList | None = None,
    shared_rows: SharedRows | None = None,
    model_input_declarations: Iterable[ModelInputDeclaration] = (),
) -> StudyMapping:
    return StudyMapping(
        dataset_id,
        {group_id: GroupMapping(group_id, tuple(columns), judgement_list, shared_rows)},
        {t.name: t for t in tables},
        tuple(model_input_declarations),
    )


def _row(cells: Iterable[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _column_cells(column: MappedColumn) -> list[str]:
    cells = [
        column.source_column,
        column.internal_name,
        column.field_class,
        column.target,
        derived_text(column.derived),
        column.source_location,
        codes_cell(column.missing_codes),
        column.missing_code_source,
        column.marker,
        column.note,
    ]
    for index, cell in enumerate(cells):
        if index != 6 and (any(ch in cell for ch in "|\r\n") or cell != cell.strip()):
            raise ValueError(f"cell {cell!r} cannot be written to a mapping table")
    return cells


def make_judgement_list(
    list_field: str = "annotations",
    task_id_field: str = "item",
    element_id_field: str | None = None,
    *,
    allow_missing: AllowedCase | None = None,
    allow_null: AllowedCase | None = None,
    allow_non_list: AllowedCase | None = None,
) -> JudgementList:
    return JudgementList(list_field, task_id_field, element_id_field, allow_missing, allow_null, allow_non_list)


def judgement_lines(judgement: JudgementList) -> list[str]:
    """The ``### Judgement list`` sub-section: heading, blank line, the key table."""
    def allowed(case: AllowedCase | None) -> list[str]:
        return ["", case.author_source, case.location] if case is not None else ["", "", ""]

    rows = [
        ["list_field", judgement.list_field, "", ""],
        ["task_id_field", judgement.task_id_field, "", ""],
        ["element_id_field", judgement.element_id_field or "", "", ""],
        ["allow_missing", *allowed(judgement.allow_missing)],
        ["allow_null", *allowed(judgement.allow_null)],
        ["allow_non_list", *allowed(judgement.allow_non_list)],
    ]
    for row in rows:
        for cell in row:
            if any(ch in cell for ch in "|\r\n") or cell != cell.strip():
                raise ValueError(f"cell {cell!r} cannot be written to a mapping table")
    return [JUDGEMENT_HEADING, "", _row(JUDGEMENT_COLUMNS), _row("---" for _ in JUDGEMENT_COLUMNS), *[_row(r) for r in rows], ""]


def shared_rows_table(rows: Iterable[Iterable[str]]) -> list[str]:
    """A ``### Shared rows`` sub-section holding exactly the given rows, unvalidated (for refusal tests)."""
    return [SHARED_ROWS_HEADING, "", _row(SHARED_ROWS_COLUMNS), _row("---" for _ in SHARED_ROWS_COLUMNS),
            *[_row(r) for r in rows], ""]


def shared_rows_lines(shared_rows: SharedRows) -> list[str]:
    """The ``### Shared rows`` sub-section of an enabled opt-in: heading, blank line, the one-row key table."""
    row = [SHARED_ROWS_KEY, SHARED_ROWS_VALUE, shared_rows.author_source, shared_rows.location]
    for cell in row:
        if any(ch in cell for ch in "|\r\n") or cell != cell.strip():
            raise ValueError(f"cell {cell!r} cannot be written to a mapping table")
    return shared_rows_table([row])


def render_mapping(mapping: StudyMapping) -> str:
    lines = [f"{TITLE_PREFIX}{mapping.dataset_id}", ""]
    for group in mapping.groups.values():
        lines += [f"{GROUP_PREFIX}{group.group_id}", "", _row(MAPPING_COLUMNS), _row("---" for _ in MAPPING_COLUMNS)]
        lines += [_row(_column_cells(c)) for c in group.columns]
        lines.append("")
        if group.judgement_list is not None:
            lines += judgement_lines(group.judgement_list)
        if group.shared_rows is not None:  # written only when the opt-in is set, so other mappings render as before
            lines += shared_rows_lines(group.shared_rows)
    if mapping.model_input_declarations:
        lines += [MODEL_INPUT_HEADING, "", _row(MODEL_INPUT_COLUMNS), _row("---" for _ in MODEL_INPUT_COLUMNS)]
        for declaration in mapping.model_input_declarations:
            cells = [
                declaration.field,
                declaration.source_member,
                declaration.json_path,
                declaration.alignment_path or "",
                declaration.expected_type,
                "true" if declaration.required else "false",
                declaration.missing_handling,
            ]
            for cell in cells:
                if any(ch in cell for ch in "|\r\n") or cell != cell.strip():
                    raise ValueError(f"cell {cell!r} cannot be written to a mapping table")
            lines.append(_row(cells))
        lines.append("")
    lines += [TABLES_HEADING, "", _row(TABLES_COLUMNS), _row("---" for _ in TABLES_COLUMNS)]
    lines += [_row([t.name, t.grain]) for t in mapping.linked_tables.values()]
    return "\n".join(lines) + "\n"


def parse_mapping(text: str) -> StudyMapping:
    return parse_study_mapping(text)
