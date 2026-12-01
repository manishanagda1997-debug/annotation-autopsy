"""Deterministic serialisation of the Case_Input_File (Req 14.9 to 14.11).

Cases are sorted by ``case_id``, which carries no outcome, family or split. The same cases give the same bytes.
"""
from __future__ import annotations

from collections.abc import Sequence

from annotation_autopsy.benchmark.case.schema import KIND, SCHEMA_VERSION, CaseInput
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes


def case_input_document(cases: Sequence[CaseInput]) -> dict[str, object]:
    ids = [c.case_id for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("a case_id appears twice")
    return {"schema_version": SCHEMA_VERSION, "kind": KIND,
            "cases": [c.model_dump() for c in sorted(cases, key=lambda c: c.case_id)]}


def case_input_bytes(cases: Sequence[CaseInput]) -> bytes:
    return canonical_json_bytes(case_input_document(cases))
