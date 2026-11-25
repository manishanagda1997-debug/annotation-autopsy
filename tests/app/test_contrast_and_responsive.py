"""Task 8.4: contrast of the palette and responsive layout."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.support.contrast import css_colours, ratio
from tests.support.web_tools import html, imported, make_app

CSS = (Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy" / "app" / "web" / "static" / "app.css").read_text(encoding="utf-8")
C = css_colours(CSS)


def test_contrast_helper_matches_known_wcag_values() -> None:
    assert ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert ratio("#ffffff", "#ffffff") == pytest.approx(1.0)
    assert ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)
    assert ratio("#ffffff", "#000000") == ratio("#000000", "#ffffff")


@pytest.mark.parametrize(
    ("fg", "bg", "documented"),
    [("ink", "page", 14.73), ("ink", "card", 15.65), ("secondary", "card", 7.58), ("link", "card", 6.67), ("error-ink", "error-bg", 8.12)],
)
def test_body_secondary_link_and_error_text_meet_4_5_to_1(fg: str, bg: str, documented: float) -> None:
    value = ratio(C[fg], C[bg])
    assert value >= 4.5 and value == pytest.approx(documented, abs=0.01)


@pytest.mark.parametrize(
    ("outcome", "documented"),
    [("supported", 7.74), ("contradicted", 9.07), ("conflicting", 7.50), ("insufficient", 8.30)],
)
def test_each_outcome_tint_meets_4_5_to_1_and_matches_the_documented_ratio(outcome: str, documented: float) -> None:
    value = ratio(C[f"{outcome}-ink"], C[f"{outcome}-bg"])
    assert value >= 4.5 and value == pytest.approx(documented, abs=0.01)


def test_unavailable_text_meets_4_5_to_1() -> None:
    assert ratio(C["unavailable-ink"], C["unavailable-bg"]) == pytest.approx(8.61, abs=0.01)


def test_borders_and_focus_ring_meet_3_to_1() -> None:
    assert ratio(C["border"], C["card"]) >= 3.0
    assert ratio(C["focus"], C["page"]) >= 3.0 and ratio(C["focus"], C["card"]) >= 3.0
    for outcome in ("supported", "contradicted", "conflicting", "insufficient"):
        assert ratio(C["focus"], C[f"{outcome}-bg"]) >= 3.0, outcome


def test_white_button_text_on_the_link_colour_meets_4_5_to_1() -> None:
    assert ratio(C["card"], C["link"]) >= 4.5


def test_viewport_meta_is_present_on_every_page(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    imported(client)
    for path in ("/import", "/select", "/dossier/DEMO-T-001/DEMO-A-001", "/dossier/DEMO-T-001/DEMO-A-001/decision", "/no-such-page"):
        assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html(client.get(path)), path


def test_no_fixed_width_container_exceeds_320px_on_narrow_screens() -> None:
    rules = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    for match in re.finditer(r"(?<![-\w])(min-width|width)\s*:\s*(\d+(?:\.\d+)?)(px|rem|em)\s*;", rules):
        number, unit = float(match.group(2)), match.group(3)
        pixels = number if unit == "px" else number * 18
        assert pixels <= 320, match.group(0)
    assert "max-width: 72ch" in rules  # reading width follows the text, not a fixed pixel width
