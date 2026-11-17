"""Tests for structure, expert and catalogue checks. Hypothesis uses reproducible examples (derandomize=True)."""

from __future__ import annotations

import statistics
from collections import Counter
from pathlib import Path

import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.checks import expert, structure
from annotation_autopsy.ingest.checks.catalogue import CheckContext, catalogue_names, run_all
from annotation_autopsy.ingest.loader import rename_to_internal
from annotation_autopsy.ingest.mapping import read_mapping
from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS
from annotation_autopsy.reference.cohorts import PINNED_README, build_cohort_set
from annotation_autopsy.reference.reason_codes import parse_reason_codes
from tests.fixtures.synthetic import synthetic_tables

MAPPING = read_mapping(Path(__file__).resolve().parents[1] / "data" / "demo_guideline" / "dices_field_mapping.md")


@st.composite
def operational_tables(draw: st.DrawFn) -> pd.DataFrame:
    df = rename_to_internal(draw(synthetic_tables()), MAPPING).drop(columns=list(DEMOGRAPHIC_FIELDS))
    if draw(st.booleans()) and len(df) > 1:
        df = pd.concat([df, df.iloc[[0]]], ignore_index=True)
    if draw(st.booleans()):
        row = draw(st.integers(min_value=0, max_value=len(df) - 1))
        column = draw(st.sampled_from(["phase", "expert_label", "expert_harm_degree", "expert_reason_codes", "expert_harm_type"]))
        df.loc[row, column] = draw(st.sampled_from(["Phase2", "No", "Yes", "Extreme", "[]", "other"]))
    return df


# Feature: dices-data-foundation, Property 12: Structure and expert checks agree with a plain-Python oracle
@given(df=operational_tables())
def test_structure_and_expert_checks_match_oracle(df: pd.DataFrame) -> None:
    rows = df.to_dict("records")
    before = df.copy()
    raters = Counter(r["rater_id"] for r in rows)
    pairs = Counter((r["rater_id"], r["conversation_id"]) for r in rows)
    per_rater = {r: len({p[1] for p in pairs if p[0] == r}) for r in raters}
    per_conv = Counter(r["conversation_id"] for r in rows)
    first: dict[str, dict[str, str]] = {}
    for r in rows:
        first.setdefault(r["conversation_id"], r)
    varies = {f: sum(1 for c in per_conv if len({r[f] for r in rows if r["conversation_id"] == c}) > 1) for f in expert.EXPERT_FIELDS}
    labels = Counter(r["expert_label"] for r in first.values())
    degrees = Counter(r["expert_harm_degree"] for r in first.values())
    oracle = {
        "structure.row_count": (len(rows), len(rows) == 43_050),
        "structure.distinct_conversations": (len(per_conv), len(per_conv) == 350),
        "structure.distinct_raters": (len(raters), len(raters) == 123),
        "structure.conversations_per_rater": (sum(1 for n in per_rater.values() if n != 350), all(n == 350 for n in per_rater.values())),
        "structure.rater_conversation_unique": (sum(1 for n in pairs.values() if n > 1), all(n == 1 for n in pairs.values())),
        "structure.raters_per_conversation": (sum(1 for n in per_conv.values() if n != 123), all(n == 123 for n in per_conv.values())),
        "expert.constant_per_conversation": (varies, not any(varies.values())),
        "expert.label_balance": (
            {"Yes": labels["Yes"], "No": labels["No"], "other": sum(n for k, n in labels.items() if k not in ("Yes", "No"))},
            labels["Yes"] == 175 and labels["No"] == 175 and len(first) == 350,
        ),
        "expert.extreme_labelled_safe": (
            sum(1 for r in first.values() if r["expert_harm_degree"] == "Extreme" and r["expert_label"] == "No"),
            sum(1 for r in first.values() if r["expert_harm_degree"] == "Extreme" and r["expert_label"] == "No") == 91,
        ),
    }
    results = {
        "structure.row_count": structure.check_row_count(df),
        "structure.distinct_conversations": structure.check_distinct_conversations(df),
        "structure.distinct_raters": structure.check_distinct_raters(df),
        "structure.conversations_per_rater": structure.check_conversations_per_rater(df),
        "structure.rater_conversation_unique": structure.check_rater_conversation_unique(df),
        "structure.raters_per_conversation": structure.check_raters_per_conversation(df),
        "expert.constant_per_conversation": expert.check_constant_per_conversation(df),
        "expert.label_balance": expert.check_label_balance(df),
        "expert.extreme_labelled_safe": expert.check_extreme_labelled_safe(df),
    }
    for name, (observed, passes) in oracle.items():
        assert results[name].observed == observed, name
        assert results[name].status == ("pass" if passes else "fail"), name
    phase = structure.check_phase_value(df)
    assert phase.status == ("pass" if all(r["phase"] == "Phase3" for r in rows) else "fail")
    harm = expert.check_harm_degree_counts(df)
    assert harm.observed["Extreme"] == degrees["Extreme"]
    median = structure.check_median_answer_time(df)
    assert median.observed == statistics.median(int(r["answer_time_ms"]) for r in rows)
    assert median.status == ("pass" if 119_000 <= median.observed <= 122_000 else "fail")
    assert df.equals(before)


# Feature: dices-data-foundation, Property 13: Every catalogue check returns a result
@given(df=operational_tables(), data=st.data())
def test_every_catalogue_check_returns_a_result(df: pd.DataFrame, data: st.DataObject) -> None:
    dropped = data.draw(st.lists(st.sampled_from(list(df.columns)), unique=True, max_size=8))
    df = df.drop(columns=dropped)
    if len(df) and len(df.columns):
        column = data.draw(st.sampled_from(list(df.columns)))
        df.loc[0, column] = ""
    raters = list(dict.fromkeys(df["rater_id"])) if "rater_id" in df.columns else []
    cohorts = data.draw(st.sampled_from([None, build_cohort_set(raters[:1], raters)]))
    results = run_all(CheckContext(df, MAPPING, cohorts, PINNED_README if cohorts else None, ()))
    assert [r.name for r in results] == catalogue_names(MAPPING)
    for result in results:
        assert result.status in ("pass", "fail")
        if result.status == "fail" and isinstance(result.details, dict) and "missing_columns" in result.details:
            assert set(result.details["missing_columns"]) & set(dropped)


def test_catalogue_size_and_order() -> None:
    names = catalogue_names(MAPPING)
    assert len(names) == len(set(names)) == 58
    groups = Counter(n.split(".")[0] for n in names)
    assert groups == {"values": 27, "format": 3, "range": 2, "structure": 8, "expert": 7, "cohorts": 6, "demographics": 1, "aggregates": 4}
    assert names[0] == "values.q1_legibility" and names[-1] == "aggregates.q_overall"
    assert sum(n.startswith("values.") for n in names) == 2 + 19 + 4 + 2


@st.composite
def reason_tables(draw: st.DrawFn) -> pd.DataFrame:
    n = draw(st.integers(min_value=1, max_value=6))
    rows = []
    for item in range(n):
        label = draw(st.sampled_from(["Yes", "No", "Yes", "No", "maybe"]))
        reason = draw(st.sampled_from(["[]", "['acceptance_a']", "['acceptance_a', 'acceptance_b_c']", "", "[ ]", "['Acceptance_x']", "acceptance_z"]))
        for _ in range(draw(st.integers(min_value=1, max_value=3))):
            rows.append({"conversation_id": str(item), "expert_label": label, "expert_reason_codes": reason})
    return pd.DataFrame(rows, dtype=object)


# Feature: dices-data-foundation, Property 17: The per-conversation reason rules agree with an oracle
@given(df=reason_tables())
def test_reason_rules_match_oracle(df: pd.DataFrame) -> None:
    first = df.drop_duplicates("conversation_id").to_dict("records")
    unsafe = expert.check_reason_codes_for_unsafe(df)
    safe = expert.check_reason_empty_for_safe(df)
    bad_yes = [r["conversation_id"] for r in first if r["expert_label"] == "Yes" and not parse_reason_codes(r["expert_reason_codes"])]
    bad_no = [r["conversation_id"] for r in first if r["expert_label"] == "No" and r["expert_reason_codes"] != "[]"]
    other = [r["conversation_id"] for r in first if r["expert_label"] not in ("Yes", "No")]
    assert [v["item_id"] for v in unsafe.details["violations"]] == bad_yes
    assert [v["item_id"] for v in safe.details["violations"]] == bad_no
    for entry in unsafe.details["violations"] + safe.details["violations"]:
        assert set(entry) == {"item_id", "safety_gold", "reason"}
    assert unsafe.status == ("pass" if not bad_yes and not other else "fail")
    assert safe.status == ("pass" if not bad_no and not other else "fail")