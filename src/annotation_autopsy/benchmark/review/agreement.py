"""Author-labeller agreement of a locked round (Req 23; design "Agreement checker").

Raw agreement and Cohen's kappa on the outcome, per split, computed with exact fractions:
``po = matches / n``, ``pe = sum over outcomes of pA(k) * pB(k)``, ``kappa = (po - pe) / (1 - pe)``, and no number
(undefined) when ``pe`` is 1. Agreement on cited rule numbers is reported apart from it, as two shares: the
labeller cites the same set as the author, and the labeller cites every rule the author expects. The initial
disagreement list holds the case id and both outcomes of every case whose outcomes differ.

``DisclosureRow`` is the only shape in which gold content leaves this package after a verified lock: five values
per case and nothing else (Req 21.8). The static scan keeps the name in this module.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import NamedTuple

from annotation_autopsy.benchmark.gold.schema import GoldKey
from annotation_autopsy.benchmark.review.adjudication import Tally
from annotation_autopsy.benchmark.review.answers import Answer
from annotation_autopsy.benchmark.vocab import CaseId, Outcome, Statistic

WORDING = "author-labeller agreement"


class DisclosureRow(NamedTuple):
    case_id: CaseId
    expected_outcome: Outcome
    expected_rules: tuple[str, ...]
    labeller_outcome: Outcome
    labeller_rules: tuple[str, ...]


@dataclass(frozen=True)
class Disagreement:
    case_id: str
    author_outcome: Outcome = field(repr=False)
    labeller_outcome: Outcome = field(repr=False)


@dataclass(frozen=True)
class SplitAgreement:
    split: str
    n: int
    raw: Fraction
    kappa: Fraction | None
    same_rules: Fraction
    expected_rules_cited: Fraction


def _paired(a: Sequence[Outcome], b: Sequence[Outcome]) -> int:
    if len(a) != len(b) or not a:
        raise ValueError("agreement needs two label lists of the same, non-zero length")
    return len(a)


def raw_agreement(a: Sequence[Outcome], b: Sequence[Outcome]) -> Fraction:
    n = _paired(a, b)
    return Fraction(sum(x == y for x, y in zip(a, b)), n)


def cohen_kappa(a: Sequence[Outcome], b: Sequence[Outcome]) -> Fraction | None:
    """Kappa on the outcome; ``None`` (undefined) when the expected agreement is 1."""
    n = _paired(a, b)
    count_a, count_b = Counter(a), Counter(b)
    expected = sum(Fraction(count_a[k] * count_b[k], n * n) for k in set(count_a) | set(count_b))
    if expected == 1:
        return None
    return (raw_agreement(a, b) - expected) / (1 - expected)


def rule_shares(expected: Sequence[tuple[str, ...]], cited: Sequence[tuple[str, ...]]) -> tuple[Fraction, Fraction]:
    """(share citing the same rule set, share citing every expected rule)."""
    if len(expected) != len(cited) or not expected:
        raise ValueError("rule agreement needs two lists of the same, non-zero length")
    same = sum(set(e) == set(c) for e, c in zip(expected, cited))
    covered = sum(set(e) <= set(c) for e, c in zip(expected, cited))
    return Fraction(same, len(expected)), Fraction(covered, len(expected))


def statistic(value: Fraction | None) -> Statistic:
    return Statistic("undefined" if value is None else f"{float(value):.4f}".replace("-0.0000", "0.0000"))


def _joined(gold: Sequence[GoldKey], answers: Mapping[str, Answer]) -> list[tuple[GoldKey, Answer]]:
    missing = [g.case_id for g in gold if g.case_id not in answers]
    if missing or len(answers) != len(gold):
        raise ValueError("the gold key and the answers hold different cases")
    return [(g, answers[g.case_id]) for g in sorted(gold, key=lambda g: g.case_id)]


def initial_disagreements(gold: Sequence[GoldKey], answers: Mapping[str, Answer]) -> list[Disagreement]:
    return [Disagreement(g.case_id, g.expected_outcome, a.outcome) for g, a in _joined(gold, answers) if g.expected_outcome != a.outcome]


def split_agreements(gold: Sequence[GoldKey], answers: Mapping[str, Answer]) -> list[SplitAgreement]:
    pairs = _joined(gold, answers)
    result: list[SplitAgreement] = []
    for split in sorted({g.split.value for g, _ in pairs}):
        part = [(g, a) for g, a in pairs if g.split.value == split]
        author, labeller = [g.expected_outcome for g, _ in part], [a.outcome for _, a in part]
        same, cited = rule_shares([g.expected_rules for g, _ in part], [a.rules for _, a in part])
        result.append(SplitAgreement(split, len(part), raw_agreement(author, labeller), cohen_kappa(author, labeller), same, cited))
    return result


def disclosure_rows(gold: Sequence[GoldKey], answers: Mapping[str, Answer]) -> list[DisclosureRow]:
    return [DisclosureRow(CaseId(g.case_id), g.expected_outcome, tuple(g.expected_rules), a.outcome, tuple(a.rules))
            for g, a in _joined(gold, answers)]


def disagreements_document(round_number: int, disagreements: Sequence[Disagreement]) -> dict[str, object]:
    return {"schema_version": 1, "kind": "initial_disagreements", "round": round_number,
            "disagreements": [{"case_id": d.case_id, "author_outcome": d.author_outcome.value, "labeller_outcome": d.labeller_outcome.value}
                              for d in disagreements]}


def report_document(round_number: int, lock_sha256: str, record_sha256: str, splits: Sequence[SplitAgreement], tally: Tally,
                    rows: Sequence[DisclosureRow]) -> dict[str, object]:
    def number(value: Fraction | None) -> float | str:
        return "undefined" if value is None else float(value)
    return {
        "schema_version": 1, "kind": "agreement_report", "round": round_number, "wording": WORDING,
        "lock_record_sha256": lock_sha256, "commitment_record_sha256": record_sha256,
        "splits": [{"split": s.split, "n": s.n, "raw_agreement": number(s.raw), "kappa": number(s.kappa),
                    "rule_agreement": {"same_rule_set": number(s.same_rules), "every_expected_rule_cited": number(s.expected_rules_cited)}}
                   for s in splits],
        "adjudication": {"initial_disagreements": tally.disagreements, "agreed_after_discussion": tally.agreed,
                         "unresolved": tally.unresolved,
                         "rewritten": {"count": len(tally.rewritten), "reasons": list(tally.rewritten)},
                         "replaced": {"count": len(tally.replaced), "reasons": list(tally.replaced)},
                         "new_round_needed": tally.new_round_needed},
        "disclosure": [{"case_id": r.case_id, "expected_outcome": r.expected_outcome.value, "expected_rules": list(r.expected_rules),
                        "labeller_outcome": r.labeller_outcome.value, "labeller_rules": list(r.labeller_rules)} for r in rows],
    }
