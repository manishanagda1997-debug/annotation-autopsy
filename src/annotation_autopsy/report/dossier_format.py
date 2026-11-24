"""Dossier format, version 1.0: constants, enumerations and strict models.

The tables in ``.kiro/specs/investigation-app/design.md`` (sections 5.1 to 5.6) are the source of
the contents. The models hold types, ranges, patterns and enumerations. Cross-field rules live in
``dossier_validate``. This module imports no UI library.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StringConstraints, model_validator

# ---------------------------------------------------------------- identifiers and limits

FORMAT_ID = "annotation-autopsy-dossier"
FIRST_VERSION = "1.0"
SUPPORTED_MAJORS: tuple[str, ...] = ("1",)
APP_MINOR = 0

MAX_DOSSIER_BYTES = 2 * 1024 * 1024
MAX_IDENTIFIER_LENGTH = 128
MAX_TEXT_LENGTH = 20_000

IDENTIFIER_PATTERN = r"^[A-Za-z0-9._:-]{1,128}$"
TIMESTAMP_PATTERN = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
HEX64_PATTERN = r"^[0-9a-fA-F]{64}$"
VERSION_PATTERN = r"^[0-9]+\.[0-9]+$"

# ---------------------------------------------------------------- enumerations (design 5.3 to 5.6)

OUTCOMES: tuple[str, ...] = ("supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence")
CARD_TYPES: tuple[str, ...] = ("guideline", "peer_expert_reference", "timing_anomaly")
AVAILABILITY_VALUES: tuple[str, ...] = ("available", "partially_available", "unavailable")
DIRECTIONS: tuple[str, ...] = ("supports_reviewer_reason", "contradicts_reviewer_reason", "context_only")
CLAUSE_ROLES: tuple[str, ...] = ("applicable_rule", "exception", "conflicting_rule", "ambiguous_wording")
REFERENCE_KINDS: tuple[str, ...] = ("same_task", "identified_benchmark")
MATCH_VALUES: tuple[str, ...] = ("yes", "no", "not_comparable")
DURATION_BASES: tuple[str, ...] = ("recorded_duration", "start_completion_events", "none")
COMPARISONS: tuple[str, ...] = ("below_reference_range", "within_reference_range", "above_reference_range", "not_compared")
UNITS: tuple[str, ...] = ("ms", "s")
GUIDELINE_STATUSES: tuple[str, ...] = ("found", "version_not_found", "manifest_missing", "not_provided")
GENERATOR_KINDS: tuple[str, ...] = ("investigation_engine", "constructed_sample")
PROVENANCE_KINDS: tuple[str, ...] = ("constructed_demonstration", "public_dataset_demonstration", "user_supplied")
RECORD_AVAILABILITY: tuple[str, ...] = ("available", "unavailable", "ambiguous")
DECISION_CLASSES: tuple[str, ...] = ("accepted", "rejected", "disputed")
REASON_CATEGORIES: tuple[str, ...] = ("time_related", "not_time_related")
RECOMMENDED_ACTIONS: tuple[str, ...] = (
    "check_guideline_clause",
    "request_more_evidence",
    "discuss_with_reviewer",
    "refer_for_second_review",
    "no_further_action",
)

PART_CODES: dict[str, tuple[str, ...]] = {
    "guideline": ("guideline_version", "applicable_clauses"),
    "peer_expert_reference": ("peer_reference", "expert_reference"),
    "timing_anomaly": ("short_duration", "timing_variation", "submission_intervals", "unusual_gaps"),
}

# Reason codes that a dossier may carry. ``decision_value_unmapped`` and ``timing_elapsed_notice``
# are message-catalogue keys only and never appear in a dossier.
REASON_CODES: tuple[str, ...] = (
    "qc_sidecar_missing",
    "qc_join_ambiguous",
    "qc_no_matching_record",
    "timing_data_unavailable",
    "timing_single_submission",
    "timing_no_reference_data",
    "guideline_version_not_found",
    "guideline_manifest_missing",
    "guideline_no_applicable_clause",
    "peer_expert_no_data",
    "peer_expert_benchmark_not_relevant",
    "peer_data_missing",
    "expert_data_missing",
)

# Reason codes of the reviewer record, by its availability.
REVIEWER_REASON_CODES: dict[str, tuple[str, ...]] = {
    "unavailable": ("qc_sidecar_missing", "qc_no_matching_record"),
    "ambiguous": ("qc_join_ambiguous",),
}

# Part codes that may carry each card reason code (design 5.6, "Allowed codes per context").
REASON_CODE_PARTS: dict[str, tuple[str, ...]] = {
    "guideline_version_not_found": PART_CODES["guideline"],
    "guideline_manifest_missing": PART_CODES["guideline"],
    "guideline_no_applicable_clause": ("applicable_clauses",),
    "peer_expert_no_data": PART_CODES["peer_expert_reference"],
    "peer_expert_benchmark_not_relevant": PART_CODES["peer_expert_reference"],
    "peer_data_missing": ("peer_reference",),
    "expert_data_missing": ("expert_reference",),
    "timing_data_unavailable": PART_CODES["timing_anomaly"],
    "timing_single_submission": ("timing_variation", "submission_intervals", "unusual_gaps"),
    "timing_no_reference_data": PART_CODES["timing_anomaly"],
}

# ---------------------------------------------------------------- version handling (design 5.2)

_VERSION = re.compile(VERSION_PATTERN)


def parse_format_version(value: object) -> tuple[int, int] | None:
    """``(major, minor)`` for a string of the form ``MAJOR.MINOR``, otherwise ``None``."""
    if not isinstance(value, str) or _VERSION.fullmatch(value) is None:
        return None
    major, minor = value.split(".")
    return int(major), int(minor)


VersionClass = Literal["missing", "malformed", "unsupported_major", "newer_minor", "ok"]


def classify_version(value: object, supported_majors: tuple[str, ...] = SUPPORTED_MAJORS, app_minor: int = APP_MINOR) -> VersionClass:
    """Classify a format version as in the behaviour table of design 5.2."""
    if value is None:
        return "missing"
    parsed = parse_format_version(value)
    if parsed is None:
        return "malformed"
    major, minor = parsed
    if str(major) not in supported_majors:
        return "unsupported_major"
    return "newer_minor" if minor > app_minor else "ok"


# ---------------------------------------------------------------- field types


def _check_timestamp(value: str) -> str:
    """The pattern gives the shape. ``strptime`` rejects impossible dates (rule S6).

    The error text starts with a tag (``timestamp_format``, ``timestamp_date``) that the validator reads.
    """
    if re.fullmatch(TIMESTAMP_PATTERN, value) is None:
        raise ValueError("timestamp_format: must look like 2026-01-15T10:00:00Z")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as error:
        raise ValueError("timestamp_date: must be a real UTC date and time") from error
    return value


Identifier = Annotated[str, StringConstraints(pattern=IDENTIFIER_PATTERN)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_IDENTIFIER_LENGTH)]
Text = Annotated[str, StringConstraints(max_length=MAX_TEXT_LENGTH)]
Timestamp = Annotated[str, AfterValidator(_check_timestamp)]
Hex64 = Annotated[str, StringConstraints(pattern=HEX64_PATTERN)]
Version = Annotated[str, StringConstraints(pattern=VERSION_PATTERN)]
Number = StrictInt | StrictFloat
Count = Annotated[int, Field(ge=0)]
PositiveCount = Annotated[int, Field(ge=1)]

# Literal types are written out so that the generated JSON Schema carries each enumeration.
Outcome = Literal["supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence"]
Availability = Literal["available", "partially_available", "unavailable"]
Direction = Literal["supports_reviewer_reason", "contradicts_reviewer_reason", "context_only"]
ClauseRole = Literal["applicable_rule", "exception", "conflicting_rule", "ambiguous_wording"]
ReasonCode = Literal[
    "qc_sidecar_missing",
    "qc_join_ambiguous",
    "qc_no_matching_record",
    "timing_data_unavailable",
    "timing_single_submission",
    "timing_no_reference_data",
    "guideline_version_not_found",
    "guideline_manifest_missing",
    "guideline_no_applicable_clause",
    "peer_expert_no_data",
    "peer_expert_benchmark_not_relevant",
    "peer_data_missing",
    "expert_data_missing",
]
Action = Literal["check_guideline_clause", "request_more_evidence", "discuss_with_reviewer", "refer_for_second_review", "no_further_action"]
DecisionClass = Literal["accepted", "rejected", "disputed"]
ReasonCategory = Literal["time_related", "not_time_related"]


class StrictModel(BaseModel):
    """Base of every format model: strict types, unknown keys refused, immutable."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


# ---------------------------------------------------------------- common objects


class Generator(StrictModel):
    kind: Literal["investigation_engine", "constructed_sample"]
    name: ShortText
    version: ShortText


class Provenance(StrictModel):
    kind: Literal["constructed_demonstration", "public_dataset_demonstration", "user_supplied"]
    statement: Annotated[str, StringConstraints(min_length=1, max_length=MAX_TEXT_LENGTH)]


class Submission(StrictModel):
    answer_text: Text
    submitted_at: Timestamp | None


class Case(StrictModel):
    task_id: Identifier
    annotation_id: Identifier | None
    worker_ref: Identifier | None = None
    task_type: Text | None = None
    submission: Submission


class GuidelineRef(StrictModel):
    status: Literal["found", "version_not_found", "manifest_missing", "not_provided"]
    requested_version: Text | None
    resolved_version: Text | None
    source_file: Text | None
    source_file_sha256: Hex64 | None = None


class ReviewerRecord(StrictModel):
    availability: Literal["available", "unavailable", "ambiguous"]
    reason_code: ReasonCode | None
    reviewer_id: ShortText | None
    reviewer_decision: ShortText | None
    decision_class: DecisionClass | None
    reviewer_reason: Text | None
    guideline_version: ShortText | None
    reviewed_at: Timestamp | None
    reason_category: ReasonCategory | None
    reason_category_source: ShortText | None
    ambiguous_match_count: Annotated[int, Field(ge=2)] | None = None


class EvidenceRef(StrictModel):
    card_id: Identifier
    finding_id: Identifier | None
    note: Text | None


class MissingItem(StrictModel):
    item_id: Identifier
    description: Text
    related_card_id: Identifier | None
    reason_code: ReasonCode | None


class RecommendedAction(StrictModel):
    action: Action
    note: Text | None


class SystemAssessment(StrictModel):
    assessment_status: str
    provisional_outcome: Outcome
    outcome_summary: Text
    supporting_evidence: list[EvidenceRef]
    contradicting_evidence: list[EvidenceRef]
    context_evidence: list[EvidenceRef]
    missing_information: list[MissingItem]
    recommended_human_action: RecommendedAction


# ---------------------------------------------------------------- evidence cards


class Finding(StrictModel):
    finding_id: Identifier
    part: ShortText
    text: Text
    direction: Direction


class UnavailablePart(StrictModel):
    part: ShortText
    reason_code: ReasonCode
    missing_inputs: list[Text]
    detail: Text | None


class Clause(StrictModel):
    clause_id: ShortText
    role: ClauseRole
    text: Annotated[str, StringConstraints(min_length=1, max_length=MAX_TEXT_LENGTH)]
    text_sha256: Hex64
    source_file: Text
    line_start: PositiveCount
    line_end: PositiveCount
    source_tag: Text | None = None
    applies_because: Text

    @model_validator(mode="after")
    def _line_order(self) -> Clause:
        if self.line_end < self.line_start:
            raise ValueError("range_order: line_end must not be smaller than line_start")
        return self


class GuidelineDetail(StrictModel):
    guideline_version: ShortText
    clauses: list[Clause]


class Benchmark(StrictModel):
    benchmark_id: Identifier
    name: Text
    relevance_statement: Text
    relevant_to_task: bool


class AnswerCount(StrictModel):
    answer: ShortText
    count: Count


class LabelCount(StrictModel):
    label: ShortText
    count: Count


class PeerStats(StrictModel):
    rater_count: PositiveCount
    answer_counts: list[AnswerCount]
    agreeing_with_submission: Count
    compared: PositiveCount


class ExpertStats(StrictModel):
    expert_label_count: PositiveCount
    label_counts: list[LabelCount]
    matches_submission: Literal["yes", "no", "not_comparable"]


class PeerExpertDetail(StrictModel):
    reference_kind: Literal["same_task", "identified_benchmark"]
    benchmark: Benchmark | None
    peer: PeerStats | None
    expert: ExpertStats | None


class HistoryWindow(StrictModel):
    worker_task_count: Count
    task_type: ShortText | None


class TimingReference(StrictModel):
    reference_id: Identifier
    description: Text
    task_type: ShortText
    record_count: PositiveCount


class Observation(StrictModel):
    observation_id: Identifier
    part: ShortText
    description: Text
    measured_value: Number | None
    unit: Literal["ms", "s"] | None
    reference_value: Number | None
    comparison: Literal["below_reference_range", "within_reference_range", "above_reference_range", "not_compared"]


class TimingDetail(StrictModel):
    duration_basis: Literal["recorded_duration", "start_completion_events", "none"]
    history_window: HistoryWindow
    reference: TimingReference | None
    observations: list[Observation]


class _CardBase(StrictModel):
    card_id: Identifier
    title: Text
    availability: Availability
    summary: Text | None
    what_it_supports: list[Text]
    cannot_establish: list[Text]
    findings: list[Finding]
    unavailable_parts: list[UnavailablePart]


class GuidelineCard(_CardBase):
    card_type: Literal["guideline"]
    detail: GuidelineDetail | None


class PeerExpertCard(_CardBase):
    card_type: Literal["peer_expert_reference"]
    detail: PeerExpertDetail | None


class TimingCard(_CardBase):
    card_type: Literal["timing_anomaly"]
    detail: TimingDetail | None


Card = Annotated[GuidelineCard | PeerExpertCard | TimingCard, Field(discriminator="card_type")]


# ---------------------------------------------------------------- the dossier


class Dossier(StrictModel):
    format_id: Literal["annotation-autopsy-dossier"]
    dossier_format_version: Version
    dossier_id: Identifier
    generated_at: Timestamp
    generator: Generator
    data_provenance: Provenance
    case: Case
    guideline_ref: GuidelineRef
    reviewer_record: ReviewerRecord
    system_assessment: SystemAssessment
    evidence_cards: list[Card]
    notes: list[Text] | None = None


def dossier_json_schema() -> dict[str, Any]:
    """JSON Schema of the dossier format, generated from the models."""
    return Dossier.model_json_schema()
