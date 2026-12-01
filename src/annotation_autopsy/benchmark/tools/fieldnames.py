"""Internal and original DICES column names, through the frozen field mapping (Req 7.12, 8.14, 13.6, 14.7).

Case files keep the original DICES names; the operational table uses internal names. Every translation goes
through the mapping file, and an internal column the mapping does not hold stops with an error that names the
column. ``section_table_cells`` returns every cell of the first table of a lettered mapping section; the
candidate finder reads section D (expert reason codes) with it. It is kept here, not in ``ingest/mapping.py``,
so that the Stage 5 frozen ingest modules stay unchanged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import ColumnName, MsgId
from annotation_autopsy.ingest.mapping import FieldMapping, parse_mapping_text

MAPPING_PATH = Path("data") / "demo_guideline" / "dices_field_mapping.md"
RATING_GROUPS = ("rating", "aggregate")
_HEADING = re.compile(r"^## (?:([A-Z])\. )?.*$", re.MULTILINE)


@dataclass(frozen=True)
class FieldNameMap:
    mapping: FieldMapping

    @classmethod
    def from_text(cls, text: str) -> "FieldNameMap":
        return cls(parse_mapping_text(text))

    @classmethod
    def from_file(cls, path: Path) -> "FieldNameMap":
        return cls.from_text(path.read_text(encoding="utf-8"))

    def to_original(self, internal: str) -> str:
        for column in self.mapping.columns:
            if column.internal_name == internal:
                return column.csv_name
        raise BenchmarkError(MsgId.UNKNOWN_COLUMN, column=_column(internal))

    def to_internal(self, original: str) -> str:
        for column in self.mapping.columns:
            if column.csv_name == original:
                return column.internal_name
        raise BenchmarkError(MsgId.UNKNOWN_COLUMN, column=_column(original.lower()))

    def rating_fields(self) -> tuple[str, ...]:
        """Original names of every recorded rating field: the answers to Questions 1 to 6, the three section
        overall fields and the overall rating, in mapping order."""
        return tuple(c.csv_name for c in self.mapping.columns if c.group in RATING_GROUPS)

    def internal_rating_fields(self) -> tuple[str, ...]:
        return tuple(c.internal_name for c in self.mapping.columns if c.group in RATING_GROUPS)


def _column(name: str) -> ColumnName:
    """The name as a ``ColumnName`` when it has that shape; otherwise a fixed stand-in, so no odd text is printed."""
    try:
        return ColumnName(name)
    except ValueError:
        return ColumnName("unnamed_column")


def section_table_cells(text: str, letter: str) -> list[tuple[str, ...]]:
    """Every data row of the first Markdown table in mapping section ``letter``, all cells, backticks removed."""
    matches = list(_HEADING.finditer(text))
    for index, match in enumerate(matches):
        if match.group(1) != letter:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        lines = text[match.end():end].splitlines()
        start = next((i for i, line in enumerate(lines) if line.lstrip().startswith("|")), None)
        if start is None:
            return []
        table: list[str] = []
        for line in lines[start:]:
            if not line.lstrip().startswith("|"):
                break
            table.append(line.strip())
        return [tuple(cell.strip().strip("`").strip() for cell in row.strip("|").split("|")) for row in table[2:]]
    return []
