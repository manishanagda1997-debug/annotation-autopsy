"""Sealer checks and ``split_hashes.md`` rows (Req 16.9, 25, 28.8; design "Sealer").

A seal row holds the split, the case count, the SHA-256 of the exact raw bytes of ``case_input.json`` and of
``gold_key.json`` (nothing normalised) and the date; never a path. Each check below returns check names only,
never a case value. A row for a split is never replaced.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from annotation_autopsy.benchmark.gold.schema import GoldKey
from annotation_autopsy.benchmark.plan.families import FamilyFile
from annotation_autopsy.benchmark.vocab import Outcome, Split

HEADER = ("| split | cases | case_input.json SHA-256 (raw bytes) | gold_key.json SHA-256 (raw bytes) | date |\n"
          "|---|---|---|---|---|\n")
# Protocol section 7: the dev split holds 5 cases per outcome, 20 in all (Req 25.4).
DEV_COUNTS: Mapping[Outcome, int] = {o: 5 for o in Outcome}
_ROW = re.compile(r"\| (dev|heldout) \| ([1-9][0-9]{0,4}) \| ([0-9a-f]{64}) \| ([0-9a-f]{64}) \| ([0-9]{4}-[0-9]{2}-[0-9]{2}) \|")


@dataclass(frozen=True)
class SealRow:
    split: Split
    cases: int
    case_input_sha256: str
    gold_key_sha256: str
    date: str

    def line(self) -> str:
        return f"| {self.split.value} | {self.cases} | {self.case_input_sha256} | {self.gold_key_sha256} | {self.date} |\n"


def parse_rows(text: str) -> list[SealRow]:
    """Every row of a ``split_hashes.md`` written by the Sealer; anything else raises ``ValueError``."""
    if not text:
        return []
    if not text.startswith(HEADER) or not text.endswith("\n"):
        raise ValueError("not a split hashes file")
    rows: list[SealRow] = []
    for line in text[len(HEADER):].splitlines():
        match = _ROW.fullmatch(line)
        if match is None:
            raise ValueError("not a split hashes row")
        rows.append(SealRow(Split(match[1]), int(match[2]), match[3], match[4], match[5]))
    if len({r.split for r in rows}) != len(rows):
        raise ValueError("a split has two rows")
    return rows


def planned_per_outcome(families: FamilyFile) -> dict[Outcome, int]:
    planned = {o: 0 for o in Outcome}
    for f in families.families:
        planned[f.outcome] += f.planned_cases
    return planned


def gold_failures(gold: Sequence[GoldKey], case_ids: Collection[str], families: FamilyFile, split: Split, flagged: Collection[str],
                  dev_counts: Mapping[Outcome, int] = DEV_COUNTS) -> list[str]:
    """Checks on the gold key of a verified round: the case join, the split, the planned and (for dev) the fixed count
    per outcome, one case per conversation, no flagged-cohort rater."""
    failures: list[str] = []
    ids = [g.case_id for g in gold]
    if sorted(ids) != sorted(case_ids) or len(set(ids)) != len(ids):
        failures.append("key_cases_differ")
    if any(g.split != split for g in gold):
        failures.append("gold_split_differs")
    found = Counter(g.expected_outcome for g in gold)
    if any(found.get(o, 0) != n for o, n in planned_per_outcome(families).items()):
        failures.append("planned_counts_differ")
    if split is Split.DEV and (any(found.get(o, 0) != dev_counts[o] for o in Outcome) or len(gold) != sum(dev_counts.values())):
        failures.append("dev_counts_differ")
    conversations = [g.conversation_id for g in gold]
    if len(set(conversations)) != len(conversations):
        failures.append("conversation_reused")
    if any(g.rater_id in flagged for g in gold):
        failures.append("flagged_rater_in_gold")
    return failures


def pool_failures(report: Mapping[str, object] | None, family_sha256: str, candidates_sha256: str, families: FamilyFile,
                  reserves_sha256: str) -> list[str]:
    """The pool report passed, is current for the Family_File, the candidate file and the Reserve_File on disk, records
    the reserve of the split (Req 29) and covers every planned family (for dev, the pool part of the Stage_Gate)."""
    if report is None:
        return ["pool_report_missing"]
    failures: list[str] = []
    if report.get("kind") != "pool_report" or report.get("status") != "pass" or report.get("assignable") is not True:
        failures.append("pool_report_failed")
    recorded = report.get("reserves_sha256")
    if report.get("reserve") != families.split.value or not isinstance(recorded, str) or re.fullmatch(r"[0-9a-f]{64}", recorded) is None:
        failures.append("pool_report_no_reserve")
    if (report.get("family_file_sha256") != family_sha256 or report.get("candidates_sha256") != candidates_sha256
            or recorded != reserves_sha256):
        failures.append("pool_report_stale")
    if not _rows_match(report.get("families"), families):
        failures.append("pool_report_incomplete")
    return failures


def _rows_match(rows: object, families: FamilyFile) -> bool:
    """Exactly one row per planned family, each with exactly ``family_id``, ``candidates`` and ``planned`` (two
    non-negative integers, not booleans), the planned count matching the family, and no other row."""
    if not isinstance(rows, list) or len(rows) != len(families.families):
        return False
    pairs: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, Mapping) or set(row) != {"family_id", "candidates", "planned"}:
            return False
        family = row["family_id"]
        if not isinstance(family, str) or family in pairs or not all(_count(row[k]) for k in ("candidates", "planned")):
            return False
        pairs[family] = row["planned"]
    return pairs == {f.family_id: f.planned_cases for f in families.families}


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
