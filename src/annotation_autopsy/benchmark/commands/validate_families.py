"""``validate_families.py``: check a Family_File (and, optionally, the other split's file) against the protocol.

Runs the ``frozen`` integrity level, loads the Planned_Pool and the Guideline_V1 rule set, and reports every
violation as a family id (or an outcome group) with the protocol section it breaks, or, on a pass, the number of
families and planned cases per outcome. ``family_report.json`` is written to the explicit output folder either
way. Exit codes: 0 pass, 1 violations, 2 usage or input error.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.plan.families import FamilyFile, FamilyVocabulary, Violation, counts, load_family_file, validate_families
from annotation_autopsy.benchmark.plan.planned_pool import POOL_PATH, load_pool, pool_problems
from annotation_autopsy.benchmark.tools import cli, integrity
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_file
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_CHECK_FAILED, EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, MsgId


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="validate_families.py", description="Check a Family_File against the protocol.")
    parser.add_argument("--family-file", type=Path, required=True)
    parser.add_argument("--other-family-file", type=Path)
    cli.add_output_args(parser)
    return parser


def _load(path: Path) -> FamilyFile:
    if not path.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(path.name))
    return load_family_file(path)


def _row(v: Violation) -> dict[str, object]:
    return {"family_id": v.family_id, "group": v.group, "section": v.section, "check": str(v.check)}


def main(argv: Sequence[str] | None = None, root: Path | None = None) -> int:
    args = _parser().parse_args(argv)
    base = root if root is not None else repo_root()
    integrity.check_frozen(integrity.InputPaths.under(base, integrity.Pins.production()))
    folder = OutputFolder.open(args)
    families = _load(args.family_file)
    other = _load(args.other_family_file) if args.other_family_file is not None else None
    pool = load_pool(base / POOL_PATH)
    violations = validate_families(families, pool, rule_ids(base / GUIDELINE_PATH), other, vocabulary=FamilyVocabulary.from_root(base))
    reporter = Reporter()
    pool_rows = [{"pool_entry": p.entry, "check": str(p.check)} for p in pool_problems(pool)]
    for row in pool_rows:
        reporter.say(MsgId.GROUP_VIOLATION, group=CheckName(f"pool_entry_{row['pool_entry']}"), section=5, check=CheckName(row["check"]))
    for v in violations:
        if v.family_id is not None:
            reporter.say(MsgId.PLAN_VIOLATION, family=v.family_id, section=v.section, check=v.check)
        else:
            reporter.say(MsgId.GROUP_VIOLATION, group=v.group or CheckName("file"), section=v.section, check=v.check)
    passed = not violations and not pool_rows
    table = counts(families)
    if passed:
        for outcome, row in table.items():
            reporter.say(MsgId.PLAN_COUNTS, split=CheckName(families.split.value), group=CheckName(outcome),
                         families=row["families"], cases=row["planned_cases"])
    report = {"kind": "family_report", "split": families.split.value, "status": "pass" if passed else "fail",
              "family_file_sha256": sha256_file(args.family_file), "counts": table,
              "violations": [_row(v) for v in violations], "pool_problems": pool_rows}
    label = folder.write(LayoutName.fixed("family_report.json"), canonical_json_bytes(report))
    reporter.say(MsgId.CHECK_PASSED if passed else MsgId.CHECK_FAILED, file=label, **({} if passed else {"count": len(violations) + len(pool_rows)}))
    return EXIT_OK if passed else EXIT_CHECK_FAILED
