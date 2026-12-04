"""Session protocol of the live recorder (live-activity-recorder, task 5.1).

A Session_Code is issued when the owner starts a Live_Session. It has at least 8 characters and at least 40 bits of
randomness, is valid for 5 minutes and exchanges once for a Session_Token. The token is valid for the 2-hour
Session_Lifetime and stops working when the session is stopped. Every session is an Own_Session. Focus Mode and
AI-Tool Mode are both off by default and are switched on one at a time through the unchanged Stage 6 activation
check, so the release gate stays in force.

The code and the token are held in memory only. They are never logged, written to a file or placed in an error
message: every refusal carries a fixed message that repeats no submitted value.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from annotation_autopsy.watch.formats import ActivationRecord, ReleaseEvidence
from annotation_autopsy.watch.observations import ObservationError, ProjectModes

CODE_VALID = timedelta(minutes=5)
SESSION_LIFETIME = timedelta(hours=2)
CODE_RANDOM_BYTES = 9  # 72 bits, 12 URL-safe characters
MODE_FOR_KIND = {"focus_interval": "focus_mode", "paste_event": "focus_mode", "service_match": "ai_tool_mode"}

REFUSE_EXCHANGE = "The session code was refused."
REFUSE_TOKEN = "The session token was refused."
REFUSE_MODE = "This signal is not switched on for the session."
REFUSE_OWN = "A live session can only be an own session."
REFUSE_ACTIVATION = "The mode could not be switched on."
REFUSE_UNKNOWN = "The session is not known."


class SessionError(Exception):
    """A session request is refused. The message is fixed and repeats no submitted value."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class SessionCode:
    code: str
    session_ref: str
    created_at: datetime
    expires_at: datetime
    used: bool = False

    def __repr__(self) -> str:  # keeps the code out of logs and tracebacks
        return "SessionCode(<hidden>)"


@dataclass
class SessionToken:
    token: str
    session_ref: str
    issued_at: datetime
    lifetime_ends_at: datetime
    valid: bool = True

    def __repr__(self) -> str:
        return "SessionToken(<hidden>)"


@dataclass
class LiveSessionState:
    session_ref: str
    own_session: bool
    started_at: datetime
    modes: ProjectModes = field(default_factory=ProjectModes)
    stopped_at: datetime | None = None


class SessionManager:
    """In-memory session protocol. The clock is injectable so tests control time."""

    def __init__(self, clock: Callable[[], datetime] = _utc_now) -> None:
        self._clock = clock
        self._sessions: dict[str, LiveSessionState] = {}
        self._codes: list[SessionCode] = []
        self._tokens: list[SessionToken] = []

    # ------------------------------------------------------------------ start and modes
    def start(self, session_ref: str, own_session: bool) -> SessionCode:
        """Open a session and issue its one Session_Code. Anything but an Own_Session is refused."""
        if own_session is not True:
            raise SessionError(REFUSE_OWN)
        if session_ref in self._sessions:
            raise SessionError(REFUSE_UNKNOWN)
        now = self._clock()
        self._sessions[session_ref] = LiveSessionState(session_ref, True, now)
        code = SessionCode(secrets.token_urlsafe(CODE_RANDOM_BYTES), session_ref, now, now + CODE_VALID)
        self._codes.append(code)
        return code

    def enable_mode(self, session_ref: str, activation: ActivationRecord, evidence: ReleaseEvidence | None) -> None:
        """Switch one mode on through the unchanged Stage 6 activation check. The other mode is untouched."""
        state = self._open_state(session_ref)
        try:
            state.modes.enable(activation, evidence)
        except ObservationError:
            raise SessionError(REFUSE_ACTIVATION) from None

    def mode_on(self, session_ref: str, mode: str) -> bool:
        state = self._sessions.get(session_ref)
        return bool(state and state.modes.enabled.get(mode, False))

    def modes_on(self, session_ref: str) -> dict[str, bool]:
        state = self._sessions.get(session_ref)
        return dict(state.modes.enabled) if state else {"focus_mode": False, "ai_tool_mode": False}

    def require_mode_for_kind(self, session_ref: str, kind: str) -> None:
        """Refuse an event whose mode is off."""
        mode = MODE_FOR_KIND.get(kind) if isinstance(kind, str) else None
        if mode is None or not self.mode_on(session_ref, mode):
            raise SessionError(REFUSE_MODE)

    # ------------------------------------------------------------------ exchange and token
    def exchange(self, code: str) -> SessionToken:
        """Exchange a fresh code once. A used, expired or unknown code is refused with a fixed message."""
        now = self._clock()
        found: SessionCode | None = None
        if isinstance(code, str):
            for candidate in self._codes:
                if secrets.compare_digest(candidate.code.encode(), code.encode("utf-8", "replace")):
                    found = candidate
        if found is None or found.used or now >= found.expires_at:
            raise SessionError(REFUSE_EXCHANGE)
        state = self._sessions.get(found.session_ref)
        if state is None or state.stopped_at is not None:
            raise SessionError(REFUSE_EXCHANGE)
        found.used = True
        token = SessionToken(secrets.token_urlsafe(32), found.session_ref, now, now + SESSION_LIFETIME)
        self._tokens.append(token)
        return token

    def session_for_token(self, token: str) -> str:
        """Return the session reference of a valid token of an open session within its lifetime."""
        now = self._clock()
        if isinstance(token, str):
            for candidate in self._tokens:
                if secrets.compare_digest(candidate.token.encode(), token.encode("utf-8", "replace")):
                    state = self._sessions.get(candidate.session_ref)
                    if (candidate.valid and now < candidate.lifetime_ends_at and state is not None
                            and state.stopped_at is None):
                        return candidate.session_ref
        raise SessionError(REFUSE_TOKEN)

    # ------------------------------------------------------------------ stop
    def stop(self, session_ref: str) -> datetime:
        """Stop a session once. Its tokens stop working at once."""
        state = self._open_state(session_ref)
        state.stopped_at = self._clock()
        for token in self._tokens:
            if token.session_ref == session_ref:
                token.valid = False
        return state.stopped_at

    def is_open(self, session_ref: str) -> bool:
        state = self._sessions.get(session_ref)
        return state is not None and state.stopped_at is None

    def _open_state(self, session_ref: str) -> LiveSessionState:
        state = self._sessions.get(session_ref)
        if state is None or state.stopped_at is not None:
            raise SessionError(REFUSE_UNKNOWN)
        return state
