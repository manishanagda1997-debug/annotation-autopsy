"""The Live_Receiver: framework-free handlers for exchange, event and list update (live-activity-recorder, task 6.1).

Checks run in a fixed order and each failure stops before the next check: path, method, Origin (before the body is
read), body size, token, event rate, mode, Event_Id idempotence, translation, list registration, store write. The
token is resolved before the rate check because the rate limit is per session and an unknown token has no session.

Every refusal carries a fixed message that repeats no submitted value, not even a field name. No cross-origin
permission header is ever set. The receiver never deletes a file.
"""

from __future__ import annotations

import json
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from annotation_autopsy.app.live.service_match import ServiceRegistry
from annotation_autopsy.app.live.session import SessionError, SessionManager
from annotation_autopsy.app.live.store import LiveStore, StoreError
from annotation_autopsy.app.live.translate import TranslationError, translate_event
from annotation_autopsy.watch.formats import TaskSwitches
from annotation_autopsy.watch.identity import References

MAX_BODY_BYTES = 8 * 1024
MAX_EVENTS_PER_MINUTE = 120
RATE_WINDOW_S = 60.0

PATH_EXCHANGE = "/live/exchange"
PATH_EVENT = "/live/event"
PATH_LIST_UPDATE = "/live/list-update"
PATHS = (PATH_EXCHANGE, PATH_EVENT, PATH_LIST_UPDATE)

REFUSE_PATH = "The request path is not known."
REFUSE_METHOD = "The request method is not allowed."
REFUSE_ORIGIN = "The request origin is not accepted."
REFUSE_SIZE = "The request body is too large."
REFUSE_RATE = "The event rate limit is reached."
REFUSE_BODY = "The request body is not valid."
REFUSE_EVENT = "The event is not valid."
REFUSE_LIST = "The service list version is not registered."
REFUSE_STORE = "The event could not be stored. Try again."

_STATUS = {REFUSE_PATH: 404, REFUSE_METHOD: 405, REFUSE_ORIGIN: 403, REFUSE_SIZE: 413, REFUSE_RATE: 429,
           REFUSE_BODY: 400, REFUSE_EVENT: 400, REFUSE_LIST: 409, REFUSE_STORE: 503}


@dataclass(frozen=True)
class Request:
    """A parsed request. ``read_body`` is called only after the Origin check has passed."""

    method: str
    path: str
    origin: str | None
    token: str | None
    content_length: int | None
    read_body: Callable[[], bytes]


@dataclass(frozen=True)
class Response:
    status: int
    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)


def _refuse(message: str, status: int | None = None) -> Response:
    return Response(status or _STATUS.get(message, 400), {"status": "refused", "message": message})


class _Refusal(Exception):
    def __init__(self, response: Response) -> None:
        self.response = response


class LiveReceiver:
    """Handles the three accepted requests for the open sessions of one App run."""

    def __init__(self, *, sessions: SessionManager, store: LiveStore, refs: References, extension_origin: str,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._sessions = sessions
        self._store = store
        self._refs = refs
        self._origin = extension_origin
        self._clock = clock
        self._windows: dict[str, deque[float]] = {}
        self._seen: dict[tuple[str, str], dict[str, Any]] = {}
        self._registries: dict[str, ServiceRegistry] = {}
        self._switches: dict[str, TaskSwitches] = {}

    # ------------------------------------------------------------------ per-session state
    def set_switches(self, session_ref: str, switches: TaskSwitches | None) -> None:
        """Set the Task_Switches the receiver uses for ``task_expectation``. ``None`` removes them."""
        if switches is None:
            self._switches.pop(session_ref, None)
        else:
            self._switches[session_ref] = switches

    def _is_practice_task(self, session_ref: str, task_ref: str | None) -> bool:
        """True only when ``task_ref`` names the Practice_Task_Page whose Task_Switches the session currently holds."""
        switches = self._switches.get(session_ref)
        return switches is not None and task_ref is not None and task_ref == switches.task_ref

    def registry(self, session_ref: str) -> ServiceRegistry:
        return self._registries.setdefault(session_ref, ServiceRegistry())

    # ------------------------------------------------------------------ entry point
    def handle(self, request: Request) -> Response:
        try:
            handler = self._route(request)
            self._check_origin(request)
            body = self._read(request)
            return handler(request, body)
        except _Refusal as refusal:
            return refusal.response

    def _route(self, request: Request) -> Callable[[Request, bytes], Response]:
        routes = {PATH_EXCHANGE: self._exchange, PATH_EVENT: self._event, PATH_LIST_UPDATE: self._list_update}
        handler = routes.get(request.path) if isinstance(request.path, str) else None
        if handler is None:
            raise _Refusal(_refuse(REFUSE_PATH))
        if request.method != "POST":
            raise _Refusal(_refuse(REFUSE_METHOD))
        return handler

    def _check_origin(self, request: Request) -> None:
        if not isinstance(request.origin, str) or request.origin != self._origin:
            raise _Refusal(_refuse(REFUSE_ORIGIN))

    def _read(self, request: Request) -> bytes:
        if request.content_length is not None and request.content_length > MAX_BODY_BYTES:
            raise _Refusal(_refuse(REFUSE_SIZE))
        data = request.read_body()
        if len(data) > MAX_BODY_BYTES:
            raise _Refusal(_refuse(REFUSE_SIZE))
        return data

    @staticmethod
    def _json_object(data: bytes) -> dict[str, Any]:
        try:
            parsed = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise _Refusal(_refuse(REFUSE_BODY)) from None
        if not isinstance(parsed, dict):
            raise _Refusal(_refuse(REFUSE_BODY))
        return parsed

    # ------------------------------------------------------------------ exchange
    def _exchange(self, request: Request, data: bytes) -> Response:
        body = self._json_object(data)
        code = body.get("code")
        if set(body) != {"code"} or not isinstance(code, str):
            raise _Refusal(_refuse(REFUSE_BODY))
        try:
            token = self._sessions.exchange(code)
        except SessionError as error:
            raise _Refusal(_refuse(str(error), 403)) from None
        return Response(200, {"status": "ok", "session_token": token.token, "session_ref": token.session_ref})

    # ------------------------------------------------------------------ shared token check
    def _session_for(self, request: Request) -> str:
        try:
            return self._sessions.session_for_token(request.token if isinstance(request.token, str) else "")
        except SessionError as error:
            raise _Refusal(_refuse(str(error), 401)) from None

    # ------------------------------------------------------------------ list update
    def _list_update(self, request: Request, data: bytes) -> Response:
        session_ref = self._session_for(request)
        body = self._json_object(data)
        if set(body) != {"list_version", "list_sha256"} or not self.registry(session_ref).register(
                body["list_version"], body["list_sha256"]):
            raise _Refusal(_refuse(REFUSE_BODY))
        return Response(200, {"status": "ok"})

    # ------------------------------------------------------------------ event
    def _rate_check(self, session_ref: str) -> None:
        now = self._clock()
        window = self._windows.setdefault(session_ref, deque())
        while window and now - window[0] >= RATE_WINDOW_S:
            window.popleft()
        if len(window) >= MAX_EVENTS_PER_MINUTE:
            raise _Refusal(_refuse(REFUSE_RATE))
        window.append(now)

    def _event(self, request: Request, data: bytes) -> Response:
        session_ref = self._session_for(request)
        self._rate_check(session_ref)
        payload = self._json_object(data)
        try:
            self._sessions.require_mode_for_kind(session_ref, payload.get("kind"))  # type: ignore[arg-type]
        except SessionError as error:
            raise _Refusal(_refuse(str(error), 403)) from None
        event_id = payload.get("event_id")
        if isinstance(event_id, str) and (session_ref, event_id) in self._seen:
            return Response(200, self._seen[(session_ref, event_id)])
        try:
            envelope = translate_event(payload, session_ref=session_ref, refs=self._refs,
                                       switches=self._switches.get(session_ref))
        except TranslationError:
            raise _Refusal(_refuse(REFUSE_EVENT)) from None
        observation = envelope.observation
        if observation.kind == "paste_event" and not self._is_practice_task(session_ref, observation.task_ref):
            raise _Refusal(_refuse(REFUSE_EVENT))  # Requirement 6.7
        if observation.kind == "service_match" and not self.registry(session_ref).is_registered(
                observation.list_version, observation.list_sha256):
            raise _Refusal(_refuse(REFUSE_LIST))
        # "confirmed" is the receipt the extension waits for before it removes a recovered interval (Requirement 7.7).
        # An incomplete interval keeps its stored end, which equals the Last_Confirmed_Time; no end is invented.
        result = {"status": "stored", "confirmed": True, "envelope_ref": envelope.envelope_ref,
                  "complete": envelope.complete, "last_confirmed_at": envelope.last_confirmed_at}
        try:
            self._store.add_event(envelope)
        except StoreError as error:
            if "already exists" not in str(error):
                raise _Refusal(_refuse(REFUSE_STORE)) from None
        self._seen[(session_ref, envelope.event_id)] = result
        return Response(200, result)
