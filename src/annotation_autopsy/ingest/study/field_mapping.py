"""Field_Mapping reader (R5, R7.3, R9.3, R21.1, design C4).

The mapping is a Markdown file: ``# Field_Mapping: <dataset_id>``, one ``## Group: <group_id>``
section per file group with one table, and one ``## Tables`` section that lists the linked
tables. ``read_study_mapping`` raises ``StudyMappingError`` naming every problem found and
returns no partial mapping.

Not checked here because it needs the Dataset_Record: that a mapped timing column has a
``timing`` entry (R7.1). The loader checks it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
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
TITLE_PREFIX = "# Field_Mapping: "
GROUP_PREFIX = "## Group: "
TABLES_HEADING = "## Tables"
PIPE_ESCAPE = "\\u007c"

_SEPARATOR_CELL = re.compile(r"^:?-+:?$")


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
class GroupMapping:
    group_id: str
    columns: tuple[MappedColumn, ...]


@dataclass(frozen=True)
class LinkedTableSpec:
    name: str
    grain: str


@dataclass(frozen=True)
class StudyMapping:
    dataset_id: str
    groups: Mapping[str, GroupMapping]
    linked_tables: Mapping[str, LinkedTableSpec]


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


def parse_study_mapping(text: str) -> StudyMapping:
    """Parse and validate mapping text. Raises StudyMappingError with every problem found."""
    problems: list[str] = []
    if "\r" in text:
        raise StudyMappingError(["mapping file must use LF line endings"])
    lines = text.split("\n")
    dataset_id = ""
    group_rows: dict[str, list[list[str]]] = {}
    table_rows: list[list[str]] | None = None
    section: str | None = None
    seen_table = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith(TITLE_PREFIX) and not dataset_id:
            dataset_id = line[len(TITLE_PREFIX):].strip()
            index += 1
        elif line.startswith("## "):
            seen_table = False
            if line.startswith(GROUP_PREFIX):
                section = line[len(GROUP_PREFIX):].strip()
                if not section:
                    problems.append(f"line {index + 1}: group heading has no group id")
                    section = None
                elif section in group_rows:
                    problems.append(f"group {section!r} appears twice")
                    section = None
            elif line.strip() == TABLES_HEADING and table_rows is None:
                section = TABLES_HEADING
            else:
                problems.append(f"line {index + 1}: unexpected or repeated heading {line.strip()!r}")
                section = None
            index += 1
        elif line.lstrip().startswith("|"):
            if section is None:
                problems.append(f"line {index + 1}: table outside a group or {TABLES_HEADING} section")
                while index < len(lines) and lines[index].lstrip().startswith("|"):
                    index += 1
            elif seen_table:
                problems.append(f"{section}: more than one table in a section")
                while index < len(lines) and lines[index].lstrip().startswith("|"):
                    index += 1
            else:
                seen_table = True
                expected = TABLES_COLUMNS if section == TABLES_HEADING else MAPPING_COLUMNS
                data, index = _read_table(lines, index, expected, section, problems)
                if section == TABLES_HEADING:
                    table_rows = data
                else:
                    group_rows[section] = data
        else:
            index += 1
    if not dataset_id:
        problems.append(f"the file must start with '{TITLE_PREFIX}<dataset_id>'")
    if not group_rows:
        problems.append("the file has no '## Group: <group_id>' section")
    if table_rows is None:
        problems.append(f"the file has no '{TABLES_HEADING}' section")
    tables: dict[str, LinkedTableSpec] = {}
    for row in table_rows or []:
        if not row[0] or not row[1]:
            problems.append(f"{TABLES_HEADING}: a row has an empty table name or grain")
        elif row[0] in tables:
            problems.append(f"{TABLES_HEADING}: table {row[0]!r} listed twice")
        else:
            tables[row[0]] = LinkedTableSpec(row[0], row[1])
    groups: dict[str, GroupMapping] = {}
    for group_id, rows in group_rows.items():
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
        groups[group_id] = GroupMapping(group_id, tuple(columns))
    if problems:
        raise StudyMappingError(problems)
    return StudyMapping(dataset_id, groups, tables)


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
