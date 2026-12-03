"""Stage 11 task 5: the dark lab theme and the mascot."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.support.contrast import css_colours, ratio

WEB = Path(__file__).resolve().parents[3] / "src" / "annotation_autopsy" / "app" / "web"
THEME = (WEB / "static" / "theme.css").read_text(encoding="utf-8")
RULES = re.sub(r"/\*.*?\*/", "", THEME, flags=re.S)
C = css_colours(THEME)
OUTCOMES = ("supported", "contradicted", "conflicting", "insufficient")


@pytest.mark.parametrize(("fg", "bg"), [("ink", "page"), ("ink", "card"), ("secondary", "card"), ("link", "card"),
                                        ("error-ink", "error-bg"), ("unavailable-ink", "unavailable-bg"), ("evidence", "card"),
                                        ("card", "link"), *[(f"{o}-ink", f"{o}-bg") for o in OUTCOMES]])
def test_theme_text_and_states_meet_4_5_to_1(fg: str, bg: str) -> None:
    assert ratio(C[fg], C[bg]) >= 4.5, (fg, bg)


def test_theme_borders_and_focus_meet_3_to_1() -> None:
    assert ratio(C["border"], C["card"]) >= 3.0
    for bg in ("page", "card", *[f"{o}-bg" for o in OUTCOMES]):
        assert ratio(C["focus"], C[bg]) >= 3.0, bg


def test_theme_outcomes_stay_distinct_and_not_red_or_green() -> None:
    from tests.app.test_stylesheet import hue
    assert len({C[f"{o}-bg"] for o in OUTCOMES}) == 4
    for o in OUTCOMES:
        for part in ("ink", "bg"):
            h = hue(C[f"{o}-{part}"])
            assert not (h >= 0 and (h < 20 or h > 340)) and not (90 <= h <= 150), (o, part)


def test_theme_has_no_animation_outside_the_reduced_motion_block_and_no_external_resource_or_dashed_panel() -> None:
    from tests.app.test_stylesheet import split_motion
    outside, _ = split_motion(RULES)
    assert not re.search(r"\b(animation|transition|@keyframes)\b", outside)
    assert "url(" not in RULES and "http" not in RULES and "@import" not in RULES and "@font-face" not in RULES
    assert "dashed" not in RULES  # the dashed outline stays reserved for unavailable information


def test_theme_is_loaded_after_the_base_stylesheet() -> None:
    base = (WEB / "templates" / "base.html").read_text(encoding="utf-8")
    assert base.index("app.css") < base.index("theme.css")


def test_mascot_only_in_pending_states_and_on_the_home_page() -> None:
    users = sorted(p.name for p in (WEB / "templates").glob("*.html") if "ghost.svg" in p.read_text(encoding="utf-8"))
    assert users == ["home.html", "results_macros.html"]
    home = (WEB / "templates" / "home.html").read_text(encoding="utf-8")
    assert home.count("ghost.svg") == 1 and 'class="ghost-box"><img class="ghost ghost-float"' in home
    macros = (WEB / "templates" / "results_macros.html").read_text(encoding="utf-8")
    pending = macros.split("{% macro pending")[1].split("{% endmacro %}")[0]
    assert "ghost.svg" in pending and macros.count("ghost.svg") == 1


def test_mascot_has_alt_text() -> None:
    macros = (WEB / "templates" / "results_macros.html").read_text(encoding="utf-8")
    assert re.search(r'<img class="ghost"[^>]*alt="\{\{ text.render\(\'results.ghost_alt\'\) \}\}"', macros)


def test_no_brand_artwork_in_static_files() -> None:
    for path in (WEB / "static").iterdir():
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        assert "kiro" not in text and "kiro" not in path.name.lower(), path.name
        assert "<image" not in text and "base64" not in text, path.name  # drawn shapes only, no embedded picture
