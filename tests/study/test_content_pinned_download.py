"""Content-pinned downloads: refusals before any fetch, changed or missing remote files, snapshots.

The script order is composed here from the real parts: ``check_pin_file``, ``ensure_anchor``,
``raw_root`` and then ``download_one`` for every entry. This test covers the library side of
that order (pin check, then anchor, then download). The real script order of
``scripts/download_study.py`` is tested in task 5.7. No network: every fetch is a fake.
The tests assert that every check and refusal runs and fails closed (R3.42); they make no
claim about preservation under a simulated race.
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.ingest.study.docs import PinApproval, PinCapture, PinFile, ScopeDecision
from annotation_autopsy.ingest.study.download import DownloadError, PinEntry, download_one
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import (
    CapturedFile,
    FileListing,
    PinSettings,
    build_proposed_pin_file,
    check_pin_file,
    raw_root,
)
from annotation_autopsy.ingest.study.snapshot import ensure_anchor
from tests.fixtures.study_synthetic import scope_decision, scope_file_data
from tests.support.study_pin_digest import with_digest

CAPTURE = PinCapture(captured_at_utc="synthetic-time", tool_revision="synthetic-rev", captured_by="synthetic-person")
NAMES = ["data/a.csv", "data/b.csv"]
BODIES: dict[str, bytes] = {n: n.encode() for n in NAMES}
OTHER_SHA = hashlib.sha256(b"other").hexdigest()
NOW = datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


class Refused(Exception):
    """The script order stopped at the pin check; ``problems`` lists the reasons."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def make_scope() -> ScopeDecision:
    files = [scope_file_data(path=n) for n in NAMES]
    return scope_decision(files=files)


def make_pin(bodies: Mapping[str, bytes] = BODIES) -> PinFile:
    listings = [FileListing(n, "https://example.invalid/" + n, None, (), ()) for n in NAMES]
    captured = {n: CapturedFile(len(bodies[n]), hashlib.sha256(bodies[n]).hexdigest()) for n in NAMES}
    settings = PinSettings("pin-v1", "content_pinned", None, CAPTURE, "synthetic-note")
    proposed = build_proposed_pin_file(make_scope(), listings, captured, settings)
    approval = PinApproval(by="synthetic-owner", date="synthetic-date", approved_revision=proposed.revision,
                           confirmed_query_urls=[])
    return with_digest(proposed.model_copy(update={"status": "approved", "approval": approval}))


def with_entry(pin: PinFile, index: int, **changes: Any) -> PinFile:
    entries = list(pin.entries)
    entries[index] = entries[index].model_copy(update=changes)
    return pin.model_copy(update={"entries": entries})


class Server:
    """A fake remote: serves ``bodies`` by URL, records every call, can fail for chosen URLs."""

    def __init__(self, bodies: Mapping[str, bytes] = BODIES, missing: tuple[str, ...] = (),
                 down: bool = False) -> None:
        self.by_url = {"https://example.invalid/" + n: b for n, b in bodies.items()}
        self.missing = {"https://example.invalid/" + n for n in missing}
        self.down = down
        self.calls: list[str] = []

    def __call__(self, url: str) -> Iterator[bytes]:
        self.calls.append(url)
        if self.down:
            raise TimeoutError("source unavailable")
        if url in self.missing or url not in self.by_url:
            raise FileNotFoundError("404 " + url)
        return iter([self.by_url[url]])


def run_script_order(pin: PinFile, repo: Path, fetch: Any) -> Path:
    """check_pin_file, then ensure_anchor, then download_one for every entry (the script order)."""
    problems = check_pin_file(pin, make_scope())
    if problems:
        raise Refused(problems)
    paths = StudyPaths(repo)
    anchor = ensure_anchor(repo, True)
    root = raw_root(paths, "ds", pin)
    for e in pin.entries:
        entry = PinEntry(e.path, e.url, e.size, e.sha256, e.sha256_label, e.revision, pin.pin_version)
        download_one(entry, anchor, root, fetch, lambda: NOW)
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    base = tmp_path.resolve()
    (base / "data").mkdir()
    return base


def tree(folder: Path) -> dict[str, bytes | None]:
    return {p.relative_to(folder).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in sorted(folder.rglob("*"))}


# ---------------------------------------------------------------- refused before any fetch


def test_an_approved_pin_downloads_into_its_snapshot_folder(repo: Path) -> None:
    pin = make_pin()
    root = run_script_order(pin, repo, Server())
    assert root == repo / "data" / "raw" / "ds" / "snapshots" / pin.revision.removeprefix("content-sha256:")
    assert (root / "data" / "a.csv").read_bytes() == BODIES["data/a.csv"]
    assert (root / "data" / "b.csv.provenance.json").is_file()


def _unapproved() -> PinFile:
    return make_pin().model_copy(update={"status": "proposed"})


def _no_approval_block() -> PinFile:
    empty = PinApproval(by=None, date=None, approved_revision=None, confirmed_query_urls=[])
    return make_pin().model_copy(update={"approval": empty})


def _tampered_revision() -> PinFile:
    return make_pin().model_copy(update={"revision": "content-sha256:" + OTHER_SHA})


def _tampered_approved_revision() -> PinFile:
    pin = make_pin()
    approval = pin.approval.model_copy(update={"approved_revision": "content-sha256:" + OTHER_SHA})
    return pin.model_copy(update={"approval": approval})


@pytest.mark.parametrize("build", [
    _unapproved,
    _no_approval_block,
    _tampered_revision,
    _tampered_approved_revision,
    lambda: with_entry(make_pin(), 0, sha256=OTHER_SHA),
    lambda: with_entry(make_pin(), 0, size=999),
    lambda: with_entry(make_pin(), 0, path="data/c.csv"),
    lambda: with_entry(make_pin(), 0, url="https://example.invalid/changed.csv"),
], ids=["unapproved", "no_approval_block", "revision", "approved_revision", "sha256", "size", "path", "url"])
def test_unusable_pins_are_refused_before_any_fetch_and_create_nothing(repo: Path, build: Any) -> None:
    server = Server()
    before = tree(repo)
    with pytest.raises(Refused) as caught:
        run_script_order(build(), repo, server)
    assert caught.value.problems
    assert server.calls == [] and tree(repo) == before


# ---------------------------------------------------------------- remote problems


def test_a_missing_remote_file_is_refused_naming_the_file(repo: Path) -> None:
    server = Server(missing=("data/b.csv",))
    with pytest.raises(DownloadError) as caught:
        run_script_order(make_pin(), repo, server)
    assert "data/b.csv" in str(caught.value) and "example.invalid" in str(caught.value)
    assert "https://example.invalid/data/b.csv" not in str(caught.value)  # host only (R4.18)
    root = repo / "data" / "raw" / "ds" / "snapshots"
    assert not [p for p in root.rglob("*") if p.name.endswith(".part") or p.name.startswith(".dl-")]
    assert not list(root.rglob("b.csv*"))


def test_changed_remote_bytes_name_expected_and_observed_values(repo: Path) -> None:
    pin = make_pin()
    changed = {**BODIES, "data/a.csv": b"changed!!!"}
    with pytest.raises(DownloadError) as caught:
        run_script_order(pin, repo, Server(changed))
    text = str(caught.value)
    assert "data/a.csv" in text and pin.entries[0].sha256 in text
    assert hashlib.sha256(b"changed!!!").hexdigest() in text
    assert str(len(b"changed!!!")) in text


def test_changed_or_unavailable_remote_leaves_an_existing_snapshot_byte_identical(repo: Path) -> None:
    pin = make_pin()
    root = run_script_order(pin, repo, Server())
    before = tree(root)
    # an unavailable source and a source that serves changed bytes: existing files are verified, not fetched
    for server in (Server(down=True), Server({n: b"changed" for n in NAMES})):
        run_script_order(pin, repo, server)
        assert server.calls == [] and tree(root) == before
    # one file lost: the changed remote bytes are refused and the other file and its provenance stay identical
    (root / "data" / "b.csv").unlink()
    (root / "data" / "b.csv.provenance.json").unlink()
    kept = {k: v for k, v in tree(root).items() if k.startswith("data/a.csv")}
    for server in (Server(down=True), Server({n: b"changed" for n in NAMES})):
        with pytest.raises(DownloadError):
            run_script_order(pin, repo, server)
        assert {k: v for k, v in tree(root).items() if k.startswith("data/a.csv")} == kept
        assert sorted(tree(root)) == ["data", "data/a.csv", "data/a.csv.provenance.json"]


def test_a_second_capture_with_a_new_revision_lands_in_a_distinct_snapshot_folder(repo: Path) -> None:
    first_pin = make_pin()
    first_root = run_script_order(first_pin, repo, Server())
    first_tree = tree(first_root)
    new_bodies = {**BODIES, "data/a.csv": b"new content of a"}
    second_pin = make_pin(new_bodies)
    assert second_pin.revision != first_pin.revision
    second_root = run_script_order(second_pin, repo, Server(new_bodies))
    assert second_root != first_root and second_root.parent == first_root.parent
    assert tree(first_root) == first_tree
    assert (second_root / "data" / "a.csv").read_bytes() == b"new content of a"
