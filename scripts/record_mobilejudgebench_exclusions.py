"""Record the verified MobileJudgeBench exclusions in its Dataset_Record."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.study.docs import DatasetRecord, Uncertainty, dumps_document, write_document  # noqa: E402
from annotation_autopsy.ingest.study.mobilejudgebench import (  # noqa: E402
    DATASET_ID,
    REASON_CODES,
    EligibilityDocument,
    EligibilityError,
    read_eligibility,
    verify_eligibility_sources,
)
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.script_steps import (  # noqa: E402
    Stop,
    build_settings,
    check_anchor,
    check_gates,
    check_paths,
    read_documents,
)
from annotation_autopsy.ingest.study.snapshot import Inspector, os_inspect  # noqa: E402

_UNCERTAINTY_ID = "ui-tars-no-elements"
_OLD_CONFIRMATION = " This is confirmed from CHECKSUMS_files.sha256 at task 18.6."
_COUNT_MARKER = " Confirmed exclusion counts by reason code:"
_EXPECTED_REASON = "every UI-TARS trajectory is expected to be excluded with that reason."
_CONFIRMED_REASON = "every UI-TARS trajectory is excluded with reason code ui_elements_not_listed."


def _updated_uncertainty(uncertainty: Uncertainty, document: EligibilityDocument) -> Uncertainty:
    text = uncertainty.text.split(_OLD_CONFIRMATION, 1)[0].split(_COUNT_MARKER, 1)[0]
    if _EXPECTED_REASON in text:
        text = text.replace(_EXPECTED_REASON, _CONFIRMED_REASON)
    elif _CONFIRMED_REASON not in text:
        raise EligibilityError("ui-tars-no-elements has an unexpected statement")
    counts = "; ".join(f"{code}={document.counts.reason_counts[code]}" for code in sorted(REASON_CODES))
    text = f"{text}{_COUNT_MARKER} {counts}. A null entry inside a present file does not change eligibility."
    return Uncertainty(id=uncertainty.id, item=uncertainty.item, text=text, acknowledged=uncertainty.acknowledged)


def _updated_record(record: DatasetRecord, document: EligibilityDocument) -> DatasetRecord:
    matches = [item for item in record.uncertainties if item.id == _UNCERTAINTY_ID]
    if len(matches) != 1:
        raise EligibilityError("Dataset_Record must contain one ui-tars-no-elements uncertainty")
    uncertainties = [
        _updated_uncertainty(item, document) if item.id == _UNCERTAINTY_ID else item
        for item in record.uncertainties
    ]
    data = record.model_dump(mode="python")
    data["excluded_items"] = [item.model_dump(mode="python") for item in document.excluded_items]
    data["uncertainties"] = [item.model_dump(mode="python") for item in uncertainties]
    return DatasetRecord.model_validate(data)


def record_exclusions(root: Path, inspect: Inspector = os_inspect) -> EligibilityDocument:
    settings = build_settings(DATASET_ID, root, None, None)
    documents = read_documents(settings)
    check_paths(documents)
    check_gates(documents)
    check_anchor(root, inspect)
    paths = StudyPaths(root)
    eligibility_path = paths.data / "processed" / DATASET_ID / "eligibility.json"
    document = read_eligibility(eligibility_path)
    verify_eligibility_sources(paths, documents.pin, document)
    record_path = paths.study_dir(DATASET_ID) / "dataset_record.json"
    updated = _updated_record(documents.record, document)
    output = dumps_document(updated).encode("utf-8")
    if record_path.read_bytes() != output:
        write_document(record_path, updated)
    return document


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record_mobilejudgebench_exclusions.py",
        description=__doc__.split("\n")[0],
        allow_abbrev=False,
    )
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def main(argv: list[str] | None = None, inspect: Inspector = os_inspect) -> int:
    try:
        args = _parser().parse_args(argv)
        document = record_exclusions(args.root, inspect)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    except Stop as exc:
        print(f"ERROR {exc.message}", file=sys.stderr)
        return exc.code
    except (EligibilityError, OSError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    print("OK data/study_datasets/mobilejudgebench/dataset_record.json")
    for code, count in sorted(document.counts.reason_counts.items()):
        print(f"count {code}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
