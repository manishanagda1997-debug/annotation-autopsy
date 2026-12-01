"""Compare stored model answers with the human evidence and write committed aggregate tables (Requirement 8).

Usage: python scripts/compare_model_answers.py --run-id <run_id> [--run-id ...]

Each run must already be stored (records and summary). The human evidence is read only after that check. The tables
go to ``results/model_answers/comparison_<dataset_id>.json``, one file per dataset, with the runs in alphabetical
order of provider and model. No row-level text, rater ID, demographic field or combined figure is written.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from annotation_autopsy.model_answers.compare import humans  # noqa: E402
from annotation_autopsy.model_answers.compare.answers import (  # noqa: E402
    RunAnswers,
    RunIntegrityError,
    StoredRunMissing,
    load_manifest,
    load_run,
)
from annotation_autopsy.model_answers.compare.tables import (  # noqa: E402
    HUMAN_AGREEMENT_RULE,
    dices_table,
    goemotions_table,
    mhs_table,
    privacyalign_table,
)
from annotation_autopsy.model_answers.config import Plan  # noqa: E402
from annotation_autopsy.ingest.study.docs import read_document  # noqa: E402

RESULTS_DIR = "results/model_answers"
TASKS = {"dices350": "safety_rating", "privacyalign": "pair_judgement", "goemotions": "emotion_labels", "measuring_hate_speech": "survey_answers"}


def _table(root: Path, run: RunAnswers, manifest: dict, seed: int) -> dict:
    keys = manifest["case_keys"]
    if run.dataset_id == "dices350":
        cohorts = humans.dices_cohorts(root)
        return {name: dices_table(run.valid, humans.dices_ratings(root, keys, members), seed) for name, members in cohorts.items()}
    if run.dataset_id == "privacyalign":
        table = privacyalign_table(run.valid, humans.privacyalign_ratings(root, keys), manifest.get("presented_order") or {}, seed)
        table["author_flagged_annotations_in_sample"] = humans.privacyalign_author_flag_count(root, keys)
        return table
    if run.dataset_id == "goemotions":
        return goemotions_table(run.valid, humans.goemotions_ratings(root, keys), seed)
    return mhs_table(run.valid, humans.mhs_ratings(root, keys), seed)


def _dataset_of(run_id: str) -> str:
    matches = [d for d in TASKS if f"-{d}-{TASKS[d]}-" in run_id]
    if len(matches) != 1:
        raise RunIntegrityError(f"run {run_id}: the run ID names no single dataset and Task_Type")
    return matches[0]


def compare(root: Path, run_ids: list[str]) -> list[Path]:
    """Two phases: every requested run is checked first; human evidence is read only after all of them pass."""
    seed = read_document(root / "data/model_answers/plan.json", Plan).seed
    checked = []
    for run_id in run_ids:
        dataset = _dataset_of(run_id)
        manifest, manifest_sha = load_manifest(root, dataset, TASKS[dataset])
        checked.append((load_run(root, run_id, dataset, TASKS[dataset], manifest["case_keys"]), manifest, manifest_sha))
    by_dataset: dict[str, list[dict]] = {}
    for run, manifest, manifest_sha in checked:
        dataset = run.dataset_id
        by_dataset.setdefault(dataset, []).append({
            "provider": run.provider,
            "model_id": run.model_id,
            "run_id": run.run_id,
            "template_version": run.template_version,
            "manifest_sha256": manifest_sha,
            "cases_in_manifest": len(manifest["case_keys"]),
            "final_outcome_counts": run.outcome_counts,
            "status_counts": run.status_counts,
            "tables": _table(root, run, manifest, seed),
        })
    written = []
    for dataset, runs in sorted(by_dataset.items()):
        runs.sort(key=lambda r: (r["provider"], r["model_id"]))
        document = {"dataset_id": dataset, "task_type": TASKS[dataset], "bootstrap": {"seed": seed, "unit": "Case", "interval": "95 percent percentile"},
                    "human_agreement_split": HUMAN_AGREEMENT_RULE, "runs": runs}
        path = root / RESULTS_DIR / f"comparison_{dataset}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", action="append", required=True)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    try:
        for path in compare(args.root, args.run_id):
            print(f"written: {path.relative_to(args.root).as_posix()}")
    except (StoredRunMissing, RunIntegrityError, humans.HumanDataError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
