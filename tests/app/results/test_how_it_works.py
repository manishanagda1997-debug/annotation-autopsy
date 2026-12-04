"""How it works page: six steps, one static worked example, honest limits (proposed wording, development catalogue)."""

from __future__ import annotations

import html as htmllib
import re
from dataclasses import replace
from pathlib import Path

from annotation_autopsy.app.messages import Catalogue
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE, ENTRIES, RESULTS_CATALOGUE

NEW_PAGE_KEYS = ("results.how.", "results.howa.", "results.import.help.", "results.title.how_it_works", "results.nav.how_it_works")
# The wording of these pages put back to proposed (the pending message itself stays approved), to check the pending state.
ALL_PROPOSED = Catalogue(tuple(replace(e, status="blocked") if e.key.startswith(NEW_PAGE_KEYS) else e for e in ENTRIES))
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config

URL = "/watch/how-it-works"


def _html(catalogue) -> str:  # noqa: ANN001
    config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=catalogue)
    response = create_app(config).test_client().get(URL)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_page_shows_six_steps_in_order_and_the_worked_example() -> None:
    html = _html(DEV_RESULTS_CATALOGUE)
    titles = [re.search(rf"Step {n}\. ([^<]+)<", html).group(1) for n in range(1, 7)]
    assert titles == ["Set up the project", "Record the permitted activity", "Load the records into Watch", "Check the evidence",
                      "Human review", "Feedback and rule review"]
    assert html.count("Illustration of a company integration, not recorded data") == 2
    assert "Worked example: a rubric evaluation project" in html and "Task B" in html


def test_page_states_what_is_and_is_not_supported_and_the_legal_limits() -> None:
    html = htmllib.unescape(_html(DEV_RESULTS_CATALOGUE))
    for phrase in ("No live company collector is installed here", "The recorder belongs to the company's platform",
                   "does not collect camera images, screen recordings, clipboard contents, keystroke content",
                   "do not contain task start and submission timestamps, keystroke timing, tab or website identity, application identity",
                   "appropriate lawful basis", "Notice does not establish a lawful basis", "consent does not remove the need for other safeguards",
                   "is not a rule editor", "Feedback never changes a rule by itself", "never proof that someone used AI",
                   "It does not act as the recorder or start live monitoring", "not a working control panel",
                   "do not, by themselves, create a flag", "does not identify which tab, website or application"):
        assert phrase in html, phrase


def test_page_links_to_no_flag_and_shows_no_url_or_content() -> None:
    html = _html(DEV_RESULTS_CATALOGUE)
    main = html.split('<main id="main" tabindex="-1">', 1)[1].split("</main>", 1)[0]
    assert "/results/watch" not in main and not re.search(r"[0-9a-f]{12,}", main) and "://" not in main


def test_proposed_wording_shows_the_pending_state_not_the_text() -> None:
    html = _html(ALL_PROPOSED)
    assert "waiting for approval" in html and "Step 1." not in html
    released = _html(RESULTS_CATALOGUE)  # approved: the page renders in full
    assert "waiting for approval" not in released and "Step 6. Feedback and rule review" in released


def test_every_how_it_works_entry_is_proposed_until_the_owner_approves_it() -> None:
    entries = [e for e in ENTRIES if e.key.startswith("results.how.") or e.key == "results.title.how_it_works"]
    assert entries and all(e.status in ("blocked", "approved") for e in entries)


def test_autopsy_how_it_works_uses_only_the_existing_decision_options() -> None:
    config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=DEV_RESULTS_CATALOGUE)
    html = htmllib.unescape(create_app(config).test_client().get("/autopsy/how-it-works").get_data(as_text=True))
    for label in ("Uphold the reviewer's decision", "Overturn the reviewer's decision", "More information needed", "Refer for second review"):
        assert f"<li>{label}</li>" in html
    assert "Every earlier decision is kept in the history" in html and "A QC decision is disputed and needs further investigation." in html
    released = create_app(replace(config, results_catalogue=RESULTS_CATALOGUE)).test_client().get("/autopsy/how-it-works").get_data(as_text=True)
    assert "waiting for approval" not in released and "A QC decision is disputed" in released
    pending = create_app(replace(config, results_catalogue=ALL_PROPOSED)).test_client().get("/autopsy/how-it-works").get_data(as_text=True)
    assert "waiting for approval" in pending


def test_import_help_lists_the_five_importer_file_roles_in_order() -> None:
    from annotation_autopsy.app.import_result import FILE_ROLES
    assert FILE_ROLES == ("records", "sidecar", "guideline", "manifest", "decision_mapping")
    config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=DEV_RESULTS_CATALOGUE)
    html = htmllib.unescape(create_app(config).test_client().get("/import").get_data(as_text=True))
    items = re.findall(r"<li>([^<:]+):", html.split('class="five-files"', 1)[1].split("</ol>", 1)[0])
    assert items == ["Annotator answers", "QC decisions", "The guideline", "The guideline version list", "The decision mapping"]
    assert "no files need to be uploaded" in html  # the demonstration importer takes no uploads
    released = create_app(replace(config, results_catalogue=RESULTS_CATALOGUE)).test_client().get("/import").get_data(as_text=True)
    assert 'class="five-files"' in released  # approved help is shown
    pending = create_app(replace(config, results_catalogue=ALL_PROPOSED)).test_client().get("/import").get_data(as_text=True)
    assert "five-files" not in pending  # unapproved help is left out, the import screen itself still works


def test_autopsy_decision_options_match_the_record_form() -> None:
    from annotation_autopsy.app.messages import DECISION_LABELS
    from annotation_autopsy.app.web.routes_results import DECISION_OPTIONS
    assert DECISION_OPTIONS == tuple(DECISION_LABELS)


def test_illustration_label_covers_every_row_of_the_worked_example() -> None:
    html = htmllib.unescape(_html(DEV_RESULTS_CATALOGUE))
    figure = html.split('<figure class="illustration illustration-example">', 1)[1].split("</figure>", 1)[0]
    assert figure.index('<caption class="illustration-label">Illustration of a company integration, not recorded data</caption>') < figure.index("<tbody>")
    body = figure.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert body.count("<tr>") == 6  # every row sits in the one labelled table
    for row in ("Task B starts.", "Typing rhythm:", "Focus observation:", "Match with the approved AI-service list:", "Paste:", "Task B is submitted."):
        assert row in body, row
    after = html.split('<figure class="illustration illustration-example">', 1)[1].split("</figure>", 1)[1]
    assert "Typing rhythm" not in after  # outside the illustration, typing rhythm appears only as an unsupported record
