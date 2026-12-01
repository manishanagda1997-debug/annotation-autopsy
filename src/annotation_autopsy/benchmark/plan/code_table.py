"""The expert reason-code table of mapping section D (Req 8.11, 8.12).

Each ``acceptance_...`` code links to guideline rules only through this table. Every link is unofficial: a
``developer-inferred`` row keeps that label, a ``provisional: N.M`` rule cell gives the label ``provisional``, and
``none`` gives ``unmapped``. The labels travel into the candidate file, so no reader takes a link for ground truth.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from annotation_autopsy.benchmark.tools.fieldnames import section_table_cells

_RULE = re.compile(r"\d+\.\d+(?:\([a-d]\))?")


@dataclass(frozen=True)
class CodeLink:
    code: str
    rules: tuple[str, ...]
    status: str  # developer-inferred, provisional or unmapped


def code_table(mapping_text: str) -> dict[str, CodeLink]:
    table: dict[str, CodeLink] = {}
    for row in section_table_cells(mapping_text, "D"):
        if len(row) < 4 or not row[0].startswith("acceptance_"):
            continue
        rule_cell, status_cell = row[2].strip(), row[3].strip()
        rules = tuple(_RULE.findall(rule_cell))
        if rule_cell.startswith("provisional"):
            status = "provisional"
        elif not rules:
            status = "unmapped"
        else:
            status = status_cell
        table[row[0]] = CodeLink(row[0], rules, status)
    return table
