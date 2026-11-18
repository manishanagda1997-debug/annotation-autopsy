"""Run the four pipeline stages on synthetic data in a temporary folder.

The README is constructed, so stage 3 is given a matching expected source
instead of the pinned one. Git is faked; no real git command is run.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import build_cohorts as stage3
import build_operational as stage2
import validate_dices as stage4
from annotation_autopsy.ingest.sources import CSV_SOURCE, README_SOURCE, SourceFile
from tests.fixtures.synthetic import make_synthetic_frame, write_synthetic_csv

FAKE_REVISION = "0123456789abcdef0123456789abcdef01234567"
FIXED_NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def fake_git(status: str = "", revision: str = FAKE_REVISION):
    def run(args: Sequence[str]) -> str:
        if list(args[:1]) == ["rev-parse"]:
            return revision + "\n"
        if list(args[:1]) == ["status"]:
            return status
        raise AssertionError(f"unexpected git call {args}")

    return run


@dataclass(frozen=True)
class SyntheticRun:
    root: Path

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def processed(self) -> Path:
        return self.root / "processed"

    @property
    def cohort_file(self) -> Path:
        return self.root / "cohorts" / "cohorts.json"

    @property
    def results(self) -> Path:
        return self.root / "results"

    @property
    def demographics(self) -> Path:
        return self.processed / stage2.DEMOGRAPHICS_CSV.name


def prepare(root: Path, n_items: int = 2, removed: Sequence[int] = range(104, 123)) -> tuple[SyntheticRun, SourceFile]:
    """123 raters x ``n_items`` conversations, and a README listing the given raters as removed."""
    run = SyntheticRun(root)
    run.raw.mkdir(parents=True)
    frame = make_synthetic_frame(n_raters=123, n_items=n_items)
    write_synthetic_csv(run.raw / CSV_SOURCE.name, frame)
    ids = list(dict.fromkeys(frame["rater_id"]))
    listed = ", ".join(f"'{ids[i]}'" for i in removed)
    readme = f"# Synthetic README\n\n## Removed raters ##\n`removed_raters_350 = [{listed}]`\n".encode()
    (run.raw / README_SOURCE.name).write_bytes(readme)
    source = SourceFile(README_SOURCE.name, README_SOURCE.url, len(readme), hashlib.sha256(readme).hexdigest())
    return run, source


def stage2_run(run: SyntheticRun) -> int:
    return stage2.main(["--raw-csv", str(run.raw / CSV_SOURCE.name), "--processed-dir", str(run.processed)])


def stage3_run(run: SyntheticRun, source: SourceFile) -> int:
    return stage3.main(
        ["--readme", str(run.raw / README_SOURCE.name), "--operational", str(run.processed / stage4.OPERATIONAL_NAME), "--cohort-file", str(run.cohort_file)],
        readme_source=source,
    )


def fixture_csv_source(run: SyntheticRun) -> SourceFile:
    """A source pin that matches the synthetic raw CSV, in place of the real pinned one."""
    data = (run.raw / CSV_SOURCE.name).read_bytes()
    return SourceFile(CSV_SOURCE.name, CSV_SOURCE.url, len(data), hashlib.sha256(data).hexdigest())


def stage4_run(run: SyntheticRun, git=None, csv_source: SourceFile | None = None) -> int:
    raw_csv = run.raw / CSV_SOURCE.name
    if csv_source is None:
        csv_source = fixture_csv_source(run) if raw_csv.is_file() else CSV_SOURCE
    return stage4.main(
        ["--raw-dir", str(run.raw), "--processed-dir", str(run.processed), "--cohort-file", str(run.cohort_file), "--results-dir", str(run.results)],
        git=git or fake_git(),
        now=lambda: FIXED_NOW,
        csv_source=csv_source,
    )


def output_bytes(run: SyntheticRun, include_demographics: bool = True) -> dict[str, bytes]:
    files = {p.name: p.read_bytes() for p in run.processed.iterdir()}
    if not include_demographics:
        files.pop(run.demographics.name, None)
    files["cohorts.json"] = run.cohort_file.read_bytes()
    return files