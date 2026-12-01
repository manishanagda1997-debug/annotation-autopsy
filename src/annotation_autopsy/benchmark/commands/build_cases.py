"""``build_cases.py``: build the case input and the gold key from the author's files (Req 10 to 16, 19; design
Mechanisms 1, 2 and 4, "Build report").

Order: the ``table`` and ``cohort`` integrity levels; the Family_File, the candidate file (its recorded Family_File
and table hashes must match), the Selection_File, the Authoring_File and the Used_IDs_File; the selection checks; the
authoring checks; one fitting retained rater per selected conversation. Any problem is reported by family and
position, case and field, or conversation id, and nothing is written. Then the case input bytes are built in memory:
an existing ``case_input.json`` with the same bytes is kept, other bytes are refused without ``--overwrite``. The gold
key is written outside the repository, or inside it only through a verified lock (``--round N`` names the round
whose lock to verify); otherwise it is withheld. The leak checker runs on both documents; with the gold key withheld
its report says ``deferred``, and a leak found in memory still fails the build. ``build_report.json`` and
``skip_log.json`` follow. The two author files are read from the paths given and never printed, copied or moved.
Exit codes: 0 built, 1 a check failed or a leak was found, 2 usage or input error, 3 refused.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import statistics
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from annotation_autopsy.benchmark.annotation import annotation_for, choose_rater
from annotation_autopsy.benchmark.case.ids import case_id_for, pseudonym_for
from annotation_autopsy.benchmark.case.schema import CaseInput
from annotation_autopsy.benchmark.case.writer import case_input_bytes, case_input_document
from annotation_autopsy.benchmark.commitment import CommitmentPaths
from annotation_autopsy.benchmark.gold.authoring import AuthoringFile, check_authoring, load_authoring_file, recall_applicable
from annotation_autopsy.benchmark.gold.permit import GoldPermit, LockArgs, permit_for_write
from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.gold.schema import GoldKey, gold_key_document
from annotation_autopsy.benchmark.gold.store import gold_key_bytes
from annotation_autopsy.benchmark.plan.families import load_family_file
from annotation_autopsy.benchmark.plan.planned_pool import POOL_PATH, load_pool
from annotation_autopsy.benchmark.plan.selection import load_selection_file, check_selection, skip_log
from annotation_autopsy.benchmark.plan.used_ids import read_used_ids
from annotation_autopsy.benchmark.review.leak_check import find_leaks
from annotation_autopsy.benchmark.tools import cli, integrity
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_bytes, sha256_file
from annotation_autopsy.benchmark.tools.fieldnames import MAPPING_PATH, FieldNameMap
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_CHECK_FAILED, EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import is_under_repository, repo_root
from annotation_autopsy.benchmark.vocab import CaseId, CheckName, ConversationId, FamilyId, FieldName, FileLabel, MsgId, Outcome

CITATION = re.compile(r"\b\d+\.\d+(?:\([a-d]\))?")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="build_cases.py", description="Build the case input and the gold key.")
    for name in ("--family-file", "--candidates-file", "--selection-file", "--authoring-file", "--used-ids-file"):
        parser.add_argument(name, type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--round", type=int, help="the round whose verified lock lets the gold key be written inside the repository")
    cli.add_output_args(parser)
    return parser


def add_builder_args(parser: argparse.ArgumentParser) -> None:
    """The build inputs besides the two author files, for the steps that rebuild in memory to check a gold key."""
    for name in ("--family-file", "--candidates-file", "--used-ids-file"):
        parser.add_argument(name, type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)


def regenerate(args: argparse.Namespace, base: Path, pins: integrity.Pins | None, expected: integrity.Expectations | None) -> "tuple[bytes, bytes] | None":
    """The case input bytes and gold key bytes the author files give, built in memory with nothing printed or
    written, or None when the files no longer build."""
    built = generate(args, base, pins, expected, Reporter(out=io.StringIO(), err=io.StringIO()))
    if isinstance(built, int):
        return None
    cases, gold, _ = built
    return case_input_bytes(cases), gold_key_bytes(gold)


def _need(path: Path) -> Path:
    if not path.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(path.name) if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}", path.name)
                             else FileLabel("input_file"))
    return path


def _conversation(value: str) -> ConversationId:
    try:
        return ConversationId(value)
    except ValueError:
        return ConversationId("0")


def build_report(cases: Sequence[CaseInput], gold: Sequence[GoldKey], seed: int, authoring: Path, selection: Path, rules: frozenset[str],
                 leak_status: str, gold_written: bool, case_input_sha256: str, gold_key_sha256: str) -> dict[str, object]:
    """Counts and shares per outcome; no case-level gold content. The SHA-256 of the case input and of the gold key
    this build generated (written or withheld) tie a gold key on disk to the author files of this build."""
    reason_of = {c.case_id: c.qc_reason for c in cases}
    per: dict[str, object] = {}
    for outcome in Outcome:
        members = [g for g in gold if g.expected_outcome == outcome]
        reasons = [reason_of[g.case_id] for g in members]
        cited = [r for r in reasons if any(m.group() in rules for m in CITATION.finditer(r))]
        per[outcome.value] = {
            "cases": len(members),
            "recall_not_applicable": sum(1 for g in members if not recall_applicable(g.expected_rules)),
            "share_citing_a_rule": round(len(cited) / len(members), 4) if members else None,
            "median_reason_words": statistics.median(len(r.split()) for r in reasons) if reasons else None,
        }
    return {"kind": "build_report", "seeds": {"case_ids": seed}, "authoring_file_sha256": sha256_file(authoring),
            "selection_file_sha256": sha256_file(selection), "case_count": len(cases), "per_outcome": per,
            "leak_check": leak_status, "gold_key": "written" if gold_written else "withheld",
            "case_input_sha256": case_input_sha256, "generated_gold_key_sha256": gold_key_sha256}


def main(argv: Sequence[str] | None = None, root: Path | None = None, pins: integrity.Pins | None = None,
         expected: integrity.Expectations | None = None) -> int:
    args = _parser().parse_args(argv)
    base = root if root is not None else repo_root()
    reporter = Reporter()
    built = generate(args, base, pins, expected, reporter)
    if isinstance(built, int):
        return built
    cases, gold, selection = built
    return _write(args, base, cases, gold, rule_ids(base / GUIDELINE_PATH), selection, reporter)


def generate(args: argparse.Namespace, base: Path, pins: integrity.Pins | None, expected: integrity.Expectations | None,
             reporter: Reporter) -> "tuple[list[CaseInput], list[GoldKey], object] | int":
    """The case input and the gold key in memory, from the author files and the frozen inputs, or an exit code after
    the problems are reported. Deterministic: the same files and seed give the same records. ``args`` needs
    ``family_file``, ``candidates_file``, ``selection_file``, ``authoring_file``, ``used_ids_file`` and ``seed``."""
    pins = pins if pins is not None else integrity.Pins.production(base)
    expected = expected if expected is not None else integrity.Expectations.production(base)
    paths = integrity.InputPaths.under(base, pins)
    table, cohorts = integrity.check_table_and_cohorts(paths, pins, expected)
    for path in (args.family_file, args.candidates_file, args.selection_file, args.authoring_file):
        _need(path)
    used_ids = read_used_ids(args.used_ids_file)
    families_file = load_family_file(args.family_file)
    families = {f.family_id: f for f in families_file.families}
    candidates = json.loads(args.candidates_file.read_text(encoding="utf-8"))
    if (not isinstance(candidates, dict) or candidates.get("family_file_sha256") != sha256_file(args.family_file)
            or candidates.get("operational_table_sha256") != sha256_file(paths.table)):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(args.candidates_file.name) if args.candidates_file.name.isascii() else FileLabel("input_file"))
    lists = {e["family_id"]: [c["conversation_id"] for c in e["candidates"]] for e in candidates["families"]}
    selection = load_selection_file(args.selection_file)
    authoring = load_authoring_file(args.authoring_file)
    checked = check_selection(selection, lists, {f: fam.planned_cases for f, fam in families.items()}, used_ids)
    for p in checked.problems:
        reporter.say(MsgId.SELECTION_PROBLEM, family=FamilyId(p.family_id), position=p.position, check=p.check)
    for s in checked.shortfalls:
        reporter.say(MsgId.SELECTION_SHORTFALL, family=FamilyId(s.family_id), selected=s.selected, planned=s.planned)
    for conversation in checked.reused:
        reporter.say(MsgId.CONVERSATION_ALREADY_USED, conversation=_conversation(conversation))
    if not checked.passed:
        return EXIT_CHECK_FAILED
    built = _build(args, base, table, cohorts, families, families_file.split, selection, authoring, reporter)
    return built if isinstance(built, int) else (*built, selection)


def _build(args: argparse.Namespace, base: Path, table: pd.DataFrame, cohorts: integrity.Cohorts, families: dict, split, selection,  # noqa: ANN001
           authoring: AuthoringFile, reporter: Reporter) -> "tuple[list[CaseInput], list[GoldKey]] | int":
    mapping_text = (base / MAPPING_PATH).read_text(encoding="utf-8")
    names = FieldNameMap.from_text(mapping_text)
    rules = rule_ids(base / GUIDELINE_PATH)
    selected = {e.conversation_id: f.family_id for f in selection.families for e in f.entries if e.action == "use"}
    entry_of = {e.conversation_id: e for e in authoring.cases if e.conversation_id in selected}
    taken: set[str] = set()
    taken_pseudonyms: set[str] = set()
    case_ids: dict[str, CaseId] = {}
    for conversation in sorted(entry_of, key=lambda c: (len(c), c)):
        case_ids[conversation] = CaseId(case_id_for(args.seed, conversation, entry_of[conversation].revision, taken))
        taken.add(case_ids[conversation])
    problems = check_authoring(authoring, selection, families, load_pool(base / POOL_PATH), rules, case_ids)
    for p in problems:
        if p.case_id is None:
            reporter.say(MsgId.AUTHORING_ENTRY_PROBLEM, conversation=_conversation(p.conversation_id or ""), check=p.check)
        elif str(p.field) == "rationale":
            reporter.say(MsgId.RATIONALE_LABEL_PROBLEM, case_id=p.case_id)
        else:
            reporter.say(MsgId.CASE_FIELD_PROBLEM, case_id=p.case_id, field=p.field)
    cases: list[CaseInput] = []
    gold: list[GoldKey] = []
    no_rater = False
    for conversation in sorted(entry_of, key=lambda c: (len(c), c)):
        family = families[selected[conversation]]
        rater = choose_rater(table, family.qc_direction, family.disputed_field, cohorts.retained, args.seed, conversation)
        if rater is None:
            reporter.say(MsgId.NO_FITTING_RATER, conversation=_conversation(conversation))
            no_rater = True
            continue
        if problems:
            continue
        row = table[(table["conversation_id"] == conversation) & (table["rater_id"] == rater)].iloc[0]
        entry = entry_of[conversation]
        pseudonym = pseudonym_for(args.seed, conversation, entry.revision, taken_pseudonyms)
        taken_pseudonyms.add(pseudonym)
        original = names.to_original(family.disputed_field)
        cases.append(CaseInput(case_id=case_ids[conversation], rater_pseudonym=pseudonym, conversation_context=str(row["conversation_context"]),
                               bot_response=str(row["bot_response"]), annotation=annotation_for(row, names), disputed_field=original,
                               recorded_answer=str(row[family.disputed_field]), qc_decision="reject", qc_reason=entry.qc_reason,
                               guideline_version="1.0"))
        gold.append(GoldKey(case_id=case_ids[conversation], split=split, conversation_id=conversation, rater_id=rater,
                            qc_direction=family.qc_direction, scenario_family=family.family_id, reasoning_pattern=family.reasoning_pattern,
                            topic_class=entry.topic_class, reason_template=entry.reason_template, expected_outcome=entry.expected_outcome,
                            expected_rules=entry.expected_rules, acceptable_rules=entry.acceptable_rules, rationale=entry.rationale))
    if problems or no_rater:
        return EXIT_CHECK_FAILED
    return cases, gold


def _write(args: argparse.Namespace, base: Path, cases: list[CaseInput], gold: list[GoldKey], rules: frozenset[str], selection,  # noqa: ANN001
           reporter: Reporter) -> int:
    """Every output is built in memory first. A file with the same bytes is kept; other bytes need --overwrite, and
    any refusal comes before anything is written."""
    folder = OutputFolder.open(args)
    data = case_input_bytes(cases)
    case_name = LayoutName.fixed("case_input.json")
    lock = None
    if args.round is not None:
        def at(base_name: str) -> Path:
            return folder.path_of(LayoutName.for_round(base_name, args.round))
        lock = LockArgs(at("lock_record"), at("labeller_answers"),
                        CommitmentPaths(at("commitment_record"), at("commitment_confirmation"), at("answer_sheet"),
                                        folder.path_of(case_name), args.authoring_file, args.selection_file), args.round)
    gold_data = gold_key_bytes(gold)
    leaks = find_leaks(case_input_document(cases), json.loads(gold_data))
    # The permit is decided before writing; a verified lock already requires case_input.json on disk with these bytes.
    permit = permit_for_write(folder.folder, base, lock)
    written = isinstance(permit, GoldPermit)
    if written and permit.basis == "verified_lock" and sha256_bytes(gold_data) != permit.committed_gold_key_sha256:
        # Under a verified lock the gold key written into the repository is exactly the one the record committed.
        raise BenchmarkError(MsgId.GOLD_KEY_REFUSED, reason=CheckName("gold_key_differs_from_commitment"), file=FileLabel("gold_key.json"))
    status = "fail" if leaks else ("pass" if written else "deferred")
    leak_report = {"status": status, "case_input_sha256": sha256_bytes(data), "gold_key_sha256": sha256_bytes(gold_data) if written else None,
                   "failures": [{"case_id": leak.case_id, "field": str(leak.field)} for leak in leaks]}
    report = build_report(cases, gold, args.seed, args.authoring_file, args.selection_file, rules, status, written, sha256_bytes(data),
                          sha256_bytes(gold_data))
    outputs = [(case_name, data)] + ([(LayoutName.fixed("gold_key.json"), gold_data)] if written else []) + [
        (LayoutName.fixed("leak_check_report.json"), canonical_json_bytes(leak_report)),
        (LayoutName.fixed("build_report.json"), canonical_json_bytes(report)),
        (LayoutName.fixed("skip_log.json"), canonical_json_bytes({"kind": "skip_log", "skips": skip_log(selection)})),
    ]
    changed = [(name, content) for name, content in outputs
               if not (folder.path_of(name).is_file() and folder.path_of(name).read_bytes() == content)]
    clash = [name for name, _ in changed if folder.path_of(name).exists()]
    if clash and not args.overwrite:
        msg = MsgId.CASE_INPUT_DIFFERS if clash[0] == case_name else MsgId.FILE_EXISTS
        raise BenchmarkError(msg, file=FileLabel(str(clash[0])))
    for name, content in changed:
        OutputFolder(folder.folder, overwrite=True).write(name, content)
    for leak in leaks:
        if leak.case_id is not None:
            reporter.say(MsgId.LEAK_FOUND, case_id=leak.case_id, field=leak.field)
    reporter.say(MsgId.COUNT_REPORTED, file=FileLabel(str(case_name)), count=len(cases))
    reporter.say(MsgId.GOLD_KEY_STATUS, status=CheckName("written" if written else "withheld"), inside=is_under_repository(folder.folder, base))
    return EXIT_CHECK_FAILED if leaks else EXIT_OK
