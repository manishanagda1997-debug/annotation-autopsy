"""Full-pipeline forbidden-content sweep (live-activity-recorder, task 10.1). Made-up data and a made-up salt only.

Feature: live-activity-recorder, Property 13: Forbidden content never reaches a stored record.

A made-up website name, address, answer text and clipboard text are planted where the schema has no field for them:
in extra payload fields, in the task identifier, in refused bodies, in the URL, in the query string and in form fields.
The sweep then scans every stored file name and file body, every response body and header, every log line, every
captured console line, every rendered page and every extension-storage fixture for each planted value, and fails when
any of them appears. The domains the owner adds to the Service_List are the one allowed exception and are not planted.

**Validates: Requirements 10.1, 10.2, 15.6**
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings, strategies as st

from annotation_autopsy.app.web.routes_live import RUNTIME_KEY
from tests.app.live.receiver_helpers import KINDS, SESSION_REF, make_rig
from tests.app.live.test_practice_wiring import ORIGIN, make_app, token_of
from tests.app.live.translate_helpers import SHA
from tests.fixtures.watch_observations import activation, evidence
from tests.support import recorder_model as model

# Each planted value holds one unique marker, so a partial leak (a host name alone, a fragment of a sentence) is found.
SITE = "plantedsitezq-bank"
ADDRESS = "https://plantedaddrzq.example/account?q=plantedaddrzq"
ANSWER = "plantedanswerzq my own answer sentence"
CLIPBOARD = "plantedclipzq copied sentence"
PLANTED = {"website name": SITE, "address": ADDRESS, "answer text": ANSWER, "clipboard text": CLIPBOARD}
MARKERS = ("plantedsitezq", "plantedaddrzq", "plantedanswerzq", "plantedclipzq")
EXTRA_FIELDS = ("website", "site", "url", "address", "title", "page_content", "answer", "answer_text", "clipboard",
                "clipboard_text", "key", "keys", "query", "prompt", "task_expectation", "")


def leaked(haystack: str) -> list[str]:
    """The markers found in the haystack, in any letter case."""
    lowered = haystack.lower()
    return [marker for marker in MARKERS if marker in lowered]


def tree_text(root: Path) -> str:
    """Every file name and file body under a folder, as one text."""
    parts: list[str] = []
    for path in sorted(root.rglob("*")):
        parts.append(str(path.relative_to(root)))
        if path.is_file():
            parts.append(path.read_bytes().decode("utf-8", errors="replace"))
    return "\n".join(parts)


def response_text(response: Any) -> str:
    return f"{response.status}\n{response.headers}\n{response.get_data(as_text=True)}"


def planted_event(kind: str, event_id: str, **over: Any) -> dict[str, Any]:
    """A payload of one kind that also carries every planted value in fields the schema does not have."""
    extras = {"website": SITE, "url": ADDRESS, "answer": ANSWER, "clipboard": CLIPBOARD}
    return {**extras, "kind": kind, "event_id": event_id, **over}


# ---------------------------------------------------------------- the whole app, driven through the Flask test client
class Journey:
    """One session of the real app: start, exchange, valid events, many refused requests, pages and stop."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp_path = tmp_path
        self.app, self.client, self.store = make_app(tmp_path, monkeypatch)
        self.seen: list[str] = []  # every response the journey received
        self.pages: dict[str, str] = {}

    def note(self, response: Any) -> Any:
        self.seen.append(response_text(response))
        return response

    def run(self) -> None:
        client = self.client
        page = self.note(client.get("/live/practice")).get_data(as_text=True)
        self.runtime = self.app.extensions[RUNTIME_KEY]  # created by the first request
        self.runtime.activation_source = lambda mode: (activation(mode), evidence(mode))
        form_token = token_of(page)
        started = self.note(client.post("/live/session/start", data={
            "form_token": form_token, "own_session": "yes", "focus_mode": "yes", "ai_tool_mode": "yes"}))
        code = re.search(r"<code>([^<]+)</code>", started.get_data(as_text=True)).group(1)  # type: ignore[union-attr]
        headers = {"Origin": ORIGIN}
        exchanged = self.note(client.post("/live/exchange", json={"code": code}, headers=headers))
        token = exchanged.get_json()["session_token"]
        self.code, self.token = code, token
        auth = {**headers, "Authorization": f"Bearer {token}"}
        session_ref = self.runtime.current_session
        self.session_ref = session_ref
        self.note(client.get("/live/practice"))  # sets the Task_Switches of the practice task for this session
        task_id = self.runtime.attempt.task_id

        self.note(client.post("/live/list-update", json={"list_version": "v1", "list_sha256": SHA}, headers=auth))
        valid = [
            {"kind": "focus_interval", "event_id": "ok1", "task_id": task_id, "start": "2026-12-04T10:00:00Z",
             "end": "2026-12-04T10:00:10Z", "monotonic_duration_ms": 10_000, "reason": "window_blur", "complete": True},
            {"kind": "paste_event", "event_id": "ok2", "task_id": task_id, "observed_at": "2026-12-04T10:01:00Z",
             "character_count_before": 3, "character_count_after": 9},
            {"kind": "service_match", "event_id": "ok3", "task_id": task_id, "service_id": "listed-service-1",
             "observed_at": "2026-12-04T10:02:00Z", "duration_ms": 5000, "list_version": "v1", "list_sha256": SHA,
             "complete": True},
        ]
        for payload in valid:
            assert self.note(client.post("/live/event", json=payload, headers=auth)).status_code == 200
        # a stored focus interval whose free-text task identifier is a planted value is hashed, never kept
        planted_task = {**valid[0], "event_id": "ok4", "task_id": ANSWER}
        self.note(client.post("/live/event", json=planted_task, headers=auth))

        self.refused_requests(client, auth, headers, valid, task_id)
        self.form_fields(client, form_token, task_id)
        self.collect_pages(client, session_ref, form_token)

    def refused_requests(self, client: Any, auth: dict[str, str], headers: dict[str, str], valid: list[dict],
                         task_id: str) -> None:
        refused = 0
        for index, payload in enumerate(valid):
            for field in ("website", "url", "answer", "clipboard", "title"):
                response = self.note(client.post("/live/event", json={**payload, "event_id": f"x{index}{field}",
                                                                      field: SITE}, headers=auth))
                assert response.status_code == 400
                refused += 1
            planted_field_name = {**payload, "event_id": f"n{index}", ADDRESS: CLIPBOARD}
            assert self.note(client.post("/live/event", json=planted_field_name, headers=auth)).status_code == 400
            wrong_values = {**payload, "event_id": ADDRESS}  # an address in an identifier
            assert self.note(client.post("/live/event", json=wrong_values, headers=auth)).status_code == 400
            wrong_kind = {**payload, "kind": SITE}
            assert self.note(client.post("/live/event", json=wrong_kind, headers=auth)).status_code in (400, 403)
        assert refused
        self.note(client.post("/live/event", json={**valid[1], "event_id": "x9", "task_id": ADDRESS}, headers=auth))
        self.note(client.post("/live/event", json={**valid[2], "event_id": "x8", "service_id": ADDRESS}, headers=auth))
        self.note(client.post("/live/event", json={**valid[2], "event_id": "x7", "list_version": SITE}, headers=auth))
        self.note(client.post("/live/event", json={**valid[0], "event_id": "x6", "reason": CLIPBOARD}, headers=auth))
        self.note(client.post("/live/event", json={"kind": "focus_interval", ADDRESS: [ANSWER, {CLIPBOARD: SITE}]},
                              headers=auth))
        self.note(client.post("/live/event", json=[ANSWER, CLIPBOARD], headers=auth))
        self.note(client.post("/live/event", data=f'{{"answer": "{ANSWER}", "url": "{ADDRESS}"'.encode(),
                              content_type="application/json", headers=auth))  # malformed JSON
        self.note(client.post("/live/event", data=(ANSWER + CLIPBOARD).encode() * 400,
                              content_type="application/json", headers=auth))  # oversize body
        self.note(client.post("/live/event", json=planted_event("paste_event", "o1"),
                              headers={"Authorization": f"Bearer {self.token}"}))  # no Origin
        self.note(client.post("/live/event", json=planted_event("paste_event", "o2"),
                              headers={"Origin": ADDRESS, "Authorization": f"Bearer {self.token}"}))  # wrong Origin
        self.note(client.post("/live/event", json=planted_event("paste_event", "o3"),
                              headers={**headers, "Authorization": f"Bearer {SITE}"}))  # unknown token
        self.note(client.post("/live/exchange", json={"code": ANSWER, "url": ADDRESS}, headers=headers))
        self.note(client.post("/live/exchange", json={"code": SITE}, headers=headers))
        self.note(client.post("/live/list-update", json={"list_version": SITE, "list_sha256": ADDRESS}, headers=auth))
        self.note(client.post("/live/list-update", json={"list_version": "v1", "list_sha256": SHA, "site": SITE},
                              headers=auth))
        self.note(client.get("/live/event?q=" + SITE, headers=auth))  # wrong method with a query string
        self.note(client.post("/live/" + SITE, json=planted_event("paste_event", "p1"), headers=auth))  # unknown path

    def form_fields(self, client: Any, form_token: str, task_id: str) -> None:
        self.note(client.post("/live/practice/submit", data={
            "task_id": task_id, "form_token": form_token, "answer": ANSWER, "clipboard": CLIPBOARD, "url": ADDRESS,
            "website": SITE}))
        self.note(client.post("/live/practice/submit", data={"task_id": ADDRESS, "form_token": form_token,
                                                             "answer": ANSWER}))
        self.note(client.post("/live/session/start", data={"form_token": form_token, "answer": ANSWER,
                                                           "url": ADDRESS, "website": SITE}))
        self.note(client.get(f"/live/practice?ai_tools={SITE}&copy_paste={ADDRESS}&outside_editor={ANSWER}"
                             f"&answer={CLIPBOARD}"))
        self.note(client.post("/live/practice/submit", data={"task_id": task_id, "answer": ANSWER}))  # no form token

    def collect_pages(self, client: Any, session_ref: str, form_token: str) -> None:
        self.note(client.post("/live/session/stop", data={"form_token": form_token, "answer": ANSWER}))
        for path in ("/live/practice", "/watch/live", f"/watch/live/{session_ref}",
                     f"/watch/live/{session_ref}/delete", f"/watch/live/{SITE}", f"/watch/live/{ADDRESS}",
                     "/watch/live?site=" + SITE + "&answer=" + ANSWER, "/live/practice/" + CLIPBOARD,
                     f"/watch/live/{session_ref}?url={ADDRESS}"):
            response = self.note(client.get(path))
            self.pages[path] = response_text(response)


@pytest.fixture
def journey(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> Journey:
    caplog.set_level(logging.DEBUG)
    run = Journey(tmp_path, monkeypatch)
    run.run()
    return run


@pytest.mark.parametrize("name", sorted(PLANTED))
def test_a_planted_value_appears_in_no_stored_file_or_file_name(journey: Journey, name: str) -> None:
    marker = MARKERS[list(PLANTED).index(name)]
    assert marker not in tree_text(journey.tmp_path).lower()


def test_the_sweep_stored_the_valid_events_and_the_planted_task_identifier_event(journey: Journey) -> None:
    events = list((journey.store / "events").rglob("*.json"))
    assert len(events) == 4  # ok1, ok2, ok3 and ok4; every refused request wrote nothing
    stored = [json.loads(path.read_text(encoding="utf-8")) for path in events]
    assert {item["event_id"] for item in stored} == {"ok1", "ok2", "ok3", "ok4"}
    assert any(item["observation"].get("service_id") == "listed-service-1" for item in stored)  # the owner's service


def test_no_response_body_header_or_error_message_repeats_a_planted_value(journey: Journey) -> None:
    assert len(journey.seen) > 40
    assert leaked("\n".join(journey.seen)) == []


def test_no_rendered_page_repeats_a_planted_value(journey: Journey) -> None:
    assert len(journey.pages) == 9
    for path, text in journey.pages.items():
        assert leaked(text) == [], path
    assert "answer length changed by" in journey.pages[f"/watch/live/{journey.session_ref}"]


def test_no_log_line_or_console_line_repeats_a_planted_value(journey: Journey, caplog: pytest.LogCaptureFixture,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    captured = capsys.readouterr()
    assert leaked(caplog.text + "\n".join(str(r.getMessage()) + str(r.args) + str(r.exc_text) for r in caplog.records)
                  + captured.out + captured.err) == []


def test_the_session_code_and_token_are_not_stored(journey: Journey) -> None:
    text = tree_text(journey.tmp_path)
    assert journey.code not in text and journey.token not in text


def test_no_planted_value_reaches_the_decision_folder(journey: Journey) -> None:
    decisions = journey.tmp_path / "decisions"
    assert not decisions.exists() or leaked(tree_text(decisions)) == []


# ---------------------------------------------------------------- extension-storage fixtures (the model of the logic)
SAVED = {"event_id": "ev-1", "start_ms": 1_000, "last_confirmed_ms": 6_000}


def planted_saved_states() -> list[dict[str, Any]]:
    extras = {"site": SITE, "url": ADDRESS, "title": ANSWER, "page_content": CLIPBOARD, "answer": ANSWER,
              "clipboard": CLIPBOARD, ADDRESS: SITE}
    return [
        {**SAVED, **extras, "kind": "focus", "reason": "window_blur"},
        {**SAVED, **extras, "kind": "service", "service_id": "listed-service-1"},
        {**SAVED, **extras, "kind": "focus", "reason": SITE},
        {**SAVED, **extras, "kind": "service", "service_id": ADDRESS},
        {**SAVED, **extras, "kind": ANSWER},
        {**SAVED, **extras, "event_id": ADDRESS, "kind": "focus", "reason": "window_blur"},
    ]


def test_a_saved_interval_state_never_carries_a_planted_value_into_its_payload() -> None:
    outputs = [model.cut_off_interval({"saved": saved}) for saved in planted_saved_states()]
    assert [o["ok"] for o in outputs] == [True, True, False, False, False, False]
    assert leaked(json.dumps(outputs)) == []


def test_service_matching_keeps_no_visited_site_when_nothing_matches() -> None:
    entries = [{"domain": "listed.example", "service_id": "listed-service-1"}]
    for site in (SITE, ADDRESS, ANSWER, SITE + ".listed.example", "www.listed.example"):
        outcome = model.match_service({"site": site, "entries": entries})
        assert outcome == {"matched": False, "service_id": None}
        assert leaked(json.dumps(outcome)) == []
    matched = model.match_service({"site": "LISTED.example", "entries": entries})
    assert matched == {"matched": True, "service_id": "listed-service-1"}


def test_a_saved_state_payload_that_reaches_the_receiver_stores_no_planted_value(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    saved = {**SAVED, "kind": "focus", "reason": "window_blur", "site": SITE, "url": ADDRESS, "answer": ANSWER}
    payload = model.cut_off_interval({"saved": saved})["payload"]
    assert leaked(json.dumps(payload)) == []
    response = rig.post(planted_event("focus_interval", "ev-1"))
    assert response.status == 400 and leaked(json.dumps(response.body)) == []
    assert leaked("\n".join(p.read_bytes().decode("utf-8", "replace") for p in rig.store.root.rglob("*") if p.is_file())) == []


# ---------------------------------------------------------------- Property 13 at the receiver, any kind, any planted text
SECRET_TEXT = st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=0x2FF, blacklist_categories=("Cs",)),
                      min_size=0, max_size=40)
FIELD_NAMES = st.sampled_from(EXTRA_FIELDS)
PLANT_PLACES = st.sampled_from(("extra_field", "task_id", "field_name", "nested"))


def store_text(root: Path) -> str:
    return "\n".join(str(p.relative_to(root)) + (p.read_bytes().decode("utf-8", "replace") if p.is_file() else "")
                     for p in sorted(root.rglob("*")))


@settings(max_examples=100, deadline=None)
@given(kind=st.sampled_from(sorted(KINDS)), secret=SECRET_TEXT, field=FIELD_NAMES, place=PLANT_PLACES)
def test_property_13_a_planted_secret_is_refused_or_never_stored(kind: str, secret: str, field: str, place: str) -> None:
    """Feature: live-activity-recorder, Property 13: Forbidden content never reaches a stored record.

    **Validates: Requirements 10.1, 10.2, 15.6**
    """
    marked = f"zqmark-{secret}"
    payload: dict[str, Any] = KINDS[kind]("e1")
    if place == "extra_field":
        payload[field or "extra"] = marked
    elif place == "field_name":
        payload[marked] = "value"
    elif place == "nested":
        payload[field or "extra"] = {"inner": [marked, {marked: marked}]}
    else:
        payload["task_id"] = marked
    with tempfile.TemporaryDirectory() as folder:
        rig = make_rig(Path(folder))
        response = rig.post(payload)
        assert "zqmark" not in json.dumps(response.body) and "zqmark" not in str(response.headers)
        if place != "task_id":
            assert response.status == 400  # the schema has no such field, so the payload is refused
            assert rig.store.read_events(SESSION_REF) == []
        assert "zqmark" not in store_text(rig.store.root)
        assert marked not in store_text(rig.store.root)

