"""The Protected_Store: outcome, feedback, rule-record and access-log records (app-results design sections 6 and 7).

Layout (fixed): ``outcomes/``, ``feedback/``, ``rule_proposals/``, ``rule_changes/``, ``rule_declines/``,
``rule_reversals/``, ``access_log/`` and ``locks/``, one JSON file per record named ``<ref>.json``.

Before every read or write the store path is checked: absolute, an existing directory, no symbolic link on its path,
outside the repository, writable, and on POSIX mode 0700 or stricter (on Windows the folder must lie under the user's
profile; permissions are not checked portably, a documented limitation). Files are created with an exclusive create
and never rewritten. Reads and exports append an access-log record first and show nothing when that append fails.
Per-case locks hold a token, host, process ID and time; a submission has a 30-second hard limit; a lock is stale only
after 60 seconds when its same-host process is no longer running, and is taken over by an atomic rename.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import stat
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

FOLDERS = ("outcomes", "feedback", "rule_proposals", "rule_changes", "rule_declines", "rule_reversals", "access_log", "locks")
HARD_LIMIT_S, STALE_AFTER_S, WAIT_S = 30.0, 60.0, 5.0


class StoreError(RuntimeError):
    """The store is refused or an operation cannot proceed. The message names the check, never record content."""


def _utc(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def store_problems(path: Path | None, repo_root: Path) -> list[str]:
    """Every reason the store cannot be used; an empty list means it may be used."""
    if path is None:
        return ["no protected store is configured"]
    problems = []
    if not path.is_absolute():
        problems.append("the store path is not absolute")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        if current.is_symlink():
            problems.append("the store path contains a link")
            break
    if not path.is_dir():
        return [*problems, "the store folder does not exist"]
    try:
        path.resolve().relative_to(repo_root.resolve())
        problems.append("the store resolves inside the repository")
    except ValueError:
        pass
    if not os.access(path, os.W_OK):
        problems.append("the store is not writable")
    if os.name == "posix":
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            problems.append("the store is readable or writable by other users (needs mode 0700)")
    else:
        try:
            path.resolve().relative_to(Path.home().resolve())
        except ValueError:
            problems.append("the store must lie under the user's profile")
    return problems


def create_exclusive(path: Path, data: dict[str, Any]) -> None:
    """Write a new record file; refuse if it exists. Never rewrites a file."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, sort_keys=True, indent=2) + "\n")


@dataclass
class Store:
    root: Path
    repo_root: Path
    actor_ref: str
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    clock: Callable[[], float] = time.monotonic
    pid_alive: Callable[[int], bool] = field(default=lambda pid: _pid_alive(pid))

    def check(self) -> None:
        problems = store_problems(self.root, self.repo_root)
        if problems:
            raise StoreError("; ".join(problems))
        for name in FOLDERS:
            folder = self.root / name
            if folder.is_symlink():
                raise StoreError(f"{name}/ is a link")
            folder.mkdir(mode=0o700, exist_ok=True)

    # ---------------------------------------------------------------- access log
    def log(self, action: str, record_refs: Iterable[str], export_scope: str | None = None) -> None:
        """Append one access-log record (Stage 6 access-log format). Raises StoreError when it cannot be written."""
        ref = secrets.token_hex(32)
        record = {"format_id": "annotation-autopsy-watch-access-log", "format_version": "1.0", "access_ref": ref,
                  "actor_ref": self.actor_ref, "action": action, "record_refs": sorted(record_refs),
                  "recorded_at": _utc(self.now()), "export_scope": export_scope}
        try:
            create_exclusive(self.root / "access_log" / f"{ref}.json", record)
        except OSError:
            raise StoreError("the access log cannot be written; nothing is shown or exported") from None

    def read_folder(self, name: str) -> list[dict[str, Any]]:
        """Read every record of one folder after logging the read; fail closed when the log fails."""
        self.check()
        files = sorted((self.root / name).glob("*.json"))
        self.log("read", [f.stem for f in files])
        out = []
        for path in files:
            try:
                out.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                raise StoreError(f"{name}/{path.name}: unreadable or not JSON") from None
        return out

    # ---------------------------------------------------------------- locks
    def acquire(self, case_ref: str) -> "Lock":
        self.check()
        path = self.root / "locks" / f"{case_ref}.lock"
        token, started = secrets.token_hex(16), self.clock()
        body = {"token": token, "host": socket.gethostname(), "pid": os.getpid(), "created_at": _utc(self.now()),
                "created_monotonic": started}
        deadline = started + WAIT_S
        while True:
            try:
                create_exclusive(path, body)
                return Lock(self, path, token, started)
            except FileExistsError:
                if self._take_over_stale(path, case_ref):
                    continue
                if self.clock() >= deadline:
                    raise StoreError("another submission for this case is in progress") from None
                time.sleep(0.05)

    def _take_over_stale(self, path: Path, case_ref: str) -> bool:
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
            created = datetime.strptime(held["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (OSError, ValueError, KeyError):
            return False
        if held.get("host") != socket.gethostname():
            return False  # another host's lock is never taken over
        if self.now() - created < timedelta(seconds=STALE_AFTER_S) or self.pid_alive(int(held.get("pid", -1))):
            return False
        aside = path.with_name(f"{case_ref}.stale.{secrets.token_hex(8)}")
        try:
            os.rename(path, aside)  # atomic: only one process wins
        except OSError:
            return False
        self.log("stale_lock_taken_over", [case_ref])
        return True

    # ---------------------------------------------------------------- retention
    def cleanup(self, retention_days: int, access_log_retention_days: int, *, confirm: bool) -> dict[str, Any]:
        """Write-ahead cleanup. Without ``confirm`` only lists. Unfinished earlier runs are completed first."""
        self.check()
        logs = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (self.root / "access_log").glob("*.json")}
        started = {ref: rec for ref, rec in logs.items() if rec["action"] == "cleanup_started"}
        completed = {r for rec in logs.values() if rec["action"] == "cleanup_completed" for r in rec["record_refs"]}
        now = self.now()
        def old(path: Path, days: int) -> bool:
            return now - datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) > timedelta(days=days)
        pending_starts = sorted(ref for ref in started if ref not in completed)
        protected = set(pending_starts)
        expired = [p for name in ("outcomes", "feedback") for p in (self.root / name).glob("*.json") if old(p, retention_days)]
        expired += [p for p in (self.root / "access_log").glob("*.json")
                    if p.stem not in protected and logs.get(p.stem, {}).get("action") != "cleanup_started" and old(p, access_log_retention_days)]
        plan = {"resume": pending_starts, "remove": sorted(f"{p.parent.name}/{p.name}" for p in expired)}
        if not confirm:
            return plan
        for ref in pending_starts:  # finish an interrupted run before any new removal
            self.log("cleanup_completed", [ref])
        if not expired:
            return plan
        start_ref = secrets.token_hex(32)
        record = {"format_id": "annotation-autopsy-watch-access-log", "format_version": "1.0", "access_ref": start_ref,
                  "actor_ref": self.actor_ref, "action": "cleanup_started",
                  "record_refs": sorted(p.stem for p in expired), "recorded_at": _utc(now), "export_scope": None}
        try:
            create_exclusive(self.root / "access_log" / f"{start_ref}.json", record)
        except OSError:
            raise StoreError("the cleanup-started record cannot be written; nothing is removed") from None
        for path in expired:
            path.unlink(missing_ok=True)
        self.log("cleanup_completed", [start_ref])
        return plan


@dataclass
class Lock:
    store: Store
    path: Path
    token: str
    started: float

    def ensure(self) -> None:
        """Before every write: within the hard limit and still holding this lock."""
        if self.store.clock() - self.started > HARD_LIMIT_S:
            raise StoreError("the submission passed its 30-second limit; it stopped without writing")
        try:
            held = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise StoreError("the case lock was lost; the submission stopped without writing") from None
        if held.get("token") != self.token:
            raise StoreError("the case lock was taken over; the submission stopped without writing")

    def release(self) -> None:
        try:
            held = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if held.get("token") == self.token:
            self.path.unlink(missing_ok=True)

    def __enter__(self) -> "Lock":
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "posix":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    try:  # Windows: OpenProcess through ctypes, no extra package
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    except (AttributeError, OSError):
        return True  # cannot tell: treat as alive, so the lock is never taken over
