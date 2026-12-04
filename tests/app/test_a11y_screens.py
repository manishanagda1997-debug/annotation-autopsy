"""Task 8.3, part 2: the accessibility basics on every screen, for every sample."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from annotation_autopsy.app.web.config import REPO_ROOT
from annotation_autopsy.app.web.forms import TOKEN_FIELD
from tests.app.test_web_dossier import case_of
from tests.support.a11y_html import check
from tests.support.decision_tools import BytesProvider
from tests.support.expected_matrix import MATRIX
from tests.support.web_tools import html, imported, make_app

S01 = "DEMO-T-001/DEMO-A-001"


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> tuple[FlaskClient, str]:
    c = make_app(tmp_path_factory.mktemp("decisions")).test_client()
    return c, imported(c)


def confirm_page(c: FlaskClient, value: str) -> str:
    sha = re.search(r'name="dossier_sha256" value="([0-9a-f]{64})"', html(c.get(f"/dossier/{S01}/decision"))).group(1)
    form = {TOKEN_FIELD: value, "dossier_sha256": sha, "decision": "uphold_reviewer_decision", "role": "qa_lead", "rationale": ""}
    return html(c.post(f"/dossier/{S01}/decision/confirm", data=form))


def error_page_for(tmp_path: Path, data: bytes) -> str:
    from annotation_autopsy.app.web import create_app
    from annotation_autopsy.app.web.config import demo_config

    config = demo_config(REPO_ROOT, decisions_dir=tmp_path)
    app = create_app(type(config)(importer=config.importer, provider=BytesProvider({("DEMO-T-001", "DEMO-A-001"): data}), decisions_dir=tmp_path, guideline_lookup=None))
    c = app.test_client()
    imported(c)
    return html(c.get(f"/dossier/{S01}"))


def test_import_and_select_screens_pass_the_basics(client: tuple[FlaskClient, str]) -> None:
    c, _ = client
    for path in ("/import", "/select"):
        assert check(html(c.get(path))) == [], path


@pytest.mark.parametrize("sample_id", sorted(MATRIX))
def test_every_dossier_page_passes_the_basics(client: tuple[FlaskClient, str], sample_id: str) -> None:
    c, _ = client
    assert check(html(c.get(f"/dossier/{case_of(sample_id)}"))) == []


def test_record_form_and_confirmation_pass_the_basics(client: tuple[FlaskClient, str]) -> None:
    c, value = client
    assert check(html(c.get(f"/dossier/{S01}/decision"))) == []
    assert check(confirm_page(c, value)) == []


def test_error_views_pass_the_basics(client: tuple[FlaskClient, str], tmp_path: Path) -> None:
    c, value = client
    pages = {
        "E1": error_page_for(tmp_path / "e1", b"not json"),
        "E4": error_page_for(tmp_path / "e4", (REPO_ROOT / "tests" / "fixtures" / "dossiers" / "invalid" / "I06.dossier.json").read_bytes()),
        "E5": error_page_for(tmp_path / "e5", (REPO_ROOT / "tests" / "fixtures" / "dossiers" / "invalid" / "I09.dossier.json").read_bytes()),
        "provider": html(c.get("/dossier/DEMO-T-777/DEMO-A-777")),
        "http": html(c.get("/no-such-page")),
    }
    form = {TOKEN_FIELD: value, "dossier_sha256": "0" * 64, "decision": "uphold_reviewer_decision", "role": "qa_lead", "rationale": ""}
    pages["E7"] = html(c.post(f"/dossier/{S01}/decision/record", data=form))
    for name, page in pages.items():
        assert check(page, expect_error=True) == [], name


def test_skip_link_is_first_and_targets_main(client: tuple[FlaskClient, str]) -> None:
    c, _ = client
    page = html(c.get(f"/dossier/{S01}"))
    assert page.index('href="#main"') < page.index("<header") and '<main id="main" tabindex="-1">' in page


def test_every_input_has_a_visible_label(client: tuple[FlaskClient, str]) -> None:
    c, _ = client
    page = html(c.get(f"/dossier/{S01}/decision"))
    for input_id in re.findall(r'<(?:input|textarea)[^>]*\bid="([^"]+)"', page):
        assert f'<label for="{input_id}">' in page, input_id
    assert "<legend>Decision</legend>" in page and "<legend>Your role</legend>" in page


def test_errors_are_in_a_live_region_and_receive_focus_after_submit(client: tuple[FlaskClient, str], tmp_path: Path) -> None:
    page = error_page_for(tmp_path, b"not json")
    assert '<div class="error-view" role="alert" tabindex="-1" id="error-summary">' in page
    assert 'document.getElementById("error-summary")' in page and "summary.focus()" in page


def test_required_error_messages_state_what_where_and_what_to_do(client: tuple[FlaskClient, str], tmp_path: Path) -> None:
    e4 = error_page_for(tmp_path / "a", (REPO_ROOT / "tests" / "fixtures" / "dossiers" / "invalid" / "I06.dossier.json").read_bytes())
    assert "system_assessment, provisional_outcome: missing. Expected one of the four outcomes." in e4  # what and where
    assert "Back to Select" in e4  # what to do
    c, value = client
    form = {TOKEN_FIELD: value, "dossier_sha256": "0" * 64, "decision": "uphold_reviewer_decision", "role": "qa_lead", "rationale": ""}
    e7 = html(c.post(f"/dossier/{S01}/decision/record", data=form))
    assert "No decision was recorded. Reload the dossier and try again." in e7 and "Reload the dossier</a>" in e7


# ---------------------------------------------------------------- back link to the section card page (app-results Requirement 13)
@pytest.mark.parametrize("path,target,label", [("/import", "/autopsy", "Back to Annotation Autopsy"), (f"/dossier/{S01}", "/autopsy", "Back to Annotation Autopsy"),
                                               ("/watch/timeline", "/watch", "Back to AI and Behaviour Watch"),
                                               ("/live/practice", "/watch", "Back to AI and Behaviour Watch")])
def test_back_link_is_the_first_tab_stop_of_the_main_content_and_the_screen_still_passes(tmp_path: Path, path: str, target: str, label: str) -> None:
    from dataclasses import replace

    from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
    from annotation_autopsy.app.web import create_app
    from annotation_autopsy.app.web.config import demo_config

    config = demo_config(REPO_ROOT, decisions_dir=tmp_path)
    c = create_app(replace(config, results_catalogue=DEV_RESULTS_CATALOGUE)).test_client()
    imported(c)
    page = html(c.get(path))
    main = page.split('<main id="main" tabindex="-1">', 1)[1]
    first_focusable = re.search(r"<(a|button|input|select|textarea)\b[^>]*>", main)
    assert first_focusable is not None and first_focusable.group(0) == f'<a href="{target}">'  # a plain link: Tab reaches it, Enter opens it
    assert main.index(f">{label}</a>") < (main.index("<h1") if "<h1" in main else len(main))
    if path != "/live/practice":  # the Stage 13 practice page has its own heading structure
        assert check(page) == []