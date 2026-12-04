"""Field_Mapping reader (R5, R7.3, R9.3, R21.1, design C4).

The mapping is a Markdown file: ``# Field_Mapping: <dataset_id>``, one ``## Group: <group_id>``
section per file group with one table, an optional ``## Model Input`` section for declared inputs
from permitted archive members, and one ``## Tables`` section that lists the linked tables.
``read_study_mapping`` raises ``StudyMappingError`` naming every problem found and returns no
partial mapping.

Not checked here because it needs the Dataset_Record: that a mapped timing column has a
``timing`` entry (R7.1). The loader checks it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from annotation_autopsy.ingest.header import HeaderProblems, compare_header
from annotation_autopsy.ingest.study.classes import (
    CLASS_TARGET_KINDS,
    FIELD_CLASSES,
    MARKER_CONTENT_TIME,
    MARKER_EVENT_PREFIX,
    NONE_DOCUMENTED,
    REASON_TARGET,
    derived_target_forbidden,
    marker_problem,
    parse_derived,
    target_kind,
    target_table,
)

MAPPING_COLUMNS: tuple[str, ...] = (
    "source_column",
    "internal_name",
    "field_class",
    "target",
    "derived",
    "source_location",
    "missing_codes",
    "missing_code_source",
    "marker",
    "note",
)
TABLES_COLUMNS: tuple[str, ...] = ("table", "grain")
MODEL_INPUT_HEADING = "## Model Input"
MODEL_INPUT_COLUMNS: tuple[str, ...] = (
    "field",
    "source_member",
    "json_path",
    "alignment_path",
    "expected_type",
    "required",
    "missing_handling",
)
MODEL_INPUT_MEMBERS: frozenset[str] = frozenset({"trajectory.json", "ui_elements.json"})
MODEL_INPUT_MISSING_HANDLING_BY_TYPE: Mapping[str, str] = {
    "non_empty_string": "missing_key_is_shortfall",
    "ordered_action_objects": "missing_step_or_action_is_shortfall_preserve_source_indices_drop_null_action_properties",
    "ordered_non_empty_strings": "missing_step_or_reasoning_is_shortfall_preserve_source_indices",
    "ordered_screen_lists_or_null": "missing_key_is_shortfall_present_json_null_and_per_screen_null_are_preserved",
}
TITLE_PREFIX = "# Field_Mapping: "
GROUP_PREFIX = "## Group: "
TABLES_HEADING = "## Tables"
PIPE_ESCAPE = "\\u007c"
JUDGEMENT_HEADING = "### Judgement list"
JUDGEMENT_COLUMNS: tuple[str, ...] = ("key", "value", "author_source", "location")
JUDGEMENT_VALUE_KEYS: tuple[str, ...] = ("list_field", "task_id_field", "element_id_field")
JUDGEMENT_ALLOW_KEYS: tuple[str, ...] = ("allow_missing", "allow_null", "allow_non_list")
JUDGEMENT_KEYS: tuple[str, ...] = (*JUDGEMENT_VALUE_KEYS, *JUDGEMENT_ALLOW_KEYS)
# Optional row of the Judgement list sub-section. Absent, the task ID comes from task_id_field as before. With the
# value "record_position", the source has no task ID: the task ID is the Derived_Task_ID
# ``<canonical_path>#<1-based record number>``, task_id_field stays empty and no column targets shared.task_id.
TASK_ID_BASIS_KEY = "task_id_basis"
TASK_ID_BASIS_SOURCE = "source"
TASK_ID_BASIS_RECORD_POSITION = "record_position"
TASK_ID_BASES: tuple[str, ...] = (TASK_ID_BASIS_SOURCE, TASK_ID_BASIS_RECORD_POSITION)
JUDGEMENT_OPTIONAL_KEYS: tuple[str, ...] = (TASK_ID_BASIS_KEY,)
# Optional opt-in of a group: one Shared_Table row per source record although the group maps no shared field
# besides the worker ID and the task ID (design C4, C5). Off unless the sub-section is present.
SHARED_ROWS_HEADING = "### Shared rows"
SHARED_ROWS_COLUMNS: tuple[str, ...] = JUDGEMENT_COLUMNS
SHARED_ROWS_KEY = "key_only_shared_rows"
SHARED_ROWS_VALUE = "true"
# Optional record rules of a group (``### Records``): a headerless file layout with declared column positions, and the
# shared keys every record must carry (R8.4). Off unless the sub-section is present; no header is ever detected.
RECORDS_HEADING = "### Records"
# Optional task ID rule of a flat JSON group (``### Task ID``). The source has no task ID field; the task ID is the
# Content_Task_ID: the text of the first named value, ``#``, and the SHA-256 of the named values (design C4, C5).
TASK_ID_HEADING = "### Task ID"
TASK_ID_COLUMNS: tuple[str, ...] = ("key", "value", "author_source", "location")
TASK_ID_KEYS: tuple[str, ...] = ("basis", "fields")
TASK_ID_BASIS_CONTENT_HASH = "content_hash"
_FIELD_PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\[(0|[1-9][0-9]*)\])?(\.[A-Za-z_][A-Za-z0-9_]*(\[(0|[1-9][0-9]*)\])?)*")
_MODEL_INPUT_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MODEL_INPUT_JSON_PATH = re.compile(r"^\$(?:\.[A-Za-z_][A-Za-z0-9_]*|\[\*\])+$")
_MODEL_INPUT_TOKEN = re.compile(r"^[a-z][a-z0-9_]*$")
RECORDS_COLUMNS: tuple[str, ...] = JUDGEMENT_COLUMNS
RECORDS_HEADER_KEY = "header_row"
RECORDS_HEADER_ABSENT = "absent"
RECORDS_LINKS_KEY = "required_links"
RECORDS_POSITION_PREFIX = "position."
REQUIRED_LINK_NAMES: tuple[str, ...] = ("task_id", "worker_id")
_POSITION_KEY = re.compile(r"^position\.([1-9][0-9]*)$")
ORIGINAL_RECORD_ID_TARGET = "shared.original_record_id"
TASK_ID_TARGET = "shared.task_id"
WORKER_ID_TARGET = "shared.worker_id"
# The group id of model evaluation files; ``loader.py`` imports it from here.
MODEL_EVALUATION_GROUP_ID = "model_evaluation"
MODEL_TARGET_KINDS: tuple[str, ...] = ("model_eval", "model_expl")

_SEPARATOR_CELL = re.compile(r"^:?-+:?$")
_ELEMENT_COLUMN = re.compile(r"^(?P<list>.+?)\[\]\.(?P<field>.+)$")


class StudyMappingError(Exception):
    """The mapping file broke a rule. ``problems`` holds every problem found."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class SourceNull:
    """Documented code form for formats with real nulls (JSON null, Parquet null)."""


SOURCE_NULL = SourceNull()
MissingCode = str | SourceNull


@dataclass(frozen=True)
class MappedColumn:
    source_column: str
    internal_name: str
    field_class: str
    target: str
    derived: bool
    source_location: str
    missing_codes: tuple[MissingCode, ...]
    missing_code_source: str
    marker: str
    note: str


@dataclass(frozen=True)
class AllowedCase:
    """An explicitly allowed source shape, with the Author_Source and location that justify it."""

    author_source: str
    location: str


@dataclass(frozen=True)
class JudgementList:
    """Optional declaration of one list-valued source field whose elements are judgements (R5.17, D26)."""

    list_field: str  # top-level source field that holds the list, for example "annotations"
    task_id_field: str  # top-level source field of the parent task ID
    element_id_field: str | None  # element field with the source's own annotation ID, or None (Derived_Annotation_ID)
    allow_missing: AllowedCase | None = None  # absent list field counts as zero judgements
    allow_null: AllowedCase | None = None  # same for a JSON null
    allow_non_list: AllowedCase | None = None  # same for a value that is not a list
    task_id_basis: str = TASK_ID_BASIS_SOURCE  # "source" (task_id_field) or "record_position" (Derived_Task_ID)


@dataclass(frozen=True)
class SharedRows:
    """Opt-in of a group (``### Shared rows``): write one Shared_Table row per source record with only the keys.

    Without it, a group whose only shared targets are ``shared.worker_id`` and ``shared.task_id`` writes no
    Shared_Table row. The opt-in names the source that says each source record is one individual judgement.
    """

    author_source: str
    location: str


@dataclass(frozen=True)
class RecordRules:
    """Record rules of a group (``### Records``).

    ``positions`` names the source column at each position of a file without a header, in file order; it is empty
    when the files have a header. ``required_links`` holds the names of REQUIRED_LINK_NAMES that every record must
    carry, in that order. ``header_source`` and ``links_source`` hold the Author_Source and location of the two
    declarations, or None when the declaration is absent.
    """

    positions: tuple[str, ...] = ()
    required_links: tuple[str, ...] = ()
    header_source: AllowedCase | None = None
    links_source: AllowedCase | None = None

    @property
    def header_absent(self) -> bool:
        return bool(self.positions)


@dataclass(frozen=True)
class GroupMapping:
    group_id: str
    columns: tuple[MappedColumn, ...]
    judgement_list: JudgementList | None = None
    shared_rows: SharedRows | None = None
    records: RecordRules | None = None
    task_id_rule: TaskIdRule | None = None


@dataclass(frozen=True)
class TaskIdRule:
    """Content_Task_ID rule of a flat JSON group: ``<first value>#<SHA-256 of the named values>``.

    ``fields`` are paths into a source record: a mapped top-level source column, then object keys after ``.`` and
    zero-based list positions in ``[]``, for example ``summaries[0].text``. Every named value must be a JSON string.
    """

    basis: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class LinkedTableSpec:
    name: str
    grain: str


@dataclass(frozen=True)
class ModelInputDeclaration:
    """One declared Model_Input field read from an allowed archive member."""

    field: str
    source_member: str
    json_path: str
    alignment_path: str | None
    expected_type: str
    required: bool
    missing_handling: str


@dataclass(frozen=True)
class StudyMapping:
    dataset_id: str
    groups: Mapping[str, GroupMapping]
    linked_tables: Mapping[str, LinkedTableSpec]
    model_input_declarations: tuple[ModelInputDeclaration, ...] = ()


# ---------------------------------------------------------------- cells

def _split_row(line: str) -> list[str]:
    inner = line.strip()
    if not (inner.startswith("|") and inner.endswith("|") and len(inner) >= 2):
        raise ValueError("table row must start and end with '|'")
    return [cell.strip() for cell in inner[1:-1].split("|")]


def _parse_codes(cell: str) -> tuple[MissingCode, ...]:
    value = json.loads(cell)
    if not isinstance(value, list):
        raise ValueError("missing_codes must be a JSON array")
    codes: list[MissingCode] = []
    for item in value:
        if item is None:
            codes.append(SOURCE_NULL)
        elif isinstance(item, str):
            codes.append(item)
        else:
            raise ValueError("missing_codes may hold only strings and null")
    return tuple(codes)


def codes_cell(codes: Sequence[MissingCode]) -> str:
    """JSON array text for the ``missing_codes`` cell; ``null`` stands for SourceNull; pipes are escaped."""
    items = [None if isinstance(c, SourceNull) else c for c in codes]
    return json.dumps(items, ensure_ascii=True).replace("|", PIPE_ESCAPE)


def _column_from_cells(cells: Sequence[str]) -> MappedColumn:
    source, internal, klass, target, derived, location, codes, code_source, marker, note = cells
    return MappedColumn(
        source_column=source,
        internal_name=internal,
        field_class=klass,
        target=target,
        derived=parse_derived(derived),
        source_location=location,
        missing_codes=_parse_codes(codes),
        missing_code_source=code_source,
        marker=marker,
        note=note,
    )


# ---------------------------------------------------------------- parsing

def _read_table(lines: list[str], start: int, expected: Sequence[str], where: str, problems: list[str]) -> tuple[list[list[str]], int]:
    """Read the table that starts at ``lines[start]``; return its data rows and the next index."""
    rows: list[list[str]] = []
    index = start
    while index < len(lines) and lines[index].lstrip().startswith("|"):
        try:
            rows.append(_split_row(lines[index]))
        except ValueError as error:
            problems.append(f"{where}: line {index + 1}: {error}")
        index += 1
    if len(rows) < 2:
        problems.append(f"{where}: table needs a header row and a separator row")
        return [], index
    if tuple(rows[0]) != tuple(expected):
        problems.append(f"{where}: table header must be exactly {', '.join(expected)}")
        return [], index
    if len(rows[1]) != len(expected) or not all(_SEPARATOR_CELL.match(c) for c in rows[1]):
        problems.append(f"{where}: second table row must be the separator row")
        return [], index
    data = rows[2:]
    for offset, row in enumerate(data):
        if len(row) != len(expected):
            problems.append(f"{where}: data row {offset + 1} has {len(row)} cells, expected {len(expected)}")
            return [], index
    return data, index


def _table_header(line: str) -> tuple[str, ...]:
    """The cells of a table's first row, or an empty tuple when the row is malformed."""
    try:
        return tuple(_split_row(line))
    except ValueError:
        return ()


def _check_column(column: MappedColumn, where: str, tables: Mapping[str, LinkedTableSpec]) -> list[str]:
    name = f"{where}: column {column.source_column!r}"
    problems: list[str] = []
    if not column.source_column:
        problems.append(f"{where}: a column has an empty source_column")
    if not column.internal_name:
        problems.append(f"{name} has no internal_name")
    if column.field_class not in FIELD_CLASSES:
        problems.append(f"{name} has field_class {column.field_class!r}; allowed: {', '.join(FIELD_CLASSES)}")
    kind = target_kind(column.target)
    if kind is None:
        problems.append(f"{name} has a malformed target {column.target!r}")
    elif column.field_class in CLASS_TARGET_KINDS and kind not in CLASS_TARGET_KINDS[column.field_class]:
        problems.append(f"{name} has class {column.field_class} but target {column.target!r}")
    if column.derived:
        if column.field_class == "shared":
            problems.append(f"{name} is derived and cannot have class shared")
        if derived_target_forbidden(column.target):
            problems.append(f"{name} is derived and cannot target {column.target!r}")
    if column.field_class == "dropped" and not column.note.strip():
        problems.append(f"{name} is dropped and needs a reason in note")
    if column.target == REASON_TARGET and not column.note.strip():
        problems.append(f"{name} targets {REASON_TARGET} and needs a note citing the source that says it is human-written")
    if kind == "model_input":
        problems.extend(_model_input_problems(column, name))
    problem = marker_problem(column.marker)
    if problem:
        problems.append(f"{name}: {problem}")
    if column.marker and (column.marker == MARKER_CONTENT_TIME or column.marker.startswith(MARKER_EVENT_PREFIX)) and kind != "linked":
        problems.append(f"{name} has marker {column.marker!r} and can only target linked.<table>")
    table = target_table(column.target)
    if table is not None and table not in tables:
        problems.append(f"{name} targets linked table {table!r} that is not listed under {TABLES_HEADING}")
    if not column.missing_code_source.strip():
        problems.append(f"{name} has no missing_code_source (an Author_Source and location, or '{NONE_DOCUMENTED}')")
    elif column.missing_code_source == NONE_DOCUMENTED and column.missing_codes:
        problems.append(f"{name} says '{NONE_DOCUMENTED}' but lists missing codes")
    return problems


def model_input_key(source_column: str, field: str) -> str | None:
    """The object key of a nested ``model_input.<source_column>.<key>`` field, or None for an ordinary field.

    ``field`` is the target text after ``model_input.``. An ordinary field has no dot, and its name
    may differ from the source column. A field with a dot is the nested form: it SHALL start with the
    mapping's own ``source_column`` and a dot, and the rest SHALL be exactly one object key, so a deeper
    path is refused. Raises ``ValueError`` with a message that holds no source value.
    """
    if "." not in field:
        return None
    prefix = source_column + "."
    if not field.startswith(prefix):
        raise ValueError(
            f"nested Model_Input field {field!r} must be written <source_column>.<key> with this column's own source column"
        )
    key = field[len(prefix):]
    if key == "" or "." in key:
        raise ValueError(f"nested Model_Input field {field!r} must name exactly one object key; deeper paths are refused")
    return key


def _model_input_problems(column: MappedColumn, name: str) -> list[str]:
    """Rules for a ``model_input.*`` target of one column (design C4, D29)."""
    problems: list[str] = []
    if column.field_class != "linked":
        problems.append(f"{name} targets {column.target!r} and needs class linked, not {column.field_class}")
    if column.marker:
        problems.append(f"{name} targets {column.target!r} and cannot have a marker")
    try:
        model_input_key(column.source_column, column.target.partition(".")[2])
    except ValueError as error:
        problems.append(f"{name}: {error}")
    return problems


def _duplicate_model_input_fields(
    groups: Mapping[str, GroupMapping], declarations: Sequence[ModelInputDeclaration] = ()
) -> list[str]:
    """Refuse duplicate column fields and collisions with archive-member declarations."""
    problems: list[str] = []
    column_fields: set[str] = set()
    for group in groups.values():
        seen: dict[str, str] = {}
        for column in group.columns:
            if target_kind(column.target) != "model_input" or column.derived:
                continue
            field = column.target.partition(".")[2]
            if field in seen:
                problems.append(
                    f"Group {group.group_id}: Model_Input field {field!r} is declared twice, "
                    f"by columns {seen[field]!r} and {column.source_column!r}"
                )
            else:
                seen[field] = column.source_column
                column_fields.add(field)
    for declaration in declarations:
        if declaration.field in column_fields:
            problems.append(
                f"{MODEL_INPUT_HEADING}: field {declaration.field!r} is also declared by a mapped column"
            )
    return problems


def element_parts(source_column: str) -> tuple[str, str] | None:
    """``(list_field, element_field)`` of an element column ``<list_field>[].<element_field>``, else None."""
    match = _ELEMENT_COLUMN.match(source_column)
    return (match["list"], match["field"]) if match else None


def _allowed_case(where: str, key: str, source: str, location: str, problems: list[str]) -> AllowedCase | None:
    if not source and not location:
        return None
    if not source or not location:
        problems.append(f"{where}: {key} is filled but incomplete (an author_source and a location are both needed)")
        return None
    return AllowedCase(source, location)


def _judgement_from_rows(where: str, rows: Sequence[Sequence[str]], problems: list[str]) -> JudgementList | None:
    """Build a JudgementList from the sub-section rows; None (with problems added) when a row is wrong."""
    start = len(problems)
    by_key: dict[str, Sequence[str]] = {}
    for row in rows:
        if row[0] not in JUDGEMENT_KEYS and row[0] not in JUDGEMENT_OPTIONAL_KEYS:
            problems.append(f"{where}: Judgement list has an unknown key {row[0]!r}")
        elif row[0] in by_key:
            problems.append(f"{where}: Judgement list key {row[0]!r} appears twice")
        else:
            by_key[row[0]] = row
    for key in JUDGEMENT_KEYS:
        if key not in by_key:
            problems.append(f"{where}: Judgement list has no row for key {key!r}")
    if len(problems) > start:
        return None
    for key in (*JUDGEMENT_VALUE_KEYS, *(k for k in JUDGEMENT_OPTIONAL_KEYS if k in by_key)):
        if by_key[key][2] or by_key[key][3]:
            problems.append(f"{where}: Judgement list key {key!r} takes a value only; author_source and location must be empty")
    basis = by_key[TASK_ID_BASIS_KEY][1] if TASK_ID_BASIS_KEY in by_key else TASK_ID_BASIS_SOURCE
    if basis not in TASK_ID_BASES:
        problems.append(f"{where}: Judgement list key {TASK_ID_BASIS_KEY!r} must be one of {list(TASK_ID_BASES)}")
    for key in JUDGEMENT_ALLOW_KEYS:
        if by_key[key][1]:
            problems.append(f"{where}: Judgement list key {key!r} takes an author_source and a location only; value must be empty")
    allowed = {k: _allowed_case(where, k, by_key[k][2], by_key[k][3], problems) for k in JUDGEMENT_ALLOW_KEYS}
    if len(problems) > start:
        return None
    return JudgementList(
        list_field=by_key["list_field"][1],
        task_id_field=by_key["task_id_field"][1],
        element_id_field=by_key["element_id_field"][1] or None,
        allow_missing=allowed["allow_missing"],
        allow_null=allowed["allow_null"],
        allow_non_list=allowed["allow_non_list"],
        task_id_basis=basis,
    )


def _find_column(columns: Sequence[MappedColumn], source_column: str) -> MappedColumn | None:
    return next((c for c in columns if c.source_column == source_column), None)


def _declaration_problems(group_id: str, columns: Sequence[MappedColumn], judgement: JudgementList) -> list[str]:
    """Rules of design C4 for a group that declares a Judgement_List. Names the group and fields only."""
    where = f"Group {group_id}"
    problems: list[str] = []
    list_field = judgement.list_field
    if not list_field:
        problems.append(f"{where}: Judgement list has an empty list_field")
    elif _find_column(columns, list_field) is not None:
        problems.append(f"{where}: list field {list_field!r} is also mapped as an ordinary column")
    if judgement.task_id_basis == TASK_ID_BASIS_RECORD_POSITION:
        if judgement.task_id_field:
            problems.append(f"{where}: task_id_field must be empty when {TASK_ID_BASIS_KEY} is {TASK_ID_BASIS_RECORD_POSITION!r}")
        for column in columns:
            if column.target == TASK_ID_TARGET:
                problems.append(
                    f"{where}: column {column.source_column!r} cannot target {TASK_ID_TARGET} when "
                    f"{TASK_ID_BASIS_KEY} is {TASK_ID_BASIS_RECORD_POSITION!r}"
                )
    else:
        task_column = _find_column(columns, judgement.task_id_field) if judgement.task_id_field else None
        if task_column is None or element_parts(task_column.source_column) is not None or task_column.target != TASK_ID_TARGET:
            problems.append(f"{where}: task_id_field {judgement.task_id_field!r} is not a mapped parent column with target {TASK_ID_TARGET}")
    id_column: MappedColumn | None = None
    if judgement.element_id_field is not None:
        id_column = _find_column(columns, f"{list_field}[].{judgement.element_id_field}")
        if id_column is None or id_column.target != ORIGINAL_RECORD_ID_TARGET:
            problems.append(
                f"{where}: element_id_field {judgement.element_id_field!r} is not a mapped element column "
                f"with target {ORIGINAL_RECORD_ID_TARGET}"
            )
    for column in columns:
        if column.target == ORIGINAL_RECORD_ID_TARGET and column is not id_column:
            problems.append(
                f"{where}: column {column.source_column!r} cannot target {ORIGINAL_RECORD_ID_TARGET}; "
                "only the element_id_field column may"
            )
    elements = [c for c in columns if (parts := element_parts(c.source_column)) is not None and parts[0] == list_field]
    has_worker = any(c.target == WORKER_ID_TARGET for c in elements)
    if not has_worker:
        for column in elements:
            if column.field_class == "research_only":
                problems.append(f"{where}: element column {column.source_column!r} is research_only but no element column has target {WORKER_ID_TARGET}")
    is_model = group_id == MODEL_EVALUATION_GROUP_ID or any(
        target_kind(c.target) in MODEL_TARGET_KINDS for c in columns
    )
    if is_model:
        problems.append(f"{where}: a model-evaluation group cannot declare a Judgement list")
    return problems


def _element_problems(group_id: str, columns: Sequence[MappedColumn], judgement: JudgementList | None) -> list[str]:
    """In a group that declares a Judgement_List, an element column needs that list field (R5.17)."""
    problems: list[str] = []
    for column in columns:
        parts = element_parts(column.source_column)
        if parts is not None and (judgement is None or parts[0] != judgement.list_field):
            problems.append(f"Group {group_id}: element column {column.source_column!r} names a list field that is not declared")
    return problems


def _shared_rows_from_rows(where: str, rows: Sequence[Sequence[str]], problems: list[str]) -> SharedRows | None:
    """Build a SharedRows from the ``### Shared rows`` table rows; None (with problems added) when a row is wrong."""
    start = len(problems)
    if len(rows) != 1:
        problems.append(f"{where}: Shared rows has {len(rows)} rows; it needs exactly one row with the key {SHARED_ROWS_KEY!r}")
        return None
    key, value, author_source, location = rows[0]
    if key != SHARED_ROWS_KEY:
        problems.append(f"{where}: Shared rows has an unknown key {key!r}; the only key is {SHARED_ROWS_KEY!r}")
    if value != SHARED_ROWS_VALUE:
        problems.append(
            f"{where}: Shared rows value must be exactly {SHARED_ROWS_VALUE!r}; leave the sub-section out to keep the default"
        )
    if not author_source.strip() or not location.strip():
        problems.append(f"{where}: Shared rows needs both an author_source and a location")
    if len(problems) > start:
        return None
    return SharedRows(author_source, location)


def shared_rows_problems(
    group_id: str,
    columns: Sequence[MappedColumn],
    judgement: JudgementList | None,
    shared_rows: SharedRows,
) -> list[str]:
    """Rules of the ``### Shared rows`` opt-in for one group. Names the group and the fields only.

    The parser and the loader both call this, so a mapping built in code is refused in the same way. An empty
    list means the opt-in is supported for this group.
    """
    where = f"Group {group_id}"
    problems: list[str] = []
    if not shared_rows.author_source.strip() or not shared_rows.location.strip():
        problems.append(f"{where}: Shared rows needs both an author_source and a location")
    for name, target in (("worker ID", WORKER_ID_TARGET), ("task ID", TASK_ID_TARGET)):
        mapped = [c for c in columns if c.target == target]
        if not mapped:
            problems.append(f"{where}: Shared rows needs a column with target {target} (the {name}); the group has none")
        elif len(mapped) > 1:
            problems.append(f"{where}: Shared rows needs exactly one column with target {target}; the group has {len(mapped)}")
        else:
            (column,) = mapped
            if column.field_class != "shared" or column.derived:
                problems.append(f"{where}: column {column.source_column!r} with target {target} must be class shared and not derived")
    if group_id == MODEL_EVALUATION_GROUP_ID or any(target_kind(c.target) in MODEL_TARGET_KINDS for c in columns):
        problems.append(f"{where}: Shared rows is refused for a model-evaluation group")
    if judgement is not None:
        problems.append(f"{where}: Shared rows cannot be combined with a Judgement list")
    others = [
        c for c in columns
        if target_kind(c.target) == "shared" and c.target not in (WORKER_ID_TARGET, TASK_ID_TARGET)
    ]
    if others:
        problems.append(
            f"{where}: Shared rows has no effect because the group already maps {', '.join(sorted(c.target for c in others))}; "
            "remove the Shared rows sub-section"
        )
    return problems


def _records_by_key(where: str, rows: Sequence[Sequence[str]], problems: list[str]) -> dict[str, Sequence[str]]:
    """The ``### Records`` rows by key; unknown and repeated keys are problems."""
    by_key: dict[str, Sequence[str]] = {}
    if not rows:
        problems.append(f"{where}: Records has no row")
    for row in rows:
        key = row[0]
        if key not in (RECORDS_HEADER_KEY, RECORDS_LINKS_KEY) and _POSITION_KEY.match(key) is None:
            problems.append(f"{where}: Records has an unknown key {key!r}")
        elif key in by_key:
            problems.append(f"{where}: Records key {key!r} appears twice")
        else:
            by_key[key] = row
    return by_key


def _records_source(where: str, row: Sequence[str] | None, problems: list[str]) -> AllowedCase | None:
    """The Author_Source and location of a declaration row; both are required."""
    if row is None:
        return None
    if not row[2].strip() or not row[3].strip():
        problems.append(f"{where}: Records key {row[0]!r} needs both an author_source and a location")
        return None
    return AllowedCase(row[2], row[3])


def _records_positions(where: str, by_key: Mapping[str, Sequence[str]], problems: list[str]) -> tuple[str, ...]:
    """Source columns in position order. Positions run 1 to N without a gap and take a value only."""
    numbered: dict[int, Sequence[str]] = {}
    for key, row in by_key.items():
        match = _POSITION_KEY.match(key)
        if match is not None:
            numbered[int(match.group(1))] = row
    if sorted(numbered) != list(range(1, len(numbered) + 1)):
        problems.append(f"{where}: Records positions must run from 1 to {len(numbered)} without a gap")
    for number, row in sorted(numbered.items()):
        if not row[1].strip():
            problems.append(f"{where}: Records key 'position.{number}' needs a source column as its value")
        if row[2] or row[3]:
            problems.append(f"{where}: Records key 'position.{number}' takes a value only; author_source and location must be empty")
    return tuple(numbered[n][1] for n in sorted(numbered))


def _records_links(where: str, row: Sequence[str] | None, problems: list[str]) -> tuple[str, ...]:
    """The required links of the ``required_links`` row: a space-separated set of REQUIRED_LINK_NAMES."""
    if row is None:
        return ()
    tokens = row[1].split(" ")
    unknown = [t for t in tokens if t not in REQUIRED_LINK_NAMES]
    if unknown or len(set(tokens)) != len(tokens):
        problems.append(
            f"{where}: Records required_links must be a space-separated set of {', '.join(REQUIRED_LINK_NAMES)}, got {row[1]!r}"
        )
    return tuple(n for n in REQUIRED_LINK_NAMES if n in tokens)


def _records_from_rows(where: str, rows: Sequence[Sequence[str]], problems: list[str]) -> RecordRules | None:
    """Build RecordRules from the ``### Records`` table rows; None (with problems added) when a row is wrong."""
    start = len(problems)
    by_key = _records_by_key(where, rows, problems)
    header = by_key.get(RECORDS_HEADER_KEY)
    if header is not None and header[1] != RECORDS_HEADER_ABSENT:
        problems.append(f"{where}: Records header_row must be exactly {RECORDS_HEADER_ABSENT!r}; a header row is the default")
    rules = RecordRules(
        positions=_records_positions(where, by_key, problems),
        required_links=_records_links(where, by_key.get(RECORDS_LINKS_KEY), problems),
        header_source=_records_source(where, header, problems),
        links_source=_records_source(where, by_key.get(RECORDS_LINKS_KEY), problems),
    )
    if header is not None and not rules.positions:
        problems.append(f"{where}: Records header_row absent needs one position row per column")
    return None if len(problems) > start else rules


def _position_problems(where: str, columns: Sequence[MappedColumn], positions: Sequence[str]) -> list[str]:
    names = [c.source_column for c in columns]
    problems = [f"{where}: Records position names {p!r}, which is not a column of the group" for p in positions if p not in names]
    problems += [f"{where}: column {n!r} has no Records position" for n in names if n not in positions]
    if len(set(positions)) != len(positions):
        problems.append(f"{where}: Records gives one column more than one position")
    problems += [f"{where}: element column {n!r} cannot be read from a headerless file" for n in names if element_parts(n)]
    return problems


def _link_problems(where: str, columns: Sequence[MappedColumn], links: Sequence[str]) -> list[str]:
    problems: list[str] = []
    for link in links:
        target = f"shared.{link}"
        mapped = [c for c in columns if c.target == target]
        if len(mapped) != 1:
            problems.append(f"{where}: required link {link} needs exactly one column with target {target}; the group has {len(mapped)}")
        elif mapped[0].field_class != "shared" or mapped[0].derived:
            problems.append(f"{where}: column {mapped[0].source_column!r} with target {target} must be class shared and not derived")
    return problems


def records_problems(
    group_id: str,
    columns: Sequence[MappedColumn],
    judgement: JudgementList | None,
    rules: RecordRules,
) -> list[str]:
    """Rules of the ``### Records`` sub-section for one group. Names the group and the fields only.

    The parser and the loader both call this, so a mapping built in code is refused in the same way. An empty
    list means the rules are supported for this group.
    """
    where = f"Group {group_id}"
    problems: list[str] = []
    if not rules.positions and not rules.required_links:
        problems.append(f"{where}: Records declares neither a headerless layout nor a required link")
    if bool(rules.positions) != (rules.header_source is not None):
        problems.append(f"{where}: Records positions need header_row absent with an author_source and a location")
    if bool(rules.required_links) != (rules.links_source is not None):
        problems.append(f"{where}: Records required_links needs an author_source and a location")
    if [n for n in REQUIRED_LINK_NAMES if n in rules.required_links] != list(rules.required_links):
        problems.append(f"{where}: Records required_links must be a set of {', '.join(REQUIRED_LINK_NAMES)} in that order")
    if rules.positions:
        problems += _position_problems(where, columns, rules.positions)
    problems += _link_problems(where, columns, rules.required_links)
    if group_id == MODEL_EVALUATION_GROUP_ID or any(target_kind(c.target) in MODEL_TARGET_KINDS for c in columns):
        problems.append(f"{where}: Records is refused for a model-evaluation group")
    if judgement is not None:
        problems.append(f"{where}: Records cannot be combined with a Judgement list")
    return problems


def _task_id_rule_from_rows(where: str, rows: Sequence[Sequence[str]], problems: list[str]) -> TaskIdRule | None:
    """Build a TaskIdRule from the ``### Task ID`` rows; None (with problems added) when a row is wrong."""
    start = len(problems)
    by_key: dict[str, Sequence[str]] = {}
    for row in rows:
        if row[0] not in TASK_ID_KEYS:
            problems.append(f"{where}: Task ID has an unknown key {row[0]!r}")
        elif row[0] in by_key:
            problems.append(f"{where}: Task ID key {row[0]!r} appears twice")
        else:
            by_key[row[0]] = row
    for key in TASK_ID_KEYS:
        if key not in by_key:
            problems.append(f"{where}: Task ID has no row for key {key!r}")
    if len(problems) > start:
        return None
    for key in TASK_ID_KEYS:
        if by_key[key][2] or by_key[key][3]:
            problems.append(f"{where}: Task ID key {key!r} takes a value only; author_source and location must be empty")
    if by_key["basis"][1] != TASK_ID_BASIS_CONTENT_HASH:
        problems.append(f"{where}: Task ID basis must be {TASK_ID_BASIS_CONTENT_HASH!r}")
    fields = tuple(part.strip() for part in by_key["fields"][1].split(";"))
    if not fields or any(not _FIELD_PATH.fullmatch(f) for f in fields):
        problems.append(f"{where}: Task ID fields must be paths such as info.id or summaries[0].text, separated by ';'")
    elif len(set(fields)) != len(fields):
        problems.append(f"{where}: Task ID fields must not repeat")
    if len(problems) > start:
        return None
    return TaskIdRule(TASK_ID_BASIS_CONTENT_HASH, fields)


def field_path_parts(path: str) -> list[str | int]:
    """``summaries[0].text`` -> ``["summaries", 0, "text"]``. The path must match the Task ID field syntax."""
    parts: list[str | int] = []
    for segment in path.split("."):
        name, _, index = segment.partition("[")
        parts.append(name)
        if index:
            parts.append(int(index.rstrip("]")))
    return parts


def task_id_rule_problems(
    group_id: str, columns: Sequence[MappedColumn], judgement: JudgementList | None, rule: TaskIdRule
) -> list[str]:
    """Refusals of a ``### Task ID`` declaration. Names the group and fields only, never a value."""
    where = f"Group {group_id}"
    problems: list[str] = []
    if judgement is not None:
        problems.append(f"{where}: Task ID cannot be combined with a Judgement list")
    sources = {c.source_column for c in columns if element_parts(c.source_column) is None}
    for path in rule.fields:
        parts = field_path_parts(path)
        if len(parts) < 2:
            problems.append(f"{where}: Task ID field {path!r} must name a value inside an object or list column")
        top = parts[0]
        if top not in sources:
            problems.append(f"{where}: Task ID field {path!r} does not start with a mapped source column")
    for column in columns:
        if column.target == TASK_ID_TARGET:
            problems.append(f"{where}: column {column.source_column!r} cannot target {TASK_ID_TARGET} with a Task ID rule")
    if group_id == MODEL_EVALUATION_GROUP_ID or any(target_kind(c.target) in MODEL_TARGET_KINDS for c in columns):
        problems.append(f"{where}: a model-evaluation group cannot declare a Task ID rule")
    return problems


_SUBSECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    JUDGEMENT_HEADING: ("Judgement list", JUDGEMENT_COLUMNS),
    SHARED_ROWS_HEADING: ("Shared rows", SHARED_ROWS_COLUMNS),
    RECORDS_HEADING: ("Records", RECORDS_COLUMNS),
    TASK_ID_HEADING: ("Task ID", TASK_ID_COLUMNS),
}


@dataclass
class _Scan:
    """What the line scan of a mapping file has read so far."""

    lines: list[str]
    problems: list[str] = field(default_factory=list)
    dataset_id: str = ""
    group_rows: dict[str, list[list[str]]] = field(default_factory=dict)
    sub_rows: dict[str, dict[str, list[list[str]]]] = field(default_factory=lambda: {h: {} for h in _SUBSECTIONS})
    sub_read: dict[str, set[str]] = field(default_factory=lambda: {h: set() for h in _SUBSECTIONS})
    table_rows: list[list[str]] | None = None
    model_input_rows: list[list[str]] | None = None
    model_input_seen: bool = False
    section: str | None = None
    seen_table: bool = False
    active: str | None = None


def _skip_table(lines: list[str], index: int) -> int:
    while index < len(lines) and lines[index].lstrip().startswith("|"):
        index += 1
    return index


def _on_subheading(scan: _Scan, index: int) -> int:
    scan.active = None
    heading = scan.lines[index].strip()
    if heading in _SUBSECTIONS:
        if scan.section is None or scan.section == TABLES_HEADING:
            scan.problems.append(f"line {index + 1}: '{heading}' outside a group section")
        elif scan.section in scan.sub_rows[heading]:
            scan.problems.append(f"Group {scan.section}: '{heading}' appears twice")
        else:
            scan.active = heading
            scan.sub_rows[heading][scan.section] = []
    return index + 1


def _on_heading(scan: _Scan, index: int) -> int:
    line = scan.lines[index]
    scan.seen_table = False
    scan.active = None
    if line.startswith(GROUP_PREFIX):
        scan.section = line[len(GROUP_PREFIX):].strip()
        if not scan.section:
            scan.problems.append(f"line {index + 1}: group heading has no group id")
            scan.section = None
        elif scan.section in scan.group_rows:
            scan.problems.append(f"group {scan.section!r} appears twice")
            scan.section = None
    elif line.strip() == TABLES_HEADING and scan.table_rows is None:
        scan.section = TABLES_HEADING
    elif line.strip() == MODEL_INPUT_HEADING:
        if scan.model_input_seen:
            scan.problems.append(f"line {index + 1}: '{MODEL_INPUT_HEADING}' appears twice")
            scan.section = None
        else:
            scan.model_input_seen = True
            scan.section = MODEL_INPUT_HEADING
    else:
        scan.problems.append(f"line {index + 1}: unexpected or repeated heading {line.strip()!r}")
        scan.section = None
    return index + 1


def _on_subsection_table(scan: _Scan, index: int, section: str, heading: str) -> int:
    # The column table may follow the sub-section, so a table with the column-table header is the
    # column table; any other table under the heading belongs to the sub-section.
    label, columns = _SUBSECTIONS[heading]
    if section in scan.sub_read[heading]:
        scan.problems.append(f"{section}: more than one table in the {label} sub-section")
        return _skip_table(scan.lines, index)
    scan.sub_read[heading].add(section)
    data, index = _read_table(scan.lines, index, columns, f"{section} {label}", scan.problems)
    scan.sub_rows[heading][section] = data
    return index


def _on_table(scan: _Scan, index: int) -> int:
    section = scan.section
    if section is None:
        scan.problems.append(f"line {index + 1}: table outside a group or {TABLES_HEADING} section")
        return _skip_table(scan.lines, index)
    if scan.active is not None and _table_header(scan.lines[index]) != MAPPING_COLUMNS:
        return _on_subsection_table(scan, index, section, scan.active)
    if scan.seen_table:
        scan.problems.append(f"{section}: more than one table in a section")
        return _skip_table(scan.lines, index)
    scan.seen_table = True
    expected = (
        TABLES_COLUMNS
        if section == TABLES_HEADING
        else MODEL_INPUT_COLUMNS
        if section == MODEL_INPUT_HEADING
        else MAPPING_COLUMNS
    )
    data, index = _read_table(scan.lines, index, expected, section, scan.problems)
    if section == TABLES_HEADING:
        scan.table_rows = data
    elif section == MODEL_INPUT_HEADING:
        scan.model_input_rows = data
    else:
        scan.group_rows[section] = data
    return index


def _scan_mapping(text: str) -> _Scan:
    scan = _Scan(lines=text.split("\n"))
    index = 0
    while index < len(scan.lines):
        line = scan.lines[index]
        if line.startswith(TITLE_PREFIX) and not scan.dataset_id:
            scan.dataset_id = line[len(TITLE_PREFIX):].strip()
            index += 1
        elif line.startswith("### "):
            index = _on_subheading(scan, index)
        elif line.startswith("## "):
            index = _on_heading(scan, index)
        elif line.lstrip().startswith("|"):
            index = _on_table(scan, index)
        else:
            index += 1
    if not scan.dataset_id:
        scan.problems.append(f"the file must start with '{TITLE_PREFIX}<dataset_id>'")
    if not scan.group_rows:
        scan.problems.append("the file has no '## Group: <group_id>' section")
    if scan.table_rows is None:
        scan.problems.append(f"the file has no '{TABLES_HEADING}' section")
    if scan.model_input_seen and scan.model_input_rows is None:
        scan.problems.append(f"{MODEL_INPUT_HEADING}: the section needs a table")
    return scan


def _linked_tables(table_rows: list[list[str]] | None, problems: list[str]) -> dict[str, LinkedTableSpec]:
    tables: dict[str, LinkedTableSpec] = {}
    for row in table_rows or []:
        if not row[0] or not row[1]:
            problems.append(f"{TABLES_HEADING}: a row has an empty table name or grain")
        elif row[0] in tables:
            problems.append(f"{TABLES_HEADING}: table {row[0]!r} listed twice")
        else:
            tables[row[0]] = LinkedTableSpec(row[0], row[1])
    return tables


def _model_input_declarations(
    rows: Sequence[Sequence[str]] | None, problems: list[str]
) -> tuple[ModelInputDeclaration, ...]:
    """Read and validate the optional archive-member Model_Input declaration table."""
    if rows is None:
        return ()
    if not rows:
        problems.append(f"{MODEL_INPUT_HEADING}: the table needs at least one declaration")
        return ()
    declarations: list[ModelInputDeclaration] = []
    seen: set[str] = set()
    for number, row in enumerate(rows, start=1):
        declaration = _model_input_declaration(row, number, seen, problems)
        if declaration is not None:
            declarations.append(declaration)
    return tuple(declarations)


def _model_input_declaration(
    row: Sequence[str], number: int, seen: set[str], problems: list[str]
) -> ModelInputDeclaration | None:
    field_name, source_member, json_path, alignment_path, expected_type, required_text, missing_handling = row
    valid = True
    if not _MODEL_INPUT_FIELD.fullmatch(field_name):
        problems.append(f"{MODEL_INPUT_HEADING}: row {number} has an invalid field name")
        valid = False
    if field_name in seen:
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} appears twice")
        valid = False
    seen.add(field_name)
    if source_member not in MODEL_INPUT_MEMBERS:
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} uses a member outside the permitted member set")
        valid = False
    if not _MODEL_INPUT_JSON_PATH.fullmatch(json_path):
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} has an invalid JSON path")
        valid = False
    if alignment_path and not _MODEL_INPUT_JSON_PATH.fullmatch(alignment_path):
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} has an invalid alignment path")
        valid = False
    if alignment_path and source_member != "trajectory.json":
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} has an alignment path outside trajectory.json")
        valid = False
    if not _MODEL_INPUT_TOKEN.fullmatch(expected_type):
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} has an invalid expected_type token")
        valid = False
    elif expected_type not in MODEL_INPUT_MISSING_HANDLING_BY_TYPE:
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} has an unsupported expected_type")
        valid = False
    if required_text not in {"true", "false"}:
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} required must be 'true' or 'false'")
        valid = False
    elif required_text != "true":
        problems.append(f"{MODEL_INPUT_HEADING}: archive-member Model_Input fields must be required")
        valid = False
    if not _MODEL_INPUT_TOKEN.fullmatch(missing_handling):
        problems.append(f"{MODEL_INPUT_HEADING}: field {field_name!r} has an invalid missing_handling token")
        valid = False
    elif MODEL_INPUT_MISSING_HANDLING_BY_TYPE.get(expected_type) != missing_handling:
        problems.append(
            f"{MODEL_INPUT_HEADING}: field {field_name!r} has missing_handling that does not match its expected_type"
        )
        valid = False
    if not valid:
        return None
    return ModelInputDeclaration(
        field=field_name,
        source_member=source_member,
        json_path=json_path,
        alignment_path=alignment_path or None,
        expected_type=expected_type,
        required=required_text == "true",
        missing_handling=missing_handling,
    )


def _group_columns(group_id: str, rows: list[list[str]], tables: dict[str, LinkedTableSpec], problems: list[str]) -> list[MappedColumn]:
    columns: list[MappedColumn] = []
    for number, cells in enumerate(rows, start=1):
        try:
            columns.append(_column_from_cells(cells))
        except (ValueError, json.JSONDecodeError) as error:
            problems.append(f"Group {group_id}: row {number} ({cells[0]!r}): {error}")
    seen: set[str] = set()
    for column in columns:
        if column.source_column in seen:
            problems.append(f"Group {group_id}: source column {column.source_column!r} listed twice")
        seen.add(column.source_column)
        problems.extend(_check_column(column, f"Group {group_id}", tables))
    return columns


def _build_group(group_id: str, rows: list[list[str]], scan: _Scan, tables: dict[str, LinkedTableSpec]) -> GroupMapping:
    problems = scan.problems
    columns = _group_columns(group_id, rows, tables, problems)
    # The Judgement list rules run after the column table and the sub-section are both read,
    # so the result does not depend on the order of the two in the file.
    judgement: JudgementList | None = None
    if group_id in scan.sub_rows[JUDGEMENT_HEADING]:
        judgement = _judgement_from_rows(f"Group {group_id}", scan.sub_rows[JUDGEMENT_HEADING][group_id], problems)
        if judgement is not None:
            problems.extend(_declaration_problems(group_id, columns, judgement))
    if judgement is not None:  # a group without a declaration is read as before (R5.17)
        problems.extend(_element_problems(group_id, columns, judgement))
    # The Shared rows opt-in is read the same way: absent means off, and any wrong row is refused, never ignored.
    shared_rows: SharedRows | None = None
    if group_id in scan.sub_rows[SHARED_ROWS_HEADING]:
        shared_rows = _shared_rows_from_rows(f"Group {group_id}", scan.sub_rows[SHARED_ROWS_HEADING][group_id], problems)
        if shared_rows is not None:
            problems.extend(shared_rows_problems(group_id, columns, judgement, shared_rows))
    # The Records sub-section is read the same way: absent means the file has a header and no link is required.
    records: RecordRules | None = None
    if group_id in scan.sub_rows[RECORDS_HEADING]:
        records = _records_from_rows(f"Group {group_id}", scan.sub_rows[RECORDS_HEADING][group_id], problems)
        if records is not None:
            problems.extend(records_problems(group_id, columns, judgement, records))
    # The Task ID sub-section is read the same way: absent means the task ID comes from a column, as before.
    task_id_rule: TaskIdRule | None = None
    if group_id in scan.sub_rows[TASK_ID_HEADING]:
        task_id_rule = _task_id_rule_from_rows(f"Group {group_id}", scan.sub_rows[TASK_ID_HEADING][group_id], problems)
        if task_id_rule is not None:
            problems.extend(task_id_rule_problems(group_id, columns, judgement, task_id_rule))
    return GroupMapping(group_id, tuple(columns), judgement, shared_rows, records, task_id_rule)


def parse_study_mapping(text: str) -> StudyMapping:
    """Parse and validate mapping text. Raises StudyMappingError with every problem found."""
    if "\r" in text:
        raise StudyMappingError(["mapping file must use LF line endings"])
    scan = _scan_mapping(text)
    tables = _linked_tables(scan.table_rows, scan.problems)
    groups = {group_id: _build_group(group_id, rows, scan, tables) for group_id, rows in scan.group_rows.items()}
    declarations = _model_input_declarations(scan.model_input_rows, scan.problems)
    scan.problems.extend(_duplicate_model_input_fields(groups, declarations))
    if scan.problems:
        raise StudyMappingError(scan.problems)
    return StudyMapping(scan.dataset_id, groups, tables, declarations)


def read_study_mapping(path: Path) -> StudyMapping:
    """Read a mapping file (UTF-8, LF). Raises StudyMappingError; no partial mapping is returned."""
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise StudyMappingError([f"{path.name}: cannot read as UTF-8 text: {type(error).__name__}"]) from error
    return parse_study_mapping(text)


# ---------------------------------------------------------------- use

def check_columns(header: Sequence[str], group: GroupMapping) -> HeaderProblems:
    """Compare a data header with a group's source columns (R5.3)."""
    return compare_header(header, [c.source_column for c in group.columns])


def apply_missing_code(cell: str | None, column: MappedColumn) -> str | None:
    """Return None only when ``cell`` equals a documented code exactly (case-sensitive, no trimming).

    ``SourceNull`` matches only a real null cell (``None``). A real null that is not documented
    raises ValueError: the caller must not lose it silently.
    """
    if cell is None:
        if SOURCE_NULL in column.missing_codes:
            return None
        raise ValueError(f"column {column.source_column!r}: a null cell is not a documented missing code")
    for code in column.missing_codes:
        if isinstance(code, str) and cell == code:
            return None
    return cell


_DEMOGRAPHIC_PATTERN = re.compile(
    r"^(annotator|rater|worker|labeler|crowdworker)[_ .-]?"
    r"(gender|sex|race|ethnic\w*|age|education|income|ideology|religion|nationality|experience|occupation"
    r"|job\w*|title|organi[sz]ation\w*|years\w*|practice\w*)",
    re.IGNORECASE,
)


def is_demographic_name(name: str, explicit: frozenset[str]) -> bool:
    """True for an explicit name or a name that starts with an annotator prefix and an attribute word."""
    return name in explicit or _DEMOGRAPHIC_PATTERN.match(name) is not None
