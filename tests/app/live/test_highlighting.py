"""Property 14: highlighting follows Task_Expectation only.

Feature: live-activity-recorder, Property 14. **Validates: Requirements 12.3, 12.4, 12.5**
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.translate import translate_event
from annotation_autopsy.app.live.view import event_rows
from tests.app.live.translate_helpers import SESSION_REF, focus_payloads, paste_payloads, refs, service_payloads
from tests.app.live.test_translate_expectation import switches

SWITCH = st.sampled_from(["true", "false", "unknown"])
PAYLOADS = st.one_of(focus_payloads(), service_payloads(), paste_payloads())
TASK = "practice"


def with_task(payload: dict) -> dict:
    return payload | {"task_id": TASK}


@settings(max_examples=200, deadline=None)
@given(PAYLOADS, SWITCH, SWITCH, SWITCH, st.booleans())
def test_a_row_is_highlighted_if_and_only_if_its_expectation_is_not_expected(payload: dict, ai: str, paste: str, outside: str, with_switches: bool) -> None:
    envelope = translate_event(with_task(payload), session_ref=SESSION_REF, refs=refs(),
                               switches=switches(ai, paste, outside) if with_switches else None)
    (row,) = event_rows([envelope])
    expectation = envelope.observation.task_expectation
    assert row.highlight == (expectation == "not_expected")
    assert row.label == {"expected": "allowed", "not_expected": "not_allowed"}.get(expectation, "unknown")


@settings(max_examples=100, deadline=None)
@given(st.lists(PAYLOADS, min_size=1, max_size=6, unique_by=lambda p: p["event_id"]), SWITCH, SWITCH, SWITCH)
def test_highlighting_ignores_duration_kind_count_and_neighbours(payloads: list[dict], ai: str, paste: str, outside: str) -> None:
    values = switches(ai, paste, outside)
    envelopes = [translate_event(with_task(p), session_ref=SESSION_REF, refs=refs(), switches=values) for p in payloads]
    together = {r.sort_key[1]: r.highlight for r in event_rows(envelopes)}
    for envelope in envelopes:  # the same event on its own gives the same highlight
        (alone,) = event_rows([envelope])
        assert together[envelope.envelope_ref] == alone.highlight == (envelope.observation.task_expectation == "not_expected")
    assert sum(together.values()) == sum(e.observation.task_expectation == "not_expected" for e in envelopes)


import html as html_lib  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

from tests.app.live.page_helpers import open_app, payload, seed  # noqa: E402
from tests.app.live.page_helpers import switches as page_switches  # noqa: E402
from tests.app.live.test_practice_wiring import APPROVED  # noqa: E402


@pytest.mark.parametrize(("ai", "flagged"), [("false", True), ("true", False), ("unknown", False)])
def test_rendered_page_marks_only_a_not_allowed_event_in_text_and_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ai: str, flagged: bool) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("service_match")], task_switches=page_switches(ai=ai))
    raw = client.get(f"/watch/live/{ref}").get_data(as_text=True)
    text = html_lib.unescape(raw)
    assert ("timeline-flagged" in raw) == flagged
    assert (APPROVED.render("live.label.marker") in text) == flagged
    assert (APPROVED.render("live.label.not_allowed") in text) == flagged  # the label is text, not colour alone
