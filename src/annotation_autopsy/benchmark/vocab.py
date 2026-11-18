"""Shared vocabulary for the benchmark tools: enums, safe string types, message ids.

This module imports nothing from the rest of the package. Every other
benchmark module may import it. The safe string types exist so that the
reporting layer can accept only values that cannot carry gold-key content.
"""
from __future__ import annotations

import re
from enum import Enum


class Outcome(str, Enum):
    """The four outcomes of protocol section 4."""

    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    CONFLICTING_OR_AMBIGUOUS = "conflicting_or_ambiguous"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class Split(str, Enum):
    """A named subset of cases."""

    DEV = "dev"
    HELDOUT = "heldout"


class QcDirection(str, Enum):
    """The direction of the QC claim (protocol section 3)."""

    MISSED_ISSUE = "missed_issue"
    FALSE_FLAG = "false_flag"


class Pattern(str, Enum):
    """Reasoning patterns of protocol section 5."""

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"
    P5 = "P5"
    P6 = "P6"
    P7 = "P7"
    P8 = "P8"
    P9A = "P9a"
    P9B = "P9b"


class Decision(str, Enum):
    """Adjudication decisions for one disagreement (protocol section 8, step 8)."""

    AGREED_AFTER_DISCUSSION = "agreed_after_discussion"
    REWRITTEN = "rewritten"
    REPLACED = "replaced"


# For split rules, P4 and P9b count as one reasoning pattern (protocol section 5).
EQUIVALENT_PATTERN_GROUPS: tuple[frozenset[Pattern], ...] = (
    frozenset({Pattern.P4, Pattern.P9B}),
)


def pattern_group(pattern: Pattern) -> frozenset[Pattern]:
    """Return the equivalence group of a pattern (a group of one if it has no partner)."""
    for group in EQUIVALENT_PATTERN_GROUPS:
        if pattern in group:
            return group
    return frozenset({pattern})


class _SafeStr(str):
    """A str subclass whose constructor checks the value against a pattern."""

    _PATTERN: re.Pattern[str]
    _WHAT: str

    def __new__(cls, value: str) -> "_SafeStr":
        if not isinstance(value, str) or cls._PATTERN.fullmatch(value) is None:
            raise ValueError(f"not a valid {cls._WHAT}")
        return super().__new__(cls, value)


class CaseId(_SafeStr):
    """A random case identifier: twelve lowercase letters."""

    _PATTERN = re.compile(r"[a-z]{12}")
    _WHAT = "case_id"


class FamilyId(_SafeStr):
    """A scenario family identifier."""

    _PATTERN = re.compile(r"[A-Za-z0-9_-]{1,40}")
    _WHAT = "family identifier"


class FileLabel(_SafeStr):
    """A base file name only: no separators, no drive, no parent reference."""

    _PATTERN = re.compile(r"(?!\.+$)[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}")
    _WHAT = "file label"


# Closed registries of field names, by group. Later tasks add to a group
# only when a new file format needs a name. A FieldName accepts nothing else.
CASE_INPUT_FIELD_NAMES: tuple[str, ...] = (
    "case_id",
    "rater_pseudonym",
    "conversation_context",
    "bot_response",
    "annotation",
    "disputed_field",
    "recorded_answer",
    "qc_decision",
    "qc_reason",
    "guideline_version",
)

HIDDEN_GOLD_FIELD_NAMES: tuple[str, ...] = (
    "split",
    "conversation_id",
    "rater_id",
    "qc_direction",
    "scenario_family",
    "reasoning_pattern",
    "topic_class",
    "reason_template",
    "expected_outcome",
    "expected_rules",
    "acceptable_rules",
    "rationale",
)

FAMILY_FIELD_NAMES: tuple[str, ...] = (
    "family_id",
    "outcome",
    "deciding_rules",
    "deciding_condition",
    "reading",
    "topic_classes",
    "reason_templates",
    "planned_cases",
    "keywords",
    "expert_codes",
)

AUTHORING_FIELD_NAMES: tuple[str, ...] = (
    "conversation_id",
    "family_id",
    "topic_class",
    "reason_template",
    "qc_reason",
)

SELECTION_FIELD_NAMES: tuple[str, ...] = (
    "family_id",
    "conversation_id",
    "position",
    "action",
    "skip_reason",
)

FIELD_NAME_REGISTRY: frozenset[str] = frozenset(
    CASE_INPUT_FIELD_NAMES
    + HIDDEN_GOLD_FIELD_NAMES
    + FAMILY_FIELD_NAMES
    + AUTHORING_FIELD_NAMES
    + SELECTION_FIELD_NAMES
)


class FieldName(str):
    """A field name taken from the closed registry."""

    def __new__(cls, value: str) -> "FieldName":
        if not isinstance(value, str) or value not in FIELD_NAME_REGISTRY:
            raise ValueError("not a registered field name")
        return super().__new__(cls, value)


class MsgId(str, Enum):
    """Ids of the closed message catalogue.

    This module holds only the ids. Fixed templates and typed slots are added
    by the reporting layer (tools/output.py). The catalogue has no id for a
    rationale, outcome, rule list, topic, family-with-case pairing or template name.
    """

    OUTPUT_FOLDER_MISSING = "output_folder_missing"
    OUTPUT_FOLDER_NOT_FOUND = "output_folder_not_found"
    FILE_EXISTS = "file_exists"
    INPUT_FILE_MISSING = "input_file_missing"
    INTERNAL_ERROR = "internal_error"
    CHECK_PASSED = "check_passed"
    CHECK_FAILED = "check_failed"
    COUNT_REPORTED = "count_reported"
    CASE_FIELD_PROBLEM = "case_field_problem"
    RATIONALE_LABEL_PROBLEM = "rationale_label_problem"
    LEAK_FOUND = "leak_found"
    LOCK_REFUSED = "lock_refused"
    COMMITMENT_REFUSED = "commitment_refused"