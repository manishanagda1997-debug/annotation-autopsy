"""Live_Store tests (live-activity-recorder task 4.2). Made-up data only; no network."""

from __future__ import annotations

import json
import os
import platform
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from annotation_autopsy.app.live import store as live_store
from annotation_autopsy.app.live.store import LiveSessionIndex, LiveStore, StoreError
from annotation_autopsy.watch.formats import LiveEventEnvelope, PracticeDemoTiming

REPO = Path(__file__).resolve().parents[3]
SESSION = "a" * 64
T0, T1 = "2025-03-01T10:00:00Z", "2025-03-01T10:00:30Z"


def ref(n: int) -> str:
    return f"{n:064x}"


def make_envelope(n: int, session: str = SESSION) -> LiveEventEnvelope:
    observation = {"kind": "paste_event", "observation_ref": ref(n + 1000), "evidence_ref": ref(n + 2000),
                   "task_ref": ref(3), "observed_at": T0, "character_count_before": 10, "character_count_after": 25,
                   "computed_change": 15, "task_expectation": "unknown"}
    return LiveEventEnvelope.model_validate({
        "format_id": "annotation-autopsy-watch-live-event-envelope", "format_version": "1.0",
        "envelope_ref": ref(n), "session_ref": session, "provenance": "own_live_session",
        "event_id": f"evt-{n:04d}", "complete": True, "last_confirmed_at": None, "observation": observation})


def make_store(tmp_path: Path, **over: object) -> LiveStore:
    root = tmp_path / "live_store"
    root.mkdir(exist_ok=True)
    return LiveStore(root=root, repo_root=REPO, **over)  # type: ignore[arg-type]


@pytest.fixture()
def store(tmp_path: Path) -> LiveStore:
    s = make_store(tmp_path)
    s.create_session(SESSION, T0, ["focus_mode"])
    return s


def test_store_inside_repository_is_refused() -> None:
    inside = REPO / "tests" / "app" / "live"
    with pytest.raises(StoreError, match="inside the repository"):
        LiveStore(root=inside, repo_root=REPO).check()


def test_missing_store_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(StoreError, match="does not exist"):
        LiveStore(root=tmp_path / "absent", repo_root=REPO).check()


def test_link_on_store_path_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    try:
        os.symlink(real, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("links cannot be created here (needs a privilege on Windows)")
    with pytest.raises(StoreError, match="link"):
        LiveStore(root=link, repo_root=REPO).check()


def test_fixed_layout_is_created(store: LiveStore) -> None:
    store.check()
    assert sorted(p.name for p in store.root.iterdir()) == ["events", "locks", "practice_timing", "sessions"]
    assert (store.root / "sessions" / f"{SESSION}.json").is_file()


def test_reference_must_be_hex64(store: LiveStore) -> None:
    for bad in ("../x", "A" * 64, "a" * 63, ""):
        with pytest.raises(StoreError):
            store.read_session(bad)


def test_session_created_once_and_starts_empty(store: LiveStore) -> None:
    with pytest.raises(StoreError, match="already exists"):
        store.create_session(SESSION, T0, [])
    index = store.read_session(SESSION)
    assert (index.event_count, index.stopped_at, index.own_session, index.modes_on) == (0, None, True, ["focus_mode"])


def test_exclusive_create_never_rewrites_an_event(store: LiveStore) -> None:
    store.add_event(make_envelope(1))
    path = store.root / "events" / SESSION / f"{ref(1)}.json"
    before = path.read_bytes()
    with pytest.raises(StoreError, match="already exists"):
        store.add_event(make_envelope(1))
    assert path.read_bytes() == before
    assert store.read_session(SESSION).event_count == 1


def test_timing_record_is_exclusive(store: LiveStore) -> None:
    timing = PracticeDemoTiming.model_validate({
        "format_id": "annotation-autopsy-watch-practice-demo-timing", "format_version": "1.0",
        "timing_ref": ref(7), "task_ref": ref(8), "started_at": T0, "submitted_at": None})
    store.add_practice_timing(timing)
    path = store.root / "practice_timing" / f"{ref(8)}.json"
    before = path.read_bytes()
    with pytest.raises(StoreError, match="already exists"):
        store.add_practice_timing(timing)
    assert path.read_bytes() == before


def test_index_changes_only_by_count_and_one_stop(store: LiveStore) -> None:
    store.add_event(make_envelope(1))
    store.add_event(make_envelope(2))
    before = store.read_session(SESSION)
    assert before.event_count == 2
    stopped = store.stop_session(SESSION, T1)
    assert stopped.model_dump() == {**before.model_dump(), "stopped_at": T1}
    with pytest.raises(StoreError, match="already stopped"):
        store.stop_session(SESSION, "2025-03-01T11:00:00Z")
    assert store.read_session(SESSION).stopped_at == T1


def test_event_refused_after_stop_and_nothing_written(store: LiveStore) -> None:
    store.stop_session(SESSION, T1)
    with pytest.raises(StoreError, match="stopped"):
        store.add_event(make_envelope(1))
    assert not list((store.root / "events").glob("*/*.json"))
    assert store.read_session(SESSION).event_count == 0


def test_index_stays_valid_after_writes_and_no_temp_files_remain(store: LiveStore) -> None:
    for n in range(1, 4):
        store.add_event(make_envelope(n))
    names = [p.name for p in (store.root / "sessions").iterdir()]
    assert names == [f"{SESSION}.json"]
    LiveSessionIndex.model_validate_json((store.root / "sessions" / names[0]).read_text(encoding="utf-8"))
    assert [e.envelope_ref for e in store.read_events(SESSION)] == [ref(1), ref(2), ref(3)]


def test_lock_released_after_success(store: LiveStore) -> None:
    store.add_event(make_envelope(1))
    store.stop_session(SESSION, T1)
    assert list((store.root / "locks").iterdir()) == []


def test_lock_released_after_failure(store: LiveStore) -> None:
    with pytest.raises(StoreError):
        store.add_event(make_envelope(1, session="b" * 64))  # no such session
    store.add_event(make_envelope(1))
    with pytest.raises(StoreError):
        store.add_event(make_envelope(1))  # duplicate: fails inside the lock
    store.stop_session(SESSION, T1)
    with pytest.raises(StoreError):
        store.stop_session(SESSION, T1)  # second stop fails inside the lock
    assert list((store.root / "locks").iterdir()) == []


def _plant_lock(store: LiveStore, host: str, pid: int, age_s: int) -> Path:
    store.check()
    created = datetime.now(timezone.utc) - timedelta(seconds=age_s)
    path = store.root / "locks" / f"{SESSION}.lock"
    path.write_text(json.dumps({"token": "old", "host": host, "pid": pid,
                                "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ")}), encoding="utf-8")
    return path


def test_stale_lock_taken_over_atomically(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = make_store(tmp_path, pid_alive=lambda pid: False)
    store.create_session(SESSION, T0, [])
    _plant_lock(store, platform.node(), 4242, age_s=120)
    renames: list[tuple[str, str]] = []
    real_rename = os.rename
    monkeypatch.setattr(live_store.os, "rename", lambda a, b: (renames.append((str(a), str(b))), real_rename(a, b))[1])
    store.add_event(make_envelope(1))
    assert len(renames) == 1 and renames[0][0].endswith(f"{SESSION}.lock")
    assert store.read_session(SESSION).event_count == 1


@pytest.mark.parametrize("host,pid,age_s,alive", [
    ("another-host", 4242, 600, False),     # another host: never taken over
    (platform.node(), 4242, 5, False),      # too recent
    (platform.node(), 4242, 600, True),     # holder still running
])
def test_lock_that_must_not_be_taken_over(tmp_path: Path, host: str, pid: int, age_s: int, alive: bool) -> None:
    ticks = iter(range(0, 10_000, 10))  # every clock read moves ten seconds, so the wait ends at once
    store = make_store(tmp_path, pid_alive=lambda p: alive, clock=lambda: float(next(ticks)))
    store.create_session(SESSION, T0, [])
    path = _plant_lock(store, host, pid, age_s)
    with pytest.raises(StoreError, match="in progress"):
        store.add_event(make_envelope(1))
    assert json.loads(path.read_text(encoding="utf-8"))["token"] == "old"
    assert store.read_session(SESSION).event_count == 0


def test_no_session_code_or_token_in_any_store_file(store: LiveStore) -> None:
    store.add_event(make_envelope(1))
    store.stop_session(SESSION, T1)
    for path in store.root.rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8").lower()
            assert "session_code" not in text and "session_token" not in text and '"token"' not in text
    assert not hasattr(LiveSessionIndex, "token") and "code" not in LiveSessionIndex.model_fields


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(st.integers(1, 40), unique=True, max_size=6))
def test_event_count_equals_number_of_event_files(tmp_path_factory: pytest.TempPathFactory, numbers: list[int]) -> None:
    store = make_store(tmp_path_factory.mktemp("live"))
    store.create_session(SESSION, T0, ["focus_mode", "ai_tool_mode"])
    for n in numbers:
        store.add_event(make_envelope(n))
    files = list((store.root / "events" / SESSION).glob("*.json")) if numbers else []
    assert store.read_session(SESSION).event_count == len(files) == len(numbers)
