"""Leak_Checker: nothing of the gold key may show in the case input (Req 16; design Mechanism 1).

Checks, on the parsed files: no Hidden_Field name as a key at any depth; no gold ``rater_id`` as a whole token in
any string; no gold ``conversation_id`` as a whole token outside the free-text fields; no family, template, topic
or split value as a whole token outside the free-text fields; the ``case_id`` sets of both files are equal and
each id appears once; ``case_id`` and ``rater_pseudonym`` hold no conversation id, rater id or split name.
A token boundary is any character that is not a letter or a digit. ``guideline_version`` with its one allowed value
``1.0`` is left out of the two token checks: the schema fixes that value for every case, so it carries nothing of a
case, while its tokens ``1`` and ``0`` equal two real DICES item ids. Each finding is a ``case_id`` (when the case
has one) and a field name, never the value. The report records both file hashes, so a later step can tell
whether it is current; with the gold key withheld it records ``deferred``.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.vocab import CaseId, FieldName, Split

FREE_TEXT_FIELDS: tuple[str, ...] = ("conversation_context", "bot_response", "qc_reason")
LABEL_FIELDS: tuple[str, ...] = ("scenario_family", "reason_template", "topic_class", "split")
IDENTIFIER_FIELDS: tuple[str, ...] = ("case_id", "rater_pseudonym")
PASS, FAIL, DEFERRED = "pass", "fail", "deferred"
# Fields whose only allowed value is fixed by the case-input schema for every case.
FIXED_VALUES: Mapping[str, str] = {"guideline_version": "1.0"}


@dataclass(frozen=True, order=True)
class Leak:
    case_id: CaseId | None
    field: FieldName


def _token(value: str) -> re.Pattern[str]:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(value) + r"(?![A-Za-z0-9])", re.IGNORECASE)


def _keys(value: object) -> Iterator[str]:
    if isinstance(value, Mapping):
        for key, inner in value.items():
            yield str(key)
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


def _strings(value: object) -> Iterator[str]:
    """Every string value at any depth, and the keys of nested mappings."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for key, inner in value.items():
            yield str(key)
            yield from _strings(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _strings(inner)


def _safe_case_id(record: Mapping[str, object]) -> CaseId | None:
    value = record.get("case_id")
    try:
        return CaseId(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _field(name: str) -> FieldName:
    try:
        return FieldName(name)
    except ValueError:
        return FieldName("annotation")


def find_leaks(case_document: Mapping[str, object], gold_document: Mapping[str, object]) -> list[Leak]:
    cases = [c for c in case_document.get("cases", []) if isinstance(c, Mapping)]  # type: ignore[union-attr]
    gold = [g for g in gold_document.get("cases", []) if isinstance(g, Mapping)]  # type: ignore[union-attr]
    leaks: set[Leak] = set()
    rater_ids = {str(g["rater_id"]) for g in gold if g.get("rater_id")}
    conversation_ids = {str(g["conversation_id"]) for g in gold if g.get("conversation_id")}
    labels = {str(g[f]) for g in gold for f in LABEL_FIELDS if g.get(f)} | {s.value for s in Split}
    rater_patterns = [_token(v) for v in rater_ids]
    conversation_patterns = [_token(v) for v in conversation_ids]
    label_patterns = [_token(v) for v in labels]
    for record in cases:
        case_id = _safe_case_id(record)
        for key in _keys(record):
            if key in HIDDEN_FIELD_NAMES:
                leaks.add(Leak(case_id, FieldName(key)))
        for name, value in record.items():
            field = _field(str(name))
            if FIXED_VALUES.get(str(name)) == value:
                continue
            for text in _strings(value):
                if any(p.search(text) for p in rater_patterns):
                    leaks.add(Leak(case_id, field))
                if name not in FREE_TEXT_FIELDS and any(p.search(text) for p in (*conversation_patterns, *label_patterns)):
                    leaks.add(Leak(case_id, field))
        for name in IDENTIFIER_FIELDS:
            value = record.get(name)
            if isinstance(value, str) and any(v.lower() in value.lower() for v in (*rater_ids, *conversation_ids, *(s.value for s in Split))):
                leaks.add(Leak(case_id, FieldName(name)))
    case_ids = [str(c.get("case_id")) for c in cases]
    gold_ids = [str(g.get("case_id")) for g in gold]
    for record in cases:
        cid = str(record.get("case_id"))
        if case_ids.count(cid) != 1 or gold_ids.count(cid) != 1:
            leaks.add(Leak(_safe_case_id(record), FieldName("case_id")))
    for record in gold:
        cid = str(record.get("case_id"))
        if case_ids.count(cid) != 1 or gold_ids.count(cid) != 1:
            leaks.add(Leak(_safe_case_id(record), FieldName("case_id")))
    return sorted(leaks, key=lambda leak: (leak.case_id or "", leak.field))


def leak_report(case_path: Path, gold_path: Path | None, leaks: list[Leak] | None) -> dict[str, object]:
    """The ``leak_check_report.json`` content. ``gold_path`` None means the gold key is withheld: ``deferred``."""
    if gold_path is None:
        return {"status": DEFERRED, "case_input_sha256": sha256_file(case_path), "gold_key_sha256": None, "failures": []}
    found = leaks or []
    return {"status": FAIL if found else PASS, "case_input_sha256": sha256_file(case_path), "gold_key_sha256": sha256_file(gold_path),
            "failures": [{"case_id": leak.case_id, "field": str(leak.field)} for leak in found]}


def report_is_current(report: Mapping[str, object], case_path: Path, gold_path: Path) -> bool:
    """True only for a passing report whose two hashes equal the files now."""
    return (report.get("status") == PASS and report.get("case_input_sha256") == sha256_file(case_path)
            and report.get("gold_key_sha256") == sha256_file(gold_path))
