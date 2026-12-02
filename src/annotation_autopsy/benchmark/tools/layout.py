"""The closed set of artefact names the benchmark tools write, and the round suffix ``.r<N>``.

``OutputFolder.write`` takes a ``LayoutName``, never a path, so a script can only write one of these names,
directly inside its output folder. A round artefact carries ``.r<N>`` before its extension, with N from 1 up.
"""
from __future__ import annotations

import re

FIXED_NAMES: frozenset[str] = frozenset({
    "family_report.json",
    "candidates.json",
    "pool_report.json",
    "skip_log.json",
    "case_input.json",
    "gold_key.json",
    "build_report.json",
    "leak_check_report.json",
    "answer_sheet_instructions.md",
    "split_hashes.md",
    "conversation_reserves.json",
})
# Base name -> extension of every artefact that belongs to a labelling round.
ROUND_NAMES: dict[str, str] = {
    "answer_sheet": ".csv",
    "labeller_answers": ".csv",
    "commitment_record": ".json",
    "commitment_confirmation": ".json",
    "lock_record": ".json",
    "initial_disagreements": ".json",
    "adjudication_entries": ".jsonl",
    "agreement_report": ".json",
}
_ROUND = re.compile(r"(?P<base>[a-z_]+)\.r(?P<round>[1-9][0-9]{0,3})(?P<ext>\.[a-z]+)")


class LayoutName(str):
    """One artefact name from the closed set; it holds no separator and no parent reference."""

    def __new__(cls, value: str) -> "LayoutName":
        if not isinstance(value, str) or not is_layout_name(value):
            raise ValueError("not an artefact name of the benchmark layout")
        return super().__new__(cls, value)

    @classmethod
    def fixed(cls, name: str) -> "LayoutName":
        if name not in FIXED_NAMES:
            raise ValueError("not a fixed artefact name")
        return cls(name)

    @classmethod
    def for_round(cls, base: str, round_number: int) -> "LayoutName":
        if base not in ROUND_NAMES:
            raise ValueError("not a round artefact")
        if isinstance(round_number, bool) or not isinstance(round_number, int) or not 1 <= round_number <= 9999:
            raise ValueError("a round number is an integer from 1")
        return cls(f"{base}.r{round_number}{ROUND_NAMES[base]}")


def is_layout_name(value: str) -> bool:
    if value in FIXED_NAMES:
        return True
    match = _ROUND.fullmatch(value)
    return bool(match) and ROUND_NAMES.get(match["base"]) == match["ext"]


def round_of(value: str) -> int | None:
    """The round number of a round artefact name, or None for any other name."""
    match = _ROUND.fullmatch(value)
    if match is None or ROUND_NAMES.get(match["base"]) != match["ext"]:
        return None
    return int(match["round"])
