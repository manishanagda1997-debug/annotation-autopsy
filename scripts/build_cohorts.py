"""Stage 3: build data/cohorts/dices350_cohorts.json from the pinned README.

Reads the operational table for the rater IDs. Never opens the research-only
demographics file. Exit codes: 0 ok, 2 cohort error.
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

from annotation_autopsy.ingest.header import HeaderError  # noqa: E402
from annotation_autopsy.ingest.loader import LoadError, load_operational_csv  # noqa: E402
from annotation_autopsy.ingest.mapping import read_mapping  # noqa: E402
from annotation_autopsy.ingest.sources import README_SOURCE, SourceFile  # noqa: E402
from annotation_autopsy.reference.cohorts import CohortError, build_cohorts  # noqa: E402

MAPPING = REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md"
RAW_README = REPO_ROOT / "data" / "raw" / README_SOURCE.name
OPERATIONAL_CSV = REPO_ROOT / "data" / "processed" / "dices350_operational.csv"
COHORT_FILE = REPO_ROOT / "data" / "cohorts" / "dices350_cohorts.json"


def main(argv: Sequence[str] | None = None, readme_source: SourceFile = README_SOURCE) -> int:
    parser = argparse.ArgumentParser(description="Stage 3: build the rater cohorts.")
    parser.add_argument("--readme", type=Path, default=RAW_README)
    parser.add_argument("--operational", type=Path, default=OPERATIONAL_CSV)
    parser.add_argument("--cohort-file", type=Path, default=COHORT_FILE)
    args = parser.parse_args(argv)
    try:
        table = load_operational_csv(args.operational, read_mapping(MAPPING))
        rater_ids = list(dict.fromkeys(table["rater_id"].tolist()))
        cohorts = build_cohorts(args.readme, rater_ids, args.cohort_file, readme_source)
    except (CohortError, HeaderError, LoadError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    print(
        f"OK cohorts written: retained_104={len(cohorts.retained_104)}, "
        f"removed_19={len(cohorts.removed_19)}, all_123={len(cohorts.all_123)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())