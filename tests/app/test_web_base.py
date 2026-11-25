"""Task 7.2: base layout, form token and template rules."""

from __future__ import annotations

import re
from pathlib import Path

from annotation_autopsy.app.web.forms import TOKEN_FIELD
from annotation_autopsy.report.dossier_format import OUTCOMES, REASON_CODES
from annotation_autopsy.report.validation_common import RULE_ORDER
from tests.support.web_tools import html, imported, make_app, token

TEMPLATES = Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy" / "app" / "web" / "templates"
VIEW_CODES = tuple(f"E{n}" for n in range(1, 8)) + tuple(f"N{n}" for n in range(1, 5))


def template_texts() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(TEMPLATES.glob("*.html"))}


def test_templates_contain_no_safe_filter_and_no_markup() -> None:
    for name, text in template_texts().items():
        assert "|safe" not in text.replace(" ", "") and "Markup" not in text and "autoescape false" not in text, name


def test_templates_contain_no_outcome_label_reason_code_or_rule_literals() -> None:
    literals = (*OUTCOMES, *REASON_CODES, "decision_value_unmapped", "timing_elapsed_notice")
    for name, text in template_texts().items():
        for literal in literals:
            assert literal not in text, (name, literal)
        for code in (*RULE_ORDER, *VIEW_CODES):
            assert not re.search(rf"(?<![A-Za-z0-9_-]){code}(?![A-Za-z0-9_])", text), (name, code)


def test_templates_use_only_view_model_names(tmp_path: Path) -> None:
    """Every page renders with strict undefined names, so a template that reads a missing name fails here."""
    client = make_app(tmp_path).test_client()
    imported(client)
    for path in ("/import", "/select", "/dossier/DEMO-T-001/DEMO-A-001", "/dossier/DEMO-T-001/DEMO-A-001/decision", "/no-such-page"):
        assert client.get(path).status_code in (200, 404), path


def test_post_without_token_is_refused(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    assert client.post("/import", data={}).status_code == 400
    assert client.post("/import", data={TOKEN_FIELD: "wrong"}).status_code == 400
    assert client.post("/import", data={TOKEN_FIELD: token(client)}).status_code == 302


def test_upload_over_limit_is_refused_with_a_plain_page(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    client = app.test_client()
    response = client.post("/import", data=b"x" * (app.config["MAX_CONTENT_LENGTH"] + 10), content_type="application/octet-stream")
    assert response.status_code in (400, 413) and "This page cannot be shown" in html(response)


def test_step_list_marks_the_current_step(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    assert re.search(r'<span aria-current="step">Import</span>', html(client.get("/import")))
    imported(client)
    assert re.search(r'<span aria-current="step">Select</span>', html(client.get("/select")))
    assert re.search(r'<span aria-current="step">Dossier</span>', html(client.get("/dossier/DEMO-T-001/DEMO-A-001")))


def test_later_steps_are_not_links_until_reachable(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    page = html(client.get("/import"))
    assert '<span class="step-locked">Select</span>' in page and '<span class="step-locked">Dossier</span>' in page
    imported(client)
    page = html(client.get("/import"))
    assert '<a href="/select">Select</a>' in page and '<span class="step-locked">Dossier</span>' in page


SELECT_NOTE = "Available after files are imported."
DOSSIER_NOTE = "Available after a submission is selected."


def test_select_step_shows_its_note_while_locked_and_opens_after_import(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    before = html(client.get("/import"))
    assert f'<span class="step-locked">Select</span> <span class="step-note">{SELECT_NOTE}</span>' in before
    imported(client)
    after = html(client.get("/import"))
    assert SELECT_NOTE not in after and '<a href="/select">Select</a>' in after


def test_dossier_step_shows_its_note_while_locked_and_opens_after_selection(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    assert f'<span class="step-locked">Dossier</span> <span class="step-note">{DOSSIER_NOTE}</span>' in html(client.get("/import"))
    value = imported(client)
    select_page = html(client.get("/select"))
    assert f'<span class="step-locked">Dossier</span> <span class="step-note">{DOSSIER_NOTE}</span>' in select_page
    client.post("/select", data={TOKEN_FIELD: value, "case": "DEMO-T-001/DEMO-A-001"})
    dossier = html(client.get("/dossier/DEMO-T-001/DEMO-A-001"))
    assert '<span aria-current="step">Dossier</span>' in dossier and DOSSIER_NOTE not in dossier
    back = html(client.get("/select"))
    assert DOSSIER_NOTE not in back and '<a href="/dossier/DEMO-T-001/DEMO-A-001">Dossier</a>' in back


def test_a_new_import_locks_the_dossier_step_again(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    value = imported(client)
    client.post("/select", data={TOKEN_FIELD: value, "case": "DEMO-T-001/DEMO-A-001"})
    client.post("/import", data={TOKEN_FIELD: value})
    assert DOSSIER_NOTE in html(client.get("/select"))


def test_the_current_step_carries_no_locked_note(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    imported(client)
    page = html(client.get("/select"))
    assert '<span aria-current="step">Select</span></li>' in page and SELECT_NOTE not in page


def test_every_page_has_the_base_landmarks_and_skip_link(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    page = html(client.get("/import"))
    assert page.startswith("<!doctype html>") and '<html lang="en">' in page
    assert page.index('class="skip-link" href="#main"') < page.index("<header")
    for tag in ("<header", "<nav", '<main id="main"', "<footer"):
        assert tag in page
