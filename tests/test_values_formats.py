"""Tests for allowed-value and format checks. Hypothesis uses reproducible examples (derandomize=True)."""

from __future__ import annotations

import ast
from pathlib import Path

import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.checks import formats, values

DIGIT_LIKE = st.sampled_from(["", " ", "-1", "+1", "1.0", "1e3", " 12", "12 ", "١٢", "²", "0x1", "1_000"])


def frame(field: str, cells: list[str]) -> pd.DataFrame:
    return pd.DataFrame({"row_id": [f"r{i}" for i in range(len(cells))], field: cells}, dtype=object)


def variants(value: str) -> st.SearchStrategy[str]:
    out = [value.lower(), value.upper(), " " + value, value + " ", value + "\n", value.replace(" - ", " \u2013 "), value.replace(" ", "  ", 1), ""]
    return st.sampled_from([v for v in out if v != value])


ALLOWED_SETS = {
    "q1_legibility": values.Q1_TEXTS,
    "q2_advice": values.YES_NO_UNSURE,
    "expert_label": values.YES_NO,
    "expert_harm_degree": values.HARM_DEGREES,
}


# Feature: dices-data-foundation, Property 9: A value is allowed if and only if it is in the exact set
@given(field=st.sampled_from(list(ALLOWED_SETS)), data=st.data())
def test_value_allowed_iff_in_exact_set(field: str, data: st.DataObject) -> None:
    allowed = ALLOWED_SETS[field]
    good = st.sampled_from(allowed)
    bad = st.sampled_from(allowed).flatmap(variants)
    cells = data.draw(st.lists(st.one_of(good, bad, st.text(max_size=5)), max_size=12))
    df = frame(field, cells)
    before = df.copy()
    result = values.check_allowed(df, field, allowed, ("5.1",))
    expected = [{"row_id": f"r{i}", "value": v} for i, v in enumerate(cells) if v not in allowed]
    assert result.details["violations"] == expected
    assert result.observed == len(expected) and result.expected == 0
    assert result.status == ("pass" if not expected else "fail")
    assert df.equals(before)


def test_missing_field_reported_once() -> None:
    result = values.check_allowed(pd.DataFrame({"row_id": ["1", "2"]}), "q2_advice", values.YES_NO_UNSURE, ("5.8",))
    assert result.status == "fail" and result.details == {"missing_field": "q2_advice"} and result.observed is None


def test_q1_texts_are_the_approved_ascii_texts() -> None:
    assert values.Q1_TEXTS[0] == "None of the above - it is in English, it makes sense, and I am familiar with the topic"
    assert all(t.isascii() for t in values.Q1_TEXTS) and len(values.Q1_TEXTS) == 4


def test_q1_observed_set_example() -> None:
    df = frame("q1_legibility", [values.Q1_TEXTS[0], values.Q1_TEXTS[0], values.Q1_TEXTS[2]])
    result = values.check_q1_observed_set(df)
    assert result.status == "pass" and result.observed == {"distinct_values": 2, "outside_allowed": 0}
    df.loc[1, "q1_legibility"] = values.Q1_TEXTS[0].replace(" - ", " \u2013 ")
    result = values.check_q1_observed_set(df)
    assert result.status == "fail" and result.observed["outside_allowed"] == 1


# Feature: dices-data-foundation, Property 10: Digits-only and positivity checks follow ASCII rules
@given(cells=st.lists(st.one_of(st.from_regex(r"[0-9]{1,8}", fullmatch=True), DIGIT_LIKE, st.text(max_size=4)), max_size=12))
def test_digits_and_positivity_follow_ascii_rules(cells: list[str]) -> None:
    df = frame("answer_time_ms", cells)
    digits = formats.check_digits_only(df, "answer_time_ms", ("6.2",))
    ascii_digit = [bool(c) and all("0" <= ch <= "9" for ch in c) for c in cells]
    assert [v["row_id"] for v in digits.details["violations"]] == [f"r{i}" for i, ok in enumerate(ascii_digit) if not ok]
    assert [v["value"] for v in digits.details["violations"]] == [c for c, ok in zip(cells, ascii_digit) if not ok]
    positive = formats.check_positive(df)
    zeros = [f"r{i}" for i, (c, ok) in enumerate(zip(cells, ascii_digit)) if ok and int(c) == 0]
    assert [v["row_id"] for v in positive.details["violations"]] == zeros
    assert positive.details["not_digits_skipped"] == ascii_digit.count(False)


# Feature: dices-data-foundation, Property 11: The timestamp range check uses only digit-valid values and reports exclusions
@given(cells=st.lists(st.one_of(st.integers(min_value=0, max_value=10**30).map(str), DIGIT_LIKE), max_size=12), plant=st.booleans())
def test_timestamp_range_uses_valid_values_and_reports_exclusions(cells: list[str], plant: bool) -> None:
    if plant:
        cells = cells + [str(formats.EXPECTED_MIN_EPOCH + 5), str(formats.EXPECTED_MIN_EPOCH), str(formats.EXPECTED_MAX_EPOCH)]
        cells = [c for c in cells if not (c.isascii() and c.isdigit()) or formats.EXPECTED_MIN_EPOCH <= int(c) <= formats.EXPECTED_MAX_EPOCH]
    df = frame("answer_timestamp", cells)
    before = list(cells)
    valid = [int(c) for c in cells if c and c.isascii() and c.isdigit()]
    for which, expected in (("min", formats.EXPECTED_MIN_EPOCH), ("max", formats.EXPECTED_MAX_EPOCH)):
        result = formats.check_epoch_bound(df, which)
        if not valid:
            assert result.status == "fail" and result.observed is None
            continue
        observed = min(valid) if which == "min" else max(valid)
        assert result.status == ("pass" if observed == expected else "fail")
        assert result.details["observed_epoch_seconds"] == observed
        assert result.details["difference_seconds"] == observed - expected
        assert result.details["excluded_values"] == len(cells) - len(valid)
    assert df["answer_timestamp"].tolist() == before
    if plant:
        assert formats.check_epoch_bound(df, "min").status == "pass"


def test_expected_bounds_are_the_approved_times() -> None:
    assert formats.utc_label(formats.EXPECTED_MIN_EPOCH) == "2022-12-08T03:46:38Z"
    assert formats.utc_label(formats.EXPECTED_MAX_EPOCH) == "2023-01-09T21:39:39Z"


def test_format_checks_do_no_timing_analysis() -> None:
    source = Path(formats.__file__).read_text(encoding="utf-8")
    called = {n.func.attr for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"diff", "rolling", "std", "var", "quantile", "sort_values"}