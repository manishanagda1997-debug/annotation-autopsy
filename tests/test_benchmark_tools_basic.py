"""Unit and property tests for tools/canonical.py, tools/layout.py and tools/paths.py (task 5.1; Property 10)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.tools import canonical, layout, paths

# ---------------------------------------------------------------- canonical


@given(st.dictionaries(st.text(max_size=8), st.one_of(st.integers(), st.text(max_size=8), st.lists(st.integers(), max_size=3)), max_size=6))
def test_canonical_bytes_are_deterministic_and_round_trip(value: dict) -> None:
    first = canonical.canonical_json_bytes(value)
    shuffled = dict(reversed(list(value.items())))
    assert canonical.canonical_json_bytes(shuffled) == first
    assert first.endswith(b"\n") and not first.endswith(b"\n\n")
    assert json.loads(first.decode("utf-8")) == value


def test_canonical_bytes_keep_non_ascii_and_use_two_spaces() -> None:
    assert canonical.canonical_json_bytes({"b": "é", "a": [1]}) == '{\n  "a": [\n    1\n  ],\n  "b": "é"\n}\n'.encode("utf-8")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), {"a": [float("-inf")]}])
def test_canonical_bytes_refuse_values_that_are_not_json(value: object) -> None:
    with pytest.raises(ValueError):
        canonical.canonical_json_bytes(value)


def test_sha256_file_matches_bytes(tmp_path: Path) -> None:
    path = tmp_path / "x.bin"
    path.write_bytes(b"\x00abc\r\n" * 1000)
    assert canonical.sha256_file(path) == canonical.sha256_bytes(path.read_bytes())


TEXT_LINES = st.lists(st.text(alphabet=st.characters(blacklist_characters="\r\n", blacklist_categories=("Cs",)), max_size=20),
                      min_size=1, max_size=6)


@given(lines=TEXT_LINES)
def test_lf_hash_ignores_line_endings_only(lines: list[str]) -> None:
    lf = "\n".join(lines).encode("utf-8")
    crlf = "\r\n".join(lines).encode("utf-8")
    assert canonical.sha256_bytes(canonical.lf_normalised(lf)) == canonical.sha256_bytes(canonical.lf_normalised(crlf))
    changed = lf + b"x"
    assert canonical.sha256_bytes(canonical.lf_normalised(changed)) != canonical.sha256_bytes(canonical.lf_normalised(lf))


def test_lf_hash_of_files(tmp_path: Path) -> None:
    (tmp_path / "lf.txt").write_bytes(b"a\nb\n")
    (tmp_path / "crlf.txt").write_bytes(b"a\r\nb\r\n")
    (tmp_path / "other.txt").write_bytes(b"a\nc\n")
    assert canonical.sha256_file_lf(tmp_path / "lf.txt") == canonical.sha256_file_lf(tmp_path / "crlf.txt")
    assert canonical.sha256_file_lf(tmp_path / "lf.txt") != canonical.sha256_file_lf(tmp_path / "other.txt")


def test_a_lone_carriage_return_still_counts() -> None:
    assert canonical.lf_normalised(b"a\rb\r\nc") == b"a\rb\nc"


# ---------------------------------------------------------------- layout


def test_fixed_and_round_names() -> None:
    assert layout.LayoutName.fixed("case_input.json") == "case_input.json"
    assert layout.LayoutName.for_round("answer_sheet", 2) == "answer_sheet.r2.csv"
    assert layout.LayoutName.for_round("adjudication_entries", 12) == "adjudication_entries.r12.jsonl"


@pytest.mark.parametrize("value", ["../case_input.json", "case_input.json/", "sub/case_input.json", "C:case_input.json",
                                   "answer_sheet.r0.csv", "answer_sheet.r2.json", "answer_sheet.r01.csv", "notes.txt", "", ".."])
def test_names_outside_the_closed_set_are_refused(value: str) -> None:
    with pytest.raises(ValueError):
        layout.LayoutName(value)


@pytest.mark.parametrize("args", [("case_input", 1), ("answer_sheet", 0), ("answer_sheet", True), ("answer_sheet", 10000)])
def test_round_names_need_a_known_base_and_a_round_from_1(args: tuple) -> None:
    with pytest.raises(ValueError):
        layout.LayoutName.for_round(*args)


def test_no_layout_name_holds_a_separator() -> None:
    names = list(layout.FIXED_NAMES) + [layout.LayoutName.for_round(b, 7) for b in layout.ROUND_NAMES]
    assert all("/" not in n and "\\" not in n and ".." not in n for n in names)


# ---------------------------------------------------------------- paths


def test_repo_root_holds_this_package() -> None:
    root = paths.repo_root()
    assert (root / "src" / "annotation_autopsy" / "benchmark" / "tools" / "paths.py").is_file()


def test_inside_and_outside(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "a" / "b").mkdir(parents=True)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    assert paths.is_under_repository(root, root)
    assert paths.is_under_repository(root / "a" / "b", root)
    assert paths.is_under_repository(root / "a" / ".." / "a" / "new", root)
    assert not paths.is_under_repository(outside, root)
    assert not paths.is_under_repository(tmp_path / "repo-sibling", root)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlink support")
def test_a_link_into_the_repository_counts_as_inside(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "inner").mkdir(parents=True)
    link = tmp_path / "link"
    try:
        link.symlink_to(root / "inner", target_is_directory=True)
    except OSError:
        pytest.skip("symlink not permitted on this machine")
    assert paths.is_under_repository(link, root)


def test_an_unresolvable_path_counts_as_inside(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def broken(self: Path, strict: bool = False) -> Path:
        raise OSError("no")

    monkeypatch.setattr(Path, "resolve", broken)
    assert paths.is_under_repository(tmp_path / "x", tmp_path)
