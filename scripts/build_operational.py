"""Stage 2: build the operational table and the research-only demographics file.

Exit codes: 0 ok, 2 header or load error.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.checks.base import CheckResult  # noqa: E402
from annotation_autopsy.ingest.header import HeaderError  # noqa: E402
from annotation_autopsy.ingest.loader import LoadError  # noqa: E402
from annotation_autopsy.ingest.mapping import MappingError  # noqa: E402
from annotation_autopsy.ingest.operational import build_operational  # noqa: E402
from annotation_autopsy.ingest.sources import CSV_SOURCE  # noqa: E402

RAW_CSV = REPO_ROOT / "data" / "raw" / CSV_SOURCE.name
MAPPING = REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md"
PROCESSED = REPO_ROOT / "data" / "processed"
OPERATIONAL_CSV = PROCESSED / "dices350_operational.csv"
DEMOGRAPHICS_CSV = PROCESSED / "dices350_demographics_research_only.csv"
INGEST_CHECKS = PROCESSED / "ingest_checks.json"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 2: build the operational table.")
    parser.add_argument("--raw-csv", type=Path, default=RAW_CSV)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED)
    args = parser.parse_args(argv)
    out = args.processed_dir
    try:
        result = build_operational(
            args.raw_csv,
            MAPPING,
            out / OPERATIONAL_CSV.name,
            out / DEMOGRAPHICS_CSV.name,
            out / INGEST_CHECKS.name,
        )
    except (HeaderError, LoadError, MappingError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    print(report_line(result))
    return 0


def report_line(result: CheckResult) -> str:
    """One summary line. A failed consistency check is a warning, not an OK."""
    if result.status == "pass":
        return f"OK operational table written; {result.name}: pass"
    return (
        f"WARNING demographic consistency check failed ({result.observed} raters with inconsistent values); "
        "the operational table was written, but Stage 4 validation will fail"
    )

if __name__ == "__main__":
    raise SystemExit(main())