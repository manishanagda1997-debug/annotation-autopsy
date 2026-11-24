"""Validator of the dossier format (design 5.2, 5.8): rules S1 to S9, C1 to C19 and W1 to W3.

``validate_dossier_bytes`` takes the exact bytes of a dossier file and returns a ``ValidationResult``.
A refused file carries no parsed dossier, so nothing of it can be shown. The validator never reads
the file system: the guideline text for rule W2 arrives through an injected lookup. This module imports
no UI library.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from annotation_autopsy.report.dossier_format import (
    APP_MINOR,
    CARD_TYPES,
    FORMAT_ID,
    MAX_DOSSIER_BYTES,
    PART_CODES,
    REASON_CODE_PARTS,
    REVIEWER_REASON_CODES,
    SUPPORTED_MAJORS,
    Dossier,
    GuidelineCard,
    PeerExpertCard,
    TimingCard,
    classify_version,
)
from annotation_autopsy.report.forbidden_keys import KeyPath, demographic_key_paths, human_decision_key_paths
from annotation_autopsy.report.validation_common import (
    ErrorKind,
    Issue,
    load_json_object,
    map_model_errors,
    plain_path,
    prune,
    sort_issues,
)

__all__ = ["GuidelineLookup", "Issue", "ValidationResult", "plain_path", "validate_dossier_bytes", "validate_dossier_object"]

GuidelineLookup = Callable[[str], Sequence[str] | None]

CARD_NAMES = {
    "guideline": "guideline evidence",
    "peer_expert_reference": "peer and expert reference",
    "timing_anomaly": "timing anomaly analysis",
}
_CARD_TAGS = frozenset(CARD_TYPES)

AnyCard = GuidelineCard | PeerExpertCard | TimingCard


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating one dossier. ``dossier`` is set only when no error was found."""

    dossier: Dossier | None
    issues: tuple[Issue, ...]
    notices: tuple[str, ...] = ()
    absent_optional_fields: tuple[str, ...] = ()

    @property
    def errors(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity == "error")

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity == "warning")

    @property
    def ok(self) -> bool:
        return not self.errors


def _refuse(*issues: Issue) -> ValidationResult:
    return ValidationResult(None, sort_issues(issues))


def _s_code(kind: ErrorKind, path: KeyPath) -> str:
    return {"missing": "S4", "type": "S4", "value": "S4", "length_range": "S5", "pattern": "S5", "timestamp": "S6", "unknown_key": "S7"}[kind]


# ---------------------------------------------------------------- entry points


def validate_dossier_bytes(data: bytes, *, app_minor: int = APP_MINOR, guideline_lookup: GuidelineLookup | None = None) -> ValidationResult:
    """Validate the exact bytes of a dossier file."""
    obj, issue = load_json_object(data, MAX_DOSSIER_BYTES, "S1", "E1", "file")
    if issue is not None or obj is None:
        return _refuse(*(i for i in (issue,) if i is not None))
    return validate_dossier_object(obj, app_minor=app_minor, guideline_lookup=guideline_lookup)


def validate_dossier_object(obj: dict[str, Any], *, app_minor: int = APP_MINOR, guideline_lookup: GuidelineLookup | None = None) -> ValidationResult:
    """Validate a parsed JSON object. Steps run in the order S2, S3, S8 and S9, S4 to S7, C, W."""
    if obj.get("format_id") != FORMAT_ID:
        return _refuse(Issue("S2", ("format_id",), "This file is not a dossier: its format_id is missing or wrong.", "error", "E1"))
    version = obj.get("dossier_format_version")
    version_class = classify_version(version, SUPPORTED_MAJORS, app_minor)
    if version_class in {"missing", "malformed"}:
        return _refuse(Issue("S3", ("dossier_format_version",), "The format version is missing or not written as MAJOR.MINOR, for example 1.0.", "error", "E2"))
    if version_class == "unsupported_major":
        supported = ", ".join(f"{major}.x" for major in SUPPORTED_MAJORS)
        return _refuse(Issue("S3", ("dossier_format_version",), f"Version found: {version}. This app reads version {supported}.", "error", "E3"))
    newer_minor = version_class == "newer_minor"

    issues: list[Issue] = []
    flagged: set[KeyPath] = set()
    for path in demographic_key_paths(obj):
        flagged.add(path)
        issues.append(Issue("S8", path, f"{plain_path(path)}: the format has no field of this kind and the key is refused.", "error", "E4"))
    for path in human_decision_key_paths(obj):
        flagged.add(path)
        issues.append(Issue("S9", path, f"{plain_path(path)}: a dossier holds no human decision. Decisions are stored in separate decision files.", "error", "E4"))

    model, model_issues, unknown = _parse_model(obj, flagged)
    issues.extend(model_issues)
    if newer_minor:
        if not model_issues and not flagged and unknown:
            model, model_issues, unknown = _parse_model(prune(obj, unknown), flagged)
            issues.extend(model_issues)
    else:
        for path in unknown:
            issues.append(Issue("S7", path, f"{plain_path(path)}: this key is not part of the format.", "error", "E4"))

    notices: tuple[str, ...] = ()
    if newer_minor:
        notices = ("N1",)
        issues.append(Issue("W1", (), "This dossier uses a newer minor version than this app. Some optional fields are not shown.", "warning"))

    absent: tuple[str, ...] = ()
    if model is not None and not any(i.severity == "error" for i in issues):
        issues.extend(_part_code_issues(model))
        for rule in _CROSS_FIELD_RULES:
            issues.extend(rule(model))
        issues.extend(_w2_text_differs(model, guideline_lookup))
        absent = _absent_optional_fields(model)

    ordered = sort_issues(issues)
    ok = not any(i.severity == "error" for i in ordered)
    return ValidationResult(model if ok else None, ordered, notices, absent if ok else ())


def _parse_model(obj: dict[str, Any], flagged: set[KeyPath]) -> tuple[Dossier | None, list[Issue], list[KeyPath]]:
    try:
        return Dossier.model_validate(obj), [], []
    except ValidationError as exc:
        issues, unknown = map_model_errors(exc, classify=_s_code, error_view="E4", card_tags=_CARD_TAGS, flagged=flagged)
        return None, issues, unknown


# ---------------------------------------------------------------- helpers for cross-field rules


def _c(code: str, path: KeyPath, message: str) -> Issue:
    return Issue(code, path, message, "error", "E5")


def _card(d: Dossier, card_type: str) -> AnyCard | None:
    return next((c for c in d.evidence_cards if c.card_type == card_type), None)


def _card_index(d: Dossier, card: AnyCard) -> int:
    return next(i for i, c in enumerate(d.evidence_cards) if c is card)


def _card_path(d: Dossier, card: AnyCard) -> KeyPath:
    return ("evidence_cards", _card_index(d, card))


# ---------------------------------------------------------------- S4 part codes (value allowed for the card type)


def _part_code_issues(d: Dossier) -> list[Issue]:
    issues: list[Issue] = []
    for i, card in enumerate(d.evidence_cards):
        allowed = PART_CODES[card.card_type]
        name = CARD_NAMES[card.card_type]
        for j, finding in enumerate(card.findings):
            if finding.part not in allowed:
                issues.append(Issue("S4", ("evidence_cards", i, "findings", j, "part"), f"The part '{finding.part}' is not a part of the {name} card.", "error", "E4"))
        for j, part in enumerate(card.unavailable_parts):
            if part.part not in allowed:
                issues.append(Issue("S4", ("evidence_cards", i, "unavailable_parts", j, "part"), f"The part '{part.part}' is not a part of the {name} card.", "error", "E4"))
        if isinstance(card, TimingCard) and card.detail is not None:
            for j, observation in enumerate(card.detail.observations):
                if observation.part not in allowed:
                    issues.append(Issue("S4", ("evidence_cards", i, "detail", "observations", j, "part"), f"The part '{observation.part}' is not a part of the {name} card.", "error", "E4"))
    return issues


# ---------------------------------------------------------------- cross-field rules C1 to C19


def _c1(d: Dossier) -> list[Issue]:
    issues: list[Issue] = []
    counts = Counter(card.card_type for card in d.evidence_cards)
    for card_type in CARD_TYPES:
        if counts[card_type] != 1:
            issues.append(_c("C1", ("evidence_cards",), f"Expected exactly one {CARD_NAMES[card_type]} card but found {counts[card_type]}."))
    seen_cards: set[str] = set()
    for i, card in enumerate(d.evidence_cards):
        if card.card_id in seen_cards:
            issues.append(_c("C1", ("evidence_cards", i, "card_id"), f"The card id '{card.card_id}' is used by more than one card."))
        seen_cards.add(card.card_id)
        seen_findings: set[str] = set()
        for j, finding in enumerate(card.findings):
            if finding.finding_id in seen_findings:
                issues.append(_c("C1", ("evidence_cards", i, "findings", j, "finding_id"), f"The finding id '{finding.finding_id}' is used twice in one card."))
            seen_findings.add(finding.finding_id)
    return issues


def _benchmark_only_detail(card: AnyCard) -> bool:
    """The one detail an unavailable card may keep: a peer and expert card that names a benchmark it did not use."""
    detail = getattr(card, "detail", None)
    return (
        isinstance(card, PeerExpertCard)
        and detail is not None
        and detail.benchmark is not None
        and not detail.benchmark.relevant_to_task
        and detail.peer is None
        and detail.expert is None
    )


def _c2(d: Dossier) -> list[Issue]:
    issues: list[Issue] = []
    for i, card in enumerate(d.evidence_cards):
        base: KeyPath = ("evidence_cards", i)
        name = CARD_NAMES[card.card_type]
        if card.availability == "available":
            if card.unavailable_parts:
                issues.append(_c("C2", (*base, "unavailable_parts"), f"The {name} card is marked available but lists unavailable parts."))
        elif card.availability == "unavailable":
            if card.findings:
                issues.append(_c("C2", (*base, "findings"), f"The {name} card is marked unavailable but still shows findings."))
            if card.detail is not None and not _benchmark_only_detail(card):
                issues.append(_c("C2", (*base, "detail"), f"The {name} card is marked unavailable but still holds detail."))
            if card.summary is not None:
                issues.append(_c("C2", (*base, "summary"), f"The {name} card is marked unavailable but still has a summary."))
            listed = {part.part for part in card.unavailable_parts}
            for part in PART_CODES[card.card_type]:
                if part not in listed:
                    issues.append(_c("C2", (*base, "unavailable_parts"), f"The {name} card is marked unavailable but does not list the part '{part}'."))
        else:
            if not card.unavailable_parts:
                issues.append(_c("C2", (*base, "unavailable_parts"), f"The {name} card is marked partly available but lists no unavailable part."))
            if not card.findings and card.detail is None:
                issues.append(_c("C2", (*base, "findings"), f"The {name} card is marked partly available but shows no finding or detail."))
    return issues


def _c3(d: Dossier) -> list[Issue]:
    issues: list[Issue] = []
    for i, card in enumerate(d.evidence_cards):
        name = CARD_NAMES[card.card_type]
        if not card.cannot_establish:
            issues.append(_c("C3", ("evidence_cards", i, "cannot_establish"), f"The {name} card does not say what its evidence cannot establish."))
        if card.availability != "unavailable" and not card.what_it_supports:
            issues.append(_c("C3", ("evidence_cards", i, "what_it_supports"), f"The {name} card does not say what its evidence supports."))
    return issues


_DIRECTION_LISTS = {
    "supports_reviewer_reason": "supporting_evidence",
    "contradicts_reviewer_reason": "contradicting_evidence",
    "context_only": "context_evidence",
}


def _c4(d: Dossier) -> list[Issue]:
    issues: list[Issue] = []
    cards = {card.card_id: card for card in d.evidence_cards}
    used: set[tuple[str, str]] = set()
    assessment = d.system_assessment
    for list_name in ("supporting_evidence", "contradicting_evidence", "context_evidence"):
        for k, ref in enumerate(getattr(assessment, list_name)):
            path: KeyPath = ("system_assessment", list_name, k)
            card = cards.get(ref.card_id)
            if card is None:
                issues.append(_c("C4", path, f"The reference points to the card '{ref.card_id}', which does not exist."))
                continue
            if ref.finding_id is None:
                continue
            finding = next((f for f in card.findings if f.finding_id == ref.finding_id), None)
            if finding is None:
                issues.append(_c("C4", path, f"The reference points to the finding '{ref.finding_id}', which does not exist in that card."))
                continue
            key = (ref.card_id, ref.finding_id)
            if key in used:
                issues.append(_c("C4", path, f"The finding '{ref.finding_id}' appears in more than one evidence list."))
            used.add(key)
            if _DIRECTION_LISTS[finding.direction] != list_name:
                issues.append(_c("C4", path, f"The finding '{ref.finding_id}' has direction '{finding.direction}' but is listed under {list_name.replace('_', ' ')}."))
    return issues


def _c5(d: Dossier) -> list[Issue]:
    issues: list[Issue] = []
    for i, card in enumerate(d.evidence_cards):
        if isinstance(card, PeerExpertCard):
            for j, finding in enumerate(card.findings):
                if finding.direction != "context_only":
                    issues.append(_c("C5", ("evidence_cards", i, "findings", j, "direction"), "Peer and expert findings are context only. They cannot support or contradict the reviewer's reason."))
    return issues


def _c6(d: Dossier) -> list[Issue]:
    if d.system_assessment.provisional_outcome != "supported":
        return []
    guideline = _card(d, "guideline")
    path: KeyPath = ("system_assessment", "provisional_outcome")
    if guideline is None or guideline.availability == "unavailable":
        return [_c("C6", path, "The outcome is 'supported' but the guideline evidence is unavailable.")]
    issues: list[Issue] = []
    clauses = guideline.detail.clauses if isinstance(guideline, GuidelineCard) and guideline.detail else []
    if not any(clause.role == "applicable_rule" for clause in clauses):
        issues.append(_c("C6", path, "The outcome is 'supported' but the guideline evidence holds no applicable rule."))
    if not any(ref.card_id == guideline.card_id for ref in d.system_assessment.supporting_evidence):
        issues.append(_c("C6", ("system_assessment", "supporting_evidence"), "The outcome is 'supported' but no supporting evidence refers to the guideline evidence."))
    return issues


def _c7(d: Dossier) -> list[Issue]:
    if d.system_assessment.provisional_outcome == "contradicted" and not d.system_assessment.contradicting_evidence:
        return [_c("C7", ("system_assessment", "contradicting_evidence"), "The outcome is 'contradicted' but no contradicting evidence is listed.")]
    return []


def _c8(d: Dossier) -> list[Issue]:
    if d.system_assessment.provisional_outcome != "conflicting_or_ambiguous":
        return []
    guideline = _card(d, "guideline")
    clauses = guideline.detail.clauses if isinstance(guideline, GuidelineCard) and guideline.detail else []
    conflicting = sum(1 for clause in clauses if clause.role == "conflicting_rule")
    ambiguous = sum(1 for clause in clauses if clause.role == "ambiguous_wording")
    if conflicting >= 2 or ambiguous >= 1:
        return []
    return [_c("C8", ("system_assessment", "provisional_outcome"), "The outcome is 'conflicting or ambiguous' but the guideline evidence shows neither two conflicting rules nor ambiguous wording.")]


def _c9(d: Dossier) -> list[Issue]:
    if d.system_assessment.provisional_outcome != "insufficient_evidence":
        return []
    if d.system_assessment.missing_information or any(card.availability != "available" for card in d.evidence_cards):
        return []
    return [_c("C9", ("system_assessment", "provisional_outcome"), "The outcome is 'insufficient evidence' but nothing is listed as missing and every card is available.")]


def _c10(d: Dossier) -> list[Issue]:
    ref = d.guideline_ref
    issues: list[Issue] = []
    path: KeyPath = ("guideline_ref",)
    if ref.status == "found":
        if ref.resolved_version != ref.requested_version:
            issues.append(_c("C10", (*path, "resolved_version"), "The guideline was found but the resolved version differs from the requested version."))
    elif ref.resolved_version is not None:
        issues.append(_c("C10", (*path, "resolved_version"), "The guideline was not found, so no version may be resolved. No other version is used."))
    guideline = _card(d, "guideline")
    if isinstance(guideline, GuidelineCard) and guideline.detail is not None:
        index = _card_index(d, guideline)
        if ref.resolved_version is None:
            issues.append(_c("C10", ("evidence_cards", index, "detail"), "The guideline evidence shows clauses although no guideline version was resolved."))
        elif guideline.detail.guideline_version != ref.resolved_version:
            issues.append(_c("C10", ("evidence_cards", index, "detail", "guideline_version"), "The clauses belong to a guideline version other than the resolved version."))
    return issues


def _c11(d: Dossier) -> list[Issue]:
    record = d.reviewer_record
    path: KeyPath = ("reviewer_record",)
    content = {
        "reviewer_id": record.reviewer_id,
        "reviewer_decision": record.reviewer_decision,
        "reviewer_reason": record.reviewer_reason,
        "guideline_version": record.guideline_version,
        "reviewed_at": record.reviewed_at,
    }
    issues: list[Issue] = []
    if record.availability == "available":
        if record.reason_code is not None:
            issues.append(_c("C11", (*path, "reason_code"), "The reviewer record is available but carries a reason code."))
        issues.extend(_c("C11", (*path, name), f"The reviewer record is available but '{name}' is empty.") for name, value in content.items() if value is None)
    else:
        allowed = REVIEWER_REASON_CODES[record.availability]
        if record.reason_code is None:
            issues.append(_c("C11", (*path, "reason_code"), f"The reviewer record is {record.availability} but gives no reason code."))
        elif record.reason_code not in allowed:
            issues.append(_c("C11", (*path, "reason_code"), f"The reason code '{record.reason_code}' does not fit a reviewer record that is {record.availability}."))
        issues.extend(_c("C11", (*path, name), f"The reviewer record is {record.availability} but '{name}' is filled.") for name, value in content.items() if value is not None)
    return issues


def _c12(d: Dossier) -> list[Issue]:
    sample = d.generator.kind == "constructed_sample"
    constructed = d.data_provenance.kind == "constructed_demonstration"
    if sample == constructed:
        return []
    return [_c("C12", ("data_provenance", "kind"), "The generator and the data provenance disagree: constructed samples and constructed demonstration data go together.")]


def _c13(d: Dossier) -> list[Issue]:
    if d.system_assessment.assessment_status == "provisional":
        return []
    return [_c("C13", ("system_assessment", "assessment_status"), "The assessment status must be 'provisional'. The system gives no final result.")]


def _c14(d: Dossier) -> list[Issue]:
    record = d.reviewer_record
    path: KeyPath = ("reviewer_record",)
    available = record.availability == "available"
    issues: list[Issue] = []
    if available and record.decision_class is None:
        issues.append(_c("C14", (*path, "decision_class"), "The reviewer record is available but has no decision class."))
    if not available and record.decision_class is not None:
        issues.append(_c("C14", (*path, "decision_class"), "The reviewer record is not available but has a decision class."))
    if not available and record.reason_category is not None:
        issues.append(_c("C14", (*path, "reason_category"), "The reviewer record is not available but has a reason category."))
    if record.reason_category is not None and record.reason_category_source is None:
        issues.append(_c("C14", (*path, "reason_category_source"), "The reason category has no named source field or mapping."))
    if record.reason_category is None and record.reason_category_source is not None:
        issues.append(_c("C14", (*path, "reason_category_source"), "A reason category source is named but no category is set."))
    return issues


def _c15(d: Dossier) -> list[Issue]:
    card = _card(d, "peer_expert_reference")
    if not isinstance(card, PeerExpertCard) or card.detail is None:
        return []
    index = _card_index(d, card)
    detail = card.detail
    issues: list[Issue] = []
    if detail.reference_kind == "identified_benchmark" and detail.benchmark is None:
        issues.append(_c("C15", ("evidence_cards", index, "detail", "benchmark"), "The reference is an identified benchmark but no benchmark is given."))
    if detail.benchmark is not None and not detail.benchmark.relevant_to_task:
        if card.availability != "unavailable":
            issues.append(_c("C15", ("evidence_cards", index, "availability"), "The benchmark is not relevant to this task, so the card must be unavailable."))
        if any(part.reason_code != "peer_expert_benchmark_not_relevant" for part in card.unavailable_parts):
            issues.append(_c("C15", ("evidence_cards", index, "unavailable_parts"), "The benchmark is not relevant to this task, so every unavailable part must say so."))
        if detail.peer is not None or detail.expert is not None:
            issues.append(_c("C15", ("evidence_cards", index, "detail"), "The benchmark is not relevant to this task, so no peer or expert figures may be shown."))
    return issues


def _c16(d: Dossier) -> list[Issue]:
    card = _card(d, "timing_anomaly")
    if not isinstance(card, TimingCard) or card.detail is None or card.detail.duration_basis != "none":
        return []
    if any(part.part == "short_duration" for part in card.unavailable_parts):
        return []
    return [_c("C16", (*_card_path(d, card), "unavailable_parts"), "There is no duration basis, so the short duration part must be listed as unavailable.")]


def _c17(d: Dossier) -> list[Issue]:
    issues: list[Issue] = []
    for i, card in enumerate(d.evidence_cards):
        for j, part in enumerate(card.unavailable_parts):
            path: KeyPath = ("evidence_cards", i, "unavailable_parts", j, "reason_code")
            allowed = REASON_CODE_PARTS.get(part.reason_code)
            if allowed is None:
                issues.append(_c("C17", path, f"The reason code '{part.reason_code}' belongs to the reviewer record and cannot be used in an evidence card."))
            elif part.part not in allowed and part.part in PART_CODES[card.card_type]:
                issues.append(_c("C17", path, f"The reason code '{part.reason_code}' cannot be given for the part '{part.part}' of the {CARD_NAMES[card.card_type]} card."))
    return issues


def _c18(d: Dossier) -> list[Issue]:
    guideline = _card(d, "guideline")
    if not isinstance(guideline, GuidelineCard) or guideline.detail is None:
        return []
    index = _card_index(d, guideline)
    issues: list[Issue] = []
    for j, clause in enumerate(guideline.detail.clauses):
        if hashlib.sha256(clause.text.encode("utf-8")).hexdigest() != clause.text_sha256.lower():
            issues.append(_c("C18", ("evidence_cards", index, "detail", "clauses", j, "text_sha256"), f"The stored hash of clause {clause.clause_id} does not match its text."))
    return issues


def _c19(d: Dossier) -> list[Issue]:
    card = _card(d, "timing_anomaly")
    if not isinstance(card, TimingCard):
        return []
    record = d.reviewer_record
    time_related = record.availability == "available" and record.reason_category == "time_related"
    if time_related:
        return []
    index = _card_index(d, card)
    return [
        _c("C19", ("evidence_cards", index, "findings", j, "direction"), "A timing finding may support or contradict the reviewer's reason only when that reason is explicitly classified as time related. Here it is context only.")
        for j, finding in enumerate(card.findings)
        if finding.direction != "context_only"
    ]


_CROSS_FIELD_RULES: tuple[Callable[[Dossier], list[Issue]], ...] = (
    _c1, _c2, _c3, _c4, _c5, _c6, _c7, _c8, _c9, _c10, _c11, _c12, _c13, _c14, _c15, _c16, _c17, _c18, _c19,
)


# ---------------------------------------------------------------- warnings and absent optional fields


def _normalise(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _w2_text_differs(d: Dossier, lookup: GuidelineLookup | None) -> list[Issue]:
    guideline = _card(d, "guideline")
    if lookup is None or not isinstance(guideline, GuidelineCard) or guideline.detail is None:
        return []
    lines = lookup(guideline.detail.guideline_version)
    if lines is None:
        return []
    index = _card_index(d, guideline)
    issues: list[Issue] = []
    for j, clause in enumerate(guideline.detail.clauses):
        path: KeyPath = ("evidence_cards", index, "detail", "clauses", j)
        if clause.line_end > len(lines):
            issues.append(Issue("W2", path, f"Clause {clause.clause_id}: the stored line range is outside the guideline file.", "warning"))
            continue
        source = _normalise("\n".join(line.rstrip("\r") for line in lines[clause.line_start - 1 : clause.line_end]))
        if source != _normalise(clause.text):
            issues.append(Issue("W2", path, f"Clause {clause.clause_id}: the stored text differs from the guideline file at lines {clause.line_start} to {clause.line_end}.", "warning"))
    return issues


def _absent_optional_fields(d: Dossier) -> tuple[str, ...]:
    """Plain names of optional fields whose key is absent. The view shows "Not provided" for each."""
    absent: list[str] = []
    if "notes" not in d.model_fields_set:
        absent.append("notes")
    for name in ("worker_ref", "task_type"):
        if name not in d.case.model_fields_set:
            absent.append(f"case, {name}")
    if "source_file_sha256" not in d.guideline_ref.model_fields_set:
        absent.append("guideline_ref, source_file_sha256")
    if "ambiguous_match_count" not in d.reviewer_record.model_fields_set:
        absent.append("reviewer_record, ambiguous_match_count")
    for i, card in enumerate(d.evidence_cards):
        if isinstance(card, GuidelineCard) and card.detail is not None:
            for j, clause in enumerate(card.detail.clauses):
                if "source_tag" not in clause.model_fields_set:
                    absent.append(f"evidence_cards, item {i + 1}, detail, clauses, item {j + 1}, source_tag")
    return tuple(absent)
