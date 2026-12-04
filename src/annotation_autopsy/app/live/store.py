"""The Live_Store: records of own live sessions (live-activity-recorder design, Live_Store layout).

Layout (fixed): ``sessions/<session_ref>.json`` (a LiveSessionIndex), ``events/<session_ref>/<envelope_ref>.json``,
``practice_timing/<task_ref>.json`` and ``locks/<session_ref>.lock``.

The store path is checked with ``store_problems`` of the results store: absolute, an existing directory, no link on its
path, outside the repository. Event and timing files are created exclusively and never rewritten. The session index is
the one aggregate record that changes: only by an atomic rename that raises the event count by one or sets the stop
time once. The store holds no Session_Code and no Session_Token, and no function here accepts one.

The only removal is ``delete_session``, called by the owner-confirmed delete route and never by the receiver.
A PracticeDemoTiming has no session field, so ``session_timing_paths`` derives ownership from the event ``task_ref``
values of the session and from its start-to-stop window, and leaves any record that another session also claims.
"""

from __future__ import annotations

import json
import os
import platform
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from annotation_autopsy.app.results.store import (
    HARD_LIMIT_S,
    STALE_AFTER_S,
    WAIT_S,
    Lock,
    StoreError,
    _pid_alive,
    _utc,
    create_exclusive,
    store_problems,
)
from annotation_autopsy.watch.formats import Count, LiveEventEnvelope, PracticeDemoTiming, Ref, Timestamp

FOLDERS = ("sessions", "events", "practice_timing", "locks")
_HEX = frozenset("0123456789abcdef")
__all__ = ["DeleteResult", "LiveSessionIndex", "LiveStore", "StoreError", "HARD_LIMIT_S"]


class LiveSessionIndex(BaseModel):
    """Metadata of one live session. Holds no event content, no code and no token."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    session_ref: Ref
    started_at: Timestamp
    stopped_at: Timestamp | None
    own_session: Literal[True]
    modes_on: list[Literal["focus_mode", "ai_tool_mode"]]
    event_count: Count


@dataclass(frozen=True)
class DeleteResult:
    """Outcome of ``delete_session``. ``status`` is one of deleted, open, incomplete, not_found. Holds no path."""

    status: Literal["deleted", "open", "incomplete", "not_found"]
    removed_count: int


def _is_ref(value: str) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX


def _parse_utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


@dataclass
class LiveStore:
    root: Path
    repo_root: Path
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    clock: Callable[[], float] = time.monotonic
    pid_alive: Callable[[int], bool] = field(default=lambda pid: _pid_alive(pid))

    # ---------------------------------------------------------------- checks and paths
    def check(self) -> None:
        problems = store_problems(self.root, self.repo_root)
        if problems:
            raise StoreError("; ".join(problems))
        for name in FOLDERS:
            folder = self.root / name
            if folder.is_symlink():
                raise StoreError(f"{name}/ is a link")
            folder.mkdir(mode=0o700, exist_ok=True)

    def _ref(self, value: str) -> str:
        if not _is_ref(value):
            raise StoreError("a reference is not 64 lower-case hexadecimal characters")
        return value

    def _session_path(self, session_ref: str) -> Path:
        return self.root / "sessions" / f"{self._ref(session_ref)}.json"

    def _events_dir(self, session_ref: str) -> Path:
        return self.root / "events" / self._ref(session_ref)

    # ---------------------------------------------------------------- session index
    def create_session(self, session_ref: str, started_at: str, modes_on: list[str]) -> LiveSessionIndex:
        self.check()
        index = LiveSessionIndex.model_validate(
            {"session_ref": self._ref(session_ref), "started_at": started_at, "stopped_at": None,
             "own_session": True, "modes_on": sorted(set(modes_on)), "event_count": 0})
        try:
            create_exclusive(self._session_path(session_ref), index.model_dump(mode="json"))
        except FileExistsError:
            raise StoreError("this session already exists") from None
        return index

    def read_session(self, session_ref: str) -> LiveSessionIndex:
        self.check()
        path = self._session_path(session_ref)
        try:
            return LiveSessionIndex.model_validate_json(path.read_text(encoding="utf-8"), strict=True)
        except FileNotFoundError:
            raise StoreError("the session does not exist") from None
        except (OSError, ValueError, ValidationError):
            raise StoreError("the session index is unreadable or not valid") from None

    def list_sessions(self) -> list[LiveSessionIndex]:
        self.check()
        out = []
        for path in sorted((self.root / "sessions").glob("*.json")):
            out.append(self.read_session(path.stem))
        return sorted(out, key=lambda s: (s.started_at, s.session_ref))

    def _replace_index(self, index: LiveSessionIndex) -> None:
        path = self._session_path(index.session_ref)
        temp = path.with_name(f"{path.stem}.tmp.{secrets.token_hex(8)}")
        try:
            create_exclusive(temp, index.model_dump(mode="json"))
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

    def stop_session(self, session_ref: str, stopped_at: str) -> LiveSessionIndex:
        """Set the stop time once. A second stop is refused and changes nothing."""
        with self.acquire(session_ref) as lock:
            current = self.read_session(session_ref)
            if current.stopped_at is not None:
                raise StoreError("the session is already stopped")
            updated = LiveSessionIndex.model_validate({**current.model_dump(mode="json"), "stopped_at": stopped_at})
            lock.ensure()
            self._replace_index(updated)
            return updated

    # ---------------------------------------------------------------- events and timing
    def add_event(self, envelope: LiveEventEnvelope) -> LiveSessionIndex:
        """Create the event file exclusively and raise the count by one, both under the session lock."""
        with self.acquire(envelope.session_ref) as lock:
            current = self.read_session(envelope.session_ref)
            if current.stopped_at is not None:
                raise StoreError("the session is stopped")
            folder = self._events_dir(envelope.session_ref)
            folder.mkdir(mode=0o700, exist_ok=True)
            lock.ensure()
            try:
                create_exclusive(folder / f"{self._ref(envelope.envelope_ref)}.json", envelope.model_dump(mode="json"))
            except FileExistsError:
                raise StoreError("this event record already exists") from None
            updated = LiveSessionIndex.model_validate(
                {**current.model_dump(mode="json"), "event_count": current.event_count + 1})
            self._replace_index(updated)
            return updated

    def read_events(self, session_ref: str) -> list[LiveEventEnvelope]:
        self.check()
        self.read_session(session_ref)
        out = []
        for path in sorted(self._events_dir(session_ref).glob("*.json")):
            try:
                out.append(LiveEventEnvelope.model_validate_json(path.read_text(encoding="utf-8"), strict=True))
            except (OSError, ValueError, ValidationError):
                raise StoreError("an event record is unreadable or not valid") from None
        return sorted(out, key=lambda e: e.envelope_ref)

    def add_practice_timing(self, timing: PracticeDemoTiming) -> None:
        """Create one timing record exclusively; a second record for the same task reference is refused."""
        self.check()
        try:
            create_exclusive(self.root / "practice_timing" / f"{self._ref(timing.task_ref)}.json",
                             timing.model_dump(mode="json"))
        except FileExistsError:
            raise StoreError("this timing record already exists") from None

    def record_practice_submit(self, task_ref: str, submitted_at: str) -> PracticeDemoTiming:
        """Set ``submitted_at`` once on an existing timing record, by an atomic rename. Used by the practice page only.

        A second submit, a submit time before the start time and a missing record are refused and change nothing.
        """
        self.check()
        path = self.root / "practice_timing" / f"{self._ref(task_ref)}.json"
        try:
            current = PracticeDemoTiming.model_validate_json(path.read_text(encoding="utf-8"), strict=True)
        except FileNotFoundError:
            raise StoreError("the timing record does not exist") from None
        except (OSError, ValueError, ValidationError):
            raise StoreError("the timing record is unreadable or not valid") from None
        if current.submitted_at is not None:
            raise StoreError("this practice task was already submitted")
        if submitted_at < current.started_at:
            raise StoreError("the submit time is before the start time")
        updated = PracticeDemoTiming.model_validate({**current.model_dump(mode="json"), "submitted_at": submitted_at})
        temp = path.with_name(f"{path.stem}.tmp.{secrets.token_hex(8)}")
        try:
            create_exclusive(temp, updated.model_dump(mode="json"))
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return updated

    # ---------------------------------------------------------------- deletion
    def _remove(self, path: Path) -> None:
        """The one place that removes a file or an empty folder; kept apart so a failure can be planted in tests."""
        if path.is_dir():
            path.rmdir()
        else:
            path.unlink()

    def _timing_records(self) -> list[tuple[Path, PracticeDemoTiming]]:
        out = []
        for path in sorted((self.root / "practice_timing").glob("*.json")):
            try:
                out.append((path, PracticeDemoTiming.model_validate_json(path.read_text(encoding="utf-8"), strict=True)))
            except (OSError, ValueError, ValidationError):
                continue  # an unreadable timing record cannot be tied to a session, so it is never deleted
        return out

    def _session_task_refs(self, session_ref: str) -> set[str]:
        return {e.observation.task_ref for e in self.read_events(session_ref) if e.observation.task_ref is not None}

    def session_timing_paths(self, session: LiveSessionIndex) -> list[Path]:
        """The practice timing files that belong to one session.

        A PracticeDemoTiming holds no session reference, so ownership is derived and never guessed. A timing record
        belongs to the session when (1) its ``task_ref`` equals the ``task_ref`` of an observation stored in that
        session's events, or (2) its ``started_at`` lies inside the session's window (start to stop time). In both
        cases the record is left alone when another session also claims it, by event ``task_ref`` or by window. A
        record that no session claims, or that several claim, is never deleted.
        """
        mine = self._session_task_refs(session.session_ref)
        others = [s for s in self.list_sessions() if s.session_ref != session.session_ref]
        other_refs: set[str] = set()
        for other in others:
            other_refs |= self._session_task_refs(other.session_ref)

        def in_window(s: LiveSessionIndex, moment: str) -> bool:
            return s.started_at <= moment and (s.stopped_at is None or moment <= s.stopped_at)

        paths = []
        for path, timing in self._timing_records():
            if timing.task_ref in other_refs or any(in_window(o, timing.started_at) for o in others):
                continue
            if timing.task_ref in mine or in_window(session, timing.started_at):
                paths.append(path)
        return paths

    def _safe_targets(self, session_ref: str, session: LiveSessionIndex) -> list[Path] | None:
        """Every path to delete, in deletion order (index last), or None when any path fails the containment check."""
        root = self.root.resolve()
        events_dir = root / "events" / session_ref
        targets: list[Path] = []
        if events_dir.exists() or events_dir.is_symlink():
            if events_dir.is_symlink() or not events_dir.is_dir():
                return None
            for child in sorted(events_dir.iterdir()):
                if child.is_symlink() or not child.is_file() or child.parent.resolve() != events_dir.resolve():
                    return None
                targets.append(child)
            targets.append(events_dir)
        targets.extend(self.session_timing_paths(session))
        targets.append(root / "sessions" / f"{session_ref}.json")
        session_root = {root / "events" / session_ref, root / "sessions" / f"{session_ref}.json"}
        for path in targets:
            real = path.resolve()
            if not real.is_relative_to(root) or path.is_symlink():
                return None
            own = (real in session_root or real.parent == (root / "events" / session_ref)
                   or real.parent == root / "practice_timing")
            if not own:
                return None
        return targets

    def delete_session(self, session_ref: str) -> DeleteResult:
        """Delete one closed session's own files: events, timing records, lock, and the session index last.

        Refuses an open session inside this function. Returns a result that names no path. Called only by the
        owner-confirmed delete route; the Live_Receiver never calls it.
        """
        try:
            session = self.read_session(session_ref)
        except StoreError:
            return DeleteResult("not_found", 0)
        if session.stopped_at is None:
            return DeleteResult("open", 0)
        removed = 0
        try:
            with self.acquire(session_ref):
                targets = self._safe_targets(session_ref, session)
                if targets is None:
                    return DeleteResult("incomplete", 0)
                for path in targets:
                    self._remove(path)
                    removed += 1
                # the lock file is removed when the lock is released, after the index
        except (StoreError, OSError):
            return DeleteResult("incomplete", removed)
        return DeleteResult("deleted", removed)

    # ---------------------------------------------------------------- locks
    def acquire(self, session_ref: str) -> Lock:
        self.check()
        path = self.root / "locks" / f"{self._ref(session_ref)}.lock"
        token, started = secrets.token_hex(16), self.clock()
        body: dict[str, Any] = {"token": token, "host": platform.node(), "pid": os.getpid(),
                                "created_at": _utc(self.now()), "created_monotonic": started}
        deadline = started + WAIT_S
        while True:
            try:
                create_exclusive(path, body)
                return Lock(self, path, token, started)  # type: ignore[arg-type]
            except FileExistsError:
                if self._take_over_stale(path, session_ref):
                    continue
                if self.clock() >= deadline:
                    raise StoreError("another write for this session is in progress") from None
                time.sleep(0.05)

    def _take_over_stale(self, path: Path, session_ref: str) -> bool:
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
            created = _parse_utc(held["created_at"])
        except (OSError, ValueError, KeyError):
            return False
        if held.get("host") != platform.node():
            return False  # a lock from another host is never taken over
        if self.now() - created < timedelta(seconds=STALE_AFTER_S) or self.pid_alive(int(held.get("pid", -1))):
            return False
        aside = path.with_name(f"{session_ref}.stale.{secrets.token_hex(8)}")
        try:
            os.rename(path, aside)  # atomic: only one process wins
        except OSError:
            return False
        aside.unlink(missing_ok=True)
        return True
