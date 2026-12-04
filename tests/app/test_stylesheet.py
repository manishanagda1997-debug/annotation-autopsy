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


# ---------------------------------------------------------------- app-results Requirement 10.7: the only two motions

STATIC = CSS_PATH.parent
MEDIA = "@media (prefers-reduced-motion: no-preference)"
MOTION_DECLARATION = re.compile(r"\b(?:animation|transition)(?:-[a-z-]+)?\s*:")


def _block(css: str, start: int) -> tuple[str, int]:
    """Text inside the braces that open at or after ``start``, and the index just past the closing brace."""
    opening = css.index("{", start)
    depth = 0
    for index in range(opening, len(css)):
        depth += {"{": 1, "}": -1}.get(css[index], 0)
        if depth == 0:
            return css[opening + 1 : index], index + 1
    raise AssertionError("unbalanced braces")


def split_motion(css: str) -> tuple[str, list[str]]:
    """The stylesheet without its reduced-motion blocks, and the inside of each such block."""
    outside, blocks, position = "", [], 0
    while (found := css.find(MEDIA, position)) >= 0:
        inner, end = _block(css, found)
        outside += css[position:found]
        blocks.append(inner)
        position = end
    return outside + css[position:], blocks


def all_css() -> dict[str, str]:
    return {p.name: re.sub(r"/\*.*?\*/", "", p.read_text(encoding="utf-8"), flags=re.S) for p in sorted(STATIC.glob("*.css"))}


def _rules(inner: str) -> dict[str, str]:
    rules, position = {}, 0
    while (brace := inner.find("{", position)) >= 0:
        selector = inner[position:brace].strip()
        body, position = _block(inner, brace)
        rules[selector] = body
    return rules


def test_no_motion_outside_the_one_reduced_motion_block() -> None:
    blocks = []
    for name, css in all_css().items():
        outside, found = split_motion(css)
        assert not MOTION_DECLARATION.search(outside) and "@keyframes" not in outside, name
        blocks += found
    assert len(blocks) == 1


def test_reduced_motion_block_holds_exactly_the_card_transition_and_the_mascot_float() -> None:
    [inner] = [b for css in all_css().values() for b in split_motion(css)[1]]
    rules = _rules(inner)
    assert set(rules) == {".product-card", ".nav-card", ".ghost-float", "@keyframes ghost-float"}
    for selector, body in rules.items():
        motion = MOTION_DECLARATION.findall(body)
        if selector in (".product-card", ".nav-card"):
            assert motion == ["transition:"]
            durations = [int(ms) for ms in re.findall(r"(\d+)ms", body)]
            assert durations and max(durations) <= 150 and "s " not in body.replace("ms", "")
        elif selector == ".ghost-float":
            assert motion == ["animation:"]
            seconds = float(re.search(r"ghost-float\s+([\d.]+)s", body).group(1))
            assert seconds >= 3.0


def test_mascot_float_moves_at_most_6px_peak_to_peak_with_transform_only() -> None:
    [inner] = [b for css in all_css().values() for b in split_motion(css)[1]]
    frames = _rules(inner)["@keyframes ghost-float"]
    declarations = re.findall(r"([a-z-]+)\s*:", frames)
    assert set(declarations) == {"transform"}
    offsets = [float(v or 0) for v in re.findall(r"translateY\((-?[\d.]*)(?:px)?\)", frames)]
    assert offsets and max(offsets) - min(offsets) <= 6.0
    assert not re.search(r"translate(?:X|3d)?\(|scale|rotate", frames.replace("translateY", ""))
