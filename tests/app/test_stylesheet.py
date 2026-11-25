"""Task 8.1: the hand-written stylesheet."""

from __future__ import annotations

import re
from pathlib import Path

from tests.support.web_tools import make_app

CSS_PATH = Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy" / "app" / "web" / "static" / "app.css"
RAW_CSS = CSS_PATH.read_text(encoding="utf-8")
CSS = re.sub(r"/\*.*?\*/", "", RAW_CSS, flags=re.S)  # rules only, comments removed


def rule_body(selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert match is not None, selector
    return match.group(1)


def variable(name: str) -> str:
    match = re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}});", CSS)
    assert match is not None, name
    return match.group(1).lower()


def hue(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    high, low = max(r, g, b), min(r, g, b)
    if high == low:
        return -1.0  # grey
    if high == r:
        value = ((g - b) / (high - low)) % 6
    elif high == g:
        value = (b - r) / (high - low) + 2
    else:
        value = (r - g) / (high - low) + 4
    return value * 60


def test_stylesheet_is_served(tmp_path: Path) -> None:
    response = make_app(tmp_path).test_client().get("/static/app.css")
    assert response.status_code == 200 and response.get_data(as_text=True) == RAW_CSS


def test_focus_rule_has_3px_outline_2px_offset_and_the_documented_colour() -> None:
    body = rule_body(":focus-visible")
    assert "outline: 3px solid var(--focus)" in body and "outline-offset: 2px" in body
    assert variable("focus") == "#0b5cad"


def test_no_rule_removes_the_outline_without_a_replacement() -> None:
    assert not re.search(r"outline\s*:\s*(none|0)\b", CSS)


def test_stylesheet_has_no_animation_or_transition() -> None:
    assert not re.search(r"\b(animation|transition|@keyframes)\b", CSS)


def test_stylesheet_has_no_red_or_green_outcome_colours() -> None:
    for outcome in ("supported", "contradicted", "conflicting", "insufficient"):
        for part in ("ink", "bg"):
            h = hue(variable(f"{outcome}-{part}"))
            is_red = h >= 0 and (h < 20 or h > 340)
            is_green = 90 <= h <= 150
            assert not (is_red or is_green), (outcome, part, h)


def test_the_four_outcomes_have_four_different_tints() -> None:
    assert len({variable(f"{o}-bg") for o in ("supported", "contradicted", "conflicting", "insufficient")}) == 4


def test_stylesheet_has_unavailable_style_with_dashed_outline() -> None:
    body = rule_body(".availability-unavailable,\n.availability-partial")
    assert "border-style: dashed" in body
    unavailable = rule_body(".availability-unavailable {".rstrip(" {"))
    assert "var(--unavailable-bg)" in unavailable and "error" not in unavailable


def test_stylesheet_has_stacking_rules_for_narrow_widths() -> None:
    narrow = CSS.split("@media (max-width: 40rem)", 1)[1]
    assert "display: block" in narrow and "content: attr(data-label)" in narrow
    assert "@media (min-width: 56.25rem)" in CSS  # two panels side by side only from about 900 px


def test_stylesheet_uses_system_fonts_and_loads_no_external_resource() -> None:
    assert "system-ui" in CSS and "@import" not in CSS and "@font-face" not in CSS
    assert not re.search(r"url\(", CSS) and "http" not in CSS


def test_base_text_size_is_18px_and_line_height_1_55() -> None:
    assert "font-size: 112.5%" in rule_body("html") and "line-height: 1.55" in rule_body("body")
