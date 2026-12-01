"""The adjudication log of a round: append-only JSON lines (Req 24; design "Agreement checker", "An invalid round").

A case line is ``{"case_id", "decision", "reason", "entered_on"}`` with one of the three decisions. A round line is
``{"kind": "round_invalidated", "reason", "entered_on"}`` and holds no case list. Every reason is non-empty and on
one line. A case line names a case of the round's initial disagreement list, at most once, and only while the round
is not logged as invalid. A disagreement without a case line is unresolved. A rewritten or replaced case, and an
invalid round, need a new round before sealing. Nothing here reads the gold key, and no line is ever changed.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from annotation_autopsy.benchmark.vocab import CaseId, CheckName, Decision

ROUND_INVALIDATED = "round_invalidated"


class EntryRefused(Exception):
    def __init__(self, check: str) -> None:
        super().__init__(check)
        self.check = CheckName(check)


@dataclass(frozen=True)
class CaseEntry:
    case_id: str
    decision: Decision
    reason: str = field(repr=False)
    entered_on: str


@dataclass(frozen=True)
class RoundInvalidated:
    reason: str = field(repr=False)
    entered_on: str


LogLine = CaseEntry | RoundInvalidated


@dataclass(frozen=True)
class Tally:
    disagreements: int
    agreed: int
    unresolved: int
    rewritten: tuple[str, ...] = field(repr=False)
    replaced: tuple[str, ...] = field(repr=False)
    invalidated: bool

    @property
    def new_round_needed(self) -> bool:
        return bool(self.rewritten or self.replaced or self.invalidated)


def one_line(reason: object) -> bool:
    return isinstance(reason, str) and bool(reason.strip()) and len(reason.splitlines()) == 1 and reason == reason.splitlines()[0]


def _line(value: dict[str, str]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(", ", ": ")) + "\n").encode("utf-8")


def case_line(case_id: str, decision: Decision, reason: str, entered_on: str) -> bytes:
    if not one_line(reason):
        raise EntryRefused("reason_not_one_line")
    return _line({"case_id": case_id, "decision": Decision(decision).value, "reason": reason, "entered_on": entered_on})


def invalidated_line(reason: str, entered_on: str) -> bytes:
    if not one_line(reason):
        raise EntryRefused("reason_not_one_line")
    return _line({"kind": ROUND_INVALIDATED, "reason": reason, "entered_on": entered_on})


def read_log(data: bytes) -> list[LogLine]:
    """Every line of a log; any line that is not one of the two shapes makes the log unreadable."""
    if data and not data.endswith(b"\n"):
        raise EntryRefused("log_unreadable")
    lines: list[LogLine] = []
    for raw in data.decode("utf-8").splitlines():
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            raise EntryRefused("log_unreadable") from None
        if not isinstance(value, dict) or not one_line(value.get("reason")) or not isinstance(value.get("entered_on"), str):
            raise EntryRefused("log_unreadable")
        if set(value) == {"kind", "reason", "entered_on"} and value["kind"] == ROUND_INVALIDATED:
            lines.append(RoundInvalidated(value["reason"], value["entered_on"]))
        elif set(value) == {"case_id", "decision", "reason", "entered_on"} and value["decision"] in {d.value for d in Decision}:
            lines.append(CaseEntry(str(value["case_id"]), Decision(value["decision"]), value["reason"], value["entered_on"]))
        else:
            raise EntryRefused("log_unreadable")
    return lines


def invalidated(log: Iterable[LogLine]) -> bool:
    return any(isinstance(line, RoundInvalidated) for line in log)


def check_case_entry(log: Sequence[LogLine], disagreement_ids: Iterable[str], case_id: str, reason: str) -> None:
    """Refuse an entry for an invalid round, for a case without an initial disagreement, for a case already
    decided, or with an empty or multi-line reason."""
    if invalidated(log):
        raise EntryRefused("round_invalidated")
    try:
        CaseId(case_id)
    except ValueError:
        raise EntryRefused("not_a_disagreement") from None
    if case_id not in set(disagreement_ids):
        raise EntryRefused("not_a_disagreement")
    if any(isinstance(line, CaseEntry) and line.case_id == case_id for line in log):
        raise EntryRefused("already_decided")
    if not one_line(reason):
        raise EntryRefused("reason_not_one_line")


def tally(disagreement_ids: Sequence[str], log: Sequence[LogLine]) -> Tally:
    decided = {line.case_id: line for line in log if isinstance(line, CaseEntry) and line.case_id in set(disagreement_ids)}
    by = lambda d: tuple(e.reason for e in sorted(decided.values(), key=lambda e: e.case_id) if e.decision is d)  # noqa: E731
    return Tally(len(disagreement_ids), len(by(Decision.AGREED_AFTER_DISCUSSION)), len(set(disagreement_ids) - set(decided)),
                 by(Decision.REWRITTEN), by(Decision.REPLACED), invalidated(log))
