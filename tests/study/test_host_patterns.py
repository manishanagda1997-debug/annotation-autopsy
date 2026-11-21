"""Tests of the host-pattern grammar and the label-boundary matcher in ``urltext.py``.

**Validates: Requirements 4.17, 4.16, 3.43** (Property 34, validation and matching).

Pure functions only; no network. ``*.co.uk`` is accepted on purpose: the grammar consults no
public-suffix list (documented limitation S18).
"""

from __future__ import annotations

from hypothesis import given, strategies as st
import pytest

from annotation_autopsy.ingest.study.urltext import host_matches, validate_host_pattern

LONG_LABEL = "a" * 64

ACCEPTED = [
    ("example.org", "example.org"),
    ("Example.ORG", "example.org"),
    ("*.hf.co", "*.hf.co"),
    ("*.HF.Co", "*.hf.co"),
    ("*.co.uk", "*.co.uk"),
    ("a-b.example.com", "a-b.example.com"),
    ("xn--bcher-kva.example", "xn--bcher-kva.example"),
    ("1.example.org", "1.example.org"),
    ("a" * 63 + ".org", "a" * 63 + ".org"),
]

REJECTED = [
    "",
    "*",
    "*.",
    "*.com",
    "*.COM",
    "a.*.co",
    "*.*.co",
    "*a.co",
    "hf.*",
    "**.hf.co",
    "com",
    "localhost",
    "https://hf.co",
    "//hf.co",
    "hf.co:443",
    "hf.co/path",
    "user@hf.co",
    "hf.co?x=1",
    "hf.co#frag",
    "hf.co.",
    "*.hf.co.",
    "a..co",
    ".hf.co",
    "*..hf.co",
    "127.0.0.1",
    "*.0.0.1",
    "0x7f.0.0.1",
    "2130706433",
    "[::1]",
    "-a.co",
    "a-.co",
    "a_b.co",
    "a b.co",
    " hf.co",
    "hf.co ",
    LONG_LABEL + ".org",
    "ex\u00e4mple.org",
]


@pytest.mark.parametrize(("pattern", "expected"), ACCEPTED)
def test_accepted_patterns_return_the_lower_case_form(pattern: str, expected: str) -> None:
    assert validate_host_pattern(pattern) == expected


@pytest.mark.parametrize("pattern", REJECTED)
def test_rejected_patterns_raise_naming_the_pattern(pattern: str) -> None:
    with pytest.raises(ValueError) as info:
        validate_host_pattern(pattern)
    assert ascii(pattern) in str(info.value)


@pytest.mark.parametrize(
    ("host", "pattern", "expected"),
    [
        ("a.hf.co", "*.hf.co", True),
        ("a.b.hf.co", "*.hf.co", True),
        ("A.HF.CO", "*.hf.co", True),
        ("a.hf.co", "*.HF.CO", True),
        ("hf.co", "*.hf.co", False),
        ("evilhf.co", "*.hf.co", False),
        ("a.evilhf.co", "*.hf.co", False),
        ("hf.co.evil.com", "*.hf.co", False),
        ("hf.co", "hf.co", True),
        ("HF.co", "hf.CO", True),
        ("a.hf.co", "hf.co", False),
        ("evilhf.co", "hf.co", False),
    ],
)
def test_matching_examples(host: str, pattern: str, expected: bool) -> None:
    assert host_matches(host, pattern) is expected


# ------------------------------------------------------------------ property 34


_inner = st.from_regex(r"[a-z0-9]([a-z0-9-]{0,10}[a-z0-9])?", fullmatch=True)
_last = st.from_regex(r"[a-z]([a-z0-9-]{0,8}[a-z0-9])?", fullmatch=True)


def _swap(text: str, flips: list[bool]) -> str:
    return "".join(c.upper() if flip else c for c, flip in zip(text, flips + [False] * len(text)))


@st.composite
def _names(draw: st.DrawFn, min_labels: int, max_labels: int) -> str:
    inner = draw(st.lists(_inner, min_size=min_labels - 1, max_size=max_labels - 1))
    return ".".join([*inner, draw(_last)])


@st.composite
def _cases(draw: st.DrawFn) -> tuple[str, str, str]:
    """Return (pattern text in mixed case, host text in mixed case, lower-case suffix or name)."""
    wildcard = draw(st.booleans())
    name = draw(_names(2, 4))
    pattern = f"*.{name}" if wildcard else name
    kind = draw(st.sampled_from(["independent", "under", "bare", "lookalike", "equal"]))
    if kind == "independent":
        host = draw(_names(1, 5))
    elif kind == "under":
        host = f"{draw(_names(1, 3))}.{name}"
    elif kind == "bare" or kind == "equal":
        host = name
    else:
        host = f"{draw(_inner)}{name}"
    flips = st.lists(st.booleans(), max_size=40)
    return _swap(pattern, draw(flips)), _swap(host, draw(flips)), name


@given(case=_cases())
def test_property_matching_is_on_label_boundaries_and_case_blind(case: tuple[str, str, str]) -> None:
    pattern, host, name = case
    accepted = validate_host_pattern(pattern)
    assert accepted == pattern.lower()
    if accepted.startswith("*."):
        expected = host.lower().endswith("." + name)
    else:
        expected = host.lower() == name
    assert host_matches(host, accepted) is expected
    assert host_matches(host.swapcase(), accepted.swapcase()) is expected
    if accepted.startswith("*."):
        assert host_matches(name, accepted) is False


@given(name=_names(2, 4), position=st.sampled_from(["dot", "port", "path", "user", "scheme", "star_front", "star_inside"]))
def test_property_a_spoiled_valid_pattern_is_refused(name: str, position: str) -> None:
    spoiled = {
        "dot": name + ".",
        "port": name + ":443",
        "path": name + "/x",
        "user": "u@" + name,
        "scheme": "https://" + name,
        "star_front": "*" + name,
        "star_inside": name.replace(".", ".*.", 1),
    }[position]
    with pytest.raises(ValueError):
        validate_host_pattern(spoiled)


@given(suffix=_last)
def test_property_a_wildcard_over_one_label_is_refused(suffix: str) -> None:
    with pytest.raises(ValueError):
        validate_host_pattern(f"*.{suffix}")
