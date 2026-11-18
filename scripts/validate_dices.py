"""Stage 4: run every check, write the working reports, and publish evidence only on a clean, full pass.

Exit codes: 0 all checks passed and evidence published; 1 a check failed;
2 an input is missing; 3 all checks passed but publishing was refused;
4 the raw source CSV differs from the pinned size or SHA-256, or the raw CSV or
the operational table changed during validation (no report is written).
The working report also records the SHA-256 of the operational table checked
in this run and the verified SHA-256 of the raw source CSV.

When the raw CSV is missing, differs from the pin, or either input changed
during validation, any existing working reports in the processed folder are
removed, so an older report cannot look current. The evidence folder is not
touched on these paths.

The second fingerprint check, made just before the working reports are written,
is an additional safeguard against files changing during validation. It detects
a change between the first and second fingerprints. It does not rule out every
possible concurrent change, for example one made and reverted between the two
checks, or one made after the second check.
Never opens the research-only demographics file.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.checks.base import CheckResult  # noqa: E402
from annotation_autopsy.ingest.checks.catalogue import CheckContext, run_all  # noqa: E402
from annotation_autopsy.ingest.fileio import sha256_file  # noqa: E402
from annotation_autopsy.ingest.evidence import EvidenceError, build_evidence, can_publish, dirty_paths, input_problems  # noqa: E402
from annotation_autopsy.ingest.identity import GitRunner, collect_identity, make_git_runner, tracked_changes, utc_now  # noqa: E402
from annotation_autopsy.ingest.loader import load_operational_csv  # noqa: E402
from annotation_autopsy.ingest.mapping import read_mapping  # noqa: E402
from annotation_autopsy.ingest.publish import publish_evidence  # noqa: E402
from annotation_autopsy.ingest.report import exit_code, write_reports  # noqa: E402
from annotation_autopsy.ingest.sources import CSV_SOURCE, README_SOURCE, SourceFile  # noqa: E402
from annotation_autopsy.reference.cohorts import read_cohort_file  # noqa: E402

MAPPING = REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md"
RAW_DIR = REPO_ROOT / "data" / "raw"
PROCESSED = REPO_ROOT / "data" / "processed"
COHORT_FILE = REPO_ROOT / "data" / "cohorts" / "dices350_cohorts.json"
RESULTS_DIR = REPO_ROOT / "results" / "dices_validation"
OPERATIONAL_NAME = "dices350_operational.csv"
INGEST_CHECKS_NAME = "ingest_checks.json"
REPORT_JSON = "validation_report.json"
REPORT_MD = "validation_report.md"


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage 4: validate the DICES-350 data.")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED)
    parser.add_argument("--cohort-file", type=Path, default=COHORT_FILE)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    return parser.parse_args(argv)


def _ingest(path: Path) -> tuple[str | None, list[CheckResult]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("source_raw_csv_sha256"), [CheckResult.from_json(c) for c in data.get("checks", [])]


Fingerprint = tuple[int, str]


def fingerprint(path: Path) -> Fingerprint:
    """Size and SHA-256 of a file."""
    return path.stat().st_size, sha256_file(path)


def pin_problem(found: Fingerprint, csv_source: SourceFile) -> str | None:
    """Why a raw CSV fingerprint is not the pinned source, or None when size and SHA-256 match."""
    size, sha = found
    if size != csv_source.size or sha != csv_source.sha256:
        return f"source hash differs: pinned size {csv_source.size} sha256 {csv_source.sha256}, found size {size} sha256 {sha}"
    return None


def source_hash_problem(raw_csv: Path, csv_source: SourceFile) -> str | None:
    """Why the raw CSV is not the pinned source, or None when its size and SHA-256 match."""
    if not raw_csv.is_file():
        return "source CSV missing"
    return pin_problem(fingerprint(raw_csv), csv_source)


def changed_inputs(initial: Mapping[str, tuple[Path, Fingerprint]]) -> list[str]:
    """Labels of the files whose fingerprint now differs from the initial one, or that can no longer be read."""
    changed = []
    for label, (path, first) in initial.items():
        try:
            now_fp = fingerprint(path)
        except OSError:
            now_fp = None
        if now_fp != first:
            changed.append(label)
    return changed


def invalidate_working_reports(processed_dir: Path) -> list[Path]:
    """Remove the working JSON and Markdown reports, if present. Nothing else is touched."""
    removed = []
    for name in (REPORT_JSON, REPORT_MD):
        path = processed_dir / name
        if path.is_file():
            path.unlink()
            removed.append(path)
    return removed


def fail_without_report(processed_dir: Path, problem: str, code: int) -> int:
    """The shared clean-up for every source failure: remove working reports, report the problem, return ``code``."""
    removed = invalidate_working_reports(processed_dir)
    note = " Existing working reports removed." if removed else ""
    print(f"ERROR {problem}. No report written.{note}", file=sys.stderr)
    return code


def _gate(args: argparse.Namespace, results: list[CheckResult], ingest_sha: str | None, git: GitRunner, now: Callable[[], datetime]):
    identity, issues, dirty = None, [], []
    try:
        identity = collect_identity(args.raw_dir / CSV_SOURCE.name, args.raw_dir / README_SOURCE.name, args.cohort_file, git, now)
        issues = input_problems(identity, ingest_sha)
    except (EvidenceError, subprocess.CalledProcessError, OSError) as exc:
        issues = [f"identity could not be collected: {exc}"]
    try:
        dirty = dirty_paths(tracked_changes(git))
    except (subprocess.CalledProcessError, OSError) as exc:
        dirty = [f"<git status failed: {exc}>"]
    return identity, can_publish(results, identity, issues, dirty)


def main(
    argv: Sequence[str] | None = None,
    git: GitRunner | None = None,
    now: Callable[[], datetime] = utc_now,
    csv_source: SourceFile = CSV_SOURCE,
) -> int:
    args = _parse(argv)
    operational = args.processed_dir / OPERATIONAL_NAME
    ingest_checks = args.processed_dir / INGEST_CHECKS_NAME
    required = [operational, ingest_checks, args.cohort_file, args.raw_dir / CSV_SOURCE.name, args.raw_dir / README_SOURCE.name]
    raw_csv = args.raw_dir / CSV_SOURCE.name
    missing = [p for p in required if not p.is_file()]
    if missing:
        for path in missing:
            if path != raw_csv:
                print(f"ERROR missing input: {path}", file=sys.stderr)
        if raw_csv in missing:
            return fail_without_report(args.processed_dir, f"source CSV missing: {raw_csv}", 2)
        return 2
    raw_initial = fingerprint(raw_csv)
    problem = pin_problem(raw_initial, csv_source)
    if problem is not None:
        return fail_without_report(args.processed_dir, problem, 4)
    table_initial = fingerprint(operational)
    mapping = read_mapping(MAPPING)
    df = load_operational_csv(operational, mapping)
    cohorts, source = read_cohort_file(args.cohort_file)
    ingest_sha, ingest_results = _ingest(ingest_checks)
    results = run_all(CheckContext(df, mapping, cohorts, source, ingest_results))
    changed = changed_inputs({"raw CSV": (raw_csv, raw_initial), "operational table": (operational, table_initial)})
    if changed:
        return fail_without_report(args.processed_dir, "input changed during validation: " + ", ".join(changed), 4)
    hashes = {"operational_table_sha256": table_initial[1], "source_raw_csv_sha256": csv_source.sha256}
    write_reports(results, args.processed_dir / REPORT_JSON, args.processed_dir / REPORT_MD, extra=hashes)
    failed = [r.name for r in results if r.status == "fail"]
    print(f"{len(results)} checks: {len(results) - len(failed)} passed, {len(failed)} failed. Working reports in {args.processed_dir}.")
    if failed:
        print("FAILED " + ", ".join(failed))
        return exit_code(results, [])
    identity, reasons = _gate(args, results, ingest_sha, git or make_git_runner(REPO_ROOT), now)
    code = exit_code(results, reasons)
    if code == 3:
        for reason in reasons:
            print(f"NOT PUBLISHED {reason}")
        return code
    assert identity is not None
    publish_evidence(args.results_dir, build_evidence(results, identity))
    print(f"PUBLISHED evidence report in {args.results_dir} for revision {identity.project_revision}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())