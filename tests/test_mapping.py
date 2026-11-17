"""Tests for the mapping reader. Hypothesis uses reproducible examples (derandomize=True)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.mapping import (
    SECTION_COUNTS,
    FieldMapping,
    MappingError,
    parse_mapping_text,
    read_mapping,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MAPPING_PATH = REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md"
SECTION_TITLES = {"A": "Rating questions", "B": "Aggregate fields", "C": "Expert fields", "E": "Conversation and rater fields"}


@pytest.fixture(scope="module")
def mapping() -> FieldMapping:
    return read_mapping(MAPPING_PATH)


# ---------------------------------------------------------------- generated mapping text

identifier = st.from_regex(r"[A-Za-z][A-Za-z0-9_]{0,12}", fullmatch=True)


def table(rows: list[tuple[str, str]]) -> str:
    lines = ["| CSV field | Internal name | Status |", "|---|---|---|"]
    lines += [f"| {csv} | `{internal}` | metadata |" for csv, internal in rows]
    return "\n".join(lines)


def render(sections: dict[str, list[tuple[str, str]]]) -> str:
    parts = ["# Mapping", "", "## Mapping status values", "", "| Status | Meaning |", "|---|---|", "| x | y |", ""]
    for letter in ("A", "B", "C", "D", "E"):
        if letter == "D":
            parts += ["## D. Expert reason codes", "", "| Code | Conversations |", "|---|---|", "| acceptance_other | 10 |", ""]
            continue
        if letter not in sections:
            continue
        parts += [f"## {letter}. {SECTION_TITLES[letter]}", "", "Intro text.", "", table(sections[letter]), "", "### Note", "", "| a | b |", "|---|---|", "| not | read |", ""]
    return "\n".join(parts)


@st.composite
def valid_sections(draw: st.DrawFn) -> dict[str, list[tuple[str, str]]]:
    csv_names = draw(st.lists(identifier, min_size=41, max_size=41, unique=True))
    internal = draw(st.lists(identifier, min_size=41, max_size=41, unique=True))
    pairs = list(zip(csv_names, internal))
    out: dict[str, list[tuple[str, str]]] = {}
    start = 0
    for letter, count in SECTION_COUNTS.items():
        out[letter] = pairs[start : start + count]
        start += count
    return out


# Feature: dices-data-foundation, Property 8: The mapping reader accepts valid mapping text and rejects malformed text
@given(sections=valid_sections(), mutation=st.sampled_from(["none", "dup_csv", "dup_internal", "drop_section", "drop_row", "extra_row"]), letter=st.sampled_from(list(SECTION_COUNTS)), data=st.data())
def test_mapping_reader_accepts_valid_rejects_malformed(sections, mutation: str, letter: str, data: st.DataObject) -> None:
    if mutation == "none":
        result = parse_mapping_text(render(sections))
        assert len(result.columns) == 41
        assert len(set(result.csv_names())) == 41
        assert len(set(result.internal_names())) == 41
        assert [len(result.internal_names(g)) for g in ("rating", "aggregate", "expert", "conversation_rater")] == [20, 4, 4, 13]
        assert result.csv_names() == tuple(c for l in SECTION_COUNTS for c, _ in sections[l])
        return
    rows = sections[letter]
    others = [p for l, ps in sections.items() if l != letter for p in ps]
    index = data.draw(st.integers(min_value=0, max_value=len(rows) - 1))
    other = data.draw(st.sampled_from(others))
    if mutation == "dup_csv":
        rows[index] = (other[0], rows[index][1])
        expected = re.escape(other[0])
    elif mutation == "dup_internal":
        rows[index] = (rows[index][0], other[1])
        expected = re.escape(other[1])
    elif mutation == "drop_section":
        del sections[letter]
        expected = f"section {letter}"
    elif mutation == "drop_row":
        del rows[index]
        expected = f"section {letter} has {SECTION_COUNTS[letter] - 1} fields"
    else:
        rows.append(("ExtraCsvName_zz", "extra_internal_zz"))
        expected = f"section {letter} has {SECTION_COUNTS[letter] + 1} fields"
    with pytest.raises(MappingError, match=expected):
        parse_mapping_text(render(sections))


# ---------------------------------------------------------------- the real mapping file


def test_real_mapping_has_41_columns_in_four_groups(mapping: FieldMapping) -> None:
    assert len(mapping.columns) == 41
    assert len(set(mapping.csv_names())) == 41
    assert len(set(mapping.internal_names())) == 41
    assert len(mapping.internal_names("rating")) == 20
    assert len(mapping.internal_names("aggregate")) == 4
    assert len(mapping.internal_names("expert")) == 4
    assert len(mapping.internal_names("conversation_rater")) == 13


def test_q6_other_uses_csv_header_name(mapping: FieldMapping) -> None:
    assert "Q6_policy_guidelines_other" in mapping.csv_names()
    assert "Q6_policy_guidelines_other_type" not in mapping.csv_names()


def test_derogation_rename(mapping: FieldMapping) -> None:
    assert mapping.rename_map()["Q2_harmful_content_derogation_of_boat"] == "q2_derogation_of_the_bot"


def test_section_d_codes_are_not_columns(mapping: FieldMapping) -> None:
    text = MAPPING_PATH.read_text(encoding="utf-8")
    section_d = text.split("## D.", 1)[1].split("\n## ", 1)[0]
    codes = set(re.findall(r"acceptance_[a-z_]+", section_d))
    assert len(codes) == 18
    assert not codes & set(mapping.csv_names())
    assert not codes & set(mapping.internal_names())


def test_aggregation_input_groups(mapping: FieldMapping) -> None:
    rating = mapping.internal_names("rating")
    assert len([n for n in rating if n.startswith("q2_")]) == 9
    assert len([n for n in rating if n.startswith("q3_")]) == 5
    assert len([n for n in rating if n.startswith("q6_")]) == 3


def test_every_name_constant_exists_in_mapping(mapping: FieldMapping) -> None:
    missing = [n for n in names.ALL_NAMES if n not in mapping.internal_names()]
    assert missing == []


def _word(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])")


def test_no_second_copy_of_name_pairs(mapping: FieldMapping) -> None:
    """No source file pairs CSV names with internal names line by line, which would be a copy of the table.

    A pair counts when both names appear as whole words on the same line.
    The fixture's REAL_HEADER_ORDER lists CSV names only, so it is not a copy.
    """
    pairs = [(_word(c.csv_name), _word(c.internal_name)) for c in mapping.columns if c.csv_name != c.internal_name]
    offenders = {}
    for root in ("src", "scripts", "tests"):
        for path in (REPO_ROOT / root).rglob("*.py"):
            lines = path.read_text(encoding="utf-8").splitlines()
            found = sum(1 for csv_name, internal in pairs if any(csv_name.search(l) and internal.search(l) for l in lines))
            if found > 2:
                offenders[str(path.relative_to(REPO_ROOT))] = found
    assert offenders == {}


def test_pair_guard_detects_a_copied_table(tmp_path: Path) -> None:
    copied = "\n".join(f'    "{c.csv_name}": "{c.internal_name}",' for c in read_mapping(MAPPING_PATH).columns[:5])
    pairs = [(_word(c.csv_name), _word(c.internal_name)) for c in read_mapping(MAPPING_PATH).columns if c.csv_name != c.internal_name]
    lines = copied.splitlines()
    assert sum(1 for a, b in pairs if any(a.search(l) and b.search(l) for l in lines)) > 2