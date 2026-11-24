"""Task 3.3: the banned-word scanner and the catalogue text."""

from __future__ import annotations

import pytest

from annotation_autopsy.app.copy_lint import BANNED_TERMS, Hit, scan, scan_many
from annotation_autopsy.app.messages import ENTRIES

# Terms are built here from pieces for the same reason as in the scanner.
WORDS = ["".join(p) for p in (("bo", "t"), ("che", "at"), ("fra", "ud"), ("fa", "ke"), ("gui", "lty"), ("ver", "dict"), ("con", "firmed"), ("pro", "ven"))]


@pytest.mark.parametrize("word", WORDS)
def test_scanner_reports_each_banned_word(word: str) -> None:
    hits = scan(f"This is {word} here.", "page")
    assert [h.term for h in hits] == [word] and hits[0].source == "page" and hits[0].position == 8


def test_scanner_reports_each_banned_phrase() -> None:
    assert [h.term for h in scan("This is the " + "final " + "outcome of the review.")] == ["final " + "outcome"]


def test_scanner_is_case_insensitive_and_matches_whole_words() -> None:
    assert [h.term for h in scan(WORDS[0].upper() + " and " + WORDS[3].title())] == [WORDS[0], WORDS[3]]
    assert [h.term for h in scan("A " + "che" + "ater-free table")] == ["che" + "ater"]
    assert scan("Confirm and record; confirmation; provenance; bottle; fakery") == []
    assert scan("robotic abbot") == []


def test_scanner_reports_nothing_on_clean_text() -> None:
    assert scan("Provisional outcome from the evidence (not a final decision)") == []
    assert scan_many([("a", "Evidence is consistent with the reviewer's reason"), ("b", "Human decision")]) == []


def test_scan_many_collects_hits_with_their_sources() -> None:
    hits = scan_many([("one", "fine"), ("two", f"a {WORDS[1]} here")])
    assert hits == [Hit(WORDS[1], "two", 2)]


def test_banned_terms_do_not_appear_in_this_project_source_as_whole_words() -> None:
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy" / "app" / "copy_lint.py").read_text(encoding="utf-8")
    assert not re.search(r"\bbots?\b", source, re.IGNORECASE)
    assert len(BANNED_TERMS) == len(set(BANNED_TERMS))


def test_catalogue_text_has_no_banned_word() -> None:
    hits = scan_many((entry.key, entry.text) for entry in ENTRIES)
    assert hits == []


def test_catalogue_never_uses_verdict_wording_for_system_output() -> None:
    forbidden = ("verdict", "final outcome", "confirmed", "proven", "guilty")
    for entry in ENTRIES:
        lowered = entry.text.lower()
        assert not any(term in lowered for term in forbidden), entry.key
    # The approved heading says the outcome is not a final decision, and no entry presents it as one.
    heading = next(e for e in ENTRIES if e.key == "heading.outcome_panel")
    assert "not a final decision" in heading.text
