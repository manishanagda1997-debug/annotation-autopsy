"""Stage 4: run every check, write the working reports, and publish evidence only on a clean, full pass.

Exit codes: 0 all checks passed and evidence published; 1 a check failed;
2 an input is missing; 3 all checks passed but publishing was refused.
Never opens the research-only demographics file.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.checks.base import CheckResult  # noqa: E402
from annotation_autopsy.ingest.checks.catalogue import CheckContext, run_all  # noqa: E402
from annotation_autopsy.ingest.evidence import EvidenceError, build_evidence, can_publish, dirty_paths, input_problems  # noqa: E402
from annotation_autopsy.ingest.identity import GitRunner, collect_identity, make_git_runner, tracked_changes, utc_now  # noqa: E402
from annotation_autopsy.ingest.loader import load_operational_csv  # noqa: E402
from annotation_autopsy.ingest.mapping import read_mapping  # noqa: E402
from annotation_autopsy.ingest.publish import publish_evidence  # noqa: E402
from annotation_autopsy.ingest.report import exit_code, write_reports  # noqa: E402
from annotation_autopsy.ingest.sources import CSV_SOURCE, README_SOURCE  # noqa: E402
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


def main(argv: Sequence[str] | None = None, git: GitRunner | None = None, now: Callable[[], datetime] = utc_now) -> int:
    args = _parse(argv)
    operational = args.processed_dir / OPERATIONAL_NAME
    ingest_checks = args.processed_dir / INGEST_CHECKS_NAME
    required = [operational, ingest_checks, args.cohort_file, args.raw_dir / CSV_SOURCE.name, args.raw_dir / README_SOURCE.name]
    missing = [p for p in required if not p.is_file()]
    if missing:
        for path in missing:
            print(f"ERROR missing input: {path}", file=sys.stderr)
        return 2
    mapping = read_mapping(MAPPING)
    df = load_operational_csv(operational, mapping)
    cohorts, source = read_cohort_file(args.cohort_file)
    ingest_sha, ingest_results = _ingest(ingest_checks)
    results = run_all(CheckContext(df, mapping, cohorts, source, ingest_results))
    write_reports(results, args.processed_dir / REPORT_JSON, args.processed_dir / REPORT_MD)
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