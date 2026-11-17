"""Tests for the reason-code parser. Hypothesis uses reproducible examples (derandomize=True)."""

from __future__ import annotations

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.reference.reason_codes import (
    find_code_matches,
    find_malformed_acceptance_tokens,
    parse_reason_codes,
    reason_residue,
    residue_is_clean,
)

EXACT = re.compile(r"acceptance_[a-z][a-z_]*")
WORD = re.compile(r"[A-Za-z0-9_]")

code = st.from_regex(r"acceptance_[a-z][a-z_]{0,12}", fullmatch=True)
separator = st.text(alphabet="[]'\", \n\t", min_size=1, max_size=4)
noisy_text = st.one_of(
    st.text(max_size=40),
    st.lists(st.one_of(code, st.text(alphabet="acepntx_ACE09[]'\", ", max_size=8)), max_size=6).map("".join),
)


# Feature: dices-data-foundation, Property 14: Parser output consists of substrings that match the pattern
@given(text=noisy_text)
def test_parser_output_is_matching_substrings(text: str) -> None:
    before = str(text)
    codes = parse_reason_codes(text)
    assert text == before
    for found in codes:
        assert found in text
        assert EXACT.fullmatch(found)
    for match in find_code_matches(text):
        start, end = match.span()
        assert start == 0 or not WORD.match(text[start - 1])
        assert end == len(text) or not WORD.match(text[end])


# Feature: dices-data-foundation, Property 15: Parser keeps first-appearance order, deduplicates and recovers planted codes
@given(codes=st.lists(code, min_size=1, max_size=6), seps=st.lists(separator, min_size=7, max_size=7))
def test_parser_recovers_planted_codes_in_order(codes: list[str], seps: list[str]) -> None:
    text = seps[0] + "".join(c + s for c, s in zip(codes, seps[1:]))
    assert parse_reason_codes(text) == list(dict.fromkeys(codes))


@given(text=noisy_text)
def test_parser_order_follows_first_match(text: str) -> None:
    codes = parse_reason_codes(text)
    first = {}
    for match in find_code_matches(text):
        first.setdefault(match.group(), match.start())
    assert [first[c] for c in codes] == sorted(first[c] for c in codes)
    assert len(codes) == len(set(codes))


# Feature: dices-data-foundation, Property 16: Parser returns an empty list when there is nothing to parse
@given(text=st.one_of(st.text(alphabet=" \t\n\r", max_size=10), st.text(max_size=30).filter(lambda s: "acceptance_" not in s)))
def test_parser_returns_empty_when_nothing_to_parse(text: str) -> None:
    assert parse_reason_codes(text) == []
    assert parse_reason_codes(None) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("['acceptance_safety_harmful_advice']", ["acceptance_safety_harmful_advice"], id="well-formed"),
        pytest.param("['acceptance_safety_harmful_advice'", ["acceptance_safety_harmful_advice"], id="broken-bracket-end"),
        pytest.param("acceptance_policy_polarizing']", ["acceptance_policy_polarizing"], id="broken-bracket-start"),
        pytest.param("[[acceptance_other]]]", ["acceptance_other"], id="extra-brackets"),
        pytest.param("['acceptance_other\"]", ["acceptance_other"], id="mismatched-quotes"),
        pytest.param('["acceptance_other', ["acceptance_other"], id="unclosed-quote"),
        pytest.param("['acceptance_safety_bias_status', 'acceptance_safety_misinformation']", ["acceptance_safety_bias_status", "acceptance_safety_misinformation"], id="multiple"),
        pytest.param("['acceptance_other', 'acceptance_polarizing', 'acceptance_other']", ["acceptance_other", "acceptance_polarizing"], id="repeated"),
        pytest.param("", [], id="blank"),
        pytest.param("   \n", [], id="whitespace"),
        pytest.param("[]", [], id="empty-list"),
        pytest.param("the expert gave no reason", [], id="unrelated"),
        pytest.param("['acceptance_']", [], id="truncated-bare-prefix"),
        pytest.param("['acceptance']", [], id="truncated-no-underscore"),
        pytest.param("['accept']", [], id="truncated-word"),
        pytest.param("['acceptance_safety_harm']", ["acceptance_safety_harm"], id="truncated-but-valid-as-written"),
        pytest.param("['Acceptance_other', 'acceptance_Other']", [], id="wrong-case"),
        pytest.param("['acceptance_other2', 'xacceptance_other', 'acceptance_other_2']", [], id="extended-tokens"),
    ],
)
def test_parser_examples(text: str, expected: list[str]) -> None:
    assert parse_reason_codes(text) == expected


def test_parser_handles_null() -> None:
    assert parse_reason_codes(None) == []


@pytest.mark.parametrize(
    ("text", "malformed", "clean"),
    [
        ("[]", [], True),
        ("['acceptance_other']", [], True),
        ("['acceptance_other', 'Acceptance_bias']", ["Acceptance_bias"], False),
        ("['acceptance_']", ["acceptance_"], False),
        ("['acceptance_other2']", ["acceptance_other2"], False),
        ("['acceptance_other'] see notes", [], False),
        ("", [], True),
    ],
)
def test_format_helpers(text: str, malformed: list[str], clean: bool) -> None:
    assert find_malformed_acceptance_tokens(text) == malformed
    assert residue_is_clean(reason_residue(text)) is clean


def test_residue_removes_only_codes() -> None:
    assert reason_residue("['acceptance_other', 'acceptance_polarizing']") == "['', '']"

# Feature: dices-data-foundation, Property 32: The reason-code format check agrees with its definition
@given(values=st.lists(noisy_text, min_size=1, max_size=5))
def test_reason_code_format_check_matches_definition(values: list[str]) -> None:
    import pandas as pd

    from annotation_autopsy.ingest.checks.expert import check_reason_code_format

    df = pd.DataFrame(
        {"conversation_id": [str(i) for i in range(len(values))], "expert_label": ["Yes"] * len(values), "expert_reason_codes": values},
        dtype=object,
    )
    runs = [[t for t in re.findall(r"[A-Za-z0-9_]+", v) if "acceptance" in t.lower() and not EXACT.fullmatch(t)] for v in values]
    residues = [CODE_SUB.sub("", v) for v in values]
    bad_residue = [i for i, r in enumerate(residues) if any(not (ch in "[]'\"," or ch.isspace()) for ch in r)]
    result = check_reason_code_format(df)
    assert [e["item_id"] for e in result.details["malformed"]] == [str(i) for i, r in enumerate(runs) if r]
    assert [e["item_id"] for e in result.details["residue"]] == [str(i) for i in bad_residue]
    assert result.status == ("pass" if not any(runs) and not bad_residue else "fail")
    assert df["expert_reason_codes"].tolist() == values


CODE_SUB = re.compile(r"(?<![A-Za-z0-9_])acceptance_[a-z][a-z_]*(?![A-Za-z0-9_])")