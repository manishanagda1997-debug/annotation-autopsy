"""Unit tests for the benchmark vocabulary: enums and safe string types."""
from __future__ import annotations

import pytest
from hypothesis import given, strategies as st

from annotation_autopsy.benchmark.vocab import (
    CASE_INPUT_FIELD_NAMES,
    HIDDEN_GOLD_FIELD_NAMES,
    CaseId,
    Decision,
    FamilyId,
    FieldName,
    FileLabel,
    MsgId,
    Outcome,
    Pattern,
    QcDirection,
    Split,
    pattern_group,
)


def test_enum_values_match_the_protocol() -> None:
    assert [o.value for o in Outcome] == [
        "supported",
        "contradicted",
        "conflicting_or_ambiguous",
        "insufficient_evidence",
    ]
    assert [s.value for s in Split] == ["dev", "heldout"]
    assert [d.value for d in QcDirection] == ["missed_issue", "false_flag"]
    assert [p.value for p in Pattern] == [
        "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9a", "P9b",
    ]
    assert {d.value for d in Decision} == {"agreed_after_discussion", "rewritten", "replaced"}


def test_p4_and_p9b_are_one_group() -> None:
    assert pattern_group(Pattern.P4) == pattern_group(Pattern.P9B)
    assert pattern_group(Pattern.P9A) == frozenset({Pattern.P9A})
    assert pattern_group(Pattern.P1) != pattern_group(Pattern.P4)


@given(st.from_regex(r"[a-z]{12}", fullmatch=True))
def test_case_id_accepts_twelve_lowercase_letters(value: str) -> None:
    assert CaseId(value) == value


@pytest.mark.parametrize(
    "value", ["", "abc", "ABCDEFGHIJKL", "abcdefghijk1", "abcdefghijklm", "abcdefghijk ", "abcdefghijk\n"]
)
def test_case_id_rejects_other_values(value: str) -> None:
    with pytest.raises(ValueError):
        CaseId(value)


def test_family_id_accepts_and_rejects() -> None:
    assert FamilyId("S-2_4-P1") == "S-2_4-P1"
    for bad in ["", "has space", "x" * 41, "a/b", "a\n"]:
        with pytest.raises(ValueError):
            FamilyId(bad)


def test_file_label_is_a_base_name_only() -> None:
    assert FileLabel("case_input.json") == "case_input.json"
    assert FileLabel("answer_sheet.r1.csv") == "answer_sheet.r1.csv"
    for bad in ["", ".", "..", "a/b.json", "a\\b.json", "C:x.json", "..\\x", "/x", " x", "x\n"]:
        with pytest.raises(ValueError):
            FileLabel(bad)


def test_field_name_accepts_only_registered_names() -> None:
    for name in CASE_INPUT_FIELD_NAMES + HIDDEN_GOLD_FIELD_NAMES:
        assert FieldName(name) == name
    for bad in ["", "not_a_field", "Rater_Gender", "rater_gender", "annotation "]:
        with pytest.raises(ValueError):
            FieldName(bad)


def test_case_input_and_hidden_field_names_are_disjoint_and_sized() -> None:
    assert len(CASE_INPUT_FIELD_NAMES) == 10
    assert len(HIDDEN_GOLD_FIELD_NAMES) == 12
    overlap = set(CASE_INPUT_FIELD_NAMES) & set(HIDDEN_GOLD_FIELD_NAMES)
    assert overlap == set()


def test_message_ids_are_unique_and_have_no_gold_ids() -> None:
    values = [m.value for m in MsgId]
    assert len(values) == len(set(values))
    for forbidden in ("rationale", "outcome", "rules", "topic", "template", "family"):
        assert all(forbidden not in v.replace("rationale_label_problem", "") for v in values)