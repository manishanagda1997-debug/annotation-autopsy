"""Stage 6 record formats: strict version 1.x models, enums, format identifiers and JSON schemas (design section 4).

Every record has a format identifier and a ``major.minor`` version; only major version 1 is supported. Unknown and
missing fields are refused. Timestamps are whole-second UTC with a trailing ``Z``. References and hashes are 64
lowercase hexadecimal characters. Validation issues name the record format and the field path only, never a value.

This module validates activation, release-evidence and access-log records as contracts. Stage 11 enforces access
controls, access and export logging, retention and cleanup in its app and storage; nothing here claims that a file
is access-controlled, and the release-evidence gate checks presence only, never legal sufficiency.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

# ---------------------------------------------------------------- shared types

HEX64 = r"^[0-9a-f]{64}$"
Ref = Annotated[str, Field(pattern=HEX64)]
Sha256 = Annotated[str, Field(pattern=HEX64)]
Version = Annotated[str, Field(pattern=r"^1\.[0-9]+$")]  # major version 1 only
Text = Annotated[str, Field(min_length=1, max_length=2000)]
Code = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,63}$")]
Count = Annotated[int, Field(ge=0)]

PATTERN_CODES = ("A1", "A2", "A3", "A4", "L1", "L2", "L3", "T1", "T2", "T3", "T4", "T5", "W1", "W2")
PatternCode = Literal["A1", "A2", "A3", "A4", "L1", "L2", "L3", "T1", "T2", "T3", "T4", "T5", "W1", "W2"]
DatasetCode = Literal["crowdspeech", "dices350", "goemotions", "judgmentbench", "measuring_hate_speech", "privacyalign",
                      "simulation"]
SignalType = Literal["stage5_pattern", "model_match"]
Availability = Literal["available", "unavailable", "not_applicable", "insufficient_data"]
TaskExpectation = Literal["expected", "not_expected", "unknown", "unavailable"]
Switch = Literal["true", "false", "unknown"]
OutcomeStatus = Literal["awaiting_human_outcome", "under_investigation", "concern_supported", "concern_not_supported",
                        "inconclusive"]
Outcome = Literal["under_investigation", "concern_supported", "concern_not_supported", "inconclusive"]
FINAL_OUTCOMES = ("concern_supported", "concern_not_supported", "inconclusive")
PersonRole = Literal["qc_member", "reviewer", "project_owner"]
CaseType = Literal["accurate_event_legitimate_explanation", "inappropriate_interpretation",
                   "incorrectly_recorded_or_attributed", "cannot_assess_missing_context"]
ReasonCategory = Literal["permitted_reference_material", "assistive_input", "reading_instructions", "task_design",
                         "collector_fault", "other"]
ChangeKind = Literal["disable_signal", "add_exception", "adjust_threshold"]
Mode = Literal["focus_mode", "ai_tool_mode"]
FocusReason = Literal["document_hidden", "window_blur", "both"]

# The Stage 5 values_json metric allowlist (design section 3.1).
METRIC_ALLOWLIST: dict[str, tuple[str, ...]] = {
    **{p: ("tasks", "tasks_with_signals") for p in ("A1", "A2", "A3", "A4")},
    "L1": ("distinct_labels", "records", "top_label_share"),
    "L3": ("distinct_labels", "records", "top_label_share"),
    "L2": ("agreement", "distinct_labels", "records", "top_label_share"),
    "T1": ("distinct_durations", "records"),
    "T2": ("cv", "distinct_durations", "records"),
    "T3": ("below_threshold", "distinct_durations", "records", "tasks_with_reference"),
    "T4": ("cv", "distinct_durations", "records", "slope"),
    "T5": ("distinct_durations", "long_gaps", "other_gaps", "records", "short_gaps"),
    "W1": ("distinct_reasons", "records", "top_reason_share"),
    "W2": ("distinct_reasons", "records", "top_reason_share"),
}

LIMITATION_STATEMENT = (
    "Each signal describes only what was observed. No signal establishes intent, misconduct, AI use, the source of "
    "any text or a final decision. Legitimate behaviour can match a detector pattern. A missing or non-firing signal "
    "is not a conclusion. Every flag awaits a human outcome.")


def _timestamp(value: str) -> str:
    if not isinstance(value, str) or len(value) != 20 or not value.endswith("Z"):
        raise ValueError("not a whole-second UTC timestamp")
    datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")  # raises ValueError for an impossible date or time
    return value


Timestamp = Annotated[str, Field(min_length=20, max_length=20)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    @field_validator("*", mode="after")
    @classmethod
    def _check_timestamps(cls, value: Any, info: Any) -> Any:  # noqa: ANN401
        name = info.field_name or ""
        if (name.endswith("_at") or name in ("start", "end", "effective_date")) and isinstance(value, str):
            _timestamp(value)
        return value


# ---------------------------------------------------------------- 4.1 to 4.3: report, flag, coverage

class Flag(_Record):
    format_id: Literal["annotation-autopsy-watch-flag"]
    format_version: Version
    flag_ref: Ref
    annotator_ref: Ref
    dataset_code: DatasetCode
    cohort_code: Code
    signal_type: SignalType
    signal_code: PatternCode | None
    rule_version: Code | None
    evidence_refs: list[Ref]
    evidence_metrics: dict[str, float | int]
    task_expectation: TaskExpectation
    supports: Text
    cannot_establish: Text
    outcome_status: OutcomeStatus
    scorer_id: Code | None = None
    match_configuration_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def _signal(self) -> Flag:
        if self.signal_type == "stage5_pattern":
            if self.signal_code is None or self.rule_version is None:
                raise ValueError("a Stage 5 pattern flag needs signal_code and rule_version")
            if not set(self.evidence_metrics) <= set(METRIC_ALLOWLIST[self.signal_code]):
                raise ValueError("evidence_metrics holds a metric outside the allowlist")
            if self.task_expectation != "unavailable":
                raise ValueError("worker-level patterns have unavailable task expectation")
        if self.signal_type == "model_match":
            if self.task_expectation != "unavailable":
                raise ValueError("model-match flags have unavailable task expectation")
            if self.scorer_id is None or self.match_configuration_sha256 is None or self.signal_code is not None:
                raise ValueError("a model-match flag needs scorer_id and match_configuration_sha256 and no pattern code")
            if not {"adjusted_score", "threshold", "comparator_count", "eligible_task_count"} <= set(self.evidence_metrics):
                raise ValueError("a model-match flag needs its score, threshold, comparator count and task count")
        elif self.scorer_id is not None or self.match_configuration_sha256 is not None:
            raise ValueError("only a model-match flag has a scorer")
        return self


class AnnotatorReport(_Record):
    annotator_ref: Ref
    flags: Annotated[list[Flag], Field(min_length=1)]

    @model_validator(mode="after")
    def _same_annotator(self) -> AnnotatorReport:
        if any(f.annotator_ref != self.annotator_ref for f in self.flags):
            raise ValueError("every flag must belong to the annotator of the entry")
        return self


class CoverageRecord(_Record):
    format_id: Literal["annotation-autopsy-watch-coverage"]
    format_version: Version
    dataset_code: DatasetCode
    cohort_code: Code | None
    individual_status: Availability
    reason_code: Code | None
    applicable_pattern_codes: list[PatternCode]
    figures: dict[str, float | int | None]


class SourceEntry(_Record):
    name: Annotated[str, Field(pattern=r"^[A-Za-z0-9_./-]{1,200}$")]  # repository-relative path, never absolute
    sha256: Sha256

    @field_validator("name")
    @classmethod
    def _relative(cls, value: str) -> str:
        if value.startswith("/") or ".." in value.split("/"):
            raise ValueError("source names are repository-relative")
        return value


class SourceManifest(_Record):
    sources: Annotated[list[SourceEntry], Field(min_length=1)]
    rules_version: Code
    evaluation_chain_ref: Sha256


class ModelMatchAvailability(_Record):
    status: Literal["available", "unavailable"]
    reason: Code | None


class Limitations(_Record):
    statement: Text
    stage5_limits: list[Text]

    @field_validator("statement")
    @classmethod
    def _exact(cls, value: str) -> str:
        if value != LIMITATION_STATEMENT:
            raise ValueError("the limitation statement must be the approved text")
        return value


class WatchReport(_Record):
    format_id: Literal["annotation-autopsy-watch-report"]
    format_version: Version
    report_ref: Ref
    salt_version: Code
    created_at: Timestamp
    provenance: Literal["constructed_demonstration"]
    source_manifest: SourceManifest
    dataset_coverage: list[CoverageRecord]
    annotator_reports: list[AnnotatorReport]
    model_match_availability: ModelMatchAvailability
    limitations: Limitations


# ---------------------------------------------------------------- 4.4: task switches and constructed observations

class TaskSwitches(_Record):
    format_id: Literal["annotation-autopsy-watch-task-switches"]
    format_version: Version
    task_ref: Ref
    ai_tools_part_of_task: Switch
    copy_paste_expected: Switch
    outside_editor_allowed: Switch


class FocusInterval(_Record):
    kind: Literal["focus_interval"]
    observation_ref: Ref
    evidence_ref: Ref
    task_ref: Ref | None
    start: Timestamp
    end: Timestamp
    monotonic_duration_ms: Count
    reason: FocusReason
    complete: bool
    task_expectation: TaskExpectation


class ServiceMatch(_Record):
    kind: Literal["service_match"]
    observation_ref: Ref
    evidence_ref: Ref
    task_ref: Ref | None
    service_id: Code
    observed_at: Timestamp
    duration_ms: Count
    list_version: Code
    list_sha256: Sha256
    task_expectation: TaskExpectation


class PasteEvent(_Record):
    kind: Literal["paste_event"]
    observation_ref: Ref
    evidence_ref: Ref
    task_ref: Ref | None
    observed_at: Timestamp
    character_count_before: Count
    character_count_after: Count
    computed_change: int
    task_expectation: TaskExpectation

    @model_validator(mode="after")
    def _change(self) -> PasteEvent:
        if self.computed_change != self.character_count_after - self.character_count_before:
            raise ValueError("computed_change must equal the after count minus the before count")
        return self


Observation = Annotated[FocusInterval | ServiceMatch | PasteEvent, Field(discriminator="kind")]


class ConstructedObservations(_Record):
    format_id: Literal["annotation-autopsy-watch-constructed-observations"]
    format_version: Version
    provenance: Literal["constructed_example"]
    salt_version: Code
    observations: list[Observation]
    unavailable_service_matches: Count


class ServiceEntry(_Record):
    service_id: Code
    domain: Annotated[str, Field(pattern=r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")]  # exact domain
    disclosed_at: Timestamp


class ServiceList(_Record):
    """The separately versioned AI-services-only exact-domain list. Domains live here, never in an event."""

    format_id: Literal["annotation-autopsy-watch-service-list"]
    format_version: Version
    list_version: Code
    published_at: Timestamp
    list_sha256: Sha256  # SHA-256 of the canonical JSON of ``entries``
    entries: Annotated[list[ServiceEntry], Field(min_length=1)]


# ---------------------------------------------------------------- 4.5: outcomes, feedback, rule records

class OutcomeRecord(_Record):
    format_id: Literal["annotation-autopsy-watch-flag-outcome"]
    format_version: Version
    outcome_ref: Ref
    investigation_case_ref: Ref
    flag_ref: Ref | None
    outcome: Outcome
    person_role: PersonRole
    person_ref: Ref
    recorded_at: Timestamp
    written_reason: Text | None
    correction_of_ref: Ref | None

    @model_validator(mode="after")
    def _reason(self) -> OutcomeRecord:
        if (self.outcome in FINAL_OUTCOMES or self.correction_of_ref is not None) and not self.written_reason:
            raise ValueError("a written reason is required for a final outcome and for every correction")
        return self


class EvidenceFeedback(_Record):
    format_id: Literal["annotation-autopsy-watch-evidence-feedback"]
    format_version: Version
    feedback_ref: Ref
    investigation_case_ref: Ref
    evidence_ref: Ref
    flag_ref: Ref | None
    signal_code: PatternCode
    project_ref: Ref
    task_type: Code
    case_type: CaseType
    reason_category: ReasonCategory
    optional_note: Text | None
    qc_member_ref: Ref
    qc_member_name: Annotated[str, Field(pattern=r"^Synthetic [A-Za-z ]{1,60}$")]  # synthetic names only
    recorded_at: Timestamp


class CheckEntry(_Record):
    rule_versions: Annotated[list[Code], Field(min_length=1)]
    evidence_set_ref: Ref
    result: Text
    checked_at: Timestamp


class RuleProposal(_Record):
    format_id: Literal["annotation-autopsy-watch-rule-proposal"]
    format_version: Version
    proposal_ref: Ref
    state: Literal["proposed"]
    change_kind: ChangeKind
    signal_code: PatternCode
    project_ref: Ref
    task_type: Code
    proposed_scope: Code
    reason: Text
    proposer_ref: Ref
    recorded_at: Timestamp
    supporting_feedback_refs: Annotated[list[Ref], Field(min_length=5)]
    distinct_case_count: Annotated[int, Field(ge=5)]
    distinct_qc_member_count: Annotated[int, Field(ge=2)]
    previous_rule_version: Code
    proposed_rule_version: Code
    simulated_check_entry: CheckEntry | None
    fresh_evidence_entry: CheckEntry | None
    effective_date: Timestamp


class RuleChange(_Record):
    format_id: Literal["annotation-autopsy-watch-rule-change"]
    format_version: Version
    change_ref: Ref
    proposal_ref: Ref
    change_kind: ChangeKind
    signal_code: PatternCode
    project_ref: Ref
    task_type: Code
    previous_rule_version: Code
    new_rule_version: Code
    approver_ref: Ref
    approved_at: Timestamp
    effective_date: Timestamp


class RuleDecline(_Record):
    format_id: Literal["annotation-autopsy-watch-rule-decline"]
    format_version: Version
    decline_ref: Ref
    proposal_ref: Ref
    decider_ref: Ref
    decided_at: Timestamp
    reason: Text


class RuleReversal(_Record):
    format_id: Literal["annotation-autopsy-watch-rule-reversal"]
    format_version: Version
    reversal_ref: Ref
    change_ref: Ref
    reason: Text
    author_ref: Ref
    recorded_at: Timestamp
    new_rule_version: Code


# ---------------------------------------------------------------- activation, release evidence, access log

RELEASE_EVIDENCE_FIELDS = (
    "lawful_basis_ref", "purpose_ref", "necessity_and_proportionality_ref", "less_intrusive_options_ref",
    "privacy_assessment_ref", "privacy_assessment_result", "notice_version", "notice_given_at",
    "consultation_ref", "controller_processor_roles_ref", "processing_agreements_ref", "retention_duration",
    "deletion_procedure_ref", "access_controls_ref", "export_controls_ref", "jurisdiction", "legal_review_ref",
    "data_rights_route_ref", "challenge_route_ref", "complaint_route_ref")


class ReleaseEvidence(_Record):
    """Presence-only release gate for one mode. A field may be null; a null required field keeps real use blocked."""

    format_id: Literal["annotation-autopsy-watch-release-evidence"]
    format_version: Version
    release_evidence_ref: Ref
    project_ref: Ref
    mode: Mode
    lawful_basis_ref: Ref | None
    purpose_ref: Ref | None
    necessity_and_proportionality_ref: Ref | None
    less_intrusive_options_ref: Ref | None
    privacy_assessment_ref: Ref | None
    privacy_assessment_result: Text | None
    notice_version: Code | None
    notice_given_at: Timestamp | None
    consultation_ref: Ref | None
    consultation_not_done_reason: Text | None
    controller_processor_roles_ref: Ref | None
    processing_agreements_ref: Ref | None
    retention_duration: Code | None
    deletion_procedure_ref: Ref | None
    access_controls_ref: Ref | None
    export_controls_ref: Ref | None
    jurisdiction: Code | None
    legal_review_ref: Ref | None
    data_rights_route_ref: Ref | None
    challenge_route_ref: Ref | None
    complaint_route_ref: Ref | None
    international_transfer_applies: Literal["yes", "no", "unknown"]
    international_transfer_assessment_ref: Ref | None


def release_gate_problems(evidence: ReleaseEvidence) -> list[str]:
    """Names of missing required fields. An empty list means presence only; it never means legal sufficiency.

    Consultation is present when either its reference or a documented reason it did not happen is given. An
    international transfer assessment is required when a transfer applies or it is unknown whether one applies.
    """
    missing = [name for name in RELEASE_EVIDENCE_FIELDS if name != "consultation_ref" and getattr(evidence, name) is None]
    if evidence.consultation_ref is None and evidence.consultation_not_done_reason is None:
        missing.append("consultation_ref")
    if evidence.international_transfer_applies != "no" and evidence.international_transfer_assessment_ref is None:
        missing.append("international_transfer_assessment_ref")
    return sorted(missing)


class ActivationRecord(_Record):
    format_id: Literal["annotation-autopsy-watch-activation"]
    format_version: Version
    project_ref: Ref
    mode: Mode
    activating_owner_ref: Ref
    activated_at: Timestamp
    notice_version: Code
    release_evidence_ref: Ref


def activation_problems(activation: ActivationRecord, evidence: ReleaseEvidence | None) -> list[str]:
    """Activation needs release evidence for the same project and mode, with every required field present."""
    if evidence is None or evidence.release_evidence_ref != activation.release_evidence_ref:
        return ["release_evidence_ref"]
    problems = [] if (evidence.project_ref, evidence.mode) == (activation.project_ref, activation.mode) else ["mode_or_project"]
    if evidence.notice_version != activation.notice_version:
        problems.append("notice_version")
    return problems + release_gate_problems(evidence)


class AccessLogRecord(_Record):
    format_id: Literal["annotation-autopsy-watch-access-log"]
    format_version: Version
    access_ref: Ref
    actor_ref: Ref
    action: Literal["read", "export", "write", "cleanup_started", "cleanup_completed", "stale_lock_taken_over"]
    record_refs: list[Ref]
    recorded_at: Timestamp
    export_scope: Code | None


# ---------------------------------------------------------------- model-match score contract (unit tests only)

class ScoreCandidate(_Record):
    annotator_ref: Ref
    adjusted_score: float
    eligible_task_count: Count
    min_other_annotators: Count


class ScoreInput(_Record):
    format_id: Literal["annotation-autopsy-watch-score-input"]
    format_version: Version
    dataset_code: DatasetCode
    cohort_code: Code
    task_type: Code
    scorer_id: Code
    scorer_sha256: Sha256
    match_configuration_sha256: Sha256
    candidates: list[ScoreCandidate]


# ---------------------------------------------------------------- manifest

class ManifestFile(_Record):
    name: Annotated[str, Field(pattern=r"^[a-z_]+\.(json|md)$")]
    sha256: Sha256
    provenance: Literal["constructed_demonstration", "constructed_example"]


class Manifest(_Record):
    format_id: Literal["annotation-autopsy-watch-manifest"]
    format_version: Version
    created_at: Timestamp
    files: Annotated[list[ManifestFile], Field(min_length=1)]
    sources: Annotated[list[SourceEntry], Field(min_length=1)]


# ---------------------------------------------------------------- Stage 13: live activity recorder

def _whole_second_end(start: str, duration_ms: int) -> str:
    """The start plus the duration, cut down to a whole second (timestamps carry whole seconds only)."""
    moment = datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ")
    return (moment + timedelta(seconds=duration_ms // 1000)).strftime("%Y-%m-%dT%H:%M:%SZ")


class LiveEventEnvelope(_Record):
    """One live event: an unchanged observation plus the session, provenance and completeness it does not hold."""

    format_id: Literal["annotation-autopsy-watch-live-event-envelope"]
    format_version: Version
    envelope_ref: Ref
    session_ref: Ref
    provenance: Literal["own_live_session"]
    event_id: Code
    complete: bool
    last_confirmed_at: Timestamp | None
    observation: Observation

    @model_validator(mode="after")
    def _completeness(self) -> LiveEventEnvelope:
        obs = self.observation
        if self.complete:
            if self.last_confirmed_at is not None:
                raise ValueError("last_confirmed_at must be null when complete is true")
            if isinstance(obs, FocusInterval) and not obs.complete:
                raise ValueError("the focus interval and the envelope must agree on completeness")
            return self
        if self.last_confirmed_at is None:
            raise ValueError("last_confirmed_at is required when complete is false")
        if isinstance(obs, PasteEvent):
            raise ValueError("a paste event is always complete")
        if isinstance(obs, FocusInterval):
            if obs.complete:
                raise ValueError("the focus interval and the envelope must agree on completeness")
            end = obs.end
        else:
            end = _whole_second_end(obs.observed_at, obs.duration_ms)
        if end != self.last_confirmed_at:
            raise ValueError("an incomplete observation must end at last_confirmed_at")
        return self


class PracticeDemoTiming(_Record):
    """Start and submit time of one practice task. Demo only; never part of an observation or an envelope."""

    format_id: Literal["annotation-autopsy-watch-practice-demo-timing"]
    format_version: Version
    timing_ref: Ref
    task_ref: Ref
    started_at: Timestamp
    submitted_at: Timestamp | None


# ---------------------------------------------------------------- registry and plain validation

FORMATS: dict[str, type[_Record]] = {
    "annotation-autopsy-watch-report": WatchReport,
    "annotation-autopsy-watch-flag": Flag,
    "annotation-autopsy-watch-coverage": CoverageRecord,
    "annotation-autopsy-watch-task-switches": TaskSwitches,
    "annotation-autopsy-watch-constructed-observations": ConstructedObservations,
    "annotation-autopsy-watch-service-list": ServiceList,
    "annotation-autopsy-watch-flag-outcome": OutcomeRecord,
    "annotation-autopsy-watch-evidence-feedback": EvidenceFeedback,
    "annotation-autopsy-watch-rule-proposal": RuleProposal,
    "annotation-autopsy-watch-rule-change": RuleChange,
    "annotation-autopsy-watch-rule-decline": RuleDecline,
    "annotation-autopsy-watch-rule-reversal": RuleReversal,
    "annotation-autopsy-watch-release-evidence": ReleaseEvidence,
    "annotation-autopsy-watch-activation": ActivationRecord,
    "annotation-autopsy-watch-access-log": AccessLogRecord,
    "annotation-autopsy-watch-score-input": ScoreInput,
    "annotation-autopsy-watch-manifest": Manifest,
    "annotation-autopsy-watch-live-event-envelope": LiveEventEnvelope,
    "annotation-autopsy-watch-practice-demo-timing": PracticeDemoTiming,
}


class FormatError(ValueError):
    """A record that breaks its format. The message names the format and field paths only, never a value."""

    def __init__(self, format_id: str, issues: list[str]) -> None:
        self.format_id, self.issues = format_id, issues
        super().__init__(f"{format_id}: " + "; ".join(issues))


def plain_issues(error: ValidationError) -> list[str]:
    """Each issue as ``field.path: error type``, without the input value or the pydantic message."""
    return sorted({(".".join(str(p) for p in e["loc"]) or "record") + ": " + e["type"] for e in error.errors()})


def validate_record(data: Any) -> _Record:  # noqa: ANN401
    """Validate one record by its ``format_id``. Raises FormatError with plain issues."""
    if not isinstance(data, dict) or not isinstance(data.get("format_id"), str) or data["format_id"] not in FORMATS:
        raise FormatError("unknown", ["format_id: unknown_or_missing"])
    model = FORMATS[data["format_id"]]
    try:
        return model.model_validate(data)
    except ValidationError as error:
        raise FormatError(data["format_id"], plain_issues(error)) from None


def json_schemas() -> dict[str, dict[str, Any]]:
    """The published JSON schema of every format, keyed by format identifier (the Stage 11 contract)."""
    return {name: model.model_json_schema() for name, model in sorted(FORMATS.items())}
