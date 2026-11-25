"""Task 9.2: decision journeys through the web app, on the committed decision samples."""

from __future__ import annotations

import re
from pathlib import Path

from flask.testing import FlaskClient

from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.app.web.forms import TOKEN_FIELD
from tests.support.decision_tools import BytesProvider, place, snapshot
from tests.support.journey_tools import journey, sample_case
from tests.support.web_tools import html, imported

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "dossiers"


def human_panel(page: str) -> str:
    return page.split('<section id="human-decision"', 1)[1].split("</section>", 1)[0]


def panel_for(folder: Path, sample_id: str) -> str:
    return human_panel(journey(folder, sample_id).pages["dossier"])


def test_journey_no_decision(tmp_path: Path) -> None:
    panel = panel_for(tmp_path, "S01")
    assert "No human decision recorded. A person makes this decision." in panel and "Recorded by a person." not in panel


def test_journey_current_decision_D01(tmp_path: Path) -> None:
    place(tmp_path, "D01")
    panel = panel_for(tmp_path, "S17")
    assert 'id="decision-DEMO-DECISION-001"' in panel and "Uphold the reviewer&#39;s decision" in panel
    assert "Recorded by a person." in panel and "QA lead" in panel and "Fictional rationale: clause 2.1 applies." in panel


def test_journey_history_D11_under_D02(tmp_path: Path) -> None:
    place(tmp_path, "D02", "D11")
    panel = panel_for(tmp_path, "S01")
    assert panel.index('id="decision-DEMO-DECISION-002"') < panel.index("<h3>Earlier decisions</h3>") < panel.index('id="decision-DEMO-DECISION-011"')


def test_journey_tie_same_decision_D13_with_D03(tmp_path: Path) -> None:
    place(tmp_path, "D03", "D13")
    panel = panel_for(tmp_path, "S02")
    assert "More information needed" in panel and "Recorded by a person." in panel
    assert "<code>DEMO-DECISION-003</code>" in panel and "<code>DEMO-DECISION-013</code>" in panel
    assert "No decision is shown as current." not in panel


def test_journey_tie_different_decisions_D12_with_D03(tmp_path: Path) -> None:
    place(tmp_path, "D03", "D12")
    panel = panel_for(tmp_path, "S02")
    assert "Two decision files have the same recorded time and different decisions. No decision is shown as current." in panel
    assert "Recorded by a person." not in panel
    assert 'id="decision-DEMO-DECISION-003"' in panel and 'id="decision-DEMO-DECISION-012"' in panel


def test_journey_not_applying_D05_and_D06(tmp_path: Path) -> None:
    # D05 carries the hash of a re-serialised copy of S05, so it does not apply to the committed bytes.
    s05_dir = tmp_path / "s05"
    place(s05_dir, "D05")
    panel = panel_for(s05_dir, "S05")
    assert "Decision files that do not apply to this dossier" in panel and "<code>DEMO-DECISION-005</code>" in panel
    assert "No human decision recorded." in panel

    # D06 carries the hash of the original S06; the provider here serves the one-character variant.
    s06_dir = tmp_path / "s06"
    place(s06_dir, "D06")
    config = demo_config(REPO_ROOT, decisions_dir=s06_dir)
    variant = (FIXTURES / "S06-variant.dossier.json").read_bytes()
    task, annotation = sample_case("S06").split("/")
    app = create_app(type(config)(importer=config.importer, provider=BytesProvider({(task, annotation): variant}), decisions_dir=s06_dir, guideline_lookup=config.guideline_lookup))
    client = app.test_client()
    imported(client)
    panel = human_panel(html(client.get(f"/dossier/{task}/{annotation}")))
    assert "<code>DEMO-DECISION-006</code>" in panel and "Recorded by a person." not in panel


def shown_hash(client: FlaskClient, case: str) -> str:
    match = re.search(r'name="dossier_sha256" value="([0-9a-f]{64})"', html(client.get(f"/dossier/{case}/decision")))
    assert match is not None
    return match.group(1)


def test_journey_record_new_decision_then_it_becomes_current(tmp_path: Path) -> None:
    place(tmp_path, "D02")
    walk = journey(tmp_path, "S01")
    form = {TOKEN_FIELD: walk.token, "dossier_sha256": shown_hash(walk.client, walk.case), "decision": "refer_for_second_review", "role": "other", "rationale": "Fictional rationale."}
    confirm = html(walk.client.post(f"/dossier/{walk.case}/decision/confirm", data=form))
    assert "You are about to record this decision for dossier DEMO-DOSSIER-001: Refer for second review." in confirm
    recorded = walk.client.post(f"/dossier/{walk.case}/decision/record", data=form)
    panel = human_panel(html(walk.client.get(recorded.headers["Location"])))
    assert "Refer for second review" in panel.split("<h3>Earlier decisions</h3>", 1)[0]
    assert 'id="decision-DEMO-DECISION-002"' in panel.split("<h3>Earlier decisions</h3>", 1)[1]


def test_journey_dossier_changed_before_recording_shows_E7(tmp_path: Path) -> None:
    walk = journey(tmp_path, "S01")
    form = {TOKEN_FIELD: walk.token, "dossier_sha256": "f" * 64, "decision": "uphold_reviewer_decision", "role": "qa_lead", "rationale": ""}
    response = walk.client.post(f"/dossier/{walk.case}/decision/record", data=form)
    page = html(response)
    assert response.status_code == 422 and "The dossier changed after it was opened" in page and list(tmp_path.glob("*.json")) == []


def test_journey_no_decision_file_is_modified_or_deleted(tmp_path: Path) -> None:
    place(tmp_path, "D01", "D02", "D03", "D04", "D05", "D07", "D08", "D11", "D12")
    before = snapshot(tmp_path)
    for sample_id in ("S01", "S02", "S04", "S05", "S17"):
        walk = journey(tmp_path, sample_id)
        walk.client.get(f"/dossier/{walk.case}/decision")
    walk = journey(tmp_path, "S04")
    form = {TOKEN_FIELD: walk.token, "dossier_sha256": shown_hash(walk.client, walk.case), "decision": "uphold_reviewer_decision", "role": "reviewer", "rationale": ""}
    walk.client.post(f"/dossier/{walk.case}/decision/record", data=form)
    after = snapshot(tmp_path)
    assert {name: data for name, data in after.items() if name in before} == before
    assert len(after) == len(before) + 1
