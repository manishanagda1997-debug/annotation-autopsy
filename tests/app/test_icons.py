"""Task 8.2: shapes and icons."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from annotation_autopsy.app.viewmodel import AVAILABILITY_STYLE, OUTCOME_STYLE
from tests.app.test_web_dossier import case_of
from tests.support.expected_matrix import MATRIX
from tests.support.web_tools import html, imported, make_app

SAMPLES_BY_OUTCOME = {"supported": "S01", "contradicted": "S02", "conflicting_or_ambiguous": "S04", "insufficient_evidence": "S09"}


@pytest.fixture(scope="module")
def pages(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    client = make_app(tmp_path_factory.mktemp("decisions")).test_client()
    imported(client)
    return {sample_id: html(client.get(f"/dossier/{case_of(sample_id)}")) for sample_id in sorted(MATRIX)}


def svgs(page: str) -> list[str]:
    return re.findall(r"<svg\b[^>]*>.*?</svg>", page, re.S)


def test_each_outcome_has_a_distinct_shape_and_a_text_label(pages: dict[str, str]) -> None:
    drawings = {}
    for outcome, sample_id in SAMPLES_BY_OUTCOME.items():
        panel = pages[sample_id].split('<p class="outcome-name"', 1)[1].split("</p>", 1)[0]
        shape = OUTCOME_STYLE[outcome][1]
        assert f'class="icon icon-{shape}"' in panel and re.search(r"<span>[^<]+</span>", panel), outcome
        drawings[outcome] = re.sub(r"\s+", " ", svgs(panel)[0].split(">", 1)[1])
    assert len(set(drawings.values())) == 4


def test_each_availability_state_has_icon_label_and_outline_style(pages: dict[str, str]) -> None:
    page = pages["S11"]  # available guideline and peer cards, unavailable timing card
    for state in ("available", "unavailable"):
        css_class, shape = AVAILABILITY_STYLE[state]
        card = page.split(f'class="card {css_class}"', 1)[1].split("</header>", 1)[0]
        assert f'class="icon icon-{shape}"' in card and ("Available" if state == "available" else "Unavailable") in card
    partial = pages["S10"].split('class="card availability-partial"', 1)[1].split("</header>", 1)[0]
    assert 'class="icon icon-half-square"' in partial and "Partly available" in partial


def test_decorative_icons_are_hidden_from_assistive_technology(pages: dict[str, str]) -> None:
    for page in pages.values():
        for svg in svgs(page):
            assert 'aria-hidden="true"' in svg and 'focusable="false"' in svg


def test_icon_only_elements_have_accessible_names(pages: dict[str, str]) -> None:
    """Every icon sits beside text in the same element; no element holds only an icon."""
    for page in pages.values():
        for match in re.finditer(r"<(p|h2|a|button)\b[^>]*>(.*?)</\1>", page, re.S):
            inner = match.group(2)
            if "<svg" in inner:
                assert re.sub(r"<svg\b.*?</svg>|<[^>]+>|\s", "", inner, flags=re.S), match.group(0)[:80]


def test_no_image_carries_information(pages: dict[str, str]) -> None:
    for page in pages.values():
        assert "<img" not in page
        for svg in svgs(page):
            assert "<text" not in svg and "<title" not in svg


def test_human_decision_panel_has_the_person_icon(pages: dict[str, str]) -> None:
    human = pages["S01"].split('<section id="human-decision"', 1)[1].split("</h2>", 1)[0]
    assert 'class="icon icon-person"' in human


def test_icons_template_names_no_outcome_label() -> None:
    text = (Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy" / "app" / "web" / "templates" / "icons.html").read_text(encoding="utf-8")
    for label in OUTCOME_STYLE:
        assert label not in text
