"""Compare the stored answers of two or more model runs of one dataset with each other, on matched Cases (Requirement 12, criterion 5).

Usage: python scripts/compare_models.py --run-id <run_id> --run-id <run_id> [--run-id ...]

Every run must already be stored. The human evidence is read only after every run passes its checks. The table goes to
``results/model_answers/model_agreement_<dataset_id>.json``. DICES-350 is compared once per rater cohort: the 104
retained raters are the main reference, and the 19 flagged raters and all 123 raters are sensitivity tables, the same
cohorts as the per-run comparison (Requirement 8, criterion 5.1). Only DICES-350
and PrivacyAlign are supported. No row-level text, rater ID, demographic field, combined score or ranking is written.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from annotation_autopsy.ingest.study.docs import DocumentError, read_document  # noqa: E402
from annotation_autopsy.model_answers.compare import humans  # noqa: E402
from annotation_autopsy.model_answers.compare.agreement import (  # noqa: E402
    DICES_MAIN_COHORT,
    AgreementError,
    agreement_document,
    check_runs,
    coverage,
    dices_cohort_agreement,
    matched_cases,
    privacyalign_agreement,
)
from annotation_autopsy.model_answers.compare.answers import RunIntegrityError, StoredRunMissing, load_manifest, load_run  # noqa: E402
from annotation_autopsy.model_answers.config import Plan  # noqa: E402

RESULTS_DIR = "results/model_answers"
TASKS = {"dices350": "safety_rating", "privacyalign": "pair_judgement"}


def _dataset_of(run_id: str) -> str:
    matches = [d for d in TASKS if f"-{d}-{TASKS[d]}-" in run_id]
    if len(matches) != 1:
        raise AgreementError(f"run {run_id}: only DICES-350 and PrivacyAlign runs are compared with each other")
    return matches[0]


def compare(root: Path, run_ids: list[str]) -> Path:
    """Two phases: every run is checked first; human evidence is read only after all of them pass."""
    if len(set(run_ids)) != len(run_ids):
        raise AgreementError("a run is given more than once")
    if len(run_ids) < 2:
        raise AgreementError("at least two runs are needed for a model-to-model comparison")
    datasets = {_dataset_of(r) for r in run_ids}
    if len(datasets) != 1:
        raise AgreementError("the runs are not of one dataset")
    dataset = datasets.pop()
    seed = read_document(root / "data/model_answers/plan.json", Plan).seed
    manifest, _ = load_manifest(root, dataset, TASKS[dataset])
    keys = manifest["case_keys"]
    runs = sorted((load_run(root, r, dataset, TASKS[dataset], keys) for r in run_ids), key=lambda r: (r.provider, r.model_id))
    check_runs(runs)
    matched = matched_cases(*runs)
    if dataset == "dices350":
        ratings = {name: humans.dices_ratings(root, keys, members) for name, members in humans.dices_cohorts(root).items()}
        tables = dices_cohort_agreement(runs, ratings, matched, seed)
        main_cohort: str | None = DICES_MAIN_COHORT
    else:
        tables = privacyalign_agreement(runs, humans.privacyalign_ratings(root, keys), manifest["presented_order"], matched, seed)
        main_cohort = None
    document = agreement_document(runs, coverage(runs, len(keys), matched), tables, seed, main_cohort)
    path = root / RESULTS_DIR / f"model_agreement_{dataset}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", action="append", required=True)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    try:
        path = compare(args.root, args.run_id)
    except (StoredRunMissing, RunIntegrityError, humans.HumanDataError, AgreementError, DocumentError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 3
    print(f"written: {path.relative_to(args.root).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
