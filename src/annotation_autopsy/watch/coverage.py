"""Aggregate-only coverage for real datasets (design sections 3.1 and 4.3; Requirement 4).

Each record copies only figures already present in the committed Stage 5 evaluation result of its dataset, per
cohort and applicable pattern, and adds no breakdown, no new figure and no person reference. PrivacyAlign has
individual status unavailable with reason ``no_worker_ids``. Before any record is built, every real-result file must
match the SHA-256 recorded in the disclosure-boundary review below; a change in a source, its aggregation level or
its reporting frequency needs a new review (Requirement 4.7), so a mismatch stops generation.
"""

from __future__ import annotations

from typing import Any

from annotation_autopsy.watch.formats import CoverageRecord
from annotation_autopsy.watch.input import Stage5Inputs

FORMAT_VERSION = "1.0"
REAL_DATASETS = ("crowdspeech", "dices350", "goemotions", "judgmentbench", "measuring_hate_speech")
FIGURE_KEYS = ("eligible_workers", "insufficient_data", "unavailable")

# Disclosure-boundary review of 2026-12-03: aggregation level "cohort counts per pattern", frequency "once per frozen
# Stage 5 evaluation". Each reviewed file is fixed by its SHA-256.
DISCLOSURE_REVIEW = {
    "aggregation_level": "cohort_counts_per_pattern",
    "reporting_frequency": "once_per_frozen_stage5_evaluation",
    "files": {
        "results/pattern_analysis/applicability.json": "5c0ad1bce525761f092c8f15bf90a27215aae8028b5503167611d611f93b7a4a",
        "results/pattern_analysis/real_crowdspeech_evaluation.json": "6d573df5c741d9d534e7591268051c86384b8155387fd79493092fa76a721f8b",
        "results/pattern_analysis/real_dices350_evaluation.json": "602a9f08d0ee2007bf9990440e4e23661796b670314fa223079c2904cc8bd623",
        "results/pattern_analysis/real_goemotions_evaluation.json": "dd8227bcf70f849ece4c062a0856c83cfafdab2d416e4b0cd29969c32c66ae6f",
        "results/pattern_analysis/real_judgmentbench_evaluation.json": "ded855a55a8338dac89fc23b12105cb1a1125816e153d7b5f36902f2c77fd8fe",
        "results/pattern_analysis/real_measuring_hate_speech_evaluation.json": "84a445c96fe11aff2c1eb77fef786dca002c064b159d70c568341a1ef2181ec1",
        "results/pattern_analysis/real_privacyalign.json": "86c030338ba1381fe2241759706b147e69a1eba2f031967a9a7d6b637841e923",
    },
}


class CoverageError(RuntimeError):
    """Coverage cannot be built. The message names the file or check only."""


def disclosure_review_problems(inputs: Stage5Inputs, review: dict[str, Any] = DISCLOSURE_REVIEW) -> list[str]:
    """Reviewed files that are missing or changed since the disclosure-boundary review."""
    return sorted(name for name, sha in review["files"].items() if inputs.sources.get(name) != sha)


def _flatten(cohort: str, code: str, entry: dict[str, Any]) -> dict[str, float | int | None]:
    out: dict[str, float | int | None] = {}
    for key in FIGURE_KEYS:
        if isinstance(entry.get(key), (int, float)) and not isinstance(entry.get(key), bool):
            out[f"{cohort}.{code}.{key}"] = entry[key]
    rate = entry.get("firing_rate")
    if isinstance(rate, dict):
        for key in ("count", "of"):
            if isinstance(rate.get(key), int):
                out[f"{cohort}.{code}.firing_{key}"] = rate[key]
        interval = rate.get("wilson95")
        if isinstance(interval, list) and len(interval) == 2:
            out[f"{cohort}.{code}.wilson95_low"], out[f"{cohort}.{code}.wilson95_high"] = interval
    return out


def build_coverage(inputs: Stage5Inputs, review: dict[str, Any] = DISCLOSURE_REVIEW) -> list[CoverageRecord]:
    problems = disclosure_review_problems(inputs, review)
    if problems:
        raise CoverageError("a new disclosure-boundary review is needed for: " + ", ".join(problems))
    records = []
    for dataset in REAL_DATASETS:
        name = f"results/pattern_analysis/real_{dataset}_evaluation.json"
        if name not in review["files"]:
            continue  # only reviewed results are used
        result = inputs.real_results.get(name)
        if not isinstance(result, dict) or not isinstance(result.get("evaluation", {}).get("counts"), dict):
            raise CoverageError(f"{name}: no evaluation counts")
        status = inputs.applicability.get(dataset, {})
        applicable = sorted(code for code, s in status.items() if isinstance(s, dict) and s.get("status") == "applicable")
        for cohort, patterns in sorted(result["evaluation"]["counts"].items()):
            figures: dict[str, float | int | None] = {}
            for code in sorted(patterns):
                if isinstance(patterns[code], dict):
                    figures.update(_flatten(cohort, code, patterns[code]))
            records.append(CoverageRecord(format_id="annotation-autopsy-watch-coverage", format_version=FORMAT_VERSION,
                                          dataset_code=dataset, cohort_code=cohort, individual_status="unavailable",
                                          reason_code="aggregate_only", applicable_pattern_codes=applicable,
                                          figures=figures))
    records.append(CoverageRecord(format_id="annotation-autopsy-watch-coverage", format_version=FORMAT_VERSION,
                                  dataset_code="privacyalign", cohort_code=None, individual_status="unavailable",
                                  reason_code="no_worker_ids", applicable_pattern_codes=[], figures={}))
    return records
