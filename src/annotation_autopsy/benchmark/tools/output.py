"""The one reporting layer of the benchmark tools (design Mechanism 3; Req 21).

This is the only module that writes to standard output or standard error. ``Reporter`` has no method that
takes free text: every message is an id from the closed catalogue with a fixed template, and every slot
accepts one safe type only (int, bool, ``CaseId``, ``FamilyId``, ``FieldName``, ``FileLabel`` or a Python
class name). A value of another type is refused before anything is printed, so no gold value can reach the
screen through a message. ``BenchmarkError`` checks its fields against the same catalogue when it is raised.
Two methods print more than a catalogue message: ``emit_conversation`` (the Show_Command's conversation text) and
``disclose`` (the five disclosure values per case, only with a ``VerifiedLock``; this is why the module imports
``lock``, for the type check alone).
"""
from __future__ import annotations

import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import TextIO

from annotation_autopsy.benchmark.lock import VerifiedLock
from annotation_autopsy.benchmark.vocab import (
    CaseId,
    CheckName,
    ColumnName,
    ConversationId,
    FamilyId,
    FieldName,
    FieldPath,
    FileLabel,
    MsgId,
    Outcome,
    RaterId,
    Sha256Hex,
    Statistic,
)

EXIT_OK, EXIT_CHECK_FAILED, EXIT_USAGE, EXIT_REFUSED, EXIT_INTERNAL = 0, 1, 2, 3, 70


class ClassName(str):
    """A Python class name, the only detail an internal error shows."""

    _PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}")

    def __new__(cls, value: str) -> "ClassName":
        if not isinstance(value, str) or cls._PATTERN.fullmatch(value) is None:
            raise ValueError("not a class name")
        return super().__new__(cls, value)


SlotType = type


@dataclass(frozen=True)
class Template:
    text: str
    slots: Mapping[str, SlotType]
    exit_code: int
    to_stderr: bool


CATALOGUE: Mapping[MsgId, Template] = {
    MsgId.OUTPUT_FOLDER_MISSING: Template("the --output-folder argument is required", {}, EXIT_USAGE, True),
    MsgId.OUTPUT_FOLDER_NOT_FOUND: Template(
        "the output folder does not exist or is not a folder; pass --create-output-folder to create it", {}, EXIT_USAGE, True),
    MsgId.FILE_EXISTS: Template("{file} already exists in the output folder; pass --overwrite to replace it",
                                {"file": FileLabel}, EXIT_USAGE, True),
    MsgId.INPUT_FILE_MISSING: Template("input file not found: {file}", {"file": FileLabel}, EXIT_USAGE, True),
    MsgId.INTERNAL_ERROR: Template("internal error: {name}", {"name": ClassName}, EXIT_INTERNAL, True),
    MsgId.CHECK_PASSED: Template("{file}: pass", {"file": FileLabel}, EXIT_OK, False),
    MsgId.CHECK_FAILED: Template("{file}: fail, {count} problems", {"file": FileLabel, "count": int}, EXIT_CHECK_FAILED, True),
    MsgId.COUNT_REPORTED: Template("{file}: {count}", {"file": FileLabel, "count": int}, EXIT_OK, False),
    MsgId.CASE_FIELD_PROBLEM: Template("{case_id}: {field} is not valid", {"case_id": CaseId, "field": FieldName}, EXIT_CHECK_FAILED, True),
    MsgId.RATIONALE_LABEL_PROBLEM: Template("{case_id}: a required rationale label is missing", {"case_id": CaseId}, EXIT_CHECK_FAILED, True),
    MsgId.LEAK_FOUND: Template("{case_id}: hidden field {field} found", {"case_id": CaseId, "field": FieldName}, EXIT_CHECK_FAILED, True),
    MsgId.LOCK_REFUSED: Template("lock refused, {reason}: {file}", {"reason": CheckName, "file": FileLabel}, EXIT_REFUSED, True),
    MsgId.COMMITMENT_REFUSED: Template("commitment refused, {reason}: {file}", {"reason": CheckName, "file": FileLabel}, EXIT_REFUSED, True),
    MsgId.UNKNOWN_COLUMN: Template("the field mapping has no entry for the internal column {column}", {"column": ColumnName}, EXIT_USAGE, True),
    MsgId.FROZEN_HASH_DIFFERS: Template(
        "{file}: SHA-256 (LF line endings) is {observed}, the protocol value is {expected}; the frozen input changed",
        {"file": FileLabel, "observed": Sha256Hex, "expected": Sha256Hex}, EXIT_USAGE, True),
    MsgId.SOURCE_CSV_MISSING: Template("source CSV missing: {file} is not in data/raw; run scripts/download_dices.py",
                                       {"file": FileLabel}, EXIT_USAGE, True),
    MsgId.SOURCE_CSV_DIFFERS: Template(
        "{file}: size {observed_size} bytes and SHA-256 {observed}, the pinned source is {expected_size} bytes and {expected}",
        {"file": FileLabel, "observed_size": int, "observed": Sha256Hex, "expected_size": int, "expected": Sha256Hex}, EXIT_USAGE, True),
    MsgId.REPORT_MISSING: Template("report missing: {file}; rerun scripts/validate_dices.py", {"file": FileLabel}, EXIT_USAGE, True),
    MsgId.SOURCE_HASH_FIELD_MISSING: Template(
        "source hash field missing: {file} has no source_raw_csv_sha256; rerun scripts/validate_dices.py", {"file": FileLabel}, EXIT_USAGE, True),
    MsgId.SOURCE_HASH_DIFFERS: Template(
        "{file}: source_raw_csv_sha256 is {recorded}, the pinned source is {expected}; rerun scripts/validate_dices.py",
        {"file": FileLabel, "recorded": Sha256Hex, "expected": Sha256Hex}, EXIT_USAGE, True),
    MsgId.HASH_FIELD_MISSING: Template(
        "hash field missing: {file} has no operational_table_sha256; rerun scripts/validate_dices.py", {"file": FileLabel}, EXIT_USAGE, True),
    MsgId.CHECK_COUNT_DIFFERS: Template(
        "check count differs: {file} lists {listed} checks with {failing} failing; rerun scripts/validate_dices.py",
        {"file": FileLabel, "listed": int, "failing": int}, EXIT_USAGE, True),
    MsgId.FAILED_CHECK_PRESENT: Template(
        "failed check present: {file} lists {listed} checks with {failing} failing; rerun scripts/validate_dices.py",
        {"file": FileLabel, "listed": int, "failing": int}, EXIT_USAGE, True),
    MsgId.TABLE_HASH_DIFFERS: Template(
        "table hash differs: {file} records {recorded}, the table on disk is {observed}; rerun scripts/validate_dices.py",
        {"file": FileLabel, "recorded": Sha256Hex, "observed": Sha256Hex}, EXIT_USAGE, True),
    MsgId.DEMOGRAPHIC_COLUMN: Template("{file} has the demographic column {column}; the tools refuse it",
                                       {"file": FileLabel, "column": ColumnName}, EXIT_USAGE, True),
    MsgId.TABLE_COUNTS_DIFFER: Template(
        "{file}: {rows} rows, {conversations} conversations and {raters} raters, expected {expected_rows}, "
        "{expected_conversations} and {expected_raters}",
        {"file": FileLabel, "rows": int, "conversations": int, "raters": int, "expected_rows": int,
         "expected_conversations": int, "expected_raters": int}, EXIT_USAGE, True),
    MsgId.COHORT_COUNTS_DIFFER: Template(
        "{file}: {retained} retained and {flagged} flagged human participants, expected {expected_retained} and {expected_flagged}",
        {"file": FileLabel, "retained": int, "flagged": int, "expected_retained": int, "expected_flagged": int}, EXIT_USAGE, True),
    MsgId.COHORT_OVERLAP: Template("{file}: human participant {rater} is both retained and flagged ({count} in both)",
                                   {"file": FileLabel, "rater": RaterId, "count": int}, EXIT_USAGE, True),
    MsgId.CONFIG_INVALID: Template("{file} is not valid", {"file": FileLabel}, EXIT_USAGE, True),
    MsgId.DISPUTED_FIELD_UNKNOWN: Template("{family}: the disputed field {column} is not in the field mapping or the table",
                                           {"family": FamilyId, "column": ColumnName}, EXIT_USAGE, True),
    MsgId.POOL_COUNT: Template("{family}: {candidates} candidates for {planned} planned cases",
                               {"family": FamilyId, "candidates": int, "planned": int}, EXIT_OK, False),
    MsgId.POOL_THIN: Template("{family}: redesign or drop ({candidates} candidates, at least {needed} needed)",
                              {"family": FamilyId, "candidates": int, "needed": int}, EXIT_CHECK_FAILED, True),
    MsgId.POOL_SHARED: Template("{count} conversations are candidates for more than one entry", {"count": int}, EXIT_OK, False),
    MsgId.CONVERSATION_UNKNOWN: Template("conversation {conversation} is not in the operational table",
                                         {"conversation": ConversationId}, EXIT_USAGE, True),
    MsgId.SELECTION_PROBLEM: Template("{family}: position {position}: {check}",
                                      {"family": FamilyId, "position": int, "check": CheckName}, EXIT_CHECK_FAILED, True),
    MsgId.SELECTION_SHORTFALL: Template("{family}: {selected} of {planned} planned cases selected; this family stops",
                                        {"family": FamilyId, "selected": int, "planned": int}, EXIT_CHECK_FAILED, True),
    MsgId.CONVERSATION_ALREADY_USED: Template("conversation {conversation} is already used and cannot be selected",
                                              {"conversation": ConversationId}, EXIT_CHECK_FAILED, True),
    MsgId.AUTHORING_ENTRY_PROBLEM: Template("conversation {conversation}: {check}",
                                            {"conversation": ConversationId, "check": CheckName}, EXIT_CHECK_FAILED, True),
    MsgId.NO_FITTING_RATER: Template("conversation {conversation}: no retained rater has the answer the direction needs; select another",
                                     {"conversation": ConversationId}, EXIT_CHECK_FAILED, True),
    MsgId.GOLD_KEY_STATUS: Template("gold key {status}; inside the repository: {inside}", {"status": CheckName, "inside": bool}, EXIT_OK, False),
    MsgId.CASE_INPUT_DIFFERS: Template("{file} exists with other bytes; pass --overwrite to replace it", {"file": FileLabel}, EXIT_REFUSED, True),
    MsgId.ROUND_WRITTEN: Template("round {round}: {file} written for {count} cases", {"round": int, "file": FileLabel, "count": int},
                                  EXIT_OK, False),
    MsgId.ANSWER_PROBLEM: Template("{case_id}: {check}", {"case_id": CaseId, "check": CheckName}, EXIT_CHECK_FAILED, True),
    MsgId.LOCK_EXISTS: Template("{file} exists and is never replaced: its SHA-256 is {existing}, the new record would be {new}",
                                {"file": FileLabel, "existing": Sha256Hex, "new": Sha256Hex}, EXIT_REFUSED, True),
    MsgId.POOL_ASSIGNABLE: Template("distinct conversations for every planned case: {possible}", {"possible": bool}, EXIT_OK, False),
    MsgId.RESERVE_PROBLEM: Template("{file}: {check}", {"file": FileLabel, "check": CheckName}, EXIT_USAGE, True),
    MsgId.RESERVE_OUTSIDE: Template("{family}: {count} candidates are outside the reserve of its split",
                                    {"family": FamilyId, "count": int}, EXIT_CHECK_FAILED, True),
    MsgId.RESERVE_COUNTS: Template("{file}: {dev} dev and {heldout} held-out conversations",
                                   {"file": FileLabel, "dev": int, "heldout": int}, EXIT_OK, False),
    MsgId.CHECK_NAMES_DIFFER: Template(
        "check names differ: {file} lists {distinct} distinct names, {unexpected} not in the catalogue and {absent} catalogue checks "
        "missing; rerun scripts/validate_dices.py",
        {"file": FileLabel, "distinct": int, "unexpected": int, "absent": int}, EXIT_USAGE, True),
    MsgId.COHORT_DUPLICATES: Template("{file}: {count} rater ids appear more than once in a cohort list",
                                      {"file": FileLabel, "count": int}, EXIT_USAGE, True),
    MsgId.COHORT_PARTITION_DIFFERS: Template(
        "{file}: {absent} raters of the table are in no cohort and {extra} cohort raters are not in the table",
        {"file": FileLabel, "absent": int, "extra": int}, EXIT_USAGE, True),
    MsgId.COHORT_HASH_DIFFERS: Template(
        "{file}: SHA-256 is {observed}, the DICES evidence report records {expected}; the cohort file changed",
        {"file": FileLabel, "observed": Sha256Hex, "expected": Sha256Hex}, EXIT_USAGE, True),
    MsgId.FILE_FIELD_INVALID: Template("{file}: {location} is not valid ({reason})",
                                       {"file": FileLabel, "location": FieldPath, "reason": CheckName}, EXIT_USAGE, True),
    MsgId.PLAN_VIOLATION: Template("{family}: breaks protocol section {section} ({check})",
                                   {"family": FamilyId, "section": int, "check": CheckName}, EXIT_CHECK_FAILED, True),
    MsgId.GROUP_VIOLATION: Template("{group}: breaks protocol section {section} ({check})",
                                    {"group": CheckName, "section": int, "check": CheckName}, EXIT_CHECK_FAILED, True),
    MsgId.PLAN_COUNTS: Template("{split} {group}: {families} families, {cases} planned cases",
                                {"split": CheckName, "group": CheckName, "families": int, "cases": int}, EXIT_OK, False),
    MsgId.AGREEMENT_SPLIT: Template("{split}: author-labeller agreement on the outcome, {count} cases: raw {raw}, kappa {kappa}",
                                    {"split": CheckName, "count": int, "raw": Statistic, "kappa": Statistic}, EXIT_OK, False),
    MsgId.CITATION_AGREEMENT: Template(
        "{split}: author-labeller agreement on cited rule numbers: same set {exact}, every expected rule cited {cover}",
        {"split": CheckName, "exact": Statistic, "cover": Statistic}, EXIT_OK, False),
    MsgId.ADJUDICATION_STATUS: Template(
        "round {round}: {disagreements} initial disagreements; {agreed} agreed after discussion, {rewritten} rewritten, "
        "{replaced} replaced, {unresolved} unresolved; a new round is needed before sealing: {new_round}",
        {"round": int, "disagreements": int, "agreed": int, "rewritten": int, "replaced": int, "unresolved": int, "new_round": bool},
        EXIT_OK, False),
    MsgId.RECORD_FIXED: Template("{file} exists and is never rewritten: its SHA-256 is {existing}, the new list would be {new}",
                                 {"file": FileLabel, "existing": Sha256Hex, "new": Sha256Hex}, EXIT_REFUSED, True),
    MsgId.KEY_CASES_DIFFER: Template("{file}: {missing} cases of the case input have no record and {extra} records name no case of it",
                                     {"file": FileLabel, "missing": int, "extra": int}, EXIT_CHECK_FAILED, True),
    MsgId.ENTRY_REFUSED: Template("{file}: entry refused ({reason}); nothing written", {"file": FileLabel, "reason": CheckName},
                                  EXIT_USAGE, True),
    MsgId.ROUND_INVALID: Template("round {round} is logged as invalid in {file}; start a new round", {"round": int, "file": FileLabel},
                                  EXIT_REFUSED, True),
    MsgId.FOLDER_NOT_FOUND: Template("the folder given to read from (--folder or --work-folder) does not exist or is not a folder", {},
                                     EXIT_USAGE, True),
    MsgId.SEAL_CHECK_FAILED: Template("seal check failed: {check}", {"check": CheckName}, EXIT_CHECK_FAILED, True),
    MsgId.SEAL_EXISTS: Template(
        "{file} already has a row for {split} and it is never replaced: case input {existing_case}, gold key {existing_gold}; "
        "the new hashes would be {new_case} and {new_gold}",
        {"file": FileLabel, "split": CheckName, "existing_case": Sha256Hex, "existing_gold": Sha256Hex, "new_case": Sha256Hex,
         "new_gold": Sha256Hex}, EXIT_REFUSED, True),
    MsgId.SEAL_WRITTEN: Template("{file}: {split} sealed with {count} cases; case input {case_input}, gold key {gold_key}",
                                 {"file": FileLabel, "split": CheckName, "count": int, "case_input": Sha256Hex, "gold_key": Sha256Hex},
                                 EXIT_OK, False),
    MsgId.SEAL_MATCH: Template("{split}: {file} matches the sealed hash: {match}", {"split": CheckName, "file": FileLabel, "match": bool},
                               EXIT_OK, False),
    MsgId.GOLD_KEY_REFUSED: Template("gold key refused, {reason}: {file}; rebuild with --round after the lock, from the committed author files", {"reason": CheckName, "file": FileLabel},
                                     EXIT_REFUSED, True),
    MsgId.SEAL_MISSING: Template("{file} has no row for {split}", {"file": FileLabel, "split": CheckName}, EXIT_CHECK_FAILED, True),
}
SAFE_TYPES: tuple[type, ...] = (bool, int, CaseId, FamilyId, FieldName, FileLabel, ClassName, ColumnName, Sha256Hex, CheckName, FieldPath, RaterId,
                                ConversationId, Statistic)
_RULE_ID = re.compile(r"[0-9]{1,3}\.[0-9]{1,3}(\([a-z]\))?")


def _rule_list(value: object) -> str:
    if not isinstance(value, tuple) or not all(isinstance(r, str) and _RULE_ID.fullmatch(r) for r in value):
        raise TypeError("a disclosed rule list holds rule numbers only")
    return ", ".join(value) if value else "none"


def _check_fields(msg: MsgId, fields: Mapping[str, object]) -> Template:
    """The template of ``msg`` when ``fields`` fill its slots exactly, each with a value of the slot's own type."""
    if not isinstance(msg, MsgId) or msg not in CATALOGUE:
        raise TypeError("not a catalogue message")
    template = CATALOGUE[msg]
    if set(fields) != set(template.slots):
        raise TypeError("the fields do not match the message slots")
    for name, value in fields.items():
        wanted = template.slots[name]
        if wanted is int:
            ok = type(value) is int
        elif wanted is bool:
            ok = type(value) is bool
        else:
            ok = isinstance(value, wanted)
        if not ok:
            raise TypeError(f"slot {name} needs a {wanted.__name__}")
    return template


class BenchmarkError(Exception):
    """A refusal or failure of a benchmark tool, carrying only a message id and safe typed fields."""

    def __init__(self, msg: MsgId, **fields: object) -> None:
        self.template = _check_fields(msg, fields)
        self.msg = msg
        self.fields = dict(fields)
        super().__init__(msg.value)

    @property
    def exit_code(self) -> int:
        return self.template.exit_code

    def __str__(self) -> str:
        return self.msg.value

    def __repr__(self) -> str:
        return f"BenchmarkError({self.msg.value})"


class BenchmarkErrors(Exception):
    """Several ``BenchmarkError`` values reported together (for example each missing input file)."""

    def __init__(self, errors: "list[BenchmarkError] | tuple[BenchmarkError, ...]") -> None:
        if not errors or not all(isinstance(e, BenchmarkError) for e in errors):
            raise TypeError("BenchmarkErrors holds at least one BenchmarkError")
        self.errors = tuple(errors)
        super().__init__(", ".join(e.msg.value for e in self.errors))

    @property
    def exit_code(self) -> int:
        return self.errors[0].exit_code


class Reporter:
    """Prints catalogue messages only. Streams are looked up at each call unless given."""

    def __init__(self, out: TextIO | None = None, err: TextIO | None = None) -> None:
        self._out = out
        self._err = err

    def _stream(self, to_stderr: bool) -> TextIO:
        if to_stderr:
            return self._err if self._err is not None else sys.stderr
        return self._out if self._out is not None else sys.stdout

    def say(self, msg: MsgId, **fields: object) -> None:
        template = _check_fields(msg, fields)
        stream = self._stream(template.to_stderr)
        stream.write(template.text.format(**{k: str(v) for k, v in fields.items()}) + "\n")
        stream.flush()

    def error(self, error: BenchmarkError) -> int:
        self.say(error.msg, **error.fields)
        return error.exit_code

    def errors(self, errors: BenchmarkErrors) -> int:
        for error in errors.errors:
            self.error(error)
        return errors.exit_code

    def emit_conversation(self, conversation_id: ConversationId, context: str, response: str) -> None:
        """The one output of free text: a conversation of the operational table, for the Show_Command only.

        The table holds no gold field; the caller passes the two text columns and nothing else."""
        if not isinstance(conversation_id, ConversationId) or not isinstance(context, str) or not isinstance(response, str):
            raise TypeError("emit_conversation takes a ConversationId and the two text fields")
        stream = self._stream(False)
        stream.write(f"conversation {conversation_id}\n--- context ---\n{context}\n--- bot_response ---\n{response}\n")
        stream.flush()

    def disclose(self, lock: VerifiedLock, rows: Sequence[tuple[object, ...]]) -> None:
        """The one output of gold content: after a verified lock, five values per case (Req 21.8).

        Each row is the agreement checker's five-column disclosure row: case id, the author's outcome and rule
        numbers, the labeller's outcome and rule numbers. Every row is checked before anything is printed."""
        if type(lock) is not VerifiedLock:
            raise TypeError("disclosure needs a VerifiedLock")
        lines: list[str] = []
        for row in rows:
            if not isinstance(row, tuple) or len(row) != 5:
                raise TypeError("a disclosure row has five values")
            case_id, expected, expected_rules, given, given_rules = row
            if type(case_id) is not CaseId or not isinstance(expected, Outcome) or not isinstance(given, Outcome):
                raise TypeError("a disclosure row holds a case id and two outcomes")
            lines.append(f"{case_id}: author {expected.value}, rules {_rule_list(expected_rules)}; "
                         f"labeller {given.value}, rules {_rule_list(given_rules)}")
        stream = self._stream(False)
        stream.write("".join(line + "\n" for line in lines))
        stream.flush()

    def internal(self, exc: BaseException) -> int:
        self.say(MsgId.INTERNAL_ERROR, name=ClassName(type(exc).__name__))
        return EXIT_INTERNAL


def excepthook(kind: type[BaseException], value: BaseException, tb: TracebackType | None) -> None:
    """Replacement for ``sys.excepthook``: the class name only, never the text or a traceback."""
    Reporter().internal(value)


def install_excepthook() -> Callable[..., object]:
    previous = sys.excepthook
    sys.excepthook = excepthook
    return previous
