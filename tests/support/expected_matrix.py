"""The sample matrix of design.md section 8, transcribed by hand. The builders are tested against it.

Columns: outcome, (guideline, peer and expert, timing) availability, reason codes anywhere in the dossier,
recommended action, reviewer record availability, decision class, reason category.
"""

from __future__ import annotations

from typing import NamedTuple


class Row(NamedTuple):
    outcome: str
    cards: tuple[str, str, str]
    reason_codes: frozenset[str]
    action: str
    record: str
    decision_class: str | None
    reason_category: str | None


A, P, U = "available", "partially_available", "unavailable"
NONE: frozenset[str] = frozenset()


def codes(*names: str) -> frozenset[str]:
    return frozenset(names)


MATRIX: dict[str, Row] = {
    "S01": Row("supported", (A, A, A), NONE, "check_guideline_clause", "available", "rejected", None),
    "S02": Row("contradicted", (A, A, A), NONE, "discuss_with_reviewer", "available", "rejected", None),
    "S03": Row("contradicted", (P, A, A), codes("guideline_no_applicable_clause"), "request_more_evidence", "available", "disputed", None),
    "S04": Row("conflicting_or_ambiguous", (A, A, A), NONE, "refer_for_second_review", "available", "rejected", None),
    "S05": Row("conflicting_or_ambiguous", (A, P, A), codes("expert_data_missing"), "request_more_evidence", "available", "disputed", None),
    "S06": Row("insufficient_evidence", (P, A, A), codes("guideline_no_applicable_clause"), "request_more_evidence", "available", "rejected", None),
    "S07": Row("insufficient_evidence", (U, A, A), codes("guideline_version_not_found"), "request_more_evidence", "available", "rejected", None),
    "S08": Row("insufficient_evidence", (U, A, A), codes("guideline_manifest_missing"), "request_more_evidence", "available", "rejected", None),
    "S09": Row(
        "insufficient_evidence",
        (U, U, U),
        codes("qc_sidecar_missing", "guideline_manifest_missing", "peer_expert_no_data", "timing_data_unavailable"),
        "request_more_evidence",
        "unavailable",
        None,
        None,
    ),
    "S10": Row("supported", (A, A, P), codes("timing_single_submission"), "check_guideline_clause", "available", "rejected", None),
    "S11": Row("insufficient_evidence", (A, A, U), codes("timing_data_unavailable"), "request_more_evidence", "available", "rejected", None),
    "S12": Row("supported", (A, A, P), codes("timing_no_reference_data"), "check_guideline_clause", "available", "rejected", None),
    "S13": Row("supported", (A, U, A), codes("peer_expert_no_data"), "check_guideline_clause", "available", "rejected", None),
    "S14": Row("insufficient_evidence", (A, U, A), codes("peer_expert_benchmark_not_relevant"), "request_more_evidence", "available", "rejected", None),
    "S15": Row("supported", (A, P, A), codes("expert_data_missing"), "check_guideline_clause", "available", "rejected", None),
    "S16": Row("insufficient_evidence", (A, A, A), codes("qc_join_ambiguous"), "request_more_evidence", "ambiguous", None, None),
    "S17": Row("supported", (A, A, A), NONE, "no_further_action", "available", "rejected", None),
    "S18": Row("supported", (A, A, A), NONE, "check_guideline_clause", "available", "rejected", None),
    "S19": Row("supported", (A, A, A), NONE, "check_guideline_clause", "available", "rejected", None),
    "S20": Row("supported", (A, P, A), codes("peer_data_missing"), "check_guideline_clause", "available", "rejected", None),
    "S21": Row("supported", (A, A, A), NONE, "discuss_with_reviewer", "available", "rejected", "time_related"),
    "S22": Row("supported", (A, A, A), NONE, "check_guideline_clause", "available", "rejected", None),
    "S23": Row("supported", (A, A, A), NONE, "check_guideline_clause", "available", "rejected", "not_time_related"),
    "S24": Row("contradicted", (A, A, A), NONE, "discuss_with_reviewer", "available", "disputed", None),
    "S25": Row("insufficient_evidence", (A, A, A), codes("qc_no_matching_record"), "request_more_evidence", "unavailable", None, None),
}

ALL_REASON_CODES: frozenset[str] = frozenset().union(*(row.reason_codes for row in MATRIX.values()))
