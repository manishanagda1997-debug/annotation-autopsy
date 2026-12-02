"""``find_candidates.py``: write identifier-only candidate lists for a Family_File (Req 8).

Runs the ``table`` and ``cohort`` integrity levels first, then checks the Reserve_File against the table and
against the ``--reserve`` given, which must equal the Family_File's split (Req 29). It writes ``candidates.json``
with the seed, the reserve and the SHA-256 of the operational table, the Family_File and the Reserve_File, and
prints the candidate count per family. There is no default reserve and no fallback to the whole table.
Exit codes: 0 written, 2 usage or input error.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.benchmark.plan.candidates import find_candidates
from annotation_autopsy.benchmark.plan.code_table import code_table
from annotation_autopsy.benchmark.plan.families import load_family_file
from annotation_autopsy.benchmark.plan.reserves import load_reserves, refuse, source_ids, structure_problems, table_problems
from annotation_autopsy.benchmark.tools import cli, integrity
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_file
from annotation_autopsy.benchmark.tools.fieldnames import MAPPING_PATH, FieldNameMap
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import FamilyId, FileLabel, MsgId, Split


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="find_candidates.py", description="Write identifier-only candidate lists.")
    parser.add_argument("--family-file", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--reserves-file", type=Path, required=True)
    parser.add_argument("--reserve", choices=[s.value for s in Split], required=True)
    cli.add_output_args(parser)
    return parser


def main(argv: Sequence[str] | None = None, root: Path | None = None, pins: integrity.Pins | None = None,
         expected: integrity.Expectations | None = None) -> int:
    args = _parser().parse_args(argv)
    base = root if root is not None else repo_root()
    pins = pins if pins is not None else integrity.Pins.production(base)
    expected = expected if expected is not None else integrity.Expectations.production(base)
    paths = integrity.InputPaths.under(base, pins)
    table, cohorts = integrity.check_table_and_cohorts(paths, pins, expected)
    folder = OutputFolder.open(args)
    if not args.family_file.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(args.family_file.name))
    families = load_family_file(args.family_file)
    reserves = load_reserves(args.reserves_file)
    table_sha256 = sha256_file(paths.table)
    problems = structure_problems(reserves) + table_problems(reserves, source_ids(table["conversation_id"]), table_sha256)
    if Split(args.reserve) is not families.split:
        problems.append("reserve_not_family_split")
    refuse(problems, args.reserves_file)
    mapping_text = (base / MAPPING_PATH).read_text(encoding="utf-8")
    content = find_candidates(table, families, cohorts.retained, code_table(mapping_text), FieldNameMap.from_text(mapping_text), args.seed,
                              reserves.ids(families.split))
    content["operational_table_sha256"] = table_sha256
    content["family_file_sha256"] = sha256_file(args.family_file)
    content["reserve"] = families.split.value
    content["reserves_sha256"] = sha256_file(args.reserves_file)
    label = folder.write(LayoutName.fixed("candidates.json"), canonical_json_bytes(content))
    reporter = Reporter()
    planned = {f.family_id: f.planned_cases for f in families.families}
    for entry in content["families"]:  # type: ignore[union-attr]
        reporter.say(MsgId.POOL_COUNT, family=FamilyId(entry["family_id"]), candidates=len(entry["candidates"]),
                     planned=planned[entry["family_id"]])
    reporter.say(MsgId.CHECK_PASSED, file=label)
    return EXIT_OK
