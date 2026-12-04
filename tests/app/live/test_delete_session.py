"""Live session deletion tests (live-activity-recorder task 8.2). Made-up data only; no network."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from annotation_autopsy.app.live.store import LiveStore
from annotation_autopsy.watch.formats import LiveEventEnvelope, PracticeDemoTiming

REPO = Path(__file__).resolve().parents[3]
S1, S2 = "a" * 64, "b" * 64
S1_START, S1_STOP = "2025-03-01T10:00:00Z", "2025-03-01T10:30:00Z"
S2_START, S2_STOP = "2025-03-02T10:00:00Z", "2025-03-02T10:30:00Z"


def ref(n: int) -> str:
    return f"{n:064x}"


def envelope(n: int, session: str, task: int) -> LiveEventEnvelope:
    observation = {"kind": "paste_event", "observation_ref": ref(n + 1000), "evidence_ref": ref(n + 2000),
                   "task_ref": ref(task), "observed_at": S1_START, "character_count_before": 10,
                   "character_count_after": 25, "computed_change": 15, "task_expectation": "unknown"}
    return LiveEventEnvelope.model_validate({
        "format_id": "annotation-autopsy-watch-live-event-envelope", "format_version": "1.0",
        "envelope_ref": ref(n), "session_ref": session, "provenance": "own_live_session",
        "event_id": f"evt-{n:04d}", "complete": True, "last_confirmed_at": None, "observation": observation})


def timing(task: int, started: str) -> PracticeDemoTiming:
    return PracticeDemoTiming.model_validate({
        "format_id": "annotation-autopsy-watch-practice-demo-timing", "format_version": "1.0",
        "timing_ref": ref(task + 500), "task_ref": ref(task), "started_at": started, "submitted_at": None})


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def build(tmp_path: Path, events1: int = 2, events2: int = 2, stop1: bool = True) -> LiveStore:
    root = tmp_path / "live_store"
    root.mkdir(exist_ok=True)
    store = LiveStore(root=root, repo_root=REPO)
    store.create_session(S1, S1_START, ["focus_mode"])
    store.create_session(S2, S2_START, ["focus_mode"])
    for i in range(events1):
        store.add_event(envelope(10 + i, S1, 1))
    for i in range(events2):
        store.add_event(envelope(50 + i, S2, 2))
    store.add_practice_timing(timing(1, "2025-03-01T10:01:00Z"))
    store.add_practice_timing(timing(2, "2025-03-02T10:01:00Z"))
    if stop1:
        store.stop_session(S1, S1_STOP)
    store.stop_session(S2, S2_STOP)
    return store


def test_deleting_an_open_session_removes_nothing(tmp_path: Path) -> None:
    store = build(tmp_path, stop1=False)
    before = snapshot(store.root)
    result = store.delete_session(S1)
    assert result.status == "open" and result.removed_count == 0
    assert snapshot(store.root) == before


def test_closed_session_is_removed_with_its_timing_and_the_other_stays(tmp_path: Path) -> None:
    store = build(tmp_path)
    other = {k: v for k, v in snapshot(store.root).items() if S2 in k or ref(2) in k}
    result = store.delete_session(S1)
    assert result.status == "deleted"
    after = snapshot(store.root)
    assert not any(S1 in k or ref(1) in k for k in after)
    assert not (store.root / "events" / S1).exists()
    assert not (store.root / "locks" / f"{S1}.lock").exists()
    assert {k: v for k, v in after.items() if S2 in k or ref(2) in k} == other
    assert [s.session_ref for s in store.list_sessions()] == [S2]


def test_unknown_session_reports_not_found(tmp_path: Path) -> None:
    assert build(tmp_path).delete_session("c" * 64).status == "not_found"


def test_planted_files_outside_the_session_remain(tmp_path: Path) -> None:
    store = build(tmp_path)
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("keep", encoding="utf-8")
    planted = [store.root / "sessions" / f"{S1}.json.bak", store.root / "events" / f"{S1}x.json",
               store.root / "practice_timing" / "notes.txt", store.root / "locks" / f"{S1}x.lock",
               store.root / "readme.txt"]
    for p in planted:
        p.write_text("keep", encoding="utf-8")
    (store.root / "events" / f"{S1}-sibling").mkdir()
    (store.root / "events" / f"{S1}-sibling" / "e.json").write_text("keep", encoding="utf-8")
    assert store.delete_session(S1).status == "deleted"
    assert outside.read_text(encoding="utf-8") == "keep"
    assert all(p.read_text(encoding="utf-8") == "keep" for p in planted)
    assert (store.root / "events" / f"{S1}-sibling" / "e.json").exists()


def test_timing_claimed_by_another_session_stays(tmp_path: Path) -> None:
    store = build(tmp_path)
    # a timing that starts inside session 1's window but whose task_ref appears in session 2's events
    root = store.root
    s3 = LiveStore(root=root, repo_root=REPO)
    s3.create_session("c" * 64, "2025-03-03T10:00:00Z", ["focus_mode"])
    s3.add_event(envelope(90, "c" * 64, 4))
    s3.add_practice_timing(timing(4, "2025-03-01T10:02:00Z"))
    shared = root / "practice_timing" / f"{ref(4)}.json"
    assert store.delete_session(S1).status == "deleted"
    assert shared.exists()


def test_a_nested_folder_in_events_is_refused_and_nothing_is_deleted(tmp_path: Path) -> None:
    store = build(tmp_path)
    (store.root / "events" / S1 / "nested").mkdir()
    before = snapshot(store.root)
    result = store.delete_session(S1)
    assert result.status == "incomplete" and result.removed_count == 0
    assert snapshot(store.root) == before
    assert S1 in [s.session_ref for s in store.list_sessions()]


def test_a_link_inside_the_events_folder_is_refused(tmp_path: Path) -> None:
    store = build(tmp_path)
    target = tmp_path / "target.txt"
    target.write_text("keep", encoding="utf-8")
    try:
        os.symlink(target, store.root / "events" / S1 / "link.json")
    except (OSError, NotImplementedError):
        pytest.skip("links cannot be created here (needs a privilege on Windows)")
    assert store.delete_session(S1).status == "incomplete"
    assert target.read_text(encoding="utf-8") == "keep"


def test_failure_part_way_keeps_the_session_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = build(tmp_path)
    original = LiveStore._remove
    calls = {"n": 0}

    def flaky(self: LiveStore, path: Path) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("planted failure")
        original(self, path)

    monkeypatch.setattr(LiveStore, "_remove", flaky)
    result = store.delete_session(S1)
    assert result.status == "incomplete" and result.removed_count == 1
    assert not hasattr(result, "path")
    assert S1 in [s.session_ref for s in store.list_sessions()]
    monkeypatch.setattr(LiveStore, "_remove", original)
    assert store.delete_session(S1).status == "deleted"


def test_session_index_is_removed_last(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = build(tmp_path)
    order: list[str] = []
    original = LiveStore._remove

    def spy(self: LiveStore, path: Path) -> None:
        order.append(path.name)
        original(self, path)

    monkeypatch.setattr(LiveStore, "_remove", spy)
    store.delete_session(S1)
    assert order[-1] == f"{S1}.json"


def test_receiver_module_has_no_deletion_call() -> None:
    path = Path(__file__).resolve().parents[3] / "src" / "annotation_autopsy" / "app" / "live" / "receiver.py"
    if not path.exists():
        pytest.skip("receiver.py is not written yet")
    text = path.read_text(encoding="utf-8")
    for word in ("delete_session", ".unlink(", "os.remove", "rmtree", "rmdir", "os.unlink"):
        assert word not in text


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(n1=st.integers(0, 4), n2=st.integers(0, 4), planted=st.lists(st.text("abcdef", min_size=1, max_size=6), max_size=3))
def test_property_deletion_removes_exactly_one_sessions_files(
        tmp_path_factory: pytest.TempPathFactory, n1: int, n2: int, planted: list[str]) -> None:
    """**Property 15: Deletion removes exactly one session's files and nothing else**

    **Validates: Requirements 18.4, 18.5, 18.6, 18.7**
    """
    tmp = tmp_path_factory.mktemp("del")
    store = build(tmp, n1, n2)
    for name in planted:
        (store.root / "events" / f"{S1}_{name}.json").write_text(name, encoding="utf-8")
        (tmp / f"outside_{name}.txt").write_text(name, encoding="utf-8")
    mine = {k for k in snapshot(store.root) if S1 in k or ref(1) in k}
    before = snapshot(store.root)
    outside = {p.name: p.read_bytes() for p in tmp.glob("outside_*.txt")}
    assert store.delete_session(S1).status == "deleted"
    after = snapshot(store.root)
    assert {k for k in before if k not in after} >= {k for k in mine if not k.startswith("events\\" + S1 + "_")
                                                    and not k.startswith("events/" + S1 + "_")}
    kept = {k: v for k, v in before.items() if k in after}
    assert all(after[k] == v for k, v in kept.items())
    assert set(before) - set(after) <= mine
    assert {p.name: p.read_bytes() for p in tmp.glob("outside_*.txt")} == outside
