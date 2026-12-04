"""Session protocol tests (Requirements 2.1, 2.2, 2.7, 8.3 to 8.6, 8.13, 8.15, 15.8, 15.10). Made-up data only."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live import session as session_module
from annotation_autopsy.app.live.session import (
    CODE_VALID, REFUSE_EXCHANGE, SESSION_LIFETIME, SessionError, SessionManager,
)
from annotation_autopsy.watch.formats import ReleaseEvidence
from tests.fixtures.watch_observations import activation, evidence
from tests.watch.test_formats import release

REF = "a" * 64
T0 = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def fresh() -> tuple[SessionManager, Clock]:
    clock = Clock()
    return SessionManager(clock), clock


def test_code_has_enough_length_and_entropy() -> None:
    manager, _ = fresh()
    code = manager.start(REF, True)
    assert len(code.code) >= 8
    assert session_module.CODE_RANDOM_BYTES * 8 >= 40
    assert code.expires_at - code.created_at == CODE_VALID == timedelta(minutes=5)


def test_fresh_code_exchanges_once() -> None:
    manager, _ = fresh()
    code = manager.start(REF, True)
    token = manager.exchange(code.code)
    assert manager.session_for_token(token.token) == REF
    with pytest.raises(SessionError) as err:
        manager.exchange(code.code)
    assert str(err.value) == REFUSE_EXCHANGE


def test_expired_and_unknown_codes_refused_with_fixed_message() -> None:
    manager, clock = fresh()
    code = manager.start(REF, True)
    with pytest.raises(SessionError) as unknown:
        manager.exchange("not-a-code-value")
    clock.now = T0 + CODE_VALID
    with pytest.raises(SessionError) as expired:
        manager.exchange(code.code)
    assert str(unknown.value) == str(expired.value) == REFUSE_EXCHANGE
    assert "not-a-code-value" not in str(unknown.value) and code.code not in str(expired.value)


def test_non_string_code_refused() -> None:
    manager, _ = fresh()
    manager.start(REF, True)
    with pytest.raises(SessionError):
        manager.exchange(None)  # type: ignore[arg-type]


def test_only_own_session_can_start() -> None:
    manager, _ = fresh()
    with pytest.raises(SessionError):
        manager.start(REF, False)


def test_modes_off_by_default_and_events_refused() -> None:
    manager, _ = fresh()
    manager.start(REF, True)
    assert manager.modes_on(REF) == {"focus_mode": False, "ai_tool_mode": False}
    for kind in ("focus_interval", "paste_event", "service_match", "unknown"):
        with pytest.raises(SessionError):
            manager.require_mode_for_kind(REF, kind)


@settings(max_examples=20, deadline=None)
@given(focus=st.booleans(), ai=st.booleans())
def test_modes_are_independent(focus: bool, ai: bool) -> None:
    manager, _ = fresh()
    manager.start(REF, True)
    if focus:
        manager.enable_mode(REF, activation("focus_mode"), evidence("focus_mode"))
    if ai:
        manager.enable_mode(REF, activation("ai_tool_mode"), evidence("ai_tool_mode"))
    assert manager.modes_on(REF) == {"focus_mode": focus, "ai_tool_mode": ai}
    for kind, on in (("focus_interval", focus), ("paste_event", focus), ("service_match", ai)):
        if on:
            manager.require_mode_for_kind(REF, kind)
        else:
            with pytest.raises(SessionError):
                manager.require_mode_for_kind(REF, kind)


def test_real_worker_activation_stays_blocked_by_release_gate() -> None:
    manager, _ = fresh()
    manager.start(REF, True)
    incomplete = ReleaseEvidence.model_validate(
        release(mode="focus_mode", release_evidence_ref="3" * 64, project_ref="2" * 64, legal_review_ref=None))
    with pytest.raises(SessionError):
        manager.enable_mode(REF, activation("focus_mode"), incomplete)
    with pytest.raises(SessionError):
        manager.enable_mode(REF, activation("focus_mode"), None)
    assert manager.modes_on(REF)["focus_mode"] is False


def test_token_stops_after_stop() -> None:
    manager, _ = fresh()
    token = manager.exchange(manager.start(REF, True).code)
    manager.stop(REF)
    assert not manager.is_open(REF)
    with pytest.raises(SessionError):
        manager.session_for_token(token.token)


def test_token_stops_after_lifetime() -> None:
    manager, clock = fresh()
    token = manager.exchange(manager.start(REF, True).code)
    clock.now = T0 + SESSION_LIFETIME - timedelta(seconds=1)
    assert manager.session_for_token(token.token) == REF
    clock.now = T0 + SESSION_LIFETIME
    with pytest.raises(SessionError):
        manager.session_for_token(token.token)


def test_unknown_token_refused() -> None:
    manager, _ = fresh()
    manager.start(REF, True)
    with pytest.raises(SessionError):
        manager.session_for_token("nothing")


def test_code_and_token_stay_out_of_logs_repr_and_errors(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    manager, _ = fresh()
    code = manager.start(REF, True)
    token = manager.exchange(code.code)
    errors: list[str] = []
    for call in (lambda: manager.exchange(code.code), lambda: manager.session_for_token("x" + token.token)):
        with pytest.raises(SessionError) as err:
            call()
        errors.append(str(err.value))
    shown = " ".join(errors + [repr(code), repr(token), caplog.text])
    assert code.code not in shown and token.token not in shown
