"""Scoring of engine runs against a gold key (Requirement 10 and protocol section 10). Imports no engine module: it reads
the engine's Run_Records and per-case records as files."""

from __future__ import annotations

import random
import re
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

OUTCOMES = ("supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence")
EXPECTED_CONFIGURATIONS = ("external", "local")
AMENDMENT_KIND = "engine_scoring_amendment"
AMENDMENT_HEADING = ("2026-12-04: local configuration not feasible on the available hardware; "
                     "scored evaluation uses the external configuration only")
AMENDMENT_CONFIGURATIONS = ("external",)
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 20261204
MIN_GROUP_FOR_CLAIMS = 5
_RULE_START = re.compile(r"^([1-9]\.[0-9]{1,2}) ")
_ITEM = re.compile(r"^- \(([a-d])\) ")


@dataclass(frozen=True)
class RunFiles:
    """One expected run: its Run_Record and its per-case records, keyed by case ID."""

    configuration: str
    run_record: Mapping[str, Any] | None
    cases: Mapping[str, Mapping[str, Any]]
    duplicate_case_ids: tuple[str, ...] = ()


class AmendmentError(ValueError):
    """The committed scoring amendment exists but does not hold for the current configurations or protocol."""


def amendment_configurations(doc: Mapping[str, Any], configuration_sha256: str, configuration_names: Sequence[str],
                             protocol_text: str) -> tuple[str, ...]:
    """The expected run set under the 2026-12-04 amendment (protocol section 11): exactly ``("external",)``. Raises
    AmendmentError for any mismatch; never falls back to another set."""
    if doc.get("kind") != AMENDMENT_KIND or doc.get("schema_version") != 1:
        raise AmendmentError("the scoring amendment has the wrong kind or schema version")
    if doc.get("scored_configurations") != list(AMENDMENT_CONFIGURATIONS):
        raise AmendmentError("the scoring amendment does not name exactly the external configuration")
    if doc.get("configuration_sha256") != configuration_sha256:
        raise AmendmentError("the scoring amendment's configuration hash differs from data/engine/configurations.json")
    if not set(AMENDMENT_CONFIGURATIONS) <= set(configuration_names):
        raise AmendmentError("the external configuration is not in data/engine/configurations.json")
    heading = doc.get("protocol_heading")
    if heading != AMENDMENT_HEADING or f"### {heading}\n" not in protocol_text:
        raise AmendmentError("the scoring amendment's heading is not in benchmark/protocol.md")
    return AMENDMENT_CONFIGURATIONS


def gate_problems(runs: Mapping[str, RunFiles], configuration_sha256: str, input_sha256: str, case_ids: Sequence[str],
                  heldout_commit: str | None, expected: Sequence[str] = EXPECTED_CONFIGURATIONS) -> list[str]:
    """Requirement 10.1: every check that must pass before the gold key is opened. Empty when the gate opens."""
    problems: list[str] = []
    for name in expected:
        run = runs.get(name)
        if run is None or run.run_record is None:
            problems.append(f"{name}: the expected Run_Record is missing")
            continue
        rr = run.run_record
        if rr.get("complete") is not True:
            problems.append(f"{name}: the Run_Record is not complete")
        if rr.get("configuration") != name or rr.get("configuration_sha256") != configuration_sha256:
            problems.append(f"{name}: the configuration name or hash differs")
        if rr.get("input_sha256") != input_sha256:
            problems.append(f"{name}: the input-file SHA-256 differs")
        if run.duplicate_case_ids:
            problems.append(f"{name}: duplicated case outputs")
        if sorted(run.cases) != sorted(case_ids) or sorted(rr.get("case_ids", [])) != sorted(case_ids):
            problems.append(f"{name}: the case outputs do not cover exactly the input's case IDs")
        if heldout_commit is not None and rr.get("commit") != heldout_commit:
            problems.append(f"{name}: the commit is not the engine-v1 tag")
    unexpected = sorted(set(runs) - set(expected))
    if unexpected:
        problems.append(f"unexpected configurations: {', '.join(unexpected)}")
    return problems


FAILURE = "engine_failure"


def confusion(pairs: Sequence[tuple[str, str]]) -> dict[str, dict[str, int]]:
    """Rows: expected outcome; columns: returned outcome. Engine_Failures are kept out of the 4 x 4 cells and counted
    separately (``failures_by_expected``), so each one is an error for its expected outcome and a hit for none."""
    table = {e: {r: 0 for r in OUTCOMES} for e in OUTCOMES}
    for expected, returned in pairs:
        if returned != FAILURE:
            table[expected][returned] += 1
    return table


def failures_by_expected(pairs: Sequence[tuple[str, str]]) -> dict[str, int]:
    return {k: sum(1 for e, r in pairs if e == k and r == FAILURE) for k in OUTCOMES}


def per_outcome(pairs: Sequence[tuple[str, str]]) -> dict[str, dict[str, float]]:
    out = {}
    for k in OUTCOMES:
        tp = sum(1 for e, r in pairs if e == k and r == k)
        fp = sum(1 for e, r in pairs if e != k and r == k)
        fn = sum(1 for e, r in pairs if e == k and r != k)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        out[k] = {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4), "support": tp + fn}
    return out


def macro_f1(pairs: Sequence[tuple[str, str]]) -> float:
    scores = per_outcome(pairs)
    return sum(scores[k]["f1"] for k in OUTCOMES) / len(OUTCOMES)


def bootstrap_interval(pairs: Sequence[tuple[str, str]], resamples: int = BOOTSTRAP_RESAMPLES, seed: int = BOOTSTRAP_SEED) -> list[float]:
    """95% percentile interval of macro-F1 from class-stratified resamples (cases resampled within each expected outcome)."""
    rng = random.Random(seed)
    groups = [[p for p in pairs if p[0] == k] for k in OUTCOMES]
    values = sorted(macro_f1([rng.choice(g) for g in groups if g for _ in range(len(g))]) for _ in range(resamples))
    return [round(values[int(0.025 * (resamples - 1))], 4), round(values[int(round(0.975 * (resamples - 1)))], 4)]


def outcome_metrics(pairs: Sequence[tuple[str, str]], resamples: int = BOOTSTRAP_RESAMPLES) -> dict[str, Any]:
    return {"cases": len(pairs), "confusion_matrix": confusion(pairs), "failures_by_expected": failures_by_expected(pairs),
            "per_outcome": per_outcome(pairs), "macro_f1": round(macro_f1(pairs), 4),
            "macro_f1_interval_95": bootstrap_interval(pairs, resamples) if pairs else None,
            "bootstrap": {"resamples": resamples, "seed": BOOTSTRAP_SEED, "method": "class-stratified percentile"}}


def guideline_clauses(text: str) -> dict[str, str]:
    """Rule number (and lettered item) to its paragraph text, read from the guideline file."""
    lines, clauses, index = text.split("\n"), {}, 0
    while index < len(lines):
        match = _RULE_START.match(lines[index])
        if match:
            end = index
            while end < len(lines) and lines[end].strip():
                end += 1
            clauses[match.group(1)] = "\n".join(lines[index:end])
            for line in lines[index:end]:
                item = _ITEM.match(line)
                if item:
                    clauses[f"{match.group(1)}({item.group(1)})"] = line
            index = end
        else:
            index += 1
    return clauses


def citation_measures(cases: Mapping[str, Mapping[str, Any]], gold: Mapping[str, Any], clauses: Mapping[str, str]) -> dict[str, Any]:
    """Protocol section 10. An Engine_Failure contributes no citation."""
    cited = valid = relevant = quotes = faithful = expected = recalled = 0
    for case_id, record in cases.items():
        g = gold[case_id]
        rules = [] if record.get("engine_failure") else list(record.get("cited_rules", []))
        cited += len(rules)
        valid += sum(r in clauses for r in rules)
        relevant += sum(r in set(g.expected_rules) | set(g.acceptable_rules) for r in rules)
        qs = [] if record.get("engine_failure") else list(record.get("quotes", []))
        quotes += len(qs)
        faithful += sum(q["rule"] in clauses and q["text"] in clauses[q["rule"]] for q in qs)
        expected += len(g.expected_rules)
        recalled += sum(r in rules for r in g.expected_rules)
    share = lambda a, b: None if b == 0 else round(a / b, 4)  # noqa: E731
    return {"rule_reference_validity": share(valid, cited), "quote_fidelity": share(faithful, quotes),
            "citation_relevance": share(relevant, cited), "expected_rule_recall": share(recalled, expected),
            "fabricated_citations": (cited - valid) + (quotes - faithful),
            "counts": {"cited_rules": cited, "quotes": quotes, "expected_rules": expected}}


def exercised_split(heldout_gold: Mapping[str, Any], dev_rules: set[str], returned: Mapping[str, str],
                    resamples: int = BOOTSTRAP_RESAMPLES) -> dict[str, Any]:
    """Requirement 10.4: two groups that do not overlap and together cover every held-out case."""
    groups: dict[str, list[tuple[str, str]]] = {"at_least_one_rule_exercised": [], "no_rules_exercised": []}
    for case_id, g in sorted(heldout_gold.items()):
        label = "at_least_one_rule_exercised" if set(g.expected_rules) & dev_rules else "no_rules_exercised"
        groups[label].append((_value(g.expected_outcome), returned[case_id]))
    return {label: {"cases": len(pairs), "macro_f1": round(macro_f1(pairs), 4) if pairs else None,
                    "used_for_claims": len(pairs) >= MIN_GROUP_FOR_CLAIMS} for label, pairs in groups.items()}


def median_reason_words(reasons: Mapping[str, str], gold: Mapping[str, Any]) -> dict[str, float | None]:
    out = {}
    for k in OUTCOMES:
        counts = [len(reasons[c].split()) for c, g in gold.items() if _value(g.expected_outcome) == k and c in reasons]
        out[k] = statistics.median(counts) if counts else None
    return out


def error_list(cases: Mapping[str, Mapping[str, Any]], gold: Mapping[str, Any]) -> list[dict[str, str]]:
    """Requirement 10.5: every error with its case ID, expected and returned outcome and a short cause."""
    errors = []
    for case_id in sorted(cases):
        record, g = cases[case_id], gold[case_id]
        expected = _value(g.expected_outcome)
        if record["outcome"] == expected and not record.get("engine_failure"):
            continue
        if record.get("engine_failure"):
            cause = "Engine_Failure: " + ", ".join(sorted({c for a in record.get("failed_checks", []) for c in a}))
        elif record.get("fixed_basis"):
            cause = f"fixed override ({record['fixed_basis']})"
        elif not set(g.expected_rules) <= set(record.get("cited_rules", [])):
            cause = "an expected rule was not cited"
        else:
            cause = "the expected rules were cited but read to another outcome"
        errors.append({"case_id": case_id, "expected": expected, "returned": record["outcome"], "cause": cause})
    return errors


def _value(outcome: Any) -> str:
    return outcome.value if hasattr(outcome, "value") else str(outcome)


def returned_outcomes(cases: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """The returned outcome per case, ``engine_failure`` for an Engine_Failure, which always counts as an error."""
    return {c: (FAILURE if r.get("engine_failure") else r["outcome"]) for c, r in cases.items()}


def scoring_pairs(gold: Mapping[str, Any], returned: Mapping[str, str]) -> list[tuple[str, str]]:
    return [(_value(g.expected_outcome), returned[c]) for c, g in sorted(gold.items())]
