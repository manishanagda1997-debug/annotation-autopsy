"""Dataset evidence for the Measuring Hate Speech mapping record (Requirement 4, criterion 6).

The pinned Parquet file is read only through the project reader ``ingest.study.parquet``, which is the one
module allowed to import pyarrow. This helper recomputes, for each of the ten survey items and each level, the
row count and the mean of the dataset's continuous score. Only the real-data test and the generator of the
committed record call it. No cell value other than those two statistics leaves this module.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.fileio import sha256_file
from annotation_autopsy.ingest.study.docs import PinFile, read_document
from annotation_autopsy.ingest.study.parquet import read_parquet_header, read_parquet_records
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import raw_root

DATASET_ID = "measuring_hate_speech"
REPO_ROOT = Path(__file__).resolve().parents[2]
PIN_PATH = REPO_ROOT / "data" / "study_datasets" / DATASET_ID / "pin_file.json"
RAW_PATH = "data/train-00000-of-00001.parquet"
SCORE_COLUMN = "hate_speech_score"
ITEM_COLUMNS: tuple[str, ...] = (
    "sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence", "genocide",
    "attack_defend", "hatespeech",
)
MEAN_DIGITS = 6


@dataclass(frozen=True)
class LevelStat:
    rows: int
    mean: float


@dataclass(frozen=True)
class DatasetEvidence:
    """Per item, the statistics of each level in ascending level order, plus the file facts."""

    total_rows: int
    file_sha256: str
    levels: Mapping[str, Mapping[int, LevelStat]]


def pin_file() -> PinFile:
    return read_document(PIN_PATH, PinFile)


def raw_file() -> Path:
    """Path of the pinned Parquet file (the file may be absent on a machine without ``data/raw/``)."""
    return raw_root(StudyPaths(REPO_ROOT), DATASET_ID, pin_file()) / RAW_PATH


def pinned_sha256() -> str:
    entries = [e for e in pin_file().entries if e.path == RAW_PATH]
    if len(entries) != 1:
        raise ValueError("the pin file must list the Parquet file exactly once")
    return entries[0].sha256


def _level(text: str | None) -> int:
    if text is None:
        raise ValueError("an item level is missing")
    value = float(text)
    if not value.is_integer():
        raise ValueError("an item level is not a whole number")
    return int(value)


def _collect(path: Path) -> tuple[int, dict[str, dict[int, list[float]]]]:
    header = read_parquet_header(path)
    position = {name: header.index(name) for name in (*ITEM_COLUMNS, SCORE_COLUMN)}
    scores: dict[str, dict[int, list[float]]] = {item: {} for item in ITEM_COLUMNS}
    rows = 0
    for record in read_parquet_records(path, header):
        rows += 1
        score_text = record[position[SCORE_COLUMN]]
        if score_text is None:
            raise ValueError("a score is missing")
        score = float(score_text)
        for item in ITEM_COLUMNS:
            scores[item].setdefault(_level(record[position[item]]), []).append(score)
    return rows, scores


def compute_dataset_evidence(path: Path) -> DatasetEvidence:
    """Read the pinned file once and return row counts and mean scores per item and level."""
    rows, scores = _collect(path)
    levels = {
        item: {
            level: LevelStat(len(values), round(math.fsum(values) / len(values), MEAN_DIGITS))
            for level, values in sorted(by_level.items())
        }
        for item, by_level in scores.items()
    }
    return DatasetEvidence(rows, sha256_file(path), levels)


def adjacent_reversals(levels: Mapping[int, LevelStat]) -> list[tuple[int, int]]:
    """Pairs of neighbouring levels whose mean falls instead of rising."""
    ordered: Sequence[int] = sorted(levels)
    return [(a, b) for a, b in zip(ordered, ordered[1:], strict=False) if levels[b].mean < levels[a].mean]
