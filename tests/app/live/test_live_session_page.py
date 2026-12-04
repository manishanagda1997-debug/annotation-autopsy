"""Live_Session_Page content (live-activity-recorder, task 9.4). Made-up data only."""

from __future__ import annotations

import html as html_lib
import re
from pathlib import Path

import pytest

from tests.app.live.page_helpers import open_app, payload, seed, switches
from tests.app.live.test_practice_wiring import APPROVED


def page_text(client, path: str) -> str:  # noqa: ANN001
    return html_lib.unescape(client.get(path).get_data(as_text=True))


def test_no_session_shows_the_pending_state_and_no_figure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, _, _ = open_app(tmp_path, monkeypatch)
    text = page_text(client, "/watch/live")
    assert APPROVED.render("live.page.none_yet") in text and "<table" not in text
    assert not re.search(r"\d+ events recorded", text)


def test_events_appear_in_time_order_with_labels_and_meaning_sentences(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event", 30), payload("focus_interval", 10), payload("service_match", 20)],
               task_switches=switches(ai="false", paste="true", outside="true"))
    text = page_text(client, f"/watch/live/{ref}")
    order = [text.index(APPROVED.render(key, **values)) for key, values in (
        ("live.event.window_blur", {}), ("live.event.service", {"service": "listed-service-1"}),
        ("live.event.paste", {"change": "+6", "before": 3, "after": 9}))]
    assert order == sorted(order)
    assert "2026-12-04 10:10:00 UTC" in text and "2026-12-04 10:10:10 UTC" in text and "10.0 s" in text
    for family in ("focus", "service", "paste"):
        assert APPROVED.render(f"live.event.supports.{family}") in text
        assert APPROVED.render(f"live.event.cannot.{family}") in text
    # focus: outside editor allowed -> allowed; service: AI tools false -> not allowed; paste: copy-paste expected -> allowed
    assert text.count(APPROVED.render("live.label.allowed")) == 2 and text.count(APPROVED.render("live.label.not_allowed")) == 1


def test_a_paste_states_the_length_change_and_never_claims_a_pasted_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event", 1, character_count_before=9, character_count_after=3)])
    text = page_text(client, f"/watch/live/{ref}")
    assert "answer length changed by -6 characters (from 9 to 3)" in text
    assert "characters pasted" not in text.lower() and "pasted characters" not in text.lower()


def test_an_incomplete_interval_shows_last_confirmed_time_and_no_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("focus_interval", 5, complete=False)])
    text = page_text(client, f"/watch/live/{ref}")
    assert APPROVED.render("live.event.end_unknown", time="2026-12-04 10:05:10 UTC") in text
    assert "end not known, last confirmed at 2026-12-04 10:05:10 UTC" in text
    assert text.count("2026-12-04 10:05:10 UTC") == 1  # only inside the end-not-known sentence, never as a confirmed end


def test_each_signal_shows_one_status_and_a_disabled_mode_is_never_none_observed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event")], modes=["focus_mode"])
    text = page_text(client, f"/watch/live/{ref}")
    assert text.count(APPROVED.render("live.page.status.recorded")) == 1  # paste
    assert text.count(APPROVED.render("live.page.status.none_observed")) == 2  # page hidden and window blur
    assert text.count(APPROVED.render("live.page.status.disabled")) == 1  # service, AI_Tool_Mode is off


def test_page_has_no_alert_score_flag_or_link_to_outcome_feedback_or_rule_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event"), payload("service_match", 2)], task_switches=switches(ai="false", paste="false"))
    for path in ("/watch/live", f"/watch/live/{ref}"):
        raw = client.get(path).get_data(as_text=True)
        hrefs = re.findall(r'href="([^"]*)"', raw.split('<main id="main"', 1)[1])
        # "/watch" is the section back link (app-results task 12), not an outcome, feedback or rule review link.
        assert all(h == "/watch" or h.startswith(("/live/", "/watch/live")) for h in hrefs), hrefs
        body = raw.split('<main id="main"', 1)[1].lower()
        assert not any(word in body for word in ("rule-review", "rule review", "/results/", "suspicious", "alert(", "score:", "risk"))
        assert "http://" not in body and "https://" not in body


def test_service_row_names_only_the_listed_service_identifier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("service_match")])
    text = page_text(client, f"/watch/live/{ref}")
    assert "listed-service-1" in text and not re.search(r"\b[a-z0-9-]+\.(com|org|net|io)\b", text)


def test_the_page_states_the_owner_session_and_that_a_person_decides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [])
    text = page_text(client, f"/watch/live/{ref}")
    assert APPROVED.render("live.page.own_marker") in text and APPROVED.render("live.page.person_decides") in text
    assert APPROVED.render("live.page.no_events") in text
