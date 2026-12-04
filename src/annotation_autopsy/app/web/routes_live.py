"""Live recorder routes (live-activity-recorder, task 9.2).

Three receiver routes for the extension (exchange, event, list-update), the practice page and its submit route, and the
session start and stop routes. The receiver routes hand every request to the framework-free ``LiveReceiver`` and send no
cross-origin permission header; they carry no form token because the extension does not post forms, and they are guarded
by the receiver's own Origin, Session_Token and body checks. Every other route is a browser form with the app's form
token. A page that needs wording that is not approved shows the pending state, through the app's pending-wording handler.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, Flask, abort, current_app, jsonify, make_response, render_template, request
from flask.typing import ResponseReturnValue

from annotation_autopsy.app.live.config import LiveConfig
from annotation_autopsy.app.live.evidence import build_activation_source
from annotation_autopsy.app.live.practice import (
    SWITCH_FIELDS,
    SWITCH_VALUES,
    PracticeAttempt,
    is_attempt_id,
    open_attempt,
    read_switch_values,
    stamp,
    submit_attempt,
)
from annotation_autopsy.app.live.receiver import MAX_BODY_BYTES, PATHS, LiveReceiver, Request
from annotation_autopsy.app.live.session import SessionError, SessionManager
from annotation_autopsy.app.live.store import LiveStore, StoreError
from annotation_autopsy.app.live.translate import SALT_ENV_NAME, TranslationError, references_from_environment
from annotation_autopsy.app.live.view import event_rows, signal_statuses, utc_text
from annotation_autopsy.app.web.forms import EXEMPT_KEY
from annotation_autopsy.app.web.layout import STATE_KEY, page
from annotation_autopsy.watch.formats import LIMITATION_STATEMENT, ActivationRecord, ReleaseEvidence

blueprint = Blueprint("live_pages", __name__)
SESSION_REF = re.compile(r"^[0-9a-f]{64}$")
RUNTIME_KEY = "autopsy_live_runtime"
MODES = ("focus_mode", "ai_tool_mode")
# (signal text key, the mode that switches it on)
SIGNALS = (("live.practice.signal.page_hidden", "focus_mode"), ("live.practice.signal.window_blur", "focus_mode"),
           ("live.practice.signal.paste", "focus_mode"), ("live.practice.signal.service", "ai_tool_mode"))
REFUSE_UNAVAILABLE = "Live recording is not available."
RECEIVER_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]

# Where the owner's release evidence for one mode comes from. The app has no built-in source: until the owner supplies
# one, no mode can be switched on, and the Stage 6 release check is never bypassed.
ActivationSource = Callable[[str], "tuple[ActivationRecord, ReleaseEvidence | None] | None"]


@dataclass
class LiveRuntime:
    """The live parts of one App run. Holds no Session_Code and no Session_Token apart from the session manager's own."""

    config: LiveConfig
    refs: Any  # a `watch.identity.References`; held as Any so the web layer imports only the Stage 6 contracts
    store: LiveStore
    sessions: SessionManager
    receiver: LiveReceiver
    activation_source: ActivationSource | None = None
    current_session: str | None = None
    attempt: PracticeAttempt | None = None
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)


def install(app: Flask) -> None:
    """Exempt the three receiver paths from the form token. They are guarded by the receiver's own checks."""
    app.extensions.setdefault(EXEMPT_KEY, set()).update(PATHS)


def runtime_for(app: Flask) -> tuple[LiveRuntime | None, str | None]:
    """The live runtime, or ``(None, key)`` where ``key`` names the pending sentence. A failure is never cached."""
    runtime = app.extensions.get(RUNTIME_KEY)
    if runtime is not None:
        return runtime, None
    config = app.extensions[STATE_KEY]["config"].live
    if config is None:
        return None, "live.pending.not_set_up"
    try:
        refs = references_from_environment({SALT_ENV_NAME: os.environ.get(config.salt_env_name, "")})
    except TranslationError:
        return None, "live.pending.no_salt"
    store = LiveStore(root=config.store_path, repo_root=config.repo_root)
    try:
        store.check()
    except StoreError:
        return None, "live.pending.store_unavailable"
    sessions = SessionManager()
    receiver = LiveReceiver(sessions=sessions, store=store, refs=refs, extension_origin=config.extension_origin)
    runtime = LiveRuntime(config, refs, store, sessions, receiver)
    if config.own_session_evidence is not None:  # without the owner's file the app keeps no source and every mode stays off
        runtime.activation_source = build_activation_source(config.own_session_evidence, config.repo_root)
    app.extensions[RUNTIME_KEY] = runtime
    return runtime, None


def _runtime() -> tuple[LiveRuntime | None, str | None]:
    return runtime_for(current_app)  # type: ignore[arg-type]


def _texts() -> tuple[Any, Any]:  # (results catalogue, live catalogue)
    config = current_app.extensions[STATE_KEY]["config"]
    return config.results_catalogue, config.live_catalogue


def _session_open(runtime: LiveRuntime) -> bool:
    return runtime.current_session is not None and runtime.sessions.is_open(runtime.current_session)


# ---------------------------------------------------------------- receiver routes (called by the extension only)
def _bearer() -> str | None:
    header = request.headers.get("Authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() if scheme == "Bearer" and value.strip() else None


def _receive() -> ResponseReturnValue:
    runtime, _ = _runtime()
    if runtime is None:
        return make_response(jsonify({"status": "refused", "message": REFUSE_UNAVAILABLE}), 503)
    result = runtime.receiver.handle(Request(
        method=request.method, path=request.path, origin=request.headers.get("Origin"), token=_bearer(),
        content_length=request.content_length, read_body=lambda: request.stream.read(MAX_BODY_BYTES + 1)))
    response = make_response(jsonify(result.body), result.status)
    for name, value in result.headers.items():
        response.headers[name] = value
    return response


for _path in PATHS:
    blueprint.add_url_rule(_path, endpoint=f"receive{_path.replace('/', '_')}", view_func=_receive, methods=RECEIVER_METHODS)


# ---------------------------------------------------------------- practice page
def _context(runtime: LiveRuntime | None, pending: str | None, **extra: object) -> dict[str, object]:
    results_text, live = _texts()
    modes = runtime.sessions.modes_on(runtime.current_session) if runtime and _session_open(runtime) and runtime.current_session \
        else {mode: False for mode in MODES}
    values = {form: getattr(runtime.attempt.switches, field) for field, form in SWITCH_FIELDS} \
        if runtime and runtime.attempt else {form: "unknown" for _field, form in SWITCH_FIELDS}
    base: dict[str, object] = {
        "text": results_text, "live": live, "pending_text": live.render(pending) if pending else None,
        "attempt": runtime.attempt if runtime else None, "modes": modes, "modes_order": MODES, "signals": SIGNALS,
        "switch_rows": [(form, f"live.practice.switch.{form}") for _field, form in SWITCH_FIELDS],
        "switch_values": SWITCH_VALUES, "values": values,
        "submitted": False,
    }
    return base | extra | page(current_app, "results", "title.select") | {"page_title": live.render("live.title.practice")}


def _render(runtime: LiveRuntime | None, pending: str | None, **extra: object) -> str:
    if runtime is not None and runtime.attempt is None:  # a page without an attempt still needs one for its form
        try:
            runtime.attempt = open_attempt(runtime.store, runtime.refs, read_switch_values({}), runtime.now())
        except StoreError:
            runtime, pending = None, "live.pending.store_unavailable"
    return render_template("live_practice.html", **_context(runtime, pending, **extra))


@blueprint.get("/live/practice")
def practice() -> str:
    runtime, pending = _runtime()
    if runtime is None:
        return _render(None, pending)
    try:
        runtime.attempt = open_attempt(runtime.store, runtime.refs, read_switch_values(request.args), runtime.now())
    except StoreError:
        return _render(None, "live.pending.store_unavailable")
    if _session_open(runtime) and runtime.current_session:
        runtime.receiver.set_switches(runtime.current_session, runtime.attempt.switches)
    return _render(runtime, None)


@blueprint.post("/live/practice/submit")
def practice_submit() -> str:
    runtime, pending = _runtime()
    if runtime is None:
        return _render(None, pending)
    task_id = request.form.get("task_id", "")
    if not is_attempt_id(task_id):
        abort(400)
    try:
        submit_attempt(runtime.store, runtime.refs, task_id, runtime.now())
    except StoreError:
        abort(409)
    return _render(runtime, None, submitted=True)



# ---------------------------------------------------------------- Live_Session_Page, session start and stop
def _stored_modes(modes: list[str], live: Any) -> str:
    names = [live.render(f"live.practice.mode.{mode}") for mode in modes]
    return ", ".join(names) if names else live.render("live.page.modes_none")


def _session_context(runtime: LiveRuntime | None, pending: str | None, session_ref: str | None = None, **extra: object) -> dict[str, object]:
    """Everything live_session.html needs. It only reads the Live_Store; no file is written."""
    results_text, live = _texts()
    base: dict[str, object] = {
        "text": results_text, "live": live, "pending_text": live.render(pending) if pending else None,
        "session_open": bool(runtime and _session_open(runtime)), "current_ref": runtime.current_session if runtime else None,
        "modes_order": MODES, "limitation": LIMITATION_STATEMENT, "notices": [], "code": None, "expires": None,
        "sessions": [], "session": None, "rows": [], "statuses": [], "error_check": None, "delete_allowed": False,
    }
    if runtime is not None and pending is None:
        base |= _stored_state(runtime, live, session_ref)
    return base | extra | page(current_app, "results", "title.select") | {"page_title": live.render("live.title.session")}


def _stored_state(runtime: LiveRuntime, live: Any, session_ref: str | None) -> dict[str, object]:
    """The sessions list, or one session with its rows. A record that fails validation gives a named check and no event."""
    if session_ref is None:
        try:
            listed = runtime.store.list_sessions()
        except StoreError:
            return {"error_check": "live.page.check.sessions"}
        return {"sessions": [
            {"ref": s.session_ref, "start": utc_text(s.started_at), "count": s.event_count, "is_open": s.stopped_at is None}
            for s in reversed(listed)]}
    try:
        index = runtime.store.read_session(session_ref)
    except StoreError as error:
        if "does not exist" in str(error):
            abort(404)
        return {"error_check": "live.page.check.sessions"}
    is_open = index.stopped_at is None
    shown = {"ref": index.session_ref, "start": utc_text(index.started_at), "count": index.event_count, "is_open": is_open,
             "modes": _stored_modes(list(index.modes_on), live)}
    try:
        rows = event_rows(runtime.store.read_events(session_ref))
    except StoreError:
        return {"session": shown, "error_check": "live.page.check.events"}
    return {"session": shown, "rows": rows, "statuses": signal_statuses(list(index.modes_on), rows),
            "delete_allowed": not is_open and not (runtime.current_session == session_ref)}


def _session_page(runtime: LiveRuntime | None, pending: str | None, session_ref: str | None = None, status: int = 200,
                  **extra: object) -> tuple[str, int]:
    return render_template("live_session.html", **_session_context(runtime, pending, session_ref, **extra)), status


@blueprint.get("/watch/live")
def session_index() -> tuple[str, int]:
    runtime, pending = _runtime()
    return _session_page(runtime, pending)


@blueprint.get("/watch/live/<session_ref>")
def session_detail(session_ref: str) -> tuple[str, int]:
    if not SESSION_REF.match(session_ref):
        abort(404)
    runtime, pending = _runtime()
    return _session_page(runtime, pending, session_ref)


@blueprint.post("/live/session/start")
def session_start() -> tuple[str, int]:
    runtime, pending = _runtime()
    if runtime is None:
        return _session_page(None, pending)
    _, live = _texts()
    if request.form.get("own_session") != "yes":
        return _session_page(runtime, None, notices=[live.render("live.session.own_required")])
    if _session_open(runtime):
        return _session_page(runtime, None, notices=[live.render("live.session.start_failed")])
    try:
        runtime.store.check()
        session_ref = runtime.refs.ref("project", f"live-session/{secrets.token_hex(16)}")
        code = runtime.sessions.start(session_ref, True)
    except (SessionError, StoreError):
        return _session_page(runtime, None, notices=[live.render("live.session.start_failed")])
    enabled, notices = _enable_modes(runtime, session_ref, live)
    try:
        runtime.store.create_session(session_ref, stamp(runtime.now()), enabled)
    except StoreError:
        runtime.sessions.stop(session_ref)
        return _session_page(runtime, None, notices=[live.render("live.session.start_failed")])
    runtime.current_session = session_ref
    if runtime.attempt is not None:
        runtime.receiver.set_switches(session_ref, runtime.attempt.switches)
    return _session_page(runtime, None, notices=notices, code=code.code, expires=code.expires_at.strftime("%Y-%m-%d %H:%M:%S"))


def _enable_modes(runtime: LiveRuntime, session_ref: str, live: Any) -> tuple[list[str], list[str]]:
    """Switch on the modes the owner chose, one at a time, through the unchanged Stage 6 release check.

    The release evidence of each mode comes from ``runtime.activation_source`` and from nowhere else. The app sets a
    source only when the owner supplies an own-session evidence file (``app/live/evidence.py``); otherwise every mode
    stays off.
    """
    enabled: list[str] = []
    notices: list[str] = []
    for mode in MODES:
        if request.form.get(mode) != "yes":
            continue
        pair = runtime.activation_source(mode) if runtime.activation_source else None
        try:
            if pair is None:
                raise SessionError("no release evidence")
            runtime.sessions.enable_mode(session_ref, pair[0], pair[1])
            enabled.append(mode)
        except SessionError:
            notices.append(live.render("live.session.mode_refused", mode=live.render(f"live.practice.mode.{mode}")))
    return enabled, notices


@blueprint.post("/live/session/stop")
def session_stop() -> tuple[str, int]:
    runtime, pending = _runtime()
    if runtime is None:
        return _session_page(None, pending)
    _, live = _texts()
    if not _session_open(runtime) or runtime.current_session is None:
        return _session_page(runtime, None, notices=[live.render("live.session.stop_failed")])
    session_ref = runtime.current_session
    stopped_at = runtime.sessions.stop(session_ref)
    runtime.current_session = None
    runtime.receiver.set_switches(session_ref, None)
    try:
        runtime.store.stop_session(session_ref, stamp(stopped_at))
    except StoreError:
        return _session_page(runtime, None, notices=[live.render("live.session.stop_failed")])
    return _session_page(runtime, None, notices=[live.render("live.session.stopped")])


# ---------------------------------------------------------------- deletion pages (Requirement 18)
def _closed_session(runtime: LiveRuntime, session_ref: str) -> tuple[Any, bool]:
    """The session index and whether it is open. An unknown or unreadable session is a 404."""
    if not SESSION_REF.match(session_ref):
        abort(404)
    try:
        index = runtime.store.read_session(session_ref)
    except StoreError:
        abort(404)
    return index, index.stopped_at is None or (runtime.current_session == session_ref and runtime.sessions.is_open(session_ref))


@blueprint.get("/watch/live/<session_ref>/delete")
def delete_confirm(session_ref: str) -> tuple[str, int]:
    """The confirmation step. It deletes nothing, and it refuses an open session, also for a direct request."""
    runtime, pending = _runtime()
    if runtime is None:
        return _session_page(None, pending)
    results_text, live = _texts()
    index, is_open = _closed_session(runtime, session_ref)
    if is_open:
        return _session_page(runtime, None, session_ref, 409, notices=[live.render("live.delete.open_refused")])
    context = {"text": results_text, "live": live, "pending_text": None, "session_ref": index.session_ref,
               "start": utc_text(index.started_at), "count": index.event_count} \
        | page(current_app, "results", "title.select") | {"page_title": live.render("live.title.delete")}
    return render_template("live_delete_confirm.html", **context), 200


@blueprint.post("/watch/live/<session_ref>/delete")
def delete_confirmed(session_ref: str) -> tuple[str, int]:
    """The confirmed deletion. The form token is checked for every POST before this runs."""
    runtime, pending = _runtime()
    if runtime is None:
        return _session_page(None, pending)
    _, live = _texts()
    _index, is_open = _closed_session(runtime, session_ref)
    if is_open:
        return _session_page(runtime, None, session_ref, 409, notices=[live.render("live.delete.open_refused")])
    result = runtime.store.delete_session(session_ref)  # refuses an open session itself as well
    if result.status == "deleted":
        return _session_page(runtime, None, notices=[live.render("live.delete.deleted")])
    if result.status == "open":
        return _session_page(runtime, None, session_ref, 409, notices=[live.render("live.delete.open_refused")])
    if result.status == "not_found":
        abort(404)
    return _session_page(runtime, None, session_ref, 200, notices=[live.render("live.delete.incomplete")])
