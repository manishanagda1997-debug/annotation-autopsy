"""Stage 11 task 8: the Protected_Store (temporary folders only)."""

from __future__ import annotations

import json
import os
import platform
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from annotation_autopsy.app.results.store import Store, StoreError, store_problems

ACTOR = "a" * 64
T0 = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)


def make(tmp: Path, **kw) -> Store:  # noqa: ANN003
    root = tmp / "store"
    root.mkdir(mode=0o700, exist_ok=True)
    os.chmod(root, 0o700)
    store = Store(root=root, repo_root=tmp / "repo", actor_ref=ACTOR, **kw)
    store.check()
    return store


def test_store_with_link_or_inside_repo_is_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "store").mkdir(parents=True)
    os.chmod(repo / "store", 0o700)
    assert any("inside the repository" in p for p in store_problems(repo / "store", repo))
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    assert store_problems(None, repo) == ["no protected store is configured"]
    try:
        (tmp_path / "linked").symlink_to(real)
    except OSError as exc:
        pytest.skip(f"symlink not permitted on this machine: {exc}")
    assert any("link" in p for p in store_problems(tmp_path / "linked", repo))


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_posix_mode_checked(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    folder.mkdir()
    os.chmod(folder, 0o755)
    assert any("0700" in p for p in store_problems(folder, tmp_path / "repo"))
    os.chmod(folder, 0o700)
    assert store_problems(folder, tmp_path / "repo") == []


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs POSIX permissions as a normal user")
def test_access_log_failure_shows_and_exports_nothing(tmp_path: Path) -> None:
    store = make(tmp_path)
    (store.root / "feedback" / f"{'b' * 64}.json").write_text('{"secret": "never shown"}')
    os.chmod(store.root / "access_log", 0o500)
    try:
        with pytest.raises(StoreError, match="access log cannot be written") as error:
            store.read_folder("feedback")
        assert "never shown" not in str(error.value)
    finally:
        os.chmod(store.root / "access_log", 0o700)


def test_reads_are_logged_first(tmp_path: Path) -> None:
    store = make(tmp_path)
    (store.root / "feedback" / f"{'b' * 64}.json").write_text("{}")
    assert store.read_folder("feedback") == [{}]
    logs = [json.loads(p.read_text()) for p in (store.root / "access_log").glob("*.json")]
    assert [(l["action"], l["record_refs"]) for l in logs] == [("read", ["b" * 64])]


def test_lock_released_after_success_and_failure(tmp_path: Path) -> None:
    store = make(tmp_path)
    with store.acquire("case1") as lock:
        lock.ensure()
    assert not (store.root / "locks" / "case1.lock").exists()
    with pytest.raises(RuntimeError):
        with store.acquire("case1"):
            raise RuntimeError("submission failed")
    assert not (store.root / "locks" / "case1.lock").exists()


def test_lock_released_only_with_own_token(tmp_path: Path) -> None:
    store = make(tmp_path)
    lock = store.acquire("case1")
    other = json.loads(lock.path.read_text()) | {"token": "someone-else"}
    lock.path.write_text(json.dumps(other))
    lock.release()
    assert lock.path.exists()
    with pytest.raises(StoreError, match="taken over"):
        lock.ensure()


def test_submission_aborts_after_the_hard_limit(tmp_path: Path) -> None:
    ticks = iter([0.0, 31.0])
    store = make(tmp_path, clock=lambda: next(ticks))
    lock = store.acquire("case1")
    with pytest.raises(StoreError, match="30-second limit"):
        lock.ensure()


def test_concurrent_submission_for_a_case_is_refused(tmp_path: Path) -> None:
    times = iter([0.0, 0.0, 0.0, 6.0])
    store = make(tmp_path, clock=lambda: next(times), now=lambda: T0, pid_alive=lambda pid: True)
    store.acquire("case1")
    with pytest.raises(StoreError, match="in progress"):
        store.acquire("case1")


def _stale_lock(store: Store, host: str) -> None:
    (store.root / "locks" / "case1.lock").write_text(json.dumps({"token": "old", "host": host, "pid": 999999,
                                                                 "created_at": "2026-12-04T09:00:00Z"}))


def test_live_holder_lock_is_never_taken_over(tmp_path: Path) -> None:
    times = iter([0.0, 0.0, 6.0])
    store = make(tmp_path, clock=lambda: next(times), now=lambda: T0, pid_alive=lambda pid: True)
    _stale_lock(store, platform.node())
    with pytest.raises(StoreError, match="in progress"):
        store.acquire("case1")


def test_other_host_lock_is_never_taken_over(tmp_path: Path) -> None:
    times = iter([0.0, 0.0, 6.0])
    store = make(tmp_path, clock=lambda: next(times), now=lambda: T0, pid_alive=lambda pid: False)
    _stale_lock(store, "another-host")
    with pytest.raises(StoreError, match="in progress"):
        store.acquire("case1")


def test_stale_lock_takeover_is_atomic_and_logged(tmp_path: Path) -> None:
    store = make(tmp_path, now=lambda: T0, pid_alive=lambda pid: False)
    _stale_lock(store, platform.node())
    lock = store.acquire("case1")
    lock.ensure()
    assert list((store.root / "locks").glob("case1.stale.*"))
    actions = [json.loads(p.read_text())["action"] for p in (store.root / "access_log").glob("*.json")]
    assert "stale_lock_taken_over" in actions


def _age(path: Path, days: int) -> None:
    stamp = (T0 - timedelta(days=days)).timestamp()
    os.utime(path, (stamp, stamp))


def test_cleanup_needs_confirm(tmp_path: Path) -> None:
    store = make(tmp_path, now=lambda: T0)
    old = store.root / "feedback" / f"{'c' * 64}.json"
    old.write_text("{}")
    _age(old, 40)
    plan = store.cleanup(30, 365, confirm=False)
    assert plan["remove"] == [f"feedback/{'c' * 64}.json"] and old.exists()
    store.cleanup(30, 365, confirm=True)
    assert not old.exists()
    actions = sorted(json.loads(p.read_text())["action"] for p in (store.root / "access_log").glob("*.json"))
    assert actions == ["cleanup_completed", "cleanup_started"]


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs POSIX permissions as a normal user")
def test_cleanup_started_record_failure_removes_nothing(tmp_path: Path) -> None:
    store = make(tmp_path, now=lambda: T0)
    old = store.root / "feedback" / f"{'c' * 64}.json"
    old.write_text("{}")
    _age(old, 40)
    os.chmod(store.root / "access_log", 0o500)
    try:
        with pytest.raises(StoreError, match="nothing is removed"):
            store.cleanup(30, 365, confirm=True)
    finally:
        os.chmod(store.root / "access_log", 0o700)
    assert old.exists()


def test_interrupted_cleanup_is_completed_by_the_next_run(tmp_path: Path) -> None:
    store = make(tmp_path, now=lambda: T0)
    started = {"format_id": "annotation-autopsy-watch-access-log", "format_version": "1.0", "access_ref": "d" * 64,
               "actor_ref": ACTOR, "action": "cleanup_started", "record_refs": ["e" * 64], "recorded_at": "2026-01-01T00:00:00Z",
               "export_scope": None}
    path = store.root / "access_log" / f"{'d' * 64}.json"
    path.write_text(json.dumps(started))
    _age(path, 400)
    plan = store.cleanup(30, 365, confirm=True)
    assert plan["resume"] == ["d" * 64] and path.exists()  # never removed by retention
    completed = [json.loads(p.read_text()) for p in (store.root / "access_log").glob("*.json")
                 if json.loads(p.read_text())["action"] == "cleanup_completed"]
    assert completed and completed[0]["record_refs"] == ["d" * 64]
