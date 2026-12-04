"""Made-up set-up for the receiver tests (live-activity-recorder, tasks 6.2 to 6.5). No network, no browser."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from annotation_autopsy.app.live.receiver import PATH_EVENT, LiveReceiver, Request, Response
from annotation_autopsy.app.live.session import SessionManager
from annotation_autopsy.app.live.store import LiveStore
from annotation_autopsy.watch.formats import TaskSwitches
from tests.app.live.translate_helpers import SESSION_REF, SHA, refs
from tests.fixtures.watch_observations import activation, evidence

REPO = Path(__file__).resolve().parents[3]
ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
T0 = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)
STARTED = "2026-12-04T10:00:00Z"


class Ticker:
    """A controllable clock that serves both the session manager (datetime) and the rate window (seconds)."""

    def __init__(self) -> None:
        self.seconds = 0.0

    def monotonic(self) -> float:
        return self.seconds


@dataclass
class Rig:
    receiver: LiveReceiver
    store: LiveStore
    sessions: SessionManager
    ticker: Ticker
    token: str

    def post(self, payload: Any, *, path: str = PATH_EVENT, origin: str | None = ORIGIN, token: str | None = "default",
             raw: bytes | None = None, method: str = "POST") -> Response:
        body = raw if raw is not None else json.dumps(payload).encode("utf-8")
        return self.receiver.handle(Request(method, path, origin, self.token if token == "default" else token,
                                            len(body), lambda: body))

    def files(self) -> list[str]:
        return sorted(str(p.relative_to(self.store.root)) for p in self.store.root.rglob("*") if p.is_file()
                      and p.parent.name != "locks")


def practice_switches(task_id: str = "practice") -> TaskSwitches:
    """All-unknown Task_Switches of the made-up practice task, as the practice page builds them."""
    return TaskSwitches(format_id="annotation-autopsy-watch-task-switches", format_version="1.0",
                        task_ref=refs().ref("task", task_id), ai_tools_part_of_task="unknown",
                        copy_paste_expected="unknown", outside_editor_allowed="unknown")


def make_rig(tmp_path: Path, modes: tuple[str, ...] = ("focus_mode", "ai_tool_mode"), practice_task: bool = True) -> Rig:
    root = tmp_path / "live_store"
    root.mkdir()
    store = LiveStore(root=root, repo_root=REPO)
    sessions = SessionManager(lambda: T0)
    code = sessions.start(SESSION_REF, True)
    store.create_session(SESSION_REF, STARTED, list(modes))
    for mode in modes:
        sessions.enable_mode(SESSION_REF, activation(mode), evidence(mode))
    ticker = Ticker()
    receiver = LiveReceiver(sessions=sessions, store=store, refs=refs(), extension_origin=ORIGIN,
                            clock=ticker.monotonic)
    if practice_task:
        receiver.set_switches(SESSION_REF, practice_switches())
    token = sessions.exchange(code.code).token
    return Rig(receiver, store, sessions, ticker, token)


def focus(event_id: str = "e1", **over: Any) -> dict:
    return {"kind": "focus_interval", "event_id": event_id, "task_id": "practice", "start": "2026-12-04T10:00:00Z",
            "end": "2026-12-04T10:00:10Z", "monotonic_duration_ms": 10_000, "reason": "window_blur",
            "complete": True, **over}


def service(event_id: str = "e1", **over: Any) -> dict:
    return {"kind": "service_match", "event_id": event_id, "task_id": "practice", "service_id": "svc",
            "observed_at": "2026-12-04T10:00:00Z", "duration_ms": 5000, "list_version": "v1", "list_sha256": SHA,
            "complete": True, **over}


def paste(event_id: str = "e1", **over: Any) -> dict:
    return {"kind": "paste_event", "event_id": event_id, "task_id": "practice", "observed_at": "2026-12-04T10:00:00Z",
            "character_count_before": 3, "character_count_after": 9, **over}


KINDS = {"focus_interval": focus, "service_match": service, "paste_event": paste}
