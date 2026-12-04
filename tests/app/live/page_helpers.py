"""Helpers for the live route and page tests (live-activity-recorder, tasks 9.4 to 9.6). Made-up data only.

Events are written straight into the Live_Store through the real translation layer, so a page test does not depend on
the receiver routes. The app, its approved-wording test catalogue and the form token come from ``test_practice_wiring``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.app.live.practice import build_switches
from annotation_autopsy.app.live.translate import translate_event
from annotation_autopsy.app.web.routes_live import RUNTIME_KEY
from tests.app.live.test_practice_wiring import make_app, token_of
from tests.app.live.translate_helpers import SHA, refs

TASK = "practice-0123456789abcdef"
SESSION = "c" * 64
START = "2026-12-04T10:00:00Z"
STOP = "2026-12-04T10:30:00Z"


def payload(kind: str, n: int = 1, **over: object) -> dict:
    """A valid made-up payload of one kind. ``n`` makes the Event_Id and the time distinct."""
    minute = f"{n % 60:02d}"
    if kind == "focus_interval":
        base = {"kind": kind, "event_id": f"e{n}", "task_id": TASK, "start": f"2026-12-04T10:{minute}:00Z",
                "end": f"2026-12-04T10:{minute}:10Z", "monotonic_duration_ms": 10_000, "reason": "window_blur",
                "complete": True}
    elif kind == "service_match":
        base = {"kind": kind, "event_id": f"e{n}", "task_id": TASK, "service_id": "listed-service-1", "complete": True,
                "observed_at": f"2026-12-04T10:{minute}:00Z", "duration_ms": 5000, "list_version": "v1",
                "list_sha256": SHA}
    else:
        base = {"kind": "paste_event", "event_id": f"e{n}", "task_id": TASK, "observed_at": f"2026-12-04T10:{minute}:00Z",
                "character_count_before": 3, "character_count_after": 9}
    return base | over


def switches(ai: str = "unknown", paste: str = "unknown", outside: str = "unknown"):  # noqa: ANN201
    return build_switches(refs(), TASK, {"ai_tools": ai, "copy_paste": paste, "outside_editor": outside})


def seed(store, payloads: list[dict], *, modes: list[str] | None = None, stop: bool = True,  # noqa: ANN001
         task_switches=None, session: str = SESSION) -> str:  # noqa: ANN001
    """Create one session in the Live_Store with the given events. Returns the session reference."""
    store.create_session(session, START, ["focus_mode", "ai_tool_mode"] if modes is None else modes)
    for item in payloads:
        store.add_event(translate_event(item, session_ref=session, refs=refs(), switches=task_switches))
    if stop:
        store.stop_session(session, STOP)
    return session


def open_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **kwargs: object):  # noqa: ANN201
    """The app, its client, the Live_Store folder, the live store object and a form token."""
    app, client, root = make_app(tmp_path, monkeypatch, **kwargs)  # type: ignore[arg-type]
    page = client.get("/live/practice").get_data(as_text=True)
    runtime = app.extensions[RUNTIME_KEY]
    return app, client, root, runtime.store, token_of(page)


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
