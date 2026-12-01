"""Input checks that every benchmark script runs at start (Req 5.1, 5.5, 5.6, 6.2, 7; design "Input integrity").

Three levels. ``frozen``: Guideline_V1 and the field mapping hash (LF line endings) to the values in
``benchmark/config/frozen_inputs.json``. ``table``: ``frozen`` plus the chain, stopping at the first failure:
the files exist; the Source_CSV size and SHA-256 equal the pin; the Validation_Report holds the same source hash;
it lists exactly the checks of the validator's catalogue, each once, all ``pass``; its
``operational_table_sha256`` equals the table on disk; the table header has no demographic column; the table
has the expected row, conversation and rater counts. ``cohort``: the cohort file's SHA-256 equals the one the
DICES evidence report records; its retained and flagged lists hold no repeated id, have the expected sizes and
do not overlap; and, with the table, the two lists form an exact partition of the table's raters.

Pins and expectations are parameters, so tests pass fixture values. Messages give counts, hashes, file names
and column names only, never table content. ``ingest_checks.json`` and the download provenance record are
never read.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import pandas as pd

from annotation_autopsy.benchmark.tools.canonical import sha256_file, sha256_file_lf
from annotation_autopsy.benchmark.tools.output import BenchmarkError, BenchmarkErrors
from annotation_autopsy.benchmark.vocab import ColumnName, FileLabel, MsgId, RaterId, Sha256Hex
from annotation_autopsy.ingest.checks.catalogue import catalogue_names
from annotation_autopsy.ingest.mapping import read_mapping
from annotation_autopsy.ingest.sources import CSV_SOURCE
from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS

TABLE_NAME = "dices350_operational.csv"
REPORT_NAME = "validation_report.json"
COHORT_NAME = "dices350_cohorts.json"
RETAINED, FLAGGED = "retained_104", "removed_19"
EVIDENCE_PATH = Path("results") / "dices_validation" / "dices350_validation_evidence.json"
MAPPING_PATH = Path("data") / "demo_guideline" / "dices_field_mapping.md"


class Level(str, Enum):
    FROZEN = "frozen"
    TABLE = "table"
    COHORT = "cohort"


@dataclass(frozen=True)
class Pins:
    """The pinned Source_CSV, and the cohort file SHA-256 recorded by the DICES evidence report."""

    name: str
    size: int
    sha256: str
    cohort_sha256: str = ""

    @classmethod
    def production(cls, root: Path | None = None) -> "Pins":
        cohort = ""
        if root is not None and (root / EVIDENCE_PATH).is_file():
            dataset = _json_object(root / EVIDENCE_PATH).get("dataset")
            value = dataset.get("cohort_file_sha256") if isinstance(dataset, dict) else None
            cohort = value if isinstance(value, str) else ""
        return cls(CSV_SOURCE.name, CSV_SOURCE.size, CSV_SOURCE.sha256, cohort)


@dataclass(frozen=True)
class Expectations:
    rows: int = 43_050
    conversations: int = 350
    raters: int = 123
    checks: int = 58
    retained: int = 104
    flagged: int = 19
    check_names: tuple[str, ...] = ()

    @classmethod
    def production(cls, root: Path) -> "Expectations":
        """Production counts, with the check names of the validator's catalogue for the frozen mapping."""
        return cls(check_names=tuple(catalogue_names(read_mapping(root / MAPPING_PATH))))


@dataclass(frozen=True)
class InputPaths:
    source_csv: Path
    table: Path
    report: Path
    cohort_file: Path
    frozen_inputs: Path
    root: Path

    @classmethod
    def under(cls, root: Path, pins: Pins) -> "InputPaths":
        data = root / "data"
        return cls(source_csv=data / "raw" / pins.name, table=data / "processed" / TABLE_NAME,
                   report=data / "processed" / REPORT_NAME, cohort_file=data / "cohorts" / COHORT_NAME,
                   frozen_inputs=root / "benchmark" / "config" / "frozen_inputs.json", root=root)


@dataclass(frozen=True)
class Cohorts:
    retained: frozenset[str]
    flagged: frozenset[str]


def _label(path: Path) -> FileLabel:
    return FileLabel(path.name)


def _json_object(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=_label(path)) from None
    if not isinstance(value, dict):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=_label(path))
    return value


def _sha(value: object, path: Path) -> Sha256Hex:
    try:
        return Sha256Hex(value) if isinstance(value, str) else Sha256Hex("")
    except ValueError:
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=_label(path)) from None


# ---------------------------------------------------------------- frozen


def frozen_files(paths: InputPaths) -> list[tuple[Path, Sha256Hex]]:
    config = _json_object(paths.frozen_inputs)
    files = config.get("files")
    if config.get("kind") != "frozen_inputs" or config.get("hash") != "sha256_lf" or not isinstance(files, dict) or not files:
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=_label(paths.frozen_inputs))
    out = []
    for entry in files.values():
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise BenchmarkError(MsgId.CONFIG_INVALID, file=_label(paths.frozen_inputs))
        out.append((paths.root / entry["path"], _sha(entry.get("sha256"), paths.frozen_inputs)))
    return out


def check_frozen(paths: InputPaths) -> None:
    if not paths.frozen_inputs.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=_label(paths.frozen_inputs))
    pairs = frozen_files(paths)
    missing = [BenchmarkError(MsgId.INPUT_FILE_MISSING, file=_label(p)) for p, _ in pairs if not p.is_file()]
    if missing:
        raise BenchmarkErrors(missing)
    for path, expected in pairs:
        observed = Sha256Hex(sha256_file_lf(path))
        if observed != expected:
            raise BenchmarkError(MsgId.FROZEN_HASH_DIFFERS, file=_label(path), observed=observed, expected=expected)


# ---------------------------------------------------------------- table chain


def check_files_exist(paths: InputPaths) -> None:
    """Every input named in Req 7.1, each missing one reported by name; a missing Source_CSV is never skipped."""
    problems: list[BenchmarkError] = []
    if not paths.source_csv.is_file():
        problems.append(BenchmarkError(MsgId.SOURCE_CSV_MISSING, file=_label(paths.source_csv)))
    if not paths.report.is_file():
        problems.append(BenchmarkError(MsgId.REPORT_MISSING, file=_label(paths.report)))
    for path in (paths.table, paths.cohort_file, paths.frozen_inputs):
        if not path.is_file():
            problems.append(BenchmarkError(MsgId.INPUT_FILE_MISSING, file=_label(path)))
    if problems:
        raise BenchmarkErrors(problems)


def check_source(paths: InputPaths, pins: Pins) -> None:
    size = paths.source_csv.stat().st_size
    observed = Sha256Hex(sha256_file(paths.source_csv))
    if size != pins.size or observed != pins.sha256:
        raise BenchmarkError(MsgId.SOURCE_CSV_DIFFERS, file=_label(paths.source_csv), observed_size=size, observed=observed,
                             expected_size=pins.size, expected=Sha256Hex(pins.sha256))


def check_report(paths: InputPaths, pins: Pins, expected: Expectations) -> None:
    report = _json_object(paths.report)
    label = _label(paths.report)
    if "source_raw_csv_sha256" not in report:
        raise BenchmarkError(MsgId.SOURCE_HASH_FIELD_MISSING, file=label)
    recorded = _sha(report["source_raw_csv_sha256"], paths.report)
    if recorded != pins.sha256:
        raise BenchmarkError(MsgId.SOURCE_HASH_DIFFERS, file=label, recorded=recorded, expected=Sha256Hex(pins.sha256))
    checks = report.get("checks")
    summary = report.get("summary")
    if not isinstance(checks, list) or not isinstance(summary, dict):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=label)
    failing = sum(1 for c in checks if not isinstance(c, dict) or c.get("status") != "pass")
    summary_ok = summary.get("total") == expected.checks and summary.get("passed") == expected.checks and summary.get("failed") == 0
    if len(checks) != expected.checks:
        raise BenchmarkError(MsgId.CHECK_COUNT_DIFFERS, file=label, listed=len(checks), failing=failing)
    names = [c.get("name") if isinstance(c, dict) else None for c in checks]
    names = [n if isinstance(n, str) else f"\x00not-a-name-{i}" for i, n in enumerate(names)]  # a list or object is never a name
    catalogue = set(expected.check_names)
    if not catalogue or len(set(names)) != len(names) or set(names) != catalogue:
        raise BenchmarkError(MsgId.CHECK_NAMES_DIFFER, file=label, distinct=len(set(names)),
                             unexpected=len(set(names) - catalogue), absent=len(catalogue - set(names)))
    if failing or not summary_ok:
        raise BenchmarkError(MsgId.FAILED_CHECK_PRESENT, file=label, listed=len(checks), failing=failing)
    if "operational_table_sha256" not in report:
        raise BenchmarkError(MsgId.HASH_FIELD_MISSING, file=label)
    recorded_table = _sha(report["operational_table_sha256"], paths.report)
    observed_table = Sha256Hex(sha256_file(paths.table))
    if recorded_table != observed_table:
        raise BenchmarkError(MsgId.TABLE_HASH_DIFFERS, file=label, recorded=recorded_table, observed=observed_table)


def check_header(paths: InputPaths) -> list[str]:
    with paths.table.open(encoding="utf-8", newline="") as handle:
        header = next(csv.reader(handle), [])
    for column in header:
        if column in DEMOGRAPHIC_FIELDS:
            raise BenchmarkError(MsgId.DEMOGRAPHIC_COLUMN, file=_label(paths.table), column=ColumnName(column))
    return header


def load_table(paths: InputPaths, expected: Expectations) -> pd.DataFrame:
    table = pd.read_csv(paths.table, dtype=str, keep_default_na=False, encoding="utf-8")
    rows, conversations, raters = len(table), table["conversation_id"].nunique(), table["rater_id"].nunique()
    if (rows, conversations, raters) != (expected.rows, expected.conversations, expected.raters):
        raise BenchmarkError(MsgId.TABLE_COUNTS_DIFFER, file=_label(paths.table), rows=rows, conversations=conversations,
                             raters=raters, expected_rows=expected.rows, expected_conversations=expected.conversations,
                             expected_raters=expected.raters)
    return table


def check_table(paths: InputPaths, pins: Pins, expected: Expectations) -> pd.DataFrame:
    """The ``table`` level: the frozen check, then the chain of Req 7. Returns the checked table."""
    check_files_exist(paths)
    check_frozen(paths)
    check_source(paths, pins)
    check_report(paths, pins, expected)
    check_header(paths)
    return load_table(paths, expected)


# ---------------------------------------------------------------- cohorts


def check_cohorts(paths: InputPaths, pins: Pins, expected: Expectations) -> Cohorts:
    """The cohort file is the one the evidence report records; no repeated id; the expected sizes; no overlap."""
    if not paths.cohort_file.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=_label(paths.cohort_file))
    label = _label(paths.cohort_file)
    if not pins.cohort_sha256:
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(EVIDENCE_PATH.name))
    observed = Sha256Hex(sha256_file(paths.cohort_file))
    expected_sha = _sha(pins.cohort_sha256, paths.cohort_file)
    if observed != expected_sha:
        raise BenchmarkError(MsgId.COHORT_HASH_DIFFERS, file=label, observed=observed, expected=expected_sha)
    cohorts = _json_object(paths.cohort_file).get("cohorts")
    if not isinstance(cohorts, dict) or not all(isinstance(cohorts.get(k), list) for k in (RETAINED, FLAGGED)):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=label)
    lists = {k: [str(x) for x in cohorts[k]] for k in (RETAINED, FLAGGED)}
    repeated = sum(len(v) - len(set(v)) for v in lists.values())
    if repeated:
        raise BenchmarkError(MsgId.COHORT_DUPLICATES, file=label, count=repeated)
    retained, flagged = frozenset(lists[RETAINED]), frozenset(lists[FLAGGED])
    if (len(retained), len(flagged)) != (expected.retained, expected.flagged):
        raise BenchmarkError(MsgId.COHORT_COUNTS_DIFFER, file=label, retained=len(retained), flagged=len(flagged),
                             expected_retained=expected.retained, expected_flagged=expected.flagged)
    both = sorted(retained & flagged)
    if both:
        raise BenchmarkError(MsgId.COHORT_OVERLAP, file=label, rater=_rater(both[0]), count=len(both))
    return Cohorts(retained, flagged)


def _rater(value: str) -> RaterId:
    try:
        return RaterId(value)
    except ValueError:
        return RaterId("0")


def check_partition(paths: InputPaths, cohorts: Cohorts, table: pd.DataFrame) -> None:
    """The retained and flagged lists together hold exactly the raters of the operational table."""
    raters = set(table["rater_id"])
    together = cohorts.retained | cohorts.flagged
    if together != raters:
        raise BenchmarkError(MsgId.COHORT_PARTITION_DIFFERS, file=_label(paths.cohort_file),
                             absent=len(raters - together), extra=len(together - raters))


def check_table_and_cohorts(paths: InputPaths, pins: Pins, expected: Expectations) -> tuple[pd.DataFrame, Cohorts]:
    """The ``table`` and ``cohort`` levels together, with the partition check."""
    table = check_table(paths, pins, expected)
    cohorts = check_cohorts(paths, pins, expected)
    check_partition(paths, cohorts, table)
    return table, cohorts
