"""Rubric_Page loader and view model (app-results Requirement 6).

Reads ``results/rubric_eval/comparison.json`` and ``report.md`` and checks that the locked answer file still has the
SHA-256 recorded in ``data/rubric_eval/answers_r1_v1.lock.json``. Figures are copied as recorded, each with its count,
denominator, unit and 95 percent interval; nothing is computed here.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from annotation_autopsy.app.results.sources import Unit, read_json, sha256_file

COMPARISON = "results/rubric_eval/comparison.json"
REPORT = "results/rubric_eval/report.md"
LOCK = "data/rubric_eval/answers_r1_v1.lock.json"
ANSWERS = "data/rubric_eval/answers_r1_v1.json"
MEASURES = ("prefers_stronger_response", "marked_minor_or_major", "marked_at_planted_severity", "applicability_matches_coverage")


@dataclass(frozen=True)
class Figure:
    count: int
    denominator: int
    unit: str
    low: float | None
    high: float | None


@dataclass(frozen=True)
class RubricView:
    sample: dict[str, int]
    annotator: dict[str, Figure]
    models: dict[str, dict[str, Figure]]
    a2_annotator: dict[str, int]
    a2_models: dict[str, dict[str, int]]
    repeat: dict[str, dict[str, Figure]]
    label_counts: dict[str, dict[str, int]]
    annotator_timing_ms: dict[str, float]
    model_timing_ms: dict[str, dict[str, float]]
    timing_note: str


def _figure(data: Any) -> Figure:  # noqa: ANN401
    if not isinstance(data, dict) or not isinstance(data.get("count"), int) or not isinstance(data.get("denominator"), int):
        raise ValueError("figure")
    interval = data.get("interval_95") or [None, None]
    return Figure(data["count"], data["denominator"], str(data.get("unit", "")), interval[0], interval[1])


def load_rubric(root: Path) -> tuple[Unit, RubricView | None]:
    unit = Unit("rubric")
    comparison = read_json(unit, root / COMPARISON, COMPARISON)
    if not (root / REPORT).is_file():
        unit.missing.append(REPORT)
    lock = read_json(unit, root / LOCK, LOCK)
    if isinstance(lock, dict):
        answers = root / ANSWERS
        if not answers.is_file():
            unit.missing.append(ANSWERS)
        elif sha256_file(answers) != lock.get("answer_sha256"):
            unit.fail(ANSWERS, "SHA-256 differs from the lock record")
    if unit.state != "loaded" or not isinstance(comparison, dict):
        return unit, None
    try:
        view = RubricView(
            sample={k: int(v) for k, v in comparison["sample"].items()},
            annotator={m: _figure(comparison["human_vs_design_key"][m]) for m in MEASURES},
            models={name: {m: _figure(v[m]) for m in MEASURES} for name, v in sorted(comparison["model_vs_design_key"].items())},
            a2_annotator={k: int(v) for k, v in comparison["amendment_a2"]["annotator"].items()},
            a2_models={name: {k: int(x) for k, x in v.items()} for name, v in sorted(comparison["amendment_a2"]["per_model"].items())},
            repeat={who: {k: _figure(v[k]) for k in ("same_role_preference", "same_labels_for_corresponding_responses")}
                    for who, v in comparison["repeat_consistency"].items()},
            label_counts={who: {k: int(x) for k, x in v.items()} for who, v in comparison["label_counts"].items()},
            annotator_timing_ms={k: float(v) for k, v in comparison["annotator_timing"]["milliseconds"].items()},
            model_timing_ms={name: {k: float(x) for k, x in v["milliseconds"].items()}
                             for name, v in sorted(comparison["model_timing"].items())},
            timing_note=str(comparison["timing_note"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        unit.fail(COMPARISON, "does not follow the comparison format")
        return unit, None
    return unit, view
