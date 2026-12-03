"""Stage 5 firing rows to separate pattern flags (design section 3.1; Requirement 3).

One flag per firing worker-and-pattern row; no flag for ``does_not_fire``; ``insufficient_data`` and ``unavailable``
rows are counted as unavailable for the simulation coverage, never as a non-firing result and never as a flag. Only
allowlisted numeric metrics are copied. Source worker IDs, free-form reasons and W2 frame details never leave memory.

Order never depends on a reference: annotator entries follow the source-row position of their first flag, and flags
within an entry follow signal code, rule version and source-row order.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from annotation_autopsy.watch.formats import METRIC_ALLOWLIST, AnnotatorReport, CoverageRecord, Flag
from annotation_autopsy.watch.identity import References
from annotation_autopsy.watch.input import PredictionRow
from annotation_autopsy.watch.messages import CANNOT_ESTABLISH, support_sentence

FORMAT_VERSION = "1.0"


def allowed_metrics(signal_code: str, values: dict[str, object]) -> dict[str, float | int]:
    """Only allowlisted metrics with a numeric (not boolean) value."""
    keep = {}
    for name in METRIC_ALLOWLIST[signal_code]:
        value = values.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            keep[name] = value
    return keep


@dataclass(frozen=True)
class PatternResult:
    annotator_reports: list[AnnotatorReport]
    simulation_coverage: CoverageRecord


def build_pattern_flags(rows: Sequence[PredictionRow], refs: References, rules_version: str) -> PatternResult:
    firing = [r for r in rows if r.status == "fires"]
    by_worker: dict[str, list[PredictionRow]] = {}
    for row in sorted(firing, key=lambda r: r.row_number):
        by_worker.setdefault(row.source_worker_id, []).append(row)
    reports = []
    for worker, worker_rows in by_worker.items():  # insertion order = first firing row of each worker
        annotator = refs.person(worker)
        flags = [Flag(format_id="annotation-autopsy-watch-flag", format_version=FORMAT_VERSION,
                      flag_ref=refs.flag(worker, r.definition, rules_version), annotator_ref=annotator,
                      dataset_code="simulation", cohort_code="evaluation", signal_type="stage5_pattern",
                      signal_code=r.definition, rule_version=rules_version, evidence_refs=[],
                      evidence_metrics=allowed_metrics(r.definition, r.values), task_expectation="unavailable",
                      supports=support_sentence(r.definition), cannot_establish=CANNOT_ESTABLISH,
                      outcome_status="awaiting_human_outcome")
                 for r in sorted(worker_rows, key=lambda r: (r.definition, rules_version, r.row_number))]
        reports.append(AnnotatorReport(annotator_ref=annotator, flags=flags))
    unavailable = [r for r in rows if r.status in ("insufficient_data", "unavailable")]
    figures: dict[str, float | int | None] = {
        "simulated_workers": len({r.source_worker_id for r in rows}),
        "prediction_rows": len(rows),
        "firing_rows": len(firing),
        "unavailable_rows": len(unavailable),
    }
    for code in sorted({r.definition for r in unavailable}):
        figures[f"{code}.unavailable_rows"] = sum(1 for r in unavailable if r.definition == code)
    coverage = CoverageRecord(format_id="annotation-autopsy-watch-coverage", format_version=FORMAT_VERSION,
                              dataset_code="simulation", cohort_code="evaluation", individual_status="available",
                              reason_code="simulated_cohort", applicable_pattern_codes=sorted({r.definition for r in rows}),
                              figures=figures)
    return PatternResult(reports, coverage)
