"""Property 33: path text rules, path-set rules, no I/O before the list check, containment,
fail-closed behaviour, snapshot rename and anchor, with a fake in-memory inspector.

No real links are made (those cases live in ``test_path_containment_fs.py``). The file-system
functions get an injected ``Inspector`` and a patched ``snapshot._realpath``.

Limitation R3.42: no test here simulates a race or asserts preservation under a race. A change
of a path between a check and the following operation is a stated limitation of the design.
"""

from __future__ import annotations

import builtins
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import os
from pathlib import Path
import re
import unicodedata
from unittest import mock

from hypothesis import given, strategies as st
import pytest

from annotation_autopsy.ingest.study import snapshot
from annotation_autopsy.ingest.study.snapshot import (
    Inspection,
    ManifestError,
    SnapshotExistsError,
    UnsafeDestinationError,
    canonical_path,
    canonical_path_problems,
    check_path_set,
    ensure_anchor,
    safe_destination,
    safe_snapshot_rename,
)

# ---------------------------------------------------------------------------
# Helpers: fake inspector, spies, states
# ---------------------------------------------------------------------------

BASE = Path(os.path.abspath(os.sep + "fake_repo"))
ANCHOR = BASE / "data" / "raw"
ROOT = ANCHOR / "ds1"
SNAPSHOTS = ROOT / "snapshots"
HASH = "a" * 64
FINAL = SNAPSHOTS / HASH
PENDING = SNAPSHOTS / ".pending-x"
OUTSIDE = BASE / "escaped" / "elsewhere"

DIR = Inspection(exists=True, is_dir=True)
LINK = Inspection(exists=True, is_link=True)
JUNCTION = Inspection(exists=True, is_reparse_point=True, is_dir=True)
STATES: dict[str, Inspection | None] = {"missing": None, "dir": DIR, "link": LINK, "junction": JUNCTION}
LINK_STATES = ("link", "junction")
PLAIN_STATES = ("missing", "dir")


class FakeInspector:
    """Maps path -> Inspection or exception; every other path is missing."""

    def __init__(self, table: dict[Path, Inspection | Exception]) -> None:
        self.table = table

    def __call__(self, path: Path) -> Inspection:
        entry = self.table.get(path)
        if entry is None:
            raise FileNotFoundError(str(path))
        if isinstance(entry, Exception):
            raise entry
        return entry


def build_table(
    components: list[Path], states: list[str], error: tuple[int, OSError] | None = None
) -> dict[Path, Inspection | Exception]:
    table: dict[Path, Inspection | Exception] = {}
    for path, name in zip(components, states):
        state = STATES[name]
        if state is not None:
            table[path] = state
    if error is not None:
        table[components[error[0]]] = error[1]
    return table


class SpyMakeDir:
    """Records calls and registers the new folder in the fake table."""

    def __init__(self, fake: FakeInspector) -> None:
        self.calls: list[Path] = []
        self.fake = fake

    def __call__(self, path: Path) -> None:
        self.calls.append(path)
        self.fake.table[path] = DIR


@contextmanager
def watch_writes() -> Iterator[list[str]]:
    """Record every directory creation and every write-mode ``open`` in the block."""
    seen: list[str] = []
    real_open = builtins.open

    def spy_mkdir(*args: object, **kwargs: object) -> None:
        seen.append(f"mkdir {args!r}")

    def spy_open(file: object, mode: str = "r", *args: object, **kwargs: object) -> object:
        if any(flag in str(mode) for flag in "wax+"):
            seen.append(f"open {file!r} {mode}")
        return real_open(file, mode, *args, **kwargs)

    with (
        mock.patch.object(os, "mkdir", spy_mkdir),
        mock.patch.object(Path, "mkdir", spy_mkdir),
        mock.patch.object(builtins, "open", spy_open),
    ):
        yield seen


def realpath_with(
    outside_for: Path | None = None,
    fail_for: Path | None = None,
    error: OSError | None = None,
    outside: Path = OUTSIDE,
) -> Callable[[Path], Path]:
    def fake(path: Path) -> Path:
        if fail_for is not None and Path(path) == fail_for:
            raise error if error is not None else OSError("cannot resolve")
        if outside_for is not None and Path(path) == outside_for:
            return outside
        return Path(path)

    return fake


# ---------------------------------------------------------------------------
# Strategies for path text
# ---------------------------------------------------------------------------

_DEVICES = (
    ["con", "prn", "aux", "nul", "conin$", "conout$"]
    + [f"com{n}" for n in range(1, 10)]
    + [f"lpt{n}" for n in range(1, 10)]
    + ["com\u00b9", "com\u00b2", "com\u00b3", "lpt\u00b9", "lpt\u00b2", "lpt\u00b3"]
)
_CASES: list[Callable[[str], str]] = [str.lower, str.upper, str.title, str.swapcase]
_SPECIAL_CHARS = [
    "<", ">", ":", '"', "|", "?", "*", "\x00", "\x01", "\x1f", "\x7f", "\x80", "\x9f",
    "\\", " ", ".", "\ud800", "\udbff", "\udc00", "\udfff", "\U0001f600", "\u00e9", "a", "b",
]  # fmt: skip

ordinary_names: st.SearchStrategy[str] = st.sampled_from(
    ["a", "Data", "x.csv", "\u00dcn\u00ef", "\u65e5\u672c", "\U0001f600", "a b", ".hidden", "a.b.c"]
)
device_segments: st.SearchStrategy[str] = st.builds(
    lambda name, case, spaces, ext: case(name) + spaces + ext,
    st.sampled_from(_DEVICES),
    st.sampled_from(_CASES),
    st.sampled_from(["", " ", "  "]),
    st.sampled_from(["", ".txt", ".tar.gz", ". "]),
)
special_segments: st.SearchStrategy[str] = st.text(alphabet=st.sampled_from(_SPECIAL_CHARS), max_size=4)
dot_segments: st.SearchStrategy[str] = st.sampled_from(["", ".", "..", "a.", "a ", "a. "])
segments: st.SearchStrategy[str] = st.one_of(
    ordinary_names, ordinary_names, device_segments, special_segments, dot_segments
)
prefixes: st.SearchStrategy[str] = st.sampled_from(["", "", "", "", "/", "//", "C:", "z:/", "1:"])
path_texts: st.SearchStrategy[str] = st.builds(
    lambda prefix, parts: prefix + "/".join(parts),
    prefixes,
    st.lists(segments, min_size=1, max_size=4),
)

# ---------------------------------------------------------------------------
# Independent oracle for R3.28 to R3.31 and the lone-surrogate rule
# ---------------------------------------------------------------------------

_DEVICE_RE = re.compile(
    r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9\u00b9\u00b2\u00b3]) *(?:\..*)?",
    re.IGNORECASE | re.DOTALL,
)


def oracle_path_ok(path: str) -> bool:
    if path == "" or "\\" in path:
        return False
    if any(unicodedata.category(ch) == "Cs" for ch in path):
        return False
    if path.startswith("/") or re.match(r"[A-Za-z]:", path):
        return False
    for segment in path.split("/"):
        if segment in ("", ".", ".."):
            return False
        if any(ch in '<>:"|?*' or unicodedata.category(ch) == "Cc" for ch in segment):
            return False
        if _DEVICE_RE.fullmatch(segment) or segment.endswith((" ", ".")):
            return False
    return True


# ---------------------------------------------------------------------------
# Feature: study-datasets-collection, Property 33: Canonical paths are Windows-safe and destinations stay inside their root
# ---------------------------------------------------------------------------


# Part 1: path text. **Validates: Requirements 3.28, 3.29, 3.30, 3.31, 3.32, 3.33**
@given(path=path_texts)
def test_property_33_part1_path_text_follows_the_rules(path: str) -> None:
    problems = canonical_path_problems(path)
    assert (problems == []) == oracle_path_ok(path)
    assert canonical_path_problems(path) == problems  # same answer on every call
    for problem in problems:
        assert problem.path == ascii(path)
        assert problem.rule
    if problems:
        with pytest.raises(ManifestError) as caught:
            canonical_path(path)
        message = str(caught.value)
        message.encode("utf-8")  # encodable even for a lone surrogate
        assert ascii(path) in message
        assert all(problem.rule in message for problem in problems)
    else:
        assert canonical_path(path) == path


# Part 2: path set. **Validates: Requirements 3.28, 3.29, 3.30, 3.31, 3.32, 3.33**
_SET_SEGMENTS = ["a", "A", "b", "B", "\u00df", "ss", "SS", "a.txt", "A.TXT"]
set_paths: st.SearchStrategy[list[str]] = st.lists(
    st.lists(st.sampled_from(_SET_SEGMENTS), min_size=1, max_size=3).map("/".join), max_size=5
)


def _fold(path: str) -> tuple[str, ...]:
    return tuple(segment.casefold() for segment in path.split("/"))


def _expected_set_problems(paths: list[str]) -> set[tuple[str, str, str]]:
    expected: set[tuple[str, str, str]] = set()
    for path in set(paths):
        if paths.count(path) > 1:
            expected.add((ascii(path), "duplicate", ascii(path)))
    for first in set(paths):
        for second in set(paths) - {first}:
            a, b = _fold(first), _fold(second)
            if a == b:
                expected.add((ascii(first), "case_collision", ascii(second)))
            elif len(a) < len(b) and b[: len(a)] == a:
                expected.add((ascii(first), "file_directory_conflict", ascii(second)))
                expected.add((ascii(second), "file_directory_conflict", ascii(first)))
    return expected


@given(paths=set_paths, data=st.data())
def test_property_33_part2_path_set_names_both_paths_in_any_order(
    paths: list[str], data: st.DataObject
) -> None:
    problems = check_path_set(paths)
    got = {(p.path, p.rule, p.other_path or "") for p in problems}
    assert got == _expected_set_problems(paths)
    shuffled = data.draw(st.permutations(paths))
    assert check_path_set(shuffled) == problems


# Part 3: no I/O before the list check. **Validates: Requirements 3.34, 3.35**
_KNOWN_BAD = ["", "..", "a/../b", "CON", "a:b", "/abs", "x\\y", "a ", "b.", "\ud800", "C:/x", "a//b"]


def _insert(rest: list[str], bad: str, position: int) -> list[str]:
    return [*rest[:position], bad, *rest[position:]]


bad_lists: st.SearchStrategy[list[str]] = st.builds(
    _insert,
    st.lists(path_texts, max_size=2),
    st.sampled_from(_KNOWN_BAD),
    st.integers(0, 2),
)


def study_driver(
    paths: list[str],
    inspect: FakeInspector,
    make_dir: Callable[[Path], None],
    fetch: Callable[[str], None],
) -> str:
    """The documented order: list check, then anchor, then destination, then fetch."""
    if check_path_set(paths):
        try:
            ensure_anchor(BASE, False, inspect, make_dir)
        except UnsafeDestinationError:
            pass
        return "refused"
    anchor = ensure_anchor(BASE, True, inspect, make_dir)
    for path in paths:
        safe_destination(anchor, anchor / "ds1", path, inspect)
        fetch(path)
    return "done"


@given(paths=bad_lists, raw=st.sampled_from(["missing", "dir"]))
def test_property_33_part3_bad_list_does_no_io(paths: list[str], raw: str) -> None:
    fake = FakeInspector(build_table([BASE / "data", ANCHOR], ["dir", raw]))
    before = dict(fake.table)
    spy = SpyMakeDir(fake)
    fetched: list[str] = []
    with watch_writes() as writes:
        outcome = study_driver(paths, fake, spy, fetched.append)
    assert outcome == "refused"
    assert fetched == []
    assert spy.calls == []
    assert writes == []
    assert fake.table == before


# Part 4: containment. **Validates: Requirements 3.36, 3.37, 3.38**
_CHAIN = [ANCHOR, ROOT, SNAPSHOTS, FINAL, FINAL / "sub", FINAL / "sub" / "f.csv"]
_CANONICAL = f"snapshots/{HASH}/sub/f.csv"
all_states = st.sampled_from(sorted(STATES))


@given(states=st.lists(all_states, min_size=6, max_size=6), escape=st.booleans())
def test_property_33_part4_destination_stays_inside_and_refuses_links(
    states: list[str], escape: bool
) -> None:
    fake = FakeInspector(build_table(_CHAIN, states))
    first_link = next((c for c, s in zip(_CHAIN, states) if s in LINK_STATES), None)
    patched = realpath_with(outside_for=_CHAIN[-1] if escape else None)
    with watch_writes() as writes, mock.patch.object(snapshot, "_realpath", patched):
        if first_link is not None or escape:
            with pytest.raises(UnsafeDestinationError) as caught:
                safe_destination(ANCHOR, ROOT, _CANONICAL, fake)
            if first_link is not None:
                assert caught.value.reason == "link"
                assert caught.value.path == ascii(str(first_link))
            else:
                assert caught.value.reason == "outside_anchor"
                assert caught.value.path == ascii(str(_CHAIN[-1]))
        else:
            result = safe_destination(ANCHOR, ROOT, _CANONICAL, fake)
            assert result == _CHAIN[-1]
            assert os.path.commonpath([str(ANCHOR), str(result)]) == str(ANCHOR)
    assert writes == []


# Part 5: fail closed. **Validates: Requirements 3.36, 3.37, 3.39**
io_errors = st.sampled_from([PermissionError("denied"), OSError("odd")])
resolve_sites = st.sampled_from(["anchor", "dest"])


@given(
    states=st.lists(st.sampled_from(PLAIN_STATES), min_size=6, max_size=6),
    fail=st.one_of(
        st.none(),
        st.tuples(st.just("inspect"), st.integers(0, 5), io_errors),
        st.tuples(st.just("resolve"), resolve_sites, io_errors),
    ),
)
def test_property_33_part5_destination_fails_closed(
    states: list[str], fail: tuple[str, int | str, OSError] | None
) -> None:
    error = (fail[1], fail[2]) if fail is not None and fail[0] == "inspect" else None
    assert error is None or isinstance(error[0], int)
    fake = FakeInspector(build_table(_CHAIN, states, error))  # type: ignore[arg-type]
    fail_path: Path | None = None
    if fail is not None and fail[0] == "resolve":
        fail_path = ANCHOR if fail[1] == "anchor" else _CHAIN[-1]
    patched = realpath_with(fail_for=fail_path, error=fail[2] if fail else None)
    with watch_writes() as writes, mock.patch.object(snapshot, "_realpath", patched):
        if fail is None:  # missing components are accepted
            assert safe_destination(ANCHOR, ROOT, _CANONICAL, fake) == _CHAIN[-1]
        else:
            with pytest.raises(UnsafeDestinationError) as caught:
                safe_destination(ANCHOR, ROOT, _CANONICAL, fake)
            if fail[0] == "inspect":
                assert caught.value.reason == "cannot_inspect"
                assert caught.value.path == ascii(str(_CHAIN[int(fail[1])]))
            else:
                assert caught.value.reason == "cannot_resolve"
                assert caught.value.path == ascii(str(fail_path))
    assert writes == []


_RENAME = [ANCHOR, ROOT, SNAPSHOTS, FINAL, PENDING]


@given(
    states=st.lists(st.sampled_from(PLAIN_STATES), min_size=5, max_size=5),
    fail=st.one_of(
        st.none(),
        st.tuples(st.just("inspect"), st.integers(0, 4), io_errors),
        st.tuples(st.just("resolve"), resolve_sites, io_errors),
    ),
)
def test_property_33_part5_rename_fails_closed(
    states: list[str], fail: tuple[str, int | str, OSError] | None
) -> None:
    states = [*states[:3], "missing", states[4]]  # an existing final is the existing_snapshot case
    error = (fail[1], fail[2]) if fail is not None and fail[0] == "inspect" else None
    fake = FakeInspector(build_table(_RENAME, states, error))  # type: ignore[arg-type]
    before = dict(fake.table)
    fail_path: Path | None = None
    if fail is not None and fail[0] == "resolve":
        fail_path = ANCHOR if fail[1] == "anchor" else FINAL
    patched = realpath_with(fail_for=fail_path, error=fail[2] if fail else None)
    with watch_writes() as writes, mock.patch.object(snapshot, "_realpath", patched):
        if fail is None:
            safe_snapshot_rename(ANCHOR, PENDING, FINAL, fake)
        else:
            with pytest.raises(UnsafeDestinationError) as caught:
                safe_snapshot_rename(ANCHOR, PENDING, FINAL, fake)
            if fail[0] == "inspect":
                assert caught.value.reason == "cannot_inspect"
                assert caught.value.path == ascii(str(_RENAME[int(fail[1])]))
            else:
                assert caught.value.reason == "cannot_resolve"
                assert caught.value.path == ascii(str(fail_path))
    assert writes == []
    assert fake.table == {**before, **({_RENAME[int(fail[1])]: error[1]} if error else {})}


# Part 6: rename. **Validates: Requirements 3.36, 3.38, 3.39**
@given(states=st.lists(all_states, min_size=5, max_size=5), escape=st.booleans())
def test_property_33_part6_rename_refusals_and_existing_snapshot(
    states: list[str], escape: bool
) -> None:
    fake = FakeInspector(build_table(_RENAME, states))
    before = dict(fake.table)
    first_link = next((c for c, s in zip(_RENAME[:3], states) if s in LINK_STATES), None)
    patched = realpath_with(outside_for=FINAL if escape else None)
    final_state, pending_state = states[3], states[4]
    expected: tuple[type[Exception], str, Path] | None
    if first_link is not None:
        expected = (UnsafeDestinationError, "link", first_link)
    elif final_state in LINK_STATES:  # refused as a link before the existence check
        expected = (UnsafeDestinationError, "link", FINAL)
    elif final_state == "dir":
        expected = (SnapshotExistsError, "existing_snapshot", FINAL)
    elif escape:
        expected = (UnsafeDestinationError, "outside_anchor", FINAL)
    elif pending_state in LINK_STATES:
        expected = (UnsafeDestinationError, "link", PENDING)
    else:
        expected = None
    with watch_writes() as writes, mock.patch.object(snapshot, "_realpath", patched):
        if expected is None:
            safe_snapshot_rename(ANCHOR, PENDING, FINAL, fake)
        else:
            with pytest.raises(UnsafeDestinationError) as caught:
                safe_snapshot_rename(ANCHOR, PENDING, FINAL, fake)
            kind, reason, path = expected
            assert caught.value.reason == reason
            assert caught.value.path == ascii(str(path))
            assert isinstance(caught.value, SnapshotExistsError) == (kind is SnapshotExistsError)
    assert writes == []
    assert fake.table == before


# Part 7: anchor. **Validates: Requirements 3.40, 3.41**
_DATA = BASE / "data"
_RAW = BASE / "data" / "raw"


@given(
    ok=st.booleans(),
    data=all_states,
    raw=all_states,
    escape=st.booleans(),
)
def test_property_33_part7_anchor_follows_the_oracle(
    ok: bool, data: str, raw: str, escape: bool
) -> None:
    fake = FakeInspector(build_table([_DATA, _RAW], [data, raw]))
    spy = SpyMakeDir(fake)
    created = raw == "missing" and data == "dir" and ok
    reason: str | None = None
    path = _RAW
    if data in LINK_STATES:
        reason, path = "link", _DATA
    elif data == "missing":
        reason, path = "missing_data_dir", _DATA
    elif raw in LINK_STATES:
        reason = "link"
    elif raw == "missing" and not ok:
        reason = "whole_list_not_ok"
    elif escape:
        reason = "outside_anchor"
    patched = realpath_with(
        outside_for=_RAW if escape else None, outside=BASE.parent / "elsewhere"
    )
    with watch_writes() as writes, mock.patch.object(snapshot, "_realpath", patched):
        if reason is None:
            assert ensure_anchor(BASE, ok, fake, spy) == _RAW
        else:
            with pytest.raises(UnsafeDestinationError) as caught:
                ensure_anchor(BASE, ok, fake, spy)
            assert caught.value.reason == reason
            assert caught.value.path == ascii(str(path))
    assert writes == []
    assert spy.calls == ([_RAW] if created else [])  # data/ is never created
    assert _DATA not in spy.calls
    if created:
        assert fake.table[_RAW] == DIR  # created as an ordinary folder, then inspected again
    elif raw == "missing":
        assert _RAW not in fake.table


@given(
    ok=st.booleans(),
    fail=st.one_of(
        st.tuples(st.just("inspect"), st.sampled_from(["data", "raw"]), io_errors),
        st.tuples(st.just("resolve"), st.sampled_from(["root", "raw"]), io_errors),
    ),
)
def test_property_33_part7_anchor_fails_closed(ok: bool, fail: tuple[str, str, OSError]) -> None:
    kind, site, exc = fail
    table: dict[Path, Inspection | Exception] = {_DATA: DIR, _RAW: DIR}
    if kind == "inspect":
        table[_DATA if site == "data" else _RAW] = exc
    fake = FakeInspector(table)
    spy = SpyMakeDir(fake)
    failing = None if kind == "inspect" else (BASE if site == "root" else _RAW)
    patched = realpath_with(fail_for=failing, error=exc)
    with watch_writes() as writes, mock.patch.object(snapshot, "_realpath", patched):
        with pytest.raises(UnsafeDestinationError) as caught:
            ensure_anchor(BASE, ok, fake, spy)
    expected_path = {"data": _DATA, "raw": _RAW, "root": BASE}[site]
    assert caught.value.reason == ("cannot_inspect" if kind == "inspect" else "cannot_resolve")
    assert caught.value.path == ascii(str(expected_path))
    assert writes == []
    assert spy.calls == []
