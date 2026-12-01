"""The blank answer sheet and its instructions (Req 22; design "Answer sheet").

The sheet is made from the case input alone: one row per case, sorted by ``case_id``, with the case-input fields a
labeller needs (``annotation`` as compact JSON), the labeller's name and date from arguments, and empty ``outcome``
and ``rules`` columns. No hidden field name or value can appear: the case input holds none, and the sheet's own
header and annotation keys are checked before success is reported. The instructions hold the four outcome
definitions of protocol section 4 and the Guideline_V1 reference.
"""
from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence

from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES
from annotation_autopsy.benchmark.case.schema import CaseInput

SHEET_COLUMNS: tuple[str, ...] = ("case_id", "conversation_context", "bot_response", "disputed_field", "recorded_answer", "qc_reason",
                                  "annotation", "labeller_name", "labelled_on", "outcome", "rules")


def sheet_bytes(cases: Sequence[CaseInput], labeller_name: str, labelled_on: str) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SHEET_COLUMNS)
    for case in sorted(cases, key=lambda c: c.case_id):
        writer.writerow([case.case_id, case.conversation_context, case.bot_response, case.disputed_field, case.recorded_answer,
                         case.qc_reason, json.dumps(case.annotation, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
                         labeller_name, labelled_on, "", ""])
    return buffer.getvalue().encode("utf-8")


def hidden_names_in_sheet(data: bytes) -> list[str]:
    """Hidden field names found in the header or as annotation keys (the leak check of the sheet)."""
    rows = list(csv.reader(io.StringIO(data.decode("utf-8"))))
    found = [c for c in rows[0] if c in HIDDEN_FIELD_NAMES] if rows else []
    index = rows[0].index("annotation") if rows and "annotation" in rows[0] else None
    for row in rows[1:]:
        if index is not None:
            found += [k for k in json.loads(row[index]) if k in HIDDEN_FIELD_NAMES]
    return found


def instructions_bytes(protocol_text: str, guideline_path: str, guideline_sha256: str) -> bytes:
    """Section 4 of the protocol (the outcome definitions) and the guideline reference."""
    section = protocol_text.split("\n## 4. ", 1)[1].split("\n## ", 1)[0]
    text = (f"# Answer sheet instructions\n\nLabel every case from the sheet alone. For each row, fill in `outcome` with one of "
            f"`supported`, `contradicted`, `conflicting_or_ambiguous` or `insufficient_evidence`, and `rules` with the guideline rule "
            f"numbers the outcome rests on, separated by commas.\n\n## Guideline\n\nDemo Safety Rating Guideline, Version 1.0: "
            f"`{guideline_path}` (SHA-256 with LF line endings `{guideline_sha256}`).\n\n## {section.rstrip()}\n")
    return text.encode("utf-8")
