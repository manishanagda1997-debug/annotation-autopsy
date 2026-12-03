"""Score the two engine configurations on one split (stage 9 task 7; Requirement 10, protocol section 10).

The expected run set is fixed here, not by the caller: one Run_Record for each configuration of
``data/engine/configurations.json`` (external and local). For dev, ``--run-id-external`` and ``--run-id-local`` are both
required; for held-out, exactly one complete Run_Record per configuration must exist in the held-out record folder. The gold
key is opened only after every expected run is complete, matches its configuration name and hash and the input SHA-256,
covers exactly the input's case IDs, and, for held-out, carries the ``engine-v1`` commit.

Writes ``results/engine/<split>_metrics.json`` (metrics and counts only). The per-case table and the error list go into the
record folder for dev, and into the held-out root for held-out. Imports no engine module.

Exit codes: 0 scored; 2 invalid arguments or input; 3 refused by the gate (the gold key was not opened).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.case.loader import load_cases  # noqa: E402
from annotation_autopsy.benchmark.gold.schema import GoldKey  # noqa: E402
from annotation_autopsy.evaluation import score  # noqa: E402

CONFIGURATIONS = Path("data/engine/configurations.json")
GUIDELINE = Path("data/demo_guideline/demo_safety_guideline_v1.md")
RESULTS = Path("results/engine")


def configuration_hash(raw: bytes) -> str:
    data = json.loads(raw.decode("utf-8"))
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def read_run(folder: Path, configuration: str) -> score.RunFiles:
    record_path = folder / "run_record.json"
    run_record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.is_file() else None
    cases: dict[str, dict] = {}
    duplicates: list[str] = []
    for path in sorted((folder / "cases").glob("*.json")) if (folder / "cases").is_dir() else []:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["case_key"] in cases:
            duplicates.append(record["case_key"])
        cases[record["case_key"]] = record
    return score.RunFiles(configuration, run_record, cases, tuple(duplicates))


def heldout_runs(record_folder: Path) -> tuple[dict[str, score.RunFiles], list[str]]:
    found: dict[str, list[Path]] = {}
    for path in sorted(record_folder.glob("*/run_record.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("complete") and data.get("mode") == "heldout":
            found.setdefault(data.get("configuration", ""), []).append(path.parent)
    problems = [f"{name}: {len(found.get(name, []))} complete held-out Run_Records, exactly one is required"
                for name in score.EXPECTED_CONFIGURATIONS if len(found.get(name, [])) != 1]
    runs = {name: read_run(folders[0], name) for name, folders in found.items() if len(folders) == 1}
    return runs, problems


def tag_commit(root: Path) -> str | None:
    done = subprocess.run(["git", "rev-parse", "engine-v1^{commit}"], cwd=root, capture_output=True, check=False, timeout=60)
    return done.stdout.decode().strip() if done.returncode == 0 else None


def run(argv: Sequence[str], *, out: Callable[[str], None] = print, commit_of_tag: Callable[[Path], str | None] = tag_commit,
        open_gold: Callable[[Path], bytes] = lambda p: p.read_bytes()) -> int:
    parser = argparse.ArgumentParser(prog="score_engine.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--split", required=True, choices=["dev", "heldout"])
    parser.add_argument("--record-folder", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--gold-key", type=Path, required=True)
    parser.add_argument("--agreement-report", type=Path, required=True)
    parser.add_argument("--run-id-external")
    parser.add_argument("--run-id-local")
    parser.add_argument("--heldout-root", type=Path)
    parser.add_argument("--dev-gold-key", type=Path, help="held-out only: the sealed dev gold key, for the exercised-rule split")
    parser.add_argument("--resamples", type=int, default=score.BOOTSTRAP_RESAMPLES)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    if args.split == "dev" and not (args.run_id_external and args.run_id_local):
        out("REFUSED dev scoring needs both --run-id-external and --run-id-local")
        return 2
    if args.split == "heldout" and (args.heldout_root is None or args.dev_gold_key is None or args.run_id_external or args.run_id_local):
        out("REFUSED held-out scoring needs --heldout-root and --dev-gold-key and takes no run IDs")
        return 2
    config_sha = configuration_hash((root / CONFIGURATIONS).read_bytes())
    input_bytes = args.input.read_bytes()
    cases = load_cases(args.input)
    case_ids = [c.case_id for c in cases]
    if args.split == "dev":
        runs = {"external": read_run(args.record_folder / args.run_id_external, "external"),
                "local": read_run(args.record_folder / args.run_id_local, "local")}
        problems, commit = [], None
    else:
        runs, problems = heldout_runs(args.record_folder)
        commit = commit_of_tag(root)
        if commit is None:
            problems.append("the engine-v1 tag does not exist")
    problems += score.gate_problems(runs, config_sha, hashlib.sha256(input_bytes).hexdigest(), case_ids, commit)
    if problems:
        for problem in problems:
            out(f"REFUSED {problem}")
        out("the gold key was not opened")
        return 3
    gold_doc = json.loads(open_gold(args.gold_key).decode("utf-8"))
    gold = {g.case_id: g for g in (GoldKey.model_validate(c) for c in gold_doc["cases"])}
    if sorted(gold) != sorted(case_ids) or any(g.split.value != args.split for g in gold.values()):
        out("REFUSED the gold key does not match the split's case IDs")
        return 2
    clauses = score.guideline_clauses((root / GUIDELINE).read_text(encoding="utf-8"))
    reasons = {c.case_id: c.qc_reason for c in cases}
    agreement = json.loads(args.agreement_report.read_text(encoding="utf-8"))
    split_row = next((s for s in agreement["splits"] if s["split"] == args.split), None)
    metrics: dict = {"split": args.split, "cases": len(case_ids), "configuration_sha256": config_sha,
                     "median_qc_reason_words": score.median_reason_words(reasons, gold),
                     "labelling_agreement": {"raw_agreement": split_row and split_row["raw_agreement"], "kappa": split_row and split_row["kappa"],
                                             "initial_disagreements": agreement["adjudication"]["initial_disagreements"],
                                             "rewritten": agreement["adjudication"]["rewritten"]["count"],
                                             "replaced": agreement["adjudication"]["replaced"]["count"]},
                     "configurations": {}}
    details: dict = {}
    dev_rules: set[str] = set()
    if args.split == "heldout":
        dev_doc = json.loads(open_gold(args.dev_gold_key).decode("utf-8"))
        dev_rules = {r for c in dev_doc["cases"] for r in c["expected_rules"]}
    for name, run_files in runs.items():
        returned = score.returned_outcomes(run_files.cases)
        pairs = score.scoring_pairs(gold, returned)
        block = {"run_id": run_files.run_record["run_id"], "engine_failures": sum(r == score.FAILURE for r in returned.values()),
                 **score.outcome_metrics(pairs, args.resamples), "citations": score.citation_measures(run_files.cases, gold, clauses)}
        if args.split == "heldout":
            block["exercised_rule_split"] = score.exercised_split(gold, dev_rules, returned)
        metrics["configurations"][name] = block
        details[name] = {"per_case": [{"case_id": c, "expected": e, "returned": r} for c, (e, r) in zip(sorted(gold), pairs, strict=True)],
                         "errors": score.error_list(run_files.cases, gold)}
    results = root / RESULTS
    results.mkdir(parents=True, exist_ok=True)
    (results / f"{args.split}_metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    detail_folder = args.heldout_root if args.split == "heldout" else args.record_folder
    (detail_folder / f"{args.split}_per_case_and_errors.json").write_text(json.dumps(details, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for name, block in metrics["configurations"].items():
        out(f"{name}: macro-F1 {block['macro_f1']} (95% interval {block['macro_f1_interval_95']}), Engine_Failures {block['engine_failures']}, "
            f"rule-reference validity {block['citations']['rule_reference_validity']}, fabricated citations {block['citations']['fabricated_citations']}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    return run(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    sys.exit(main())
