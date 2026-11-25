"""Task 8.3, part 1: the accessibility checker finds each planted defect."""

from __future__ import annotations

from tests.support.a11y_html import check

GOOD = """<!doctype html><html lang="en"><head><title>Page | App</title></head><body>
<a class="skip-link" href="#main">Skip to main content</a>
<header><p>App</p><nav><ol><li><a href="/import">Import</a></li></ol></nav></header>
<main id="main" tabindex="-1"><h1>Title</h1><h2>Part</h2><h3>Sub</h3>
<form><label for="r">Rationale</label><textarea id="r" name="rationale"></textarea>
<input type="hidden" name="t" value="x"><button type="submit">Go</button></form>
<img src="x.png" alt="">
</main><footer><p>App</p></footer></body></html>"""


def planted(old: str, new: str) -> list[str]:
    assert old in GOOD
    return check(GOOD.replace(old, new, 1))


def test_checker_passes_a_good_page() -> None:
    assert check(GOOD) == []


def test_checker_flags_missing_h1_or_two_h1() -> None:
    assert "expected one h1, found 0" in planted("<h1>Title</h1>", "")
    assert "expected one h1, found 2" in planted("<h1>Title</h1>", "<h1>Title</h1><h1>Again</h1>")


def test_checker_flags_skipped_heading_level() -> None:
    assert "heading level skips from h1 to h3" in planted("<h2>Part</h2>", "")


def test_checker_flags_missing_landmarks() -> None:
    assert "missing <footer> landmark" in planted("<footer><p>App</p></footer>", "")
    assert "missing <nav> landmark" in planted('<nav><ol><li><a href="/import">Import</a></li></ol></nav>', "")


def test_checker_flags_missing_title_or_lang() -> None:
    assert "missing page title" in planted("<title>Page | App</title>", "<title> </title>")
    assert "missing lang on <html>" in planted('<html lang="en">', "<html>")


def test_checker_flags_skip_link_not_first_focusable() -> None:
    assert "skip link to #main is not the first focusable element" in planted('<a class="skip-link" href="#main">Skip to main content</a>', "")
    assert "skip link to #main is not the first focusable element" in planted('<a class="skip-link"', '<a href="/x">First</a><a class="skip-link"')


def test_checker_flags_unlabelled_input() -> None:
    assert "unlabelled input name=rationale" in planted('<label for="r">Rationale</label>', "")
    assert check(GOOD.replace('<label for="r">Rationale</label><textarea id="r" name="rationale"></textarea>', '<label>Rationale <textarea name="rationale"></textarea></label>')) == []


def test_checker_flags_positive_tabindex_and_click_handlers_on_non_controls() -> None:
    assert "positive tabindex on <h2>" in planted("<h2>Part</h2>", '<h2 tabindex="3">Part</h2>')
    assert "click handler on non-control <h3>" in planted("<h3>Sub</h3>", '<h3 onclick="x()">Sub</h3>')


def test_checker_flags_error_region_without_live_announcement() -> None:
    assert "error page has no announced error region (role=alert)" in check(GOOD, expect_error=True)
    assert check(GOOD.replace("<h1>Title</h1>", '<div role="alert"><h1>Title</h1></div>'), expect_error=True) == []


def test_checker_flags_img_without_alt() -> None:
    assert "<img> without alt" in planted('<img src="x.png" alt="">', '<img src="x.png">')
