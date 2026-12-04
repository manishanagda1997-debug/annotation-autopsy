"""Structure checks for the live recorder manual checklist.

Validates: Requirements 15.14, 15.24, 16.1, 16.9, 16.10.
The tests read the committed Markdown files only. They check structure, not Chrome behaviour.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECKLIST = ROOT / "docs" / "live_recorder_manual_checklist.md"
LIMITS = ROOT / "docs" / "live_recorder_testing_limits.md"
ITEMS_HEADING = "## The 25 items"
ITEM_RE = re.compile(r"^### Item (\d+): (.+)$", re.MULTILINE)
EXPECTED_RE = re.compile(r"^Expected(?:, [^:\n]+)?: \S", re.MULTILINE)


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _items() -> dict[int, str]:
    """Map each item number to its body text (up to the next item heading)."""
    text = _text(CHECKLIST)
    start = text.index(ITEMS_HEADING)
    section = text[start:]
    matches = list(ITEM_RE.finditer(section))
    items: dict[int, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(section)
        items[int(match.group(1))] = section[match.end() : end]
    return items


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_files_exist_and_use_lf() -> None:
    for path in (CHECKLIST, LIMITS):
        assert path.is_file()
        assert b"\r" not in path.read_bytes()


def test_exactly_25_numbered_items_in_order() -> None:
    text = _text(CHECKLIST)
    numbers = [int(m.group(1)) for m in ITEM_RE.finditer(text)]
    assert numbers == list(range(1, 26))
    assert "## The 25 items" in text
    assert len(re.findall(r"^### Item \d+\b", text, re.MULTILINE)) == 25


def test_no_item_heading_beyond_25_in_any_form() -> None:
    text = _text(CHECKLIST)
    assert not re.search(r"^#+ Item (?:2[6-9]|[3-9]\d|\d{3,})\b", text, re.MULTILINE)


@pytest.mark.parametrize("number", range(1, 26))
def test_every_item_has_steps_expected_result_and_coverage(number: int) -> None:
    body = _items()[number]
    assert number in _items()
    if number == 25:
        # Item 25 is a list of five parts, each with its own expected result.
        assert len(re.findall(r"Expected: \S", body)) == 5
    else:
        assert "Steps: " in body
        assert EXPECTED_RE.search(body), f"item {number} has no expected result"
    assert "Covers: " in body


def test_item_24_names_open_session_refusal_and_direct_request() -> None:
    body = _flat(_items()[24])
    assert "open session" in body.lower()
    assert "This session is still open. Stop the session first, then delete it." in body
    assert "directly" in body
    assert "/delete" in body
    assert "Nothing is deleted" in body


def test_item_25_names_all_five_parts_and_the_limit_document() -> None:
    body = _items()[25]
    for letter in "abcde":
        assert re.search(rf"^- \({letter}\) ", body, re.MULTILINE), f"part ({letter}) missing"
    assert len(re.findall(r"^- \([a-z]\) ", body, re.MULTILINE)) == 5
    assert "docs/live_recorder_testing_limits.md" in body


def test_limit_statement_document_states_real_javascript_is_not_checked() -> None:
    flat = _flat(_text(LIMITS))
    assert "pytest does not check the real JavaScript" in flat
    assert "only the Python model" in flat
    assert "Node is not installed" in flat
    assert "Item 25 of the manual checklist" in flat
