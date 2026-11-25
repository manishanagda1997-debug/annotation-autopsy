"""Task 7.6: the decision routes."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from flask.testing import FlaskClient

from annotation_autopsy.app.web.config import REPO_ROOT
from annotation_autopsy.app.web.forms import TOKEN_FIELD
from tests.support.decision_tools import place, snapshot
from tests.support.web_tools import html, imported, make_app

S01 = "DEMO-T-001/DEMO-A-001"
S02 = "DEMO-T-002/DEMO-A-002"
S05 = "DEMO-T-005/DEMO-A-005"


def client_for(folder: Path) -> tuple[FlaskClient, str]:
    client = make_app(folder).test_client()
    return client, imported(client)


def shown_hash(client: FlaskClient, case: str) -> str:
    match = re.search(r'name="dossier_sha256" value="([0-9a-f]{64})"', html(client.get(f"/dossier/{case}/decision")))
    assert match is not None
    return match.group(1)


def record(client: FlaskClient, value: str, case: str, decision: str = "uphold_reviewer_decision", role: str = "qa_lead", sha: str | None = None) -> object:
    form = {TOKEN_FIELD: value, "dossier_sha256": sha or shown_hash(client, case), "decision": decision, "role": role, "rationale": "Fictional rationale."}
    return client.post(f"/dossier/{case}/decision/record", data=form)


def test_record_form_is_a_separate_page_with_the_approved_statement(tmp_path: Path) -> None:
    client, _ = client_for(tmp_path)
    page = html(client.get(f"/dossier/{S01}/decision"))
    assert "<h1>Record a human decision</h1>" in page
    assert "You record this decision. It is about the reviewer&#39;s decision on this submission. It does not change any annotation." in page
    assert "Evidence cards" not in page


def test_record_form_offers_exactly_the_four_decisions_and_four_roles(tmp_path: Path) -> None:
    client, _ = client_for(tmp_path)
    page = html(client.get(f"/dossier/{S01}/decision"))
    assert re.findall(r'name="decision" value="([a-z_]+)"', page) == ["uphold_reviewer_decision", "overturn_reviewer_decision", "need_more_information", "refer_for_second_review"]
    assert re.findall(r'name="role" value="([a-z_]+)"', page) == ["qa_lead", "project_manager", "reviewer", "other"]


def test_record_form_has_no_free_text_role_field(tmp_path: Path) -> None:
    client, _ = client_for(tmp_path)
    page = html(client.get(f"/dossier/{S01}/decision"))
    assert not re.search(r'<input type="text"[^>]*name="role"', page) and page.count('name="role"') == 4


def test_record_form_notes_that_the_earlier_decision_moves_to_history(tmp_path: Path) -> None:
    client, value = client_for(tmp_path)
    note = "This new decision becomes the current decision. The earlier decision moves to the history."
    assert note not in html(client.get(f"/dossier/{S01}/decision"))
    record(client, value, S01)
    assert note in html(client.get(f"/dossier/{S01}/decision"))


def test_confirm_step_repeats_the_choice_and_dossier_id(tmp_path: Path) -> None:
    client, value = client_for(tmp_path)
    form = {TOKEN_FIELD: value, "dossier_sha256": shown_hash(client, S01), "decision": "need_more_information", "role": "reviewer", "rationale": ""}
    page = html(client.post(f"/dossier/{S01}/decision/confirm", data=form))
    assert "You are about to record this decision for dossier DEMO-DOSSIER-001: More information needed." in page
    assert '<button type="submit">Confirm and record</button>' in page and list(tmp_path.iterdir()) == []


def test_confirm_step_refuses_values_outside_the_fixed_lists(tmp_path: Path) -> None:
    client, value = client_for(tmp_path)
    form = {TOKEN_FIELD: value, "dossier_sha256": shown_hash(client, S01), "decision": "reject_annotation", "role": "qa_lead", "rationale": ""}
    assert client.post(f"/dossier/{S01}/decision/confirm", data=form).status_code == 400


def test_record_writes_one_new_file_and_shows_it_as_current(tmp_path: Path) -> None:
    client, value = client_for(tmp_path)
    response = record(client, value, S01, "overturn_reviewer_decision", "project_manager")
    assert response.status_code == 302 and response.headers["Location"].endswith(f"/dossier/{S01}?recorded=1")
    assert len(list(tmp_path.glob("*.decision.json"))) == 1
    page = html(client.get(response.headers["Location"]))
    human = page.split('<section id="human-decision"', 1)[1].split("</section>", 1)[0]
    assert "Overturn the reviewer&#39;s decision" in human and "Project manager" in human and "Recorded by a person." in human
    assert "The decision was recorded as a new file." in page


def test_record_after_dossier_change_shows_E7_and_writes_nothing(tmp_path: Path) -> None:
    client, value = client_for(tmp_path)
    response = record(client, value, S01, sha="0" * 64)
    page = html(response)
    assert response.status_code == 422 and "The dossier changed after it was opened" in page
    assert "No decision was recorded. Reload the dossier and try again." in page and "Reload the dossier" in page
    assert list(tmp_path.iterdir()) == []


def test_viewing_or_following_the_recommended_action_writes_no_file(tmp_path: Path) -> None:
    client, _ = client_for(tmp_path)
    for path in (f"/dossier/{S01}", f"/dossier/{S01}/decision", f"/dossier/{S02}"):
        client.get(path)
    assert list(tmp_path.iterdir()) == []


def test_ambiguous_tie_page_shows_N3_and_no_current_decision(tmp_path: Path) -> None:
    place(tmp_path, "D03", "D12")
    client, _ = client_for(tmp_path)
    human = html(client.get(f"/dossier/{S02}")).split('<section id="human-decision"', 1)[1].split("</section>", 1)[0]
    assert "Two decision files have the same recorded time and different decisions. No decision is shown as current." in human
    assert "Recorded by a person." not in human


def test_not_applying_files_render_under_N2(tmp_path: Path) -> None:
    place(tmp_path, "D05", "D15", "D15M")
    client, _ = client_for(tmp_path)
    human = html(client.get(f"/dossier/{S05}")).split('<section id="human-decision"', 1)[1].split("</section>", 1)[0]
    assert "Decision files that do not apply to this dossier" in human and "<code>DEMO-DECISION-015</code>" in human
    assert "These decision files refer to this dossier&#39;s ID but to different file contents. They are not shown as the decision." in human


def test_history_renders_under_N4(tmp_path: Path) -> None:
    place(tmp_path, "D02", "D11")
    client, _ = client_for(tmp_path)
    human = html(client.get(f"/dossier/{S01}")).split('<section id="human-decision"', 1)[1].split("</section>", 1)[0]
    assert human.index('id="decision-DEMO-DECISION-002"') < human.index("<h3>Earlier decisions</h3>") < human.index('id="decision-DEMO-DECISION-011"')


def test_existing_decision_files_stay_byte_identical(tmp_path: Path) -> None:
    for path in (REPO_ROOT / "data" / "demo_samples" / "decisions").glob("*.decision.json"):
        shutil.copyfile(path, tmp_path / path.name)
    before = snapshot(tmp_path)
    client, value = client_for(tmp_path)
    record(client, value, S01)
    after = snapshot(tmp_path)
    assert {k: v for k, v in after.items() if k in before} == before and len(after) == len(before) + 1
