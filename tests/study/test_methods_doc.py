"""The study methods document and its NOTICE credit (pattern-analysis task 5.14; study tasks 24.10 and 24.11).

Checks the committed ``docs/study_methods.md``: every method has its own section, every method section ends its
claims with a ``Source:`` line, every credited work has a row in the source-checks table, the credited works in the
document, the table and the NOTICE credit are the same set, the works that are not credited are absent from NOTICE,
and the statements that limit what the sources and the reason similarity measure establish are present.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DOC = REPO_ROOT / "docs" / "study_methods.md"
NOTICE = REPO_ROOT / "NOTICE"
CREDIT_HEADING = "Research methods credited in docs/study_methods.md"

METHOD_SECTIONS = (
    "Sampling by SHA-256 ordering",
    "Volume groups",
    "Split balancing",
    "Timing registry",
    "Missing-code handling",
    "Simulated worker patterns",
    "Reason similarity",
)
CHECKS_SECTION = "Source checks"

# Each credited work: (first author surname as written, year).
CREDITED = (
    ("Wise", "2005"),
    ("Wise", "2012"),
    ("van der Linden", "2006"),
    ("Barabási", "2005"),
    ("Raykar", "2012"),
    ("Dawid", "1979"),
    ("Vuurens", "2011"),
    ("Vuurens", "2012"),
    ("Gadiraju", "2015"),
    ("Rzeszotarski", "2011"),
    ("Broder", "1997"),
)
NOT_CREDITED = (("Kittur, Chi & Suh", "2008", "Kittur, A., Chi"), ("Schnipke & Scrams", "1997", "Schnipke"))

LIMIT_STATEMENTS = (
    "It does not validate the project's specific detector definitions, numerical parameters or application to annotation reviews.",
    "No cited source establishes that these patterns identify automation, prove a worker's behaviour or establish wrongdoing.",
    "it is not a measure of honesty, independence or automation",
    "The reference supports the resemblance measure only and does not validate any interpretation of the results.",
    "with a maximum of 10 seconds",
)


def sections(text: str) -> dict[str, str]:
    """Second-level sections by heading, each with its body."""
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def table_rows(body: str) -> list[str]:
    """First cells of the source-checks table, header and rule excluded."""
    rows = [line for line in body.splitlines() if line.startswith("|")]
    return [row.split("|")[1].strip() for row in rows[2:]]


def notice_credit(text: str) -> str:
    """The NOTICE credit block: from its heading to the next dataset heading, or to the end of the file.

    Dataset entries are appended after the credit block, so the block ends where the next
    ``Dataset:`` heading begins.
    """
    start = text.index(CREDIT_HEADING)
    following = re.search(r"\n-{72}\nDataset: ", text[start:])
    return text[start:] if following is None else text[start : start + following.start()]


def notice_entries(credit: str) -> list[str]:
    """Each ``  - `` entry of the credit, joined across its continuation lines."""
    entries: list[str] = []
    for line in credit.splitlines():
        if line.startswith("  - "):
            entries.append(line[4:])
        elif line.startswith("    ") and entries:
            entries[-1] += " " + line.strip()
    return entries


@pytest.fixture(scope="module")
def doc() -> str:
    return DOC.read_text(encoding="utf-8")


def test_the_document_has_its_title_and_every_section(doc: str) -> None:
    assert doc.startswith("# Study methods\n")
    assert list(sections(doc)) == [*METHOD_SECTIONS, CHECKS_SECTION]


@pytest.mark.parametrize("name", METHOD_SECTIONS)
def test_every_method_section_has_a_source_line(doc: str, name: str) -> None:
    lines = [line for line in sections(doc)[name].splitlines() if line.strip()]
    assert lines[-1].startswith("Source: "), f"{name}: the last line is not a Source: line"


@pytest.mark.parametrize(("author", "year"), CREDITED)
def test_every_credited_work_is_in_the_text_the_table_and_notice(doc: str, author: str, year: str) -> None:
    body = sections(doc)
    credited_text = body["Simulated worker patterns"] + body["Reason similarity"]
    assert re.search(rf"{re.escape(author)}[^()]*\({year}\)", credited_text), f"{author} ({year}) is not credited in the text"
    assert any(row.startswith(author) and row.endswith(f"({year})") for row in table_rows(body[CHECKS_SECTION]))
    entries = notice_entries(notice_credit(NOTICE.read_text(encoding="utf-8")))
    assert any(entry.startswith(author) and f"({year})" in entry for entry in entries)


def test_the_table_and_notice_hold_exactly_the_credited_works(doc: str) -> None:
    assert len(table_rows(sections(doc)[CHECKS_SECTION])) == len(CREDITED)
    assert len(notice_entries(notice_credit(NOTICE.read_text(encoding="utf-8")))) == len(CREDITED)


@pytest.mark.parametrize(("name", "year", "notice_start"), NOT_CREDITED)
def test_a_work_that_could_not_be_read_is_named_as_not_credited_and_absent_from_notice(doc: str, name: str, year: str, notice_start: str) -> None:
    checks = sections(doc)[CHECKS_SECTION]
    assert f"{name} ({year})" in checks and "not credited" in checks
    assert not any(row.startswith(name.split(",")[0].split(" ")[0]) for row in table_rows(checks))
    assert notice_start not in notice_credit(NOTICE.read_text(encoding="utf-8"))


def test_every_table_row_says_what_was_read(doc: str) -> None:
    rows = [line for line in sections(doc)[CHECKS_SECTION].splitlines() if line.startswith("|")][2:]
    for row in rows:
        read = row.split("|")[2].strip()
        assert read.startswith(("Full text", "Paper text", "Abstract")), row


@pytest.mark.parametrize("statement", LIMIT_STATEMENTS)
def test_the_limiting_statements_are_present(doc: str, statement: str) -> None:
    assert statement in " ".join(doc.split())


def test_the_notice_credit_is_appended_once_at_the_end_and_keeps_the_design_distinction() -> None:
    text = NOTICE.read_text(encoding="utf-8")
    assert text.count(CREDIT_HEADING) == 1 and text.endswith("\n")
    credit = " ".join(notice_credit(text).split())
    assert "Other patterns, simulation parameters and study methods are the project's own design" in credit
    assert "No text, code or data from these works is included in this project." in credit


def test_the_document_uses_no_first_person(doc: str) -> None:
    assert not re.search(r"\b(we|our|us|I)\b", doc)
