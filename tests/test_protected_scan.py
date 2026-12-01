"""Property 36: the protected-name scan (dev-benchmark-tools task 6.2; Req 4.5).

The name is never written whole here: it comes from the helper, which builds it in pieces.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.support.protected_scan import files_under, offending_labels, offending_paths, protected_names

NAME = protected_names()[0]
FILLER = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=40)


def _case_variant(text: str, mask: list[bool]) -> str:
    return "".join(c.upper() if m else c for c, m in zip(text, mask + [False] * len(text)))


@given(before=FILLER, after=FILLER, mask=st.lists(st.booleans(), max_size=20))
def test_any_text_holding_the_name_is_flagged_in_any_case(before: str, after: str, mask: list[bool]) -> None:
    text = before + _case_variant(NAME, mask) + after
    assert offending_labels({"captured": text}) == ["captured"]


@given(text=FILLER)
def test_a_text_without_the_name_passes(text: str) -> None:
    if NAME not in text.lower():
        assert offending_labels({"captured": text}) == []


def test_files_are_flagged_by_path_only(tmp_path: Path) -> None:
    clean = tmp_path / "clean.md"
    clean.write_text("nothing here\n", encoding="utf-8")
    dirty = tmp_path / "sub" / "dirty.json"
    dirty.parent.mkdir()
    dirty.write_text('{"where": "../' + NAME.upper() + '/x"}\n', encoding="utf-8")
    binary = tmp_path / "blob.bin"
    binary.write_bytes(b"\xff\xfe\x00" + NAME.encode("utf-8") + b"\x80")
    found = offending_paths(files_under(tmp_path))
    assert found == [binary, dirty]
    assert all(isinstance(p, Path) for p in found)


def test_missing_paths_and_folders_are_skipped(tmp_path: Path) -> None:
    assert offending_paths([tmp_path, tmp_path / "missing.txt"]) == []
    assert files_under(tmp_path / "absent") == []


def test_the_name_is_built_from_pieces() -> None:
    source = (Path(__file__).resolve().parent / "support" / "protected_scan.py").read_text(encoding="utf-8").lower()
    assert NAME not in source
    assert NAME not in Path(__file__).read_text(encoding="utf-8").lower()


@pytest.mark.parametrize("fragment", [NAME[: len(NAME) // 2], NAME[len(NAME) // 2:]])
def test_half_the_name_is_not_a_match(fragment: str) -> None:
    assert offending_labels({"captured": fragment}) == []
