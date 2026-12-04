"""Task 9.3: wording, tone and required sentences on every rendered page."""

from __future__ import annotations

import re
import string

import pytest

from annotation_autopsy.app.copy_lint import scan
from annotation_autopsy.app.display import format_duration, format_time
from annotation_autopsy.app.messages import ACTION_LABELS, CATALOGUE, ENTRIES
from annotation_autopsy.app.results.messages import ENTRIES as RESULTS_ENTRIES
from tests.support.journey_tools import section, text_nodes, visible_text
from tests.support.page_corpus import Page, build_corpus

QC_MISSING = "Annotation information imported. QC decision evidence unavailable."
TIMING = "Timing evidence unavailable: this dataset does not contain comparable duration information."
PUNCTUATION_ONLY = re.compile(r"[\s\d.,:;()/|\-]*")


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> list[Page]:
    return build_corpus(tmp_path_factory.mktemp("corpus"))


def template_pattern(text: str) -> re.Pattern[str]:
    parts: list[str] = []
    for literal, name, _, _ in string.Formatter().parse(text):
        parts.append(re.escape(literal))
        if name:
            parts.append(".+?")
    return re.compile("".join(parts), re.S)


# A template that is only a placeholder ("{reason}", "{rule}") would match any text, so it is left out:
# its rendered text must then be found in the page's own data (the validator's message for that input).
# The navigation of the results sections also appears on these pages; only its approved wording can be rendered.
CATALOGUE_PATTERNS = [template_pattern(e.text) for e in (*ENTRIES, *(r for r in RESULTS_ENTRIES if r.status == "approved")) if "".join(lit for lit, _, _, _ in string.Formatter().parse(e.text)).strip()]


def from_catalogue(node: str) -> bool:
    """Catalogue wording, allowing punctuation that the template puts around it, as in "(Context only)"."""
    core = node.strip(" :;,()|")
    return any(p.fullmatch(node) or p.fullmatch(core) for p in CATALOGUE_PATTERNS)


def from_data(node: str, data: set[str]) -> bool:
    if node in data:
        return True
    if any(node.strip("()") in (format_time(v), format_duration(v)) for v in data):  # a stored time or duration shown in readable form
        return True
    remainder = node
    for value in sorted(data, key=len, reverse=True):
        if len(value) > 1 or value.isdigit():
            remainder = remainder.replace(value, " ")
    return PUNCTUATION_ONLY.fullmatch(remainder) is not None


def test_the_corpus_covers_every_kind_of_page(corpus: list[Page]) -> None:
    kinds = {page.name.split(":")[0] for page in corpus}
    assert kinds == {"import", "select", "dossier", "decision-form", "decision-confirm", "error"}
    assert sum(page.name.startswith("dossier:") for page in corpus) == 25
    assert sum(page.name.startswith("error:I") for page in corpus) == 24


def test_every_rendered_fixed_string_comes_from_the_catalogue(corpus: list[Page]) -> None:
    """Each visible text node is catalogue wording, a value of the page's own data, or punctuation only."""
    strays: dict[str, list[str]] = {}
    for page in corpus:
        for node in text_nodes(page.html):
            if PUNCTUATION_ONLY.fullmatch(node) or from_catalogue(node) or from_data(node, page.data):
                continue
            strays.setdefault(page.name, []).append(node)
    assert strays == {}


def test_banned_word_scan_passes_on_every_rendered_page(corpus: list[Page]) -> None:
    hits = {page.name: [h.term for h in scan(visible_text(page.html))] for page in corpus}
    assert {name: terms for name, terms in hits.items() if terms} == {}


def test_qc_sidecar_sentence_appears_on_the_import_screen_and_in_the_reviewer_record_panel(corpus: list[Page]) -> None:
    pages = {page.name: page.html for page in corpus}
    assert QC_MISSING in pages["import:no-sidecar"] and QC_MISSING not in pages["import:demo"]
    record = pages["dossier:S09"].split('<section id="reviewer-record"', 1)[1].split("</section>", 1)[0]
    assert QC_MISSING in record


def without_timing_card_and_its_missing_items(page: str) -> str:
    card = section(page, '<section id="card-timing"')
    return re.sub(r'<li><a href="#card-timing">.*?</li>', "", page.replace(card, ""), flags=re.S)


def test_the_stray_check_catches_text_that_is_neither_catalogue_nor_data(corpus: list[Page]) -> None:
    page = next(p for p in corpus if p.name == "dossier:S01")
    planted = page.html.replace("<h1>", "<p>Hard-coded template wording</p><h1>", 1)
    assert [n for n in text_nodes(planted) if not (PUNCTUATION_ONLY.fullmatch(n) or from_catalogue(n) or from_data(n, page.data))] == ["Hard-coded template wording"]
    assert not from_catalogue("any free text at all")


def test_the_timing_card_cut_removes_the_card(corpus: list[Page]) -> None:
    page = next(p for p in corpus if p.name == "dossier:S11").html
    cut = without_timing_card_and_its_missing_items(page)
    assert '<section id="card-timing"' not in cut and '<section id="card-guideline"' in cut


def test_timing_sentence_appears_in_the_timing_card_only(corpus: list[Page]) -> None:
    """Outside the timing card the sentence appears only as a missing-information item that links to the card."""
    shown = [page for page in corpus if TIMING in page.html]
    assert {page.name for page in shown} == {"dossier:S09", "dossier:S11"}
    for page in shown:
        assert TIMING in page.html.split('<section id="card-timing"', 1)[1]
        assert TIMING not in without_timing_card_and_its_missing_items(page.html), page.name


def test_no_page_calls_system_output_a_verdict_final_confirmed_or_proven(corpus: list[Page]) -> None:
    for page in corpus:
        text = visible_text(page.html).lower()
        for phrase in ("verdict", "final outcome", "confirmed", "proven", "guilty"):
            assert phrase not in text, (page.name, phrase)
        assert "final decision" not in text.replace("(not a final decision)", ""), page.name


def test_no_page_says_or_implies_misconduct_or_calls_anyone_a_bot(corpus: list[Page]) -> None:
    words = ("mis" + "conduct", "che" + "at", "fra" + "ud", "dis" + "honest", "bo" + "t", "bo" + "ts", "cul" + "prit", "fa" + "ke")
    for page in corpus:
        tokens = set(re.findall(r"[a-z]+", visible_text(page.html).lower()))
        assert not tokens & set(words), page.name


def test_no_page_shows_ai_use_or_ai_reference_similarity(corpus: list[Page]) -> None:
    for page in corpus:
        text = visible_text(page.html).lower()
        for phrase in ("ai use", "ai-use", "ai reference", "similarity", "generated by ai", "language model", "chatgpt", "gemini", "claude"):
            assert phrase not in text, (page.name, phrase)


def test_recommended_action_text_never_states_a_decision(corpus: list[Page]) -> None:
    for page in corpus:
        if not page.name.startswith("dossier:"):
            continue
        outcome = page.html.split('<section id="outcome"', 1)[1].split("</section>", 1)[0]
        step = re.search(r'<p class="next-step">([^<]+)</p>', outcome).group(1).replace("&#39;", "'")
        assert step in ACTION_LABELS.values(), page.name
        assert not re.search(r"\b(uphold|overturn|reject|accept|approve|decided)\b", step.lower()), step
        assert "Suggested next step (a person decides)" in outcome
        human = page.html.split('<section id="human-decision"', 1)[1].split("</section>", 1)[0]
        assert f'<p class="next-step">' not in human
    assert CATALOGUE.render("heading.next_step") == "Suggested next step (a person decides)"
