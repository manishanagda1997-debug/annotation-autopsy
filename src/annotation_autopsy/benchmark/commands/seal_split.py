"""``seal_split.py``: seal a split, or verify a sealed one (Req 16.9, 25, 28.8; design "Sealer").

The gold key is used only when an in-memory rebuild from the committed author files, the gold-key hash in the round's
commitment record and the file on disk all agree; seal mode therefore also takes ``--used-ids-file`` and ``--seed``.

Seal mode runs the input integrity chain first (any failure stops the run). It then runs every check of the
Sealer table and lists each failure by name, writing nothing (exit 1): the family validator; the pool report
(passed, current for the Family_File, the candidate file and the Reserve_File, recording the reserve of the split, every planned family) and a Reserve_File that passes its structure checks and matches the current Operational_Table; no artefact of any later round exists and the round is not logged invalid; the lock of that
round, including the commitment chain; complete answers; the agreement report records the current lock and
commitment record; every initial disagreement is agreed after discussion (a rewritten or replaced case needs a
new round); and, read only after the lock verifies, the gold key: the case join, planned counts per outcome (for
dev 5 each and 20 in all), one case per conversation, no flagged-cohort rater, and a passing, current leak report.
When every check holds it appends one row to ``split_hashes.md`` in the output folder; a row for the split is
never replaced (exit 3). ``--verify`` is read-only: it takes no output folder, recomputes both raw-byte hashes and
prints a match or a mismatch for each file. Nothing of the gold key is printed.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.benchmark.case.loader import CaseLoadError, load_cases
from annotation_autopsy.benchmark.commands.build_cases import regenerate
from annotation_autopsy.benchmark.commands.lock_answers import commitment_paths
from annotation_autopsy.benchmark.commitment import LockRefused
from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.gold.store import gold_key_problem, read_gold_key
from annotation_autopsy.benchmark.lock import verify_lock
from annotation_autopsy.benchmark.plan.families import FamilyVocabulary, load_family_file, validate_families
from annotation_autopsy.benchmark.plan.planned_pool import POOL_PATH, load_pool, pool_problems
from annotation_autopsy.benchmark.plan.reserves import load_reserves, source_ids, structure_problems, table_problems
from annotation_autopsy.benchmark.review import adjudication as log
from annotation_autopsy.benchmark.review.agreement import initial_disagreements
from annotation_autopsy.benchmark.review.answers import parse_answers
from annotation_autopsy.benchmark.review.leak_check import report_is_current
from annotation_autopsy.benchmark.review.seal import HEADER, SealRow, gold_failures, parse_rows, pool_failures
from annotation_autopsy.benchmark.tools import cli, integrity
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.layout import LayoutName, round_of
from annotation_autopsy.benchmark.tools.output import EXIT_CHECK_FAILED, EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, MsgId, Sha256Hex, Split

HASHES = LayoutName.fixed("split_hashes.md")
CASE_INPUT = LayoutName.fixed("case_input.json")
GOLD_KEY = LayoutName.fixed("gold_key.json")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seal_split.py", description="Seal a split, or verify a sealed split.")
    parser.add_argument("--split", required=True, choices=[s.value for s in Split])
    parser.add_argument("--verify", action="store_true", help="read-only: recompute both hashes (with --folder and --hashes-file)")
    parser.add_argument("--folder", type=Path, help="for --verify: the folder holding case_input.json and gold_key.json")
    parser.add_argument("--hashes-file", type=Path, help="for --verify: the split_hashes.md to compare with")
    parser.add_argument("--round", type=int)
    parser.add_argument("--work-folder", type=Path, help="the folder holding the case files and every round file (read only)")
    for name in ("--family-file", "--candidates-file", "--reserves-file", "--authoring-file", "--selection-file", "--used-ids-file"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--output-folder", type=Path)
    parser.add_argument("--create-output-folder", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    return parser


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _rows(path: Path) -> list[SealRow]:
    try:
        return parse_rows(path.read_text(encoding="utf-8")) if path.is_file() else []
    except (UnicodeDecodeError, ValueError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(str(HASHES))) from None


def _verify(args: argparse.Namespace) -> int:
    if (args.output_folder is not None or args.create_output_folder or args.overwrite or args.folder is None or args.hashes_file is None
            or any(v is not None for v in (args.round, args.work_folder, args.family_file, args.candidates_file, args.reserves_file,
                                            args.authoring_file, args.selection_file, args.used_ids_file, args.seed))):
        raise BenchmarkError(MsgId.FOLDER_NOT_FOUND)
    if not args.folder.is_dir():
        raise BenchmarkError(MsgId.FOLDER_NOT_FOUND)
    if not args.hashes_file.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(str(HASHES)))
    split = Split(args.split)
    row = next((r for r in _rows(args.hashes_file) if r.split is split), None)
    if row is None:
        raise BenchmarkError(MsgId.SEAL_MISSING, file=FileLabel(str(HASHES)), split=CheckName(split.value))
    reporter = Reporter()
    matches = []
    for name, sealed in ((CASE_INPUT, row.case_input_sha256), (GOLD_KEY, row.gold_key_sha256)):
        path = args.folder / name
        match = path.is_file() and sha256_file(path) == sealed
        matches.append(match)
        reporter.say(MsgId.SEAL_MATCH, split=CheckName(split.value), file=FileLabel(str(name)), match=match)
    return EXIT_OK if all(matches) else EXIT_CHECK_FAILED


def main(argv: Sequence[str] | None = None, root: Path | None = None, pins: integrity.Pins | None = None,
         expected: integrity.Expectations | None = None, now: Callable[[], datetime] = _utc_now) -> int:
    args = _parser().parse_args(argv)
    if args.verify:
        return _verify(args)
    needed = (args.round, args.work_folder, args.family_file, args.candidates_file, args.reserves_file, args.authoring_file,
              args.selection_file, args.used_ids_file, args.seed)
    if any(v is None for v in needed) or args.folder is not None or args.hashes_file is not None:
        raise BenchmarkError(MsgId.OUTPUT_FOLDER_MISSING if args.output_folder is None else MsgId.FOLDER_NOT_FOUND)
    base = root if root is not None else repo_root()
    pins = pins if pins is not None else integrity.Pins.production(base)
    expected = expected if expected is not None else integrity.Expectations.production(base)
    paths = integrity.InputPaths.under(base, pins)
    table, cohorts = integrity.check_table_and_cohorts(paths, pins, expected)
    if not args.work_folder.is_dir():
        raise BenchmarkError(MsgId.FOLDER_NOT_FOUND)
    for role, path in (("family_file", args.family_file), ("candidates_file", args.candidates_file), ("reserves_file", args.reserves_file)):
        if not path.is_file():
            raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(role))
    output = OutputFolder.open(args)
    split = Split(args.split)
    work = OutputFolder(args.work_folder, overwrite=False)
    failures = _checks(args, base, work, split, cohorts.flagged, pins, expected)
    reserves = load_reserves(args.reserves_file)
    if structure_problems(reserves) or table_problems(reserves, source_ids(table["conversation_id"]), sha256_file(paths.table)):
        failures.append("reserve_file_invalid")
    reporter = Reporter()
    if failures:
        for check in failures:
            reporter.say(MsgId.SEAL_CHECK_FAILED, check=CheckName(check))
        reporter.say(MsgId.CHECK_FAILED, file=FileLabel(str(HASHES)), count=len(failures))
        return EXIT_CHECK_FAILED
    cases = len(load_cases(work.path_of(CASE_INPUT)))
    row = SealRow(split, cases, sha256_file(work.path_of(CASE_INPUT)), sha256_file(work.path_of(GOLD_KEY)), now().date().isoformat())
    hashes = output.path_of(HASHES)
    existing = next((r for r in _rows(hashes) if r.split is split), None)
    if existing is not None:
        raise BenchmarkError(MsgId.SEAL_EXISTS, file=FileLabel(str(HASHES)), split=CheckName(split.value),
                             existing_case=Sha256Hex(existing.case_input_sha256), existing_gold=Sha256Hex(existing.gold_key_sha256),
                             new_case=Sha256Hex(row.case_input_sha256), new_gold=Sha256Hex(row.gold_key_sha256))
    output.append(HASHES, ((HEADER if not hashes.is_file() or not hashes.read_bytes() else "") + row.line()).encode("utf-8"))
    reporter.say(MsgId.SEAL_WRITTEN, file=FileLabel(str(HASHES)), split=CheckName(split.value), count=cases,
                 case_input=Sha256Hex(row.case_input_sha256), gold_key=Sha256Hex(row.gold_key_sha256))
    return EXIT_OK


def _checks(args: argparse.Namespace, base: Path, work: OutputFolder, split: Split, flagged: frozenset[str], pins: integrity.Pins,
            expected: integrity.Expectations) -> list[str]:
    failures: list[str] = []
    families = load_family_file(args.family_file)
    if families.split is not split:
        failures.append("family_file_split_differs")
    pool = load_pool(base / POOL_PATH)
    if validate_families(families, pool, rule_ids(base / GUIDELINE_PATH), vocabulary=FamilyVocabulary.from_root(base)) or pool_problems(pool):
        failures.append("family_validation_failed")
    failures += pool_failures(_json(work.path_of(LayoutName.fixed("pool_report.json"))), sha256_file(args.family_file),
                              sha256_file(args.candidates_file), families, sha256_file(args.reserves_file))
    n = args.round
    if any((r := round_of(p.name)) is not None and r > n for p in work.folder.iterdir()):
        failures.append("later_round_exists")
    try:
        lines = log.read_log(work.path_of(LayoutName.for_round("adjudication_entries", n)).read_bytes()) \
            if work.path_of(LayoutName.for_round("adjudication_entries", n)).is_file() else []
    except (log.EntryRefused, UnicodeDecodeError):
        failures.append("adjudication_log_unreadable")
        lines = []
    if log.invalidated(lines):
        failures.append("round_invalidated")
    paths = commitment_paths(work, n, args.authoring_file, args.selection_file)
    lock_path = work.path_of(LayoutName.for_round("lock_record", n))
    answers_path = work.path_of(LayoutName.for_round("labeller_answers", n))
    try:
        lock = verify_lock(lock_path, answers_path, paths, n)
    except LockRefused as refusal:
        return [*failures, str(refusal.reason)]
    try:
        case_ids = [c.case_id for c in load_cases(paths.case_input)]
    except CaseLoadError:
        return [*failures, "case_input_unreadable"]
    answers, problems = parse_answers(answers_path.read_bytes(), case_ids, rule_ids(base / GUIDELINE_PATH))
    if problems:
        failures.append("answers_incomplete")
    report = _json(work.path_of(LayoutName.for_round("agreement_report", n)))
    if report is None:
        failures.append("agreement_report_missing")
    elif report.get("lock_record_sha256") != sha256_file(lock_path) or report.get("commitment_record_sha256") != sha256_file(paths.record):
        failures.append("agreement_report_stale")
    listed = _json(work.path_of(LayoutName.for_round("initial_disagreements", n)))
    gold_path = work.path_of(GOLD_KEY)
    problem = gold_key_problem(lock, gold_path, paths.case_input, regenerate(args, base, pins, expected))
    if problem is not None:
        return [*failures, problem]
    try:
        gold = read_gold_key(gold_path, lock)
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return [*failures, "gold_key_unreadable"]
    failures += gold_failures(gold, case_ids, families, split, flagged)
    leak = _json(work.path_of(LayoutName.fixed("leak_check_report.json")))
    if leak is None or not report_is_current(leak, paths.case_input, gold_path):
        failures.append("leak_report_failed_or_stale")
    if listed is None or not isinstance(listed.get("disagreements"), list):
        failures.append("disagreements_missing")
    elif not problems and "key_cases_differ" not in failures:
        ids = [str(d.get("case_id")) for d in listed["disagreements"] if isinstance(d, dict)]
        if sorted(ids) != sorted(d.case_id for d in initial_disagreements(gold, answers)):
            failures.append("disagreements_stale")
        tally = log.tally(ids, lines)
        if tally.unresolved:
            failures.append("disagreement_unresolved")
        if tally.rewritten or tally.replaced:
            failures.append("new_round_needed")
    return failures
