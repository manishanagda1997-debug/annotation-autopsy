"""``check_pool.py``: count candidates per family and check that the planned cases can be filled (Req 9).

Reads the Family_File, its ``candidates.json`` (whose recorded Family_File hash must match) and the Reserve_File
(whose hash and reserve the candidate file must record). Every candidate must belong to the reserve of the split
(Req 29): a candidate outside it fails the check. Prints the
candidate and planned counts per family, flags thin families, reports shared conversations and whether distinct
conversations can fill every planned case. On a pass it writes ``pool_report.json`` with the date, the seed and
the hashes of the three files and the reserve; on a flag it writes no passing report. Exit codes: 0 pass, 1 flagged or not assignable,
2 usage or input error.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.benchmark.plan.families import load_family_file
from annotation_autopsy.benchmark.plan.pool_check import CANDIDATES_PER_CASE, pool_check
from annotation_autopsy.benchmark.plan.reserves import load_reserves, outside, refuse, structure_problems
from annotation_autopsy.benchmark.tools import cli
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_file
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_CHECK_FAILED, EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.vocab import FamilyId, FileLabel, MsgId, Split


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="check_pool.py", description="Check the candidate pool of a Family_File.")
    parser.add_argument("--family-file", type=Path, required=True)
    parser.add_argument("--candidates-file", type=Path, required=True)
    parser.add_argument("--reserves-file", type=Path, required=True)
    cli.add_output_args(parser)
    return parser


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def main(argv: Sequence[str] | None = None, now: Callable[[], datetime] = _utc_now) -> int:
    args = _parser().parse_args(argv)
    for path in (args.family_file, args.candidates_file, args.reserves_file):
        if not path.is_file():
            raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(path.name))
    families = load_family_file(args.family_file)
    try:
        candidates = json.loads(args.candidates_file.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(args.candidates_file.name)) from None
    if (not isinstance(candidates, dict) or candidates.get("kind") != "candidate_file"
            or candidates.get("family_file_sha256") != sha256_file(args.family_file)):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(args.candidates_file.name))
    reserves = load_reserves(args.reserves_file)
    reserves_sha256 = sha256_file(args.reserves_file)
    problems = structure_problems(reserves)
    if candidates.get("reserve") != families.split.value or candidates.get("split") != families.split.value:
        problems.append("reserve_not_family_split")
    if candidates.get("reserves_sha256") != reserves_sha256:
        problems.append("reserve_file_differs")
    refuse(problems, args.reserves_file)
    folder = OutputFolder.open(args)
    planned = {f.family_id: f.planned_cases for f in families.families}
    result = pool_check(candidates, planned)
    reporter = Reporter()
    split = Split(families.split.value)
    stray = {str(e["family_id"]): outside(reserves, split, [str(c["conversation_id"]) for c in e["candidates"]])
             for e in candidates.get("families", [])}
    for family_id, count in sorted(stray.items()):
        if count:
            reporter.say(MsgId.RESERVE_OUTSIDE, family=FamilyId(family_id), count=count)
    for row in result.rows:
        reporter.say(MsgId.POOL_COUNT, family=FamilyId(row.family_id), candidates=row.candidates, planned=row.planned)
        if row.flagged:
            reporter.say(MsgId.POOL_THIN, family=FamilyId(row.family_id), candidates=row.candidates, needed=CANDIDATES_PER_CASE * row.planned)
    reporter.say(MsgId.POOL_SHARED, count=result.shared)
    reporter.say(MsgId.POOL_ASSIGNABLE, possible=result.assignable)
    if not result.passed or any(stray.values()):
        return EXIT_CHECK_FAILED
    report = {"kind": "pool_report", "status": "pass", "date": now().date().isoformat(), "seed": candidates.get("seed"),
              "family_file_sha256": sha256_file(args.family_file), "candidates_sha256": sha256_file(args.candidates_file),
              "reserve": split.value, "reserves_sha256": reserves_sha256,
              "families": [{"family_id": r.family_id, "candidates": r.candidates, "planned": r.planned} for r in result.rows],
              "shared_conversations": result.shared, "assignable": True}
    label = folder.write(LayoutName.fixed("pool_report.json"), canonical_json_bytes(report))
    reporter.say(MsgId.CHECK_PASSED, file=label)
    return EXIT_OK
