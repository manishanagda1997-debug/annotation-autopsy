"""Fairness check of the Stage 5 Detectors (pattern-analysis Requirement 8; design section 6). RESEARCH ONLY.

Written and tested before the freeze, fixed in the Freeze_Record, and run once after it. Only
``scripts/fairness_check.py`` imports this module. It reads the research-only attribute files of DICES-350
and Measuring Hate Speech through the research readers, one attribute at a time, and reports for each group
and Detector how often the Detector fires. The results are descriptive: they show only whether firing falls
unevenly across groups, and say nothing about actual AI use or about error rates.

Committed output names each attribute and identifies each group only by an opaque code (``G01`` upward, in
the order of the SHA-256 of ``<dataset_id>|<attribute>|<value>``). The key from code to value, and the IDs of
any worker whose attribute rows conflict, are written only to the gitignored ``data/processed/fairness_check/``.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.research.demographics import read_demographics
from annotation_autopsy.research.study_attributes import read_study_attributes

MIN_GROUP = 20
MISSING = "(missing)"
OUTPUT_COLUMNS: tuple[str, ...] = (
    "dataset_id", "cohort", "attribute", "group_id", "status", "group_size", "insufficient_data",
    "detector_id", "fired", "firing_rate", "wilson_low", "wilson_high",
)
STATEMENT = (
    "These results are descriptive. They show only whether detector firing falls unevenly across rater groups. "
    "They say nothing about actual AI use, and nothing about whether error rates are equal across groups."
)
DICES_COLUMNS: dict[str, str] = {"gender": "rater_gender", "race": "rater_race", "age": "rater_age", "education": "rater_education"}
MHS_RACE_OPTIONS: tuple[str, ...] = ("asian", "black", "latinx", "middle_eastern", "native_american", "pacific_islander", "white", "other")
MHS_COLUMNS: dict[str, str] = {
    "gender": "annotator_gender", "age": "annotator_age", "education": "annotator_educ",
    **{f"race_{o}": f"annotator_race_{o}" for o in MHS_RACE_OPTIONS},
}
AGE_BANDS: tuple[tuple[int, int, str], ...] = ((18, 29, "18 to 29"), (30, 44, "30 to 44"), (45, 64, "45 to 64"), (65, 200, "65 and over"))
Z95 = 1.959963984540054


class FairnessError(ValueError):
    """The attribute data cannot be used: a worker has more than one row or conflicting values."""


@dataclass(frozen=True)
class WorkerOutcome:
    """One worker of the pattern data: Logical_Task count and the status of each applicable Detector."""

    tasks: int
    detectors: Mapping[str, str]


# ---------------------------------------------------------------- attribute values


def age_band(value: str) -> str:
    """Measuring Hate Speech numeric age to its fixed band; a non-numeric or out-of-range value is missing."""
    try:
        age = float(value)
    except ValueError:
        return MISSING
    if not math.isfinite(age) or age != int(age):
        return MISSING
    for low, high, name in AGE_BANDS:
        if low <= age <= high:
            return name
    return MISSING


def _clean(value: str | None) -> str:
    return MISSING if value is None or not value.strip() else value


def _race_option(value: str | None) -> str:
    return value if value in ("true", "false") else MISSING


def attribute_value(dataset_id: str, attribute: str, raw: str | None) -> str:
    """The group value of one attribute: as given, the age band, or the race selected / not selected value."""
    if dataset_id == "measuring_hate_speech" and attribute == "age":
        return MISSING if raw is None else age_band(raw)
    if dataset_id == "measuring_hate_speech" and attribute.startswith("race_"):
        return _race_option(raw)
    return _clean(raw)


def one_row_per_worker(rows: Sequence[Mapping[str, str]], key: str, columns: Mapping[str, str]) -> tuple[dict[str, dict[str, str]], dict[str, list[str]]]:
    """Worker → raw values of the named columns; also, per attribute, the workers with repeated or conflicting rows."""
    seen: dict[str, dict[str, str]] = {}
    problems: dict[str, list[str]] = {}
    for row in rows:
        worker = row[key]
        values = {attribute: row[column] for attribute, column in columns.items()}
        if worker in seen:
            for attribute in columns:
                problems.setdefault(attribute if seen[worker][attribute] != values[attribute] else "duplicate row", []).append(worker)
            continue
        seen[worker] = values
    return seen, {k: sorted(set(v)) for k, v in problems.items()}


def read_attributes(root: Path, dataset_id: str) -> tuple[dict[str, dict[str, str]], dict[str, list[str]]]:
    """Raw attribute values per worker from the research-only file of design section 6."""
    if dataset_id == "dices350":
        frame = read_demographics(root / "data" / "processed" / "dices350_demographics_research_only.csv")
        return one_row_per_worker(frame.to_dict("records"), "rater_id", DICES_COLUMNS)
    if dataset_id == "measuring_hate_speech":
        path = root / "data" / "processed" / "measuring_hate_speech" / "measuring_hate_speech_attributes_research_only.csv"
        header = path.read_text(encoding="utf-8").split("\n", 1)[0]
        columns = [c.strip('"') for c in header.split(",")][2:]
        frame = read_study_attributes(path, dataset_id, columns)
        return one_row_per_worker(frame.to_dict("records"), "worker_id", MHS_COLUMNS)
    raise FairnessError(f"the fairness check covers DICES-350 and Measuring Hate Speech only, not {dataset_id}")


# ---------------------------------------------------------------- groups and rows


def group_codes(dataset_id: str, attribute: str, values: Sequence[str]) -> dict[str, str]:
    """Opaque ``G01``.. codes in the order of SHA-256 of ``<dataset_id>|<attribute>|<value>``."""
    ordered = sorted(set(values), key=lambda v: hashlib.sha256(f"{dataset_id}|{attribute}|{v}".encode("utf-8")).hexdigest())
    return {value: f"G{index:02d}" for index, value in enumerate(ordered, start=1)}


def wilson(successes: int, total: int) -> tuple[float, float]:
    p = successes / total
    centre = (p + Z95 * Z95 / (2 * total)) / (1 + Z95 * Z95 / total)
    half = Z95 * math.sqrt(p * (1 - p) / total + Z95 * Z95 / (4 * total * total)) / (1 + Z95 * Z95 / total)
    return (round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4))


def _rows_for_group(base: dict[str, object], members: Sequence[WorkerOutcome], detectors: Sequence[str], minimum: int) -> list[dict[str, object]]:
    eligible = [m for m in members if m.tasks >= minimum]
    insufficient = len(members) - len(eligible)
    rows = []
    for detector in detectors:
        row: dict[str, object] = {**base, "group_size": len(eligible), "detector_id": detector}
        if len(eligible) < MIN_GROUP:
            row.update(status="too_small_to_assess", insufficient_data=None, fired=None, firing_rate=None, wilson_low=None, wilson_high=None)
        else:
            fired = sum(1 for m in eligible if m.detectors.get(detector) == "fires")
            low, high = wilson(fired, len(eligible))
            row.update(status="assessed", insufficient_data=insufficient, fired=fired, firing_rate=round(fired / len(eligible), 4),
                       wilson_low=low, wilson_high=high)
        rows.append({column: row[column] for column in OUTPUT_COLUMNS})
    return rows


def fairness_rows(dataset_id: str, cohort: str, outcomes: Mapping[str, WorkerOutcome], attributes: Mapping[str, Mapping[str, str]],
                  attribute_names: Sequence[str], detectors: Sequence[str], minimum: int) -> tuple[list[dict[str, object]], dict[str, dict[str, str]]]:
    """Rows of one cohort, one attribute at a time, and the code key per attribute (for the gitignored file)."""
    rows: list[dict[str, object]] = []
    keys: dict[str, dict[str, str]] = {}
    for attribute in attribute_names:
        value_of = {w: attribute_value(dataset_id, attribute, attributes.get(w, {}).get(attribute)) for w in outcomes}
        codes = group_codes(dataset_id, attribute, list(value_of.values()))
        keys[attribute] = {code: value for value, code in codes.items()}
        for value, code in sorted(codes.items(), key=lambda kv: kv[1]):
            members = [outcomes[w] for w in sorted(outcomes) if value_of[w] == value]
            base = {"dataset_id": dataset_id, "cohort": cohort, "attribute": attribute, "group_id": code}
            rows += _rows_for_group(base, members, detectors, minimum)
    return rows, keys


def check_attributes(dataset_id: str, problems: Mapping[str, Sequence[str]], private_folder: Path) -> None:
    """Stop with no fairness output when any worker has repeated or conflicting rows; IDs go to the private folder only."""
    if not problems:
        return
    private_folder.mkdir(parents=True, exist_ok=True)
    (private_folder / f"{dataset_id}_attribute_conflicts.json").write_text(json.dumps(problems, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    summary = "; ".join(f"{attribute}: {len(workers)} workers" for attribute, workers in sorted(problems.items()))
    raise FairnessError(f"{dataset_id}: attribute rows repeat or conflict ({summary}); no fairness output is written")


def check_worker_sets(dataset_id: str, attribute_workers: Iterable[str], pattern_workers: Iterable[str], private_folder: Path) -> None:
    """Stop with no fairness output when a worker of the attribute file is absent from the pattern data.

    Such a worker would drop out of every group unseen. The IDs go only to the private folder. A worker of the
    pattern data with no attribute row is allowed: it falls into the missing group of every attribute.
    """
    absent = sorted(set(attribute_workers) - set(pattern_workers))
    if not absent:
        return
    private_folder.mkdir(parents=True, exist_ok=True)
    (private_folder / f"{dataset_id}_workers_without_pattern_data.json").write_text(json.dumps(absent, indent=2) + "\n", encoding="utf-8")
    raise FairnessError(f"{dataset_id}: {len(absent)} workers of the attribute file have no pattern data; no fairness output is written")


def write_outputs(root: Path, dataset_id: str, rows: Sequence[Mapping[str, object]], keys: Mapping[str, object]) -> tuple[Path, Path]:
    """The committed result file and the gitignored key file."""
    result = root / "experiments" / "fairness_check" / "results" / f"{dataset_id}.json"
    key_file = root / "data" / "processed" / "fairness_check" / f"{dataset_id}_group_key.json"
    result.parent.mkdir(parents=True, exist_ok=True)
    key_file.parent.mkdir(parents=True, exist_ok=True)
    document = {"dataset_id": dataset_id, "statement": STATEMENT, "columns": list(OUTPUT_COLUMNS), "rows": list(rows)}
    result.write_bytes((json.dumps(document, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    key_file.write_bytes((json.dumps(keys, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return result, key_file
