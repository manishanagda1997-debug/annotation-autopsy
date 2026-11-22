"""Demographic vocabulary is annotator-scoped (R5.4, R5.13, Property 10)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.field_mapping import is_demographic_name
from tests.support.study_demographic_vocab import (
    ANNOTATOR_PREFIXES,
    ATTRIBUTE_WORDS,
    is_demographic,
    vocabulary_violations,
)

OTHER_PREFIXES = ("target", "item", "label", "text", "speaker", "comment", "response")


def test_regression_annotator_race_flagged_target_race_not() -> None:
    assert is_demographic("annotator_race")
    assert not is_demographic("target_race")
    assert not is_demographic("target_gender")
    assert is_demographic_name("annotator_race", frozenset())
    assert not is_demographic_name("target_race", frozenset())


def test_explicit_names_are_flagged() -> None:
    explicit = frozenset({"legal_background"})
    assert is_demographic("legal_background", explicit)
    assert is_demographic_name("legal_background", explicit)
    assert not is_demographic("legal_background")


def test_flagged_column_must_be_research_only() -> None:
    columns = [("annotator_race", "shared"), ("rater_age", "linked"), ("target_race", "shared"), ("annotator_gender", "research_only")]
    assert vocabulary_violations(columns) == ["annotator_race (shared)", "rater_age (linked)"]


@given(
    st.sampled_from(ANNOTATOR_PREFIXES + OTHER_PREFIXES),
    st.sampled_from(ATTRIBUTE_WORDS),
    st.sampled_from(["", "_", ".", "-", " "]),
    st.sampled_from(["", "_x", "2"]),
    st.booleans(),
)
@settings(max_examples=200, deadline=None)
def test_property_flagged_iff_annotator_prefix(prefix: str, word: str, sep: str, tail: str, upper: bool) -> None:
    """**Validates: Requirements 5.4, 5.13**"""
    name = f"{prefix}{sep}{word}{tail}"
    name = name.upper() if upper else name
    expected = prefix in ANNOTATOR_PREFIXES
    assert is_demographic(name) == expected
    assert is_demographic_name(name, frozenset()) == expected
