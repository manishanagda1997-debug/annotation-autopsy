"""Checksum-file lines: exactly two shapes are accepted (R3.52, Property 42). No network."""
from __future__ import annotations

import pytest
from hypothesis import given, strategies as st

from annotation_autopsy.ingest.study.pinning import PinError, parse_checksum_file

H1 = "a" * 64
H2 = "0123456789abcdef" * 4


def test_text_mode_line_is_accepted() -> None:
    assert parse_checksum_file(f"{H1}  data/a.csv\n") == {"data/a.csv": H1}


def test_binary_mode_line_is_accepted() -> None:
    assert parse_checksum_file(f"{H1} *data/a.csv\n") == {"data/a.csv": H1}


def test_both_shapes_in_one_file_and_empty_lines_and_crlf() -> None:
    text = f"{H1}  a.csv\r\n\r\n{H2} *b.csv\r\n"
    assert parse_checksum_file(text) == {"a.csv": H1, "b.csv": H2}


def test_the_last_line_needs_no_newline() -> None:
    assert parse_checksum_file(f"{H1}  a.csv") == {"a.csv": H1}


def test_a_path_with_inner_spaces_is_kept() -> None:
    """sha256sum allows spaces in a file name, so text after the separator is one path, not extra fields."""
    assert parse_checksum_file(f"{H1}  my file.csv") == {"my file.csv": H1}


BAD_LINES = {
    "short hash": "a" * 63 + "  a.csv",
    "long hash": "a" * 65 + "  a.csv",
    "one space": H1 + " a.csv",
    "three spaces": H1 + "   a.csv",
    "tab": H1 + "\ta.csv",
    "missing path": H1 + "  ",
    "no separator": H1,
    "hash and star only": H1 + " *",
    "uppercase hash": "A" * 64 + "  a.csv",
    "mixed-case hash": "aA" * 32 + " *a.csv",
    "non-hex character": "g" * 64 + "  a.csv",
    "leading space": " " + H1 + "  a.csv",
    "path first": "a.csv  " + H1,
    "blank but not empty": "   ",
}


@pytest.mark.parametrize("name", sorted(BAD_LINES))
def test_every_other_shape_is_refused_naming_the_line_number(name: str) -> None:
    text = f"{H1}  ok.csv\n{BAD_LINES[name]}\n"
    with pytest.raises(PinError, match="line 2"):
        parse_checksum_file(text)


def test_an_uppercase_hash_gets_a_lowercase_hint() -> None:
    with pytest.raises(PinError, match="lowercase"):
        parse_checksum_file("A" * 64 + "  a.csv")


def test_a_repeated_path_is_refused_naming_both_lines() -> None:
    with pytest.raises(PinError, match=r"line 2.*line 1"):
        parse_checksum_file(f"{H1}  a.csv\n{H2} *a.csv\n")


# ---------------------------------------------------------------- Property 42

hex64 = st.text(alphabet="0123456789abcdef", min_size=64, max_size=64)
paths = st.lists(
    st.text(alphabet=st.characters(blacklist_categories=("Cs", "Cc", "Zs", "Zl", "Zp")), min_size=1, max_size=8),
    min_size=1,
    max_size=5,
    unique=True,
)


@given(paths=paths, digests=st.lists(hex64, min_size=5, max_size=5), stars=st.lists(st.booleans(), min_size=5, max_size=5))
def test_property_42_both_shapes_give_the_mapping(paths: list[str], digests: list[str], stars: list[bool]) -> None:
    """**Validates: Requirements 3.52**"""
    expected = dict(zip(paths, digests))
    lines = [f"{expected[p]} {'*' if stars[i] else ' '}{p}" for i, p in enumerate(paths)]
    assert parse_checksum_file("\n".join(lines) + "\n") == expected


BAD_BUILDERS = [
    lambda d, p: d[:-1] + "  " + p,
    lambda d, p: d + "a  " + p,
    lambda d, p: d + " " + p,
    lambda d, p: d + "\t" + p,
    lambda d, p: d + "  ",
    lambda d, p: d.upper().replace("0", "A") + "  " + p + "A",
    lambda d, p: "G" + d[1:] + "  " + p,
]


@given(
    digest=hex64.map(lambda d: "a" + d[1:]),  # at least one letter, so the uppercase variant differs
    path=st.text(alphabet="abcdef/._", min_size=1, max_size=6),
    which=st.integers(min_value=0, max_value=len(BAD_BUILDERS) - 1),
    before=st.integers(min_value=0, max_value=3),
)
def test_property_42_any_other_shape_is_refused_with_its_line_number(digest: str, path: str, which: int, before: int) -> None:
    """**Validates: Requirements 3.52**"""
    good = [f"{digest}  ok{i}.csv" for i in range(before)]
    text = "\n".join([*good, BAD_BUILDERS[which](digest, path)]) + "\n"
    with pytest.raises(PinError, match=f"line {before + 1}"):
        parse_checksum_file(text)
