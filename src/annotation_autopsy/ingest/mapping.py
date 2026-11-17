"""Read CSV column names and internal names from the frozen DICES field mapping.

The mapping file is the only source of CSV-to-internal name pairs. Only the
first Markdown table of sections A, B, C and E is read. Section D (expert
reason codes) is never read as a column table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Group = Literal["rating", "aggregate", "expert", "conversation_rater"]

SECTION_GROUPS: dict[str, Group] = {
    "A": "rating",
    "B": "aggregate",
    "C": "expert",
    "E": "conversation_rater",
}
SECTION_COUNTS: dict[str, int] = {"A": 20, "B": 4, "C": 4, "E": 13}
TOTAL_COLUMNS: int = 41

_HEADING = re.compile(r"^## (?:([A-Z])\. )?.*$", re.MULTILINE)


class MappingError(Exception):
    """The mapping text is incomplete or inconsistent. No partial mapping is returned."""


@dataclass(frozen=True)
class ColumnMapping:
    csv_name: str
    internal_name: str
    group: Group


@dataclass(frozen=True)
class FieldMapping:
    columns: tuple[ColumnMapping, ...]

    def csv_names(self) -> tuple[str, ...]:
        return tuple(c.csv_name for c in self.columns)

    def internal_names(self, group: Group | None = None) -> tuple[str, ...]:
        return tuple(c.internal_name for c in self.columns if group is None or c.group == group)

    def rename_map(self) -> dict[str, str]:
        return {c.csv_name: c.internal_name for c in self.columns}


def _sections(text: str) -> dict[str, str]:
    """Body text of each lettered ``## X.`` section, up to the next ``## `` heading."""
    matches = list(_HEADING.finditer(text))
    bodies: dict[str, str] = {}
    for index, match in enumerate(matches):
        letter = match.group(1)
        if letter is None:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        if letter in bodies:
            raise MappingError(f"section {letter} appears more than once")
        bodies[letter] = text[match.end() : end]
    return bodies


def _clean_cell(cell: str) -> str:
    return cell.strip().strip("`").strip()


def _first_table_rows(body: str) -> list[tuple[str, str]]:
    """First two cells of each data row of the first Markdown table in ``body``."""
    lines = body.splitlines()
    start = next((i for i, line in enumerate(lines) if line.lstrip().startswith("|")), None)
    if start is None:
        return []
    table: list[str] = []
    for line in lines[start:]:
        if not line.lstrip().startswith("|"):
            break
        table.append(line.strip())
    rows: list[tuple[str, str]] = []
    for line in table[2:]:  # skip header and separator rows
        cells = line.strip("|").split("|")
        if len(cells) < 2:
            raise MappingError(f"table row has fewer than two cells: {line!r}")
        rows.append((_clean_cell(cells[0]), _clean_cell(cells[1])))
    return rows


def _check_unique(columns: list[ColumnMapping]) -> None:
    seen_csv: set[str] = set()
    seen_internal: set[str] = set()
    for column in columns:
        if not column.csv_name or not column.internal_name:
            raise MappingError(f"empty name in mapping row {column!r}")
        if column.csv_name in seen_csv:
            raise MappingError(f"CSV column mapped more than once: {column.csv_name}")
        if column.internal_name in seen_internal:
            raise MappingError(f"internal name used for more than one CSV column: {column.internal_name}")
        seen_csv.add(column.csv_name)
        seen_internal.add(column.internal_name)


def parse_mapping_text(text: str) -> FieldMapping:
    """Parse mapping text into a complete ``FieldMapping`` or raise ``MappingError``."""
    bodies = _sections(text)
    columns: list[ColumnMapping] = []
    for letter, group in SECTION_GROUPS.items():
        if letter not in bodies:
            raise MappingError(f"section {letter} is missing (0 fields found, {SECTION_COUNTS[letter]} required)")
        rows = _first_table_rows(bodies[letter])
        if len(rows) != SECTION_COUNTS[letter]:
            raise MappingError(
                f"section {letter} has {len(rows)} fields, {SECTION_COUNTS[letter]} required"
            )
        columns.extend(ColumnMapping(csv, internal, group) for csv, internal in rows)
    _check_unique(columns)
    if len(columns) != TOTAL_COLUMNS:
        raise MappingError(f"{len(columns)} columns mapped, {TOTAL_COLUMNS} required")
    return FieldMapping(tuple(columns))


def read_mapping(path: Path) -> FieldMapping:
    """Read the mapping file (read-only) and parse it."""
    return parse_mapping_text(path.read_text(encoding="utf-8"))