"""Task 7.5: the dossier route and templates, first on S01, then on every sample and invalid fixture."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from annotation_autopsy.app.messages import CATALOGUE, OUTCOME_MEANINGS, OUTCOME_NAMES
from annotation_autopsy.app.web import routes_dossier
from annotation_autopsy.app.web.config import REPO_ROOT
from tests.support.expected_matrix import MATRIX
from tests.support.web_tools import esc, html, imported, make_app

BUNDLE = REPO_ROOT / "data" / "demo_samples"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "dossiers"


def case_of(sample_id: str) -> str:
    case = json.loads((BUNDLE / "dossiers" / f"{sample_id}.dossier.json").read_text(encoding="utf-8"))["case"]
    return case["task_id"] if case["annotation_id"] is None else f"{case['task_id']}/{case['annotation_id']}"


def dossier_page(tmp_path: Path, sample_id: str = "S01") -> str:
    client = make_app(tmp_path).test_client()
    imported(client)
    response = client.get(f"/dossier/{case_of(sample_id)}")
    assert response.status_code == 200, html(response)
    return html(response)


# ---------------------------------------------------------------- first journey sample: S01


def test_dossier_page_reading_order_matches_design_section_6(tmp_path: Path) -> None:
    page = dossier_page(tmp_path)
    marks = [
        "Constructed demonstration data",
        '<div class="case-header">',
        'id="outcome-heading"',
        'id="human-heading"',
        'id="submission-heading"',
        'id="reviewer-heading"',
        'id="summary-heading"',
        'id="card-guideline-title"',
        'id="card-peer-expert-title"',
        'id="card-timing-title"',
    ]
    positions = [page.index(mark) for mark in marks]
    assert positions == sorted(positions)


def test_outcome_and_human_decision_are_two_separate_panels_with_their_own_headings(tmp_path: Path) -> None:
    page = dossier_page(tmp_path)
    outcome = page.split('<section id="outcome"', 1)[1].split("</section>", 1)[0]
    human = page.split('<section id="human-decision"', 1)[1].split("</section>", 1)[0]
    assert "Provisional outcome from the evidence (not a final decision)" in outcome and "Human decision" not in outcome
    assert re.search(r'<h2 id="human-heading"><svg[^>]*aria-hidden="true".*?</svg>\s*<span>Human decision</span></h2>', human, re.S)
    assert "Provisional outcome" not in human
    assert "No human decision recorded. A person makes this decision." in human


def test_outcome_panel_shows_display_name_then_label_then_meaning(tmp_path: Path) -> None:
    outcome = dossier_page(tmp_path).split('<section id="outcome"', 1)[1].split("</section>", 1)[0]
    name, label, meaning = esc(OUTCOME_NAMES["supported"]), "<code>supported</code>", esc(OUTCOME_MEANINGS["supported"])
    assert outcome.index(name) < outcome.index(label) < outcome.index(meaning)


def test_outcome_panel_heading_says_not_a_final_decision(tmp_path: Path) -> None:
    assert '<h2 id="outcome-heading">Provisional outcome from the evidence (not a final decision)</h2>' in dossier_page(tmp_path)


def test_three_cards_in_fixed_order_each_with_supports_and_cannot_establish(tmp_path: Path) -> None:
    page = dossier_page(tmp_path)
    cards = page.split('<section aria-labelledby="cards-heading">', 1)[1].split('<section id="card-')[1:]
    assert [c.split('"', 1)[0] for c in cards] == ["guideline", "peer-expert", "timing"]
    for card in cards:
        assert "<h4>What this evidence supports</h4>" in card and "<h4>What it cannot establish</h4>" in card


# ---------------------------------------------------------------- every sample


@pytest.mark.parametrize("sample_id", sorted(MATRIX))
def test_every_sample_renders_its_outcome_and_card_states(tmp_path: Path, sample_id: str) -> None:
    page = dossier_page(tmp_path, sample_id)
    row = MATRIX[sample_id]
    assert f"<code>{row.outcome}</code>" in page and esc(OUTCOME_NAMES[row.outcome]) in page
    labels = [CATALOGUE.render(f"availability.{state}") for state in row.cards]
    found = [re.sub(r"<[^>]+>", "", part.split("</p>", 1)[0].split(">", 1)[1]).strip() for part in page.split('<p class="availability"')[1:]]
    assert found == labels
    for code in row.reason_codes:
        if code != "guideline_version_not_found":
            assert esc(CATALOGUE.render(code)) in page, code


def test_unavailable_card_is_shown_with_message_and_missing_inputs(tmp_path: Path) -> None:
    page = dossier_page(tmp_path, "S11")
    timing = page.split('<section id="card-timing"', 1)[1]
    assert "Unavailable" in timing and "<code>duration_ms</code>" in timing and "Missing inputs" in timing


def test_defined_timing_sentence_appears_in_the_timing_card(tmp_path: Path) -> None:
    sentence = "Timing evidence unavailable: this dataset does not contain comparable duration information."
    page = dossier_page(tmp_path, "S11")
    assert sentence in page.split('<section id="card-timing"', 1)[1]


def test_defined_qc_sentence_appears_in_the_reviewer_record_panel(tmp_path: Path) -> None:
    page = dossier_page(tmp_path, "S09")
    record = page.split('<section id="reviewer-record"', 1)[1].split("</section>", 1)[0]
    assert "Annotation information imported. QC decision evidence unavailable." in record


def test_guideline_version_not_found_names_the_requested_version(tmp_path: Path) -> None:
    assert "Guideline evidence unavailable: version 2.0 was not found in the guideline manifest. No other version was used." in dossier_page(tmp_path, "S07")


def test_notice_N1_and_the_constructed_banner_render(tmp_path: Path) -> None:
    page = dossier_page(tmp_path, "S18")
    assert "This dossier uses a newer minor version than this app. Some optional fields are not shown." in page
    assert "Constructed demonstration data" in page


def test_clause_text_is_shown_whole_and_W2_warning_on_S19(tmp_path: Path) -> None:
    s01 = dossier_page(tmp_path / "a", "S01")
    clause = json.loads((BUNDLE / "dossiers" / "S01.dossier.json").read_text(encoding="utf-8"))["evidence_cards"][0]["detail"]["clauses"][0]["text"]
    assert f'<blockquote class="clause-text">{esc(clause)}</blockquote>' in s01
    assert "Warning: the stored text differs from the guideline file." in dossier_page(tmp_path / "b", "S19")


# ---------------------------------------------------------------- refused files


INVALID = sorted(p.name for p in (FIXTURES / "invalid").glob("*.dossier.json"))


@pytest.mark.parametrize("name", INVALID)
def test_error_pages_E1_to_E5_show_nothing_from_the_refused_file(tmp_path: Path, name: str) -> None:
    from annotation_autopsy.app.web import create_app
    from annotation_autopsy.app.web.config import demo_config
    from tests.support.decision_tools import BytesProvider

    data = (FIXTURES / "invalid" / name).read_bytes()
    config = demo_config(REPO_ROOT, decisions_dir=tmp_path)
    app = create_app(type(config)(importer=config.importer, provider=BytesProvider({("DEMO-T-001", "DEMO-A-001"): data}), decisions_dir=tmp_path, guideline_lookup=None))
    client = app.test_client()
    imported(client)
    response = client.get("/dossier/DEMO-T-001/DEMO-A-001")
    page = html(response)
    assert response.status_code == 422 and "Nothing from this file is shown." in page and '<details class="technical">' in page
    assert "Evidence cards" not in page and "Fictional answer" not in page


def test_dossier_route_imports_only_service_and_view_model_modules() -> None:
    tree = ast.parse(Path(routes_dossier.__file__).read_text(encoding="utf-8"))
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert {m for m in modules if m.startswith("annotation_autopsy")} <= {"annotation_autopsy.app", "annotation_autopsy.app.web.cards", "annotation_autopsy.app.web.layout"}  # cards: approved-label lookup only
