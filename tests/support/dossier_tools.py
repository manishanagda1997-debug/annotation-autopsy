"""Helpers for the validator tests: run a dossier object through the validator and build single-defect variants."""

from __future__ import annotations

import copy
from typing import Any

from annotation_autopsy.report.constructed_samples import minimal_valid_dossier, serialise
from annotation_autopsy.report.dossier_format import PART_CODES
from annotation_autopsy.report.dossier_validate import ValidationResult, validate_dossier_bytes

CARD_INDEX = {"guideline": 0, "peer_expert_reference": 1, "timing_anomaly": 2}
DEFAULT_REASON = {
    "guideline": "guideline_manifest_missing",
    "peer_expert_reference": "peer_expert_no_data",
    "timing_anomaly": "timing_data_unavailable",
}


def run(obj: dict[str, Any], **kwargs: Any) -> ValidationResult:
    """Validate ``obj`` through the byte-level entry point."""
    return validate_dossier_bytes(serialise(obj), **kwargs)


def codes(result: ValidationResult) -> list[str]:
    return [issue.code for issue in result.issues]


def error_codes(result: ValidationResult) -> list[str]:
    return [issue.code for issue in result.errors]


def valid() -> dict[str, Any]:
    return minimal_valid_dossier()


def card_of(obj: dict[str, Any], card_type: str) -> dict[str, Any]:
    return obj["evidence_cards"][CARD_INDEX[card_type]]


def drop_refs(obj: dict[str, Any], card_id: str) -> None:
    """Remove every evidence reference to ``card_id`` (in place)."""
    assessment = obj["system_assessment"]
    for name in ("supporting_evidence", "contradicting_evidence", "context_evidence"):
        assessment[name] = [ref for ref in assessment[name] if ref["card_id"] != card_id]


def make_unavailable(obj: dict[str, Any], card_type: str, reason: str | None = None) -> dict[str, Any]:
    """A copy in which the card is unavailable in the shape the format requires, and no reference points at it."""
    result = copy.deepcopy(obj)
    card = card_of(result, card_type)
    card.update(
        availability="unavailable",
        summary=None,
        what_it_supports=[],
        findings=[],
        detail=None,
        unavailable_parts=[
            {"part": part, "reason_code": reason or DEFAULT_REASON[card_type], "missing_inputs": [], "detail": None}
            for part in PART_CODES[card_type]
        ],
    )
    drop_refs(result, card["card_id"])
    return result


def make_partial(obj: dict[str, Any], card_type: str, part: str, reason: str) -> dict[str, Any]:
    """A copy in which one part of the card is unavailable and the rest stays."""
    result = copy.deepcopy(obj)
    card = card_of(result, card_type)
    card["availability"] = "partially_available"
    card["unavailable_parts"] = [{"part": part, "reason_code": reason, "missing_inputs": ["fictional input"], "detail": None}]
    return result


def set_timing_finding(obj: dict[str, Any], direction: str, list_name: str | None) -> dict[str, Any]:
    """A copy whose timing finding has ``direction`` and is listed under ``list_name`` (or under none)."""
    result = copy.deepcopy(obj)
    card_of(result, "timing_anomaly")["findings"][0]["direction"] = direction
    assessment = result["system_assessment"]
    assessment["context_evidence"] = [r for r in assessment["context_evidence"] if r["card_id"] != "CARD-TIMING"]
    if list_name is not None:
        assessment[list_name].append({"card_id": "CARD-TIMING", "finding_id": "F-TIMING-1", "note": None})
    return result
