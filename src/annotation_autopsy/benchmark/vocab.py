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


class Sha256Hex(_SafeStr):
    """A SHA-256 value: 64 lowercase hexadecimal characters."""

    _PATTERN = re.compile(r"[0-9a-f]{64}")
    _WHAT = "SHA-256 value"


class ColumnName(_SafeStr):
    """A table column name (a name, never a value): lowercase letters, digits and underscores."""

    _PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")
    _WHAT = "column name"


class RaterId(_SafeStr):
    """A DICES rater identifier (digits only), shown only where a requirement names one, never beside a case."""

    _PATTERN = re.compile(r"[0-9]{1,20}")
    _WHAT = "rater identifier"


class ConversationId(_SafeStr):
    """A DICES conversation identifier (digits only), shown only in family-level lists, never beside a case."""

    _PATTERN = re.compile(r"[0-9]{1,10}")
    _WHAT = "conversation identifier"


class CheckName(_SafeStr):
    """The name of a check, condition or group (lowercase words): never a case value."""

    _PATTERN = re.compile(r"[a-z][a-z0-9_]{0,59}")
    _WHAT = "check name"


class Statistic(_SafeStr):
    """An agreement statistic with four decimals, or ``undefined`` (kappa when expected agreement is 1)."""

    _PATTERN = re.compile(r"-?[01]\.[0-9]{4}|undefined")
    _WHAT = "statistic"


class FieldPath(_SafeStr):
    """A location inside an input file, such as ``families.2.reading``: field names and positions only."""

    _PATTERN = re.compile(r"[A-Za-z0-9_]{1,40}(\.[A-Za-z0-9_]{1,40}){0,7}")
    _WHAT = "field path"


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
    "revision",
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
    UNKNOWN_COLUMN = "unknown_column"
    FROZEN_HASH_DIFFERS = "frozen_hash_differs"
    SOURCE_CSV_MISSING = "source_csv_missing"
    SOURCE_CSV_DIFFERS = "source_csv_differs"
    REPORT_MISSING = "report_missing"
    SOURCE_HASH_FIELD_MISSING = "source_hash_field_missing"
    SOURCE_HASH_DIFFERS = "source_hash_differs"
    HASH_FIELD_MISSING = "hash_field_missing"
    CHECK_COUNT_DIFFERS = "check_count_differs"
    FAILED_CHECK_PRESENT = "failed_check_present"
    TABLE_HASH_DIFFERS = "table_hash_differs"
    DEMOGRAPHIC_COLUMN = "demographic_column"
    TABLE_COUNTS_DIFFER = "table_counts_differ"
    COHORT_COUNTS_DIFFER = "cohort_counts_differ"
    COHORT_OVERLAP = "cohort_overlap"
    CHECK_NAMES_DIFFER = "check_names_differ"
    COHORT_DUPLICATES = "cohort_duplicates"
    COHORT_PARTITION_DIFFERS = "cohort_partition_differs"
    COHORT_HASH_DIFFERS = "cohort_hash_differs"
    DISPUTED_FIELD_UNKNOWN = "disputed_field_unknown"
    POOL_COUNT = "pool_count"
    POOL_THIN = "pool_thin"
    POOL_SHARED = "pool_shared"
    POOL_ASSIGNABLE = "pool_assignable"
    CONVERSATION_UNKNOWN = "conversation_unknown"
    SELECTION_PROBLEM = "selection_problem"
    SELECTION_SHORTFALL = "selection_shortfall"
    CONVERSATION_ALREADY_USED = "conversation_already_used"
    AUTHORING_ENTRY_PROBLEM = "authoring_entry_problem"
    NO_FITTING_RATER = "no_fitting_rater"
    GOLD_KEY_STATUS = "gold_key_status"
    CASE_INPUT_DIFFERS = "case_input_differs"
    ROUND_WRITTEN = "round_written"
    ANSWER_PROBLEM = "answer_problem"
    LOCK_EXISTS = "lock_exists"
    CONFIG_INVALID = "config_invalid"
    FILE_FIELD_INVALID = "file_field_invalid"
    PLAN_VIOLATION = "plan_violation"
    GROUP_VIOLATION = "group_violation"
    PLAN_COUNTS = "plan_counts"
    AGREEMENT_SPLIT = "agreement_split"
    CITATION_AGREEMENT = "citation_agreement"
    ADJUDICATION_STATUS = "adjudication_status"
    RECORD_FIXED = "record_fixed"
    KEY_CASES_DIFFER = "key_cases_differ"
    ENTRY_REFUSED = "entry_refused"
    ROUND_INVALID = "round_invalid"
    FOLDER_NOT_FOUND = "folder_not_found"
    SEAL_CHECK_FAILED = "seal_check_failed"
    SEAL_EXISTS = "seal_exists"
    SEAL_WRITTEN = "seal_written"
    SEAL_MATCH = "seal_match"
    SEAL_MISSING = "seal_missing"
    RESERVE_PROBLEM = "reserve_problem"
    RESERVE_OUTSIDE = "reserve_outside"
    RESERVE_COUNTS = "reserve_counts"
    GOLD_KEY_REFUSED = "gold_key_refused"