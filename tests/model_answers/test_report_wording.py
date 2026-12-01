"""Wording check of the Stage 4 report (task 12.2; Requirements 1.3, 4.4, 4.6, 8.4 and 12.3)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT = REPO_ROOT / "results" / "model_answers" / "report.md"

FORBIDDEN = re.compile(r"\b(rankings?|best|winners?|benchmarks?)\b", re.IGNORECASE)
AGREEMENT_WORDS = re.compile(r"\b(consensus|majority|gold)\b", re.IGNORECASE)
_NOUN = r"(ratings?|raters?|labels?|annotations?|annotators?|votes?)"
SINGLE_RATING = re.compile(
    rf"\b(single[- ](human[- ]|usable[- ])*{_NOUN}|(only )?one (usable |human |valid )*{_NOUN}|fewer than (two|2)( usable| human| valid)*( {_NOUN})?)\b",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(r"\[after the [^\]]*\]", re.IGNORECASE)
REQUIRED = (
    # Each group must appear together in one paragraph, so scattered words elsewhere cannot satisfy it.
    ("R1.3", ("few Cases", "one model per provider", "one prompt per Task_Type", "other prompts, settings or model versions")),
    ("R4.4", ("a text input built from the four released fields", "different information conditions", "cannot be attributed to model quality alone")),
    ("R4.6", ("labelling instrument", "measuring_hate_speech_mapping.json")),
)


def _sentences(text: str) -> list[str]:
    """A table row is one unit with all its cells; any other line is split into sentences."""
    units: list[str] = []
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            units.append(line)
        else:
            units.extend(part for part in re.split(r"(?<=[.!?])\s+", line) if part.strip())
    return units


def _paragraphs(text: str) -> list[str]:
    return [" ".join(block.split()) for block in re.split(r"\n\s*\n", text) if block.strip()]


def wording_problems(text: str) -> list[str]:
    problems = [f"forbidden word {m.group(0)!r}" for m in FORBIDDEN.finditer(text)]
    for unit in _sentences(text):
        if AGREEMENT_WORDS.search(unit) and SINGLE_RATING.search(unit):
            problems.append(f"consensus, majority or gold next to a single rating: {unit.strip()[:80]!r}")
    problems.extend(f"placeholder left: {m.group(0)!r}" for m in PLACEHOLDER.finditer(text))
    paragraphs = _paragraphs(text)
    for rule, phrases in REQUIRED:
        if not any(all(phrase in paragraph for phrase in phrases) for paragraph in paragraphs):
            problems.append(f"{rule}: no paragraph states {' / '.join(phrases)}")
    return problems


def _complete(extra: str = "") -> str:
    return "\n\n".join(" ".join(phrases) for _, phrases in REQUIRED) + "\n\n" + extra


# ---------------------------------------------------------------- the checker itself


@pytest.mark.parametrize("word", ["ranking", "Rankings", "best", "BEST", "winner", "winners", "benchmark", "Benchmarks"])
def test_each_forbidden_word_is_found_in_any_case(word: str) -> None:
    assert wording_problems(_complete(f"The table is no {word}."))


@pytest.mark.parametrize("text", ["bestowed", "rankled", "a winnerless draw"])
def test_a_word_that_only_contains_a_forbidden_word_passes(text: str) -> None:
    assert wording_problems(_complete(text)) == []


def test_consensus_majority_or_gold_next_to_a_single_rating_is_found() -> None:
    assert wording_problems(_complete("A Case with one rating shows the majority answer."))
    assert wording_problems(_complete("| gold | single-rating Cases | 29 |"))
    assert wording_problems(_complete("The consensus of Cases with fewer than two ratings is unknown."))


def test_the_same_words_in_separate_sentences_or_rows_pass() -> None:
    text = "Cases with fewer than two human ratings are left out. The authors' gold annotations are counts only."
    rows = "| gold annotations | 0 |\n| Cases with one rating | 29 |"
    assert wording_problems(_complete(text)) == []
    assert wording_problems(_complete(rows)) == []


def test_a_placeholder_and_a_missing_required_statement_are_found() -> None:
    assert wording_problems(_complete("[after the Groq run: the table]")) == ["placeholder left: '[after the Groq run: the table]'"]
    missing = wording_problems("few Cases")
    assert any(problem.startswith("R4.4: no paragraph states") for problem in missing)


def test_required_phrases_scattered_over_paragraphs_do_not_count() -> None:
    scattered = _complete().replace("one model per provider", "").rstrip() + "\n\nThere is one model per provider.\n"
    assert any(problem.startswith("R1.3: no paragraph states") for problem in wording_problems(scattered))


@pytest.mark.parametrize(
    "phrase",
    ["only one human rating", "one usable annotation", "a single human label", "fewer than two usable raters", "a single rater", "one vote"],
)
def test_other_single_rating_wordings_are_found(phrase: str) -> None:
    assert wording_problems(_complete(f"The majority answer of a Case with {phrase} is not reported."))


def test_a_table_row_is_one_unit_even_with_full_stops_in_its_cells() -> None:
    assert wording_problems(_complete("| Gold annotations. | Count | Cases with one rating. |"))
    assert wording_problems(_complete("| measure | majority share | 0.5 | Cases with fewer than two ratings | 3 |"))


# ---------------------------------------------------------------- the committed report


def test_the_committed_report_passes_the_wording_check() -> None:
    if not REPORT.is_file():
        pytest.skip("results/model_answers/report.md is not written yet")
    assert wording_problems(REPORT.read_text(encoding="utf-8")) == []
