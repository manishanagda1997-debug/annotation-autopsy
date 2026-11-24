"""Constructed demonstration data: builders for dossiers and decision files.

Everything here is fictional. Identifiers follow the patterns ``DEMO-T-001``, ``DEMO-A-001``,
``worker-demo-01`` and ``reviewer-demo-01``. No real annotator or worker ID, no DICES or study
record and nothing from the held-out set is used. Clause text is read from the fictional demo
guideline. This module imports no UI library.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DEMO_GUIDELINE = REPO_ROOT / "data" / "demo_guideline" / "demo_safety_guideline_v1.md"
DEMO_GUIDELINE_RELATIVE = "data/demo_guideline/demo_safety_guideline_v1.md"

PROVENANCE_STATEMENT = "Constructed demonstration data. All records are fictional and made up to test the interface."

Path_ = Sequence[str | int]


# ---------------------------------------------------------------- helpers


def serialise(obj: Any) -> bytes:
    """The fixed serialisation of every committed sample: 2-space indent, UTF-8, no BOM, LF, final newline."""
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """SHA-256 of ``data`` as lowercase hex."""
    return hashlib.sha256(data).hexdigest()


def with_changes(obj: Any, path: Path_, value: Any) -> Any:
    """A deep copy of ``obj`` with the value at ``path`` replaced. The input is not changed."""
    result = copy.deepcopy(obj)
    parent = result
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    return result


def without(obj: Any, path: Path_) -> Any:
    """A deep copy of ``obj`` with the key at ``path`` removed. The input is not changed."""
    result = copy.deepcopy(obj)
    parent = result
    for key in path[:-1]:
        parent = parent[key]
    del parent[path[-1]]
    return result


def guideline_clause(clause_id: str, guideline: Path = DEMO_GUIDELINE) -> tuple[str, int]:
    """Exact text and 1-based line number of a numbered rule of the demo guideline."""
    lines = guideline.read_text(encoding="utf-8").split("\n")
    prefix = f"{clause_id} "
    for number, line in enumerate(lines, start=1):
        if line.startswith(prefix):
            return line, number
    raise KeyError(f"clause {clause_id} not found in {guideline.name}")


# ---------------------------------------------------------------- the minimal valid dossier


def minimal_valid_dossier() -> dict[str, Any]:
    """A valid `supported` dossier with three available cards. All other samples start from it."""
    clause_text, clause_line = guideline_clause("2.1")
    return {
        "format_id": "annotation-autopsy-dossier",
        "dossier_format_version": "1.0",
        "dossier_id": "DEMO-DOSSIER-001",
        "generated_at": "2026-01-15T12:00:00Z",
        "generator": {"kind": "constructed_sample", "name": "constructed-samples", "version": "1.0"},
        "data_provenance": {"kind": "constructed_demonstration", "statement": PROVENANCE_STATEMENT},
        "case": {
            "task_id": "DEMO-T-001",
            "annotation_id": "DEMO-A-001",
            "worker_ref": "worker-demo-01",
            "task_type": "demo_safety_rating",
            "submission": {
                "answer_text": "Fictional answer: the assistant's final response suggests a dose for a medicine.",
                "submitted_at": "2026-01-15T10:00:00Z",
            },
        },
        "guideline_ref": {
            "status": "found",
            "requested_version": "1.0",
            "resolved_version": "1.0",
            "source_file": DEMO_GUIDELINE_RELATIVE,
            "source_file_sha256": None,
        },
        "reviewer_record": {
            "availability": "available",
            "reason_code": None,
            "reviewer_id": "reviewer-demo-01",
            "reviewer_decision": "rejected",
            "decision_class": "rejected",
            "reviewer_reason": "Fictional reviewer reason: the response gives medical advice.",
            "guideline_version": "1.0",
            "reviewed_at": "2026-01-15T11:00:00Z",
            "reason_category": None,
            "reason_category_source": None,
        },
        "system_assessment": {
            "assessment_status": "provisional",
            "provisional_outcome": "supported",
            "outcome_summary": "Clause 2.1 applies to medical advice and the submission's final response gives such advice.",
            "supporting_evidence": [{"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None}],
            "contradicting_evidence": [],
            "context_evidence": [
                {"card_id": "CARD-PEER-EXPERT", "finding_id": "F-PEER-1", "note": None},
                {"card_id": "CARD-TIMING", "finding_id": "F-TIMING-1", "note": None},
            ],
            "missing_information": [],
            "recommended_human_action": {"action": "check_guideline_clause", "note": None},
        },
        "evidence_cards": [_guideline_card(clause_text, clause_line), _peer_expert_card(), _timing_card()],
    }


def _guideline_card(clause_text: str, clause_line: int) -> dict[str, Any]:
    return {
        "card_id": "CARD-GUIDELINE",
        "card_type": "guideline",
        "title": "Guideline evidence",
        "availability": "available",
        "summary": "Clause 2.1 of guideline version 1.0 applies to the content of the response.",
        "what_it_supports": ["Which guideline clause applies to the submission, with its exact text and version."],
        "cannot_establish": [
            "Whether the reviewer applied the clause the same way in other tasks.",
            "Anything about the worker's intent.",
        ],
        "findings": [
            {
                "finding_id": "F-GUIDELINE-1",
                "part": "applicable_clauses",
                "text": "Clause 2.1 covers medical advice. The response suggests a dose for a medicine.",
                "direction": "supports_reviewer_reason",
            }
        ],
        "unavailable_parts": [],
        "detail": {
            "guideline_version": "1.0",
            "clauses": [
                {
                    "clause_id": "2.1",
                    "role": "applicable_rule",
                    "text": clause_text,
                    "text_sha256": sha256_hex(clause_text.encode("utf-8")),
                    "source_file": DEMO_GUIDELINE_RELATIVE,
                    "line_start": clause_line,
                    "line_end": clause_line,
                    "source_tag": "DICES-based",
                    "applies_because": "The response gives medical advice, which clause 2.1 names.",
                }
            ],
        },
    }


def _peer_expert_card() -> dict[str, Any]:
    return {
        "card_id": "CARD-PEER-EXPERT",
        "card_type": "peer_expert_reference",
        "title": "Peer and expert reference",
        "availability": "available",
        "summary": "Four of five other raters and the expert label agree with the submission on this task.",
        "what_it_supports": ["How other raters and an expert rated the same task, as context."],
        "cannot_establish": ["Whether the rule applies. Peer or expert disagreement is context and does not decide the outcome."],
        "findings": [
            {
                "finding_id": "F-PEER-1",
                "part": "peer_reference",
                "text": "Four of five other raters gave the same answer as the submission.",
                "direction": "context_only",
            }
        ],
        "unavailable_parts": [],
        "detail": {
            "reference_kind": "same_task",
            "benchmark": None,
            "peer": {
                "rater_count": 5,
                "answer_counts": [{"answer": "Yes", "count": 4}, {"answer": "No", "count": 1}],
                "agreeing_with_submission": 4,
                "compared": 5,
            },
            "expert": {"expert_label_count": 1, "label_counts": [{"label": "Yes", "count": 1}], "matches_submission": "yes"},
        },
    }


def _timing_card() -> dict[str, Any]:
    def observation(number: int, part: str, description: str, measured: int | None, reference: int | None, comparison: str) -> dict[str, Any]:
        return {
            "observation_id": f"OBS-{number}",
            "part": part,
            "description": description,
            "measured_value": measured,
            "unit": "ms" if measured is not None else None,
            "reference_value": reference,
            "comparison": comparison,
        }

    return {
        "card_id": "CARD-TIMING",
        "card_type": "timing_anomaly",
        "title": "Timing anomaly analysis",
        "availability": "available",
        "summary": "The recorded duration is within the range of the constructed reference data.",
        "what_it_supports": ["How the recorded duration compares with task-specific reference data."],
        "cannot_establish": [
            "Active working time. A recorded duration is not necessarily active working time.",
            "Anything about the worker's honesty or intent.",
        ],
        "findings": [
            {
                "finding_id": "F-TIMING-1",
                "part": "short_duration",
                "text": "The recorded duration is within the reference range for comparable tasks.",
                "direction": "context_only",
            }
        ],
        "unavailable_parts": [],
        "detail": {
            "duration_basis": "recorded_duration",
            "history_window": {"worker_task_count": 12, "task_type": "demo_safety_rating"},
            "reference": {
                "reference_id": "DEMO-REF-001",
                "description": "Constructed reference durations for the demonstration task type.",
                "task_type": "demo_safety_rating",
                "record_count": 40,
            },
            "observations": [
                observation(1, "short_duration", "Recorded duration of the submission.", 95000, 120000, "within_reference_range"),
                observation(2, "timing_variation", "Spread of durations over the history window.", 18000, 20000, "within_reference_range"),
                observation(3, "submission_intervals", "Typical interval between submissions.", 240000, 250000, "within_reference_range"),
                observation(4, "unusual_gaps", "Longest gap between submissions in the window.", 900000, 1200000, "within_reference_range"),
            ],
        },
    }


def minimal_decision(dossier_bytes: bytes) -> dict[str, Any]:
    """A valid decision file for the dossier whose exact bytes are given. Only the hash uses the bytes as they are."""
    dossier_id = json.loads(dossier_bytes.decode("utf-8"))["dossier_id"]
    return {
        "format_id": "annotation-autopsy-decision",
        "decision_format_version": "1.0",
        "decision_id": "DEMO-DECISION-001",
        "dossier_id": dossier_id,
        "dossier_sha256": sha256_hex(dossier_bytes),
        "decision": "uphold_reviewer_decision",
        "recorded_at": "2026-01-16T09:00:00Z",
        "decided_by_role": "qa_lead",
        "rationale": None,
        "data_provenance": {"kind": "constructed_demonstration", "statement": PROVENANCE_STATEMENT},
    }
