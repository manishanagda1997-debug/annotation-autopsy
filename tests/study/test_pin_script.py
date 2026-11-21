"""Tests of ``scripts/pin_study.py`` (task 5.6). No real network, ever.

Every run uses a temporary repository root ``tmp_path/repo``, synthetic documents and a fake
fetch (a callable ``url -> Iterable[bytes]``). The module-level ``default_fetch`` of the script
is replaced by a spy for the whole file, so a test that fails to inject a fetch can never reach
a real URL. No test claims preservation under a simulated race (R3.42).
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import pin_study
from annotation_autopsy.ingest.study.docs import PinFile, ScopeDecision, read_document, write_document
from annotation_autopsy.ingest.study.pinning import check_pin_file
from annotation_autopsy.ingest.study.snapshot import Inspection, os_inspect
from tests.fixtures.study_synthetic import (
    dataset_record,
    licence_entry_data,
    scope_decision,
    scope_file_data,
)
from annotation_autopsy.ingest.study.download import read_capture_record
from fetch_study import FetchError
from tests.support.network_scan import scan_source, violations
from tests.support.stream_doubles import (
    FRAGMENT_SECRET,
    MESSAGE_SECRET,
    PATH_SECRET,
    QUERY_SECRET,
    Result,
    Stream,
    error_texts,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "pin_study.py"
ID = "synthetic-dataset"
URL_A = "https://example.invalid/files/a.csv"
URL_B = "https://example.invalid/files/b.csv"
CHK_URL = "https://example.invalid/files/SHA256SUMS"
BODY_A = b"id,label\n1,a\n"
BODY_B = b"id,label\n2,b\n3,c\n"
NOW = datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
COMMIT = "c" * 40


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


@dataclass(frozen=True)
class Spec:
    path: str
    url: str
    body: bytes
    size: int | None = None
    identifiers: tuple[dict[str, str], ...] = ()


def spec_a(**changes: Any) -> Spec:
    return Spec("data/a.csv", URL_A, BODY_A, **changes)


def spec_b(**changes: Any) -> Spec:
    return Spec("data/b.csv", URL_B, BODY_B, **changes)


def lfs(body: bytes) -> dict[str, str]:
    return {"type": "lfs_sha256", "value": sha(body)}


class FakeGit:
    """A fake git runner (no real git call). ``fail`` names the refusal to simulate."""

    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, args: Any) -> str:
        self.calls.append(tuple(args))
        step = args[0]
        if self.fail == "unavailable":
            raise OSError("synthetic: no git")
        if step == "rev-parse":
            return "false\n" if self.fail == "not_tree" else "true\n"
        if step == "ls-files" and self.fail == "untracked":
            raise OSError("synthetic: not tracked")
        if step == "status" and self.fail == "dirty":
            return " M data/study_datasets/x/scope_decision.json\n"
        return ""


class FakeFetch:
    """Serves bodies in two chunks, records every requested URL and can fail on one URL."""

    def __init__(self, bodies: dict[str, bytes], fail_url: str | None = None,
                 hook: Callable[[str], None] | None = None) -> None:
        self.bodies = bodies
        self.fail_url = fail_url
        self.hook = hook
        self.calls: list[str] = []

    def __call__(self, url: str) -> Iterator[bytes]:
        self.calls.append(url)
        if url == self.fail_url:
            raise OSError("synthetic failure")
        if self.hook is not None:
            self.hook(url)
        body = self.bodies[url]
        return iter([body[:5], body[5:]])


def fetch_for(*specs: Spec, checksum: str | None = None, **kwargs: Any) -> FakeFetch:
    bodies = {s.url: s.body for s in specs}
    if checksum is not None:
        bodies[CHK_URL] = checksum.encode("utf-8")
    return FakeFetch(bodies, **kwargs)


@dataclass
class Env:
    repo: Path
    sources: Path
    specs: list[Spec] = field(default_factory=list)

    @property
    def raw(self) -> Path:
        return self.repo / "data" / "raw" / ID

    @property
    def pin_path(self) -> Path:
        return self.repo / "data" / "study_datasets" / ID / "pin_file.json"

    def args(self, mode: str, kind: str = "commit", pin_version: str = "pin-v1", out: Path | None = None,
             extra: tuple[str, ...] = ()) -> list[str]:
        result = ["--dataset-id", ID, "--mode", mode, "--root", str(self.repo), "--sources", str(self.sources),
                  "--revision-kind", kind, "--pin-version", pin_version, "--captured-by", "tester"]
        result += ["--revision-note", "synthetic note"] if kind == "content_pinned" else ["--revision", COMMIT]
        if out is not None:
            result += ["--out", str(out)]
        return result + list(extra)

    def run(self, mode: str, fetch: Any = None, kind: str = "commit", pin_version: str = "pin-v1",
            out: Path | None = None, inspect: Any = os_inspect, git: Any = None) -> int:
        runner = git if git is not None else FakeGit()
        return pin_study.main(self.args(mode, kind, pin_version, out), fetch=fetch, now=lambda: NOW, inspect=inspect,
                              git_runner=runner)

    def pin(self, path: Path | None = None) -> PinFile:
        return read_document(path or self.pin_path, PinFile)


def make_env(tmp_path: Path, specs: list[Spec], *, checksum_covers: list[str] | None = None, status: str = "confirmed",
             entry_covers: list[str] | None = None, file_entries: list[str] | None = None, raw: bool = False,
             scope_extra: dict[str, dict[str, Any]] | None = None, scope_hosts: list[str] | None = None) -> Env:
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    if raw:
        (repo / "data" / "raw").mkdir()
    folder = repo / "data" / "study_datasets" / ID
    entry = licence_entry_data(status=status, covers=entry_covers or ["synthetic-group-1"])
    write_document(folder / "dataset_record.json", dataset_record(licence_entries=[entry]))
    extra = scope_extra or {}
    files = [
        scope_file_data(path=s.path, licence_entries=file_entries or ["synthetic-entry-1"], **extra.get(s.path, {}))
        for s in specs
    ]
    skip = scope_file_data(path="data/skip.csv", role="exclude", licence_entries=[], reason="synthetic-reason")
    hosts = {} if scope_hosts is None else {"allowed_redirect_hosts": scope_hosts}
    write_document(folder / "scope_decision.json", scope_decision(files=[*files, skip], **hosts))
    document = {
        "files": [
            {"path": s.path, "url": s.url, "size": s.size, "identifiers": list(s.identifiers), "unclassified": []}
            for s in specs
        ],
        "checksum_files": [{"url": CHK_URL, "covers": checksum_covers}] if checksum_covers else [],
    }
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps(document), encoding="utf-8")
    return Env(repo, sources, specs)


def tree(folder: Path) -> dict[str, bytes | None]:
    return {p.relative_to(folder).as_posix(): (p.read_bytes() if p.is_file() else None) for p in sorted(folder.rglob("*"))}


def oracle_hex(items: list[tuple[str, str, bytes]]) -> str:
    """Independent oracle of the Content_Pinned_Revision: sha256 of the canonical manifest bytes."""
    entries = sorted(
        ({"path": p, "sha256": sha(b), "size": len(b), "url": u} for p, u, b in items),
        key=lambda e: e["path"].encode("utf-8"),
    )
    text = json.dumps({"entries": entries, "format": "snapshot-manifest-v1"}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def checksum_text(*specs: Spec) -> str:
    return "".join(f"{sha(s.body)}  {s.path}\n" for s in specs)


@pytest.fixture(autouse=True)
def default_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the real ``default_fetch`` of the script with a spy that records and raises."""
    calls: list[str] = []

    def spy(url: str, **kwargs: Any) -> Iterator[bytes]:
        calls.append(url)
        raise RuntimeError("sentinel: the real fetch must not be used in a test")

    monkeypatch.setattr(pin_study, "default_fetch", spy)
    return calls


# ---------------------------------------------------------------- bad list, anchor, URL check


def test_bad_path_list_creates_nothing_and_never_calls_fetch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    specs = [spec_a(), Spec("data/CON.txt", "https://example.invalid/c", b"c"),
             Spec("data/Dup.csv", "https://example.invalid/d1", b"d"), Spec("data/dup.csv", "https://example.invalid/d2", b"e")]
    env = make_env(tmp_path, specs)
    fetch = fetch_for(*specs)
    before = tree(env.repo)
    assert env.run("capture", fetch) == 2
    err = capsys.readouterr().err
    assert "CON.txt" in err and "reserved_name" in err and "case_collision" in err
    assert not (env.repo / "data" / "raw").exists()
    assert tree(env.repo) == before
    assert fetch.calls == []


def test_missing_data_folder_stops_naming_data_and_creates_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()])
    fetch = fetch_for(spec_a())
    before = tree(env.repo)

    def inspector(path: Path) -> Inspection:
        if path.name == "data" and path.parent.name == "repo":
            raise FileNotFoundError(path)
        return os_inspect(path)

    assert env.run("capture", fetch, inspect=inspector) == 3
    err = capsys.readouterr().err
    assert "missing_data_dir" in err and "data" in err
    assert tree(env.repo) == before and fetch.calls == []


def test_a_link_at_data_raw_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()], raw=True)
    fetch = fetch_for(spec_a())

    def inspector(path: Path) -> Inspection:
        if path.name == "raw":
            return Inspection(exists=True, is_link=True, is_dir=True)
        return os_inspect(path)

    assert env.run("capture", fetch, inspect=inspector) == 3
    assert "link" in capsys.readouterr().err
    assert fetch.calls == [] and not env.pin_path.exists()


@pytest.mark.parametrize(("url", "code"), [
    ("https://example.invalid/files/a.csv?sig=SECRETVALUE&se=2030-01-01", 3),
    ("https://user:pw0rd@example.invalid/files/a.csv", 2),  # user information fails the https rule first
    ("https://example.invalid/files/a.csv#access_token=SECRETVALUE", 3),
])
def test_token_suspected_url_stops_before_any_fetch_and_prints_the_host_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str, code: int
) -> None:
    specs = [Spec("data/a.csv", url, BODY_A)]
    env = make_env(tmp_path, specs)
    fetch = fetch_for(*specs)
    assert env.run("capture", fetch) == code
    shown = capsys.readouterr()
    text = shown.out + shown.err
    assert "example.invalid" in text and "data/a.csv" in text
    for hidden in ("/files/a.csv", "SECRETVALUE", "pw0rd", "2030", "sig", "access_token"):
        assert hidden not in text
    assert fetch.calls == [] and not env.pin_path.exists()
    assert not (env.repo / "data" / "raw").exists()


def test_url_with_a_plain_query_proceeds_to_a_proposed_pin_that_cannot_be_approved(tmp_path: Path) -> None:
    url = "https://example.invalid/files/a.csv?download=1"
    specs = [Spec("data/a.csv", url, BODY_A)]
    env = make_env(tmp_path, specs)
    assert env.run("capture", fetch_for(*specs)) == 0
    pin = env.pin()
    assert pin.entries[0].url == url and pin.entries[0].url_check == "query_confirmed_by_owner"
    scope = read_document(env.repo / "data" / "study_datasets" / ID / "scope_decision.json", ScopeDecision)
    assert any("confirmed_query_urls" in p for p in check_pin_file(pin, scope))


# ---------------------------------------------------------------- licence gate


@pytest.mark.parametrize("mode", ["list", "capture"])
@pytest.mark.parametrize("case", ["unconfirmed", "blocked", "uncovered"])
def test_licence_refusal_builds_no_fetch_and_writes_no_pin(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], mode: str, case: str
) -> None:
    kwargs: dict[str, Any] = {"status": case} if case != "uncovered" else {
        "entry_covers": ["other-group"], "file_entries": ["no-such-entry"]}
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs, checksum_covers=["data/a.csv"], **kwargs)
    assert env.run(mode) == 3  # no injected fetch: the real one would be built after the gate
    assert "licence gate refused" in capsys.readouterr().err
    assert default_calls == []
    assert not env.pin_path.exists()


def test_approval_required_group_is_refused_in_capture_and_not_read_in_list(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    specs = [spec_a(), spec_b(size=len(BODY_B), identifiers=(lfs(BODY_B),))]
    extra = {"data/a.csv": {"approval_required_for_download": True}}
    env = make_env(tmp_path, specs, scope_extra=extra)
    fetch = fetch_for(*specs)
    assert env.run("capture", fetch) == 3
    assert "synthetic-group-1" in capsys.readouterr().err and fetch.calls == []
    env2 = make_env(tmp_path / "second", specs, checksum_covers=["data/b.csv"], scope_extra=extra)
    fetch2 = fetch_for(*specs, checksum=checksum_text(spec_b()))
    assert env2.run("list", fetch2) == 0
    assert fetch2.calls == [CHK_URL] and not env2.pin_path.exists()


# ---------------------------------------------------------------- list mode


def test_list_mode_reads_only_checksum_files_and_writes_a_proposed_pin_when_all_are_published(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, b = spec_a(size=len(BODY_A)), spec_b(size=len(BODY_B), identifiers=(lfs(BODY_B),))
    env = make_env(tmp_path, [a, b], checksum_covers=["data/a.csv"])
    fetch = fetch_for(a, b, checksum=checksum_text(a))
    assert env.run("list", fetch) == 0
    assert fetch.calls == [CHK_URL]
    pin = env.pin()
    assert pin.status == "proposed" and pin.revision == COMMIT and pin.capture.captured_by == "tester"
    assert pin.capture.captured_at_utc == "2025-01-02T03:04:05Z"
    assert (pin.approval.by, pin.approval.date, pin.approval.approved_revision, pin.approval.confirmed_query_urls) == (None, None, None, [])
    labels = {e.path: (e.sha256_label, e.sha256) for e in pin.entries}
    assert labels == {"data/a.csv": ("author_sha256_file", sha(BODY_A)), "data/b.csv": ("lfs_sha256", sha(BODY_B))}
    assert "published_sha256" in capsys.readouterr().out
    assert not env.raw.exists()


def test_list_mode_with_a_git_blob_id_only_writes_nothing_and_names_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blob = {"type": "git_blob_id", "value": "e" * 40}
    a, b = spec_a(size=len(BODY_A)), spec_b(size=len(BODY_B), identifiers=(blob,))
    env = make_env(tmp_path, [a, b], checksum_covers=["data/a.csv"])
    fetch = fetch_for(a, b, checksum=checksum_text(a))
    assert env.run("list", fetch) == 0
    out = capsys.readouterr().out
    assert "need capture" in out and "data/b.csv" in out and "data/a.csv'" not in out.split("need capture")[1]
    assert fetch.calls == [CHK_URL] and not env.pin_path.exists()


def test_list_mode_for_content_pinned_always_needs_capture(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = spec_a(size=len(BODY_A), identifiers=(lfs(BODY_A),))
    env = make_env(tmp_path, [a])
    fetch = fetch_for(a)
    assert env.run("list", fetch, kind="content_pinned") == 0
    out = capsys.readouterr().out
    assert "need capture" in out and "data/a.csv" in out.split("need capture")[1]
    assert fetch.calls == [] and not env.pin_path.exists()


def test_list_mode_with_conflicting_published_values_exits_4(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = spec_a(size=len(BODY_A), identifiers=(lfs(b"other"),))
    env = make_env(tmp_path, [a], checksum_covers=["data/a.csv"])
    assert env.run("list", fetch_for(a, checksum=checksum_text(a))) == 4
    assert "identifier conflict" in capsys.readouterr().err and not env.pin_path.exists()


# ---------------------------------------------------------------- capture, commit kind


def test_capture_commit_kind_quarantines_only_what_is_needed_and_stays_proposed(tmp_path: Path) -> None:
    a, b = spec_a(), spec_b(size=len(BODY_B), identifiers=(lfs(BODY_B),))
    env = make_env(tmp_path, [a, b])
    fetch = fetch_for(a, b)
    assert env.run("capture", fetch) == 0
    assert fetch.calls == [URL_A]
    assert (env.raw / ".captured" / "data" / "a.csv").read_bytes() == BODY_A
    assert not (env.raw / ".captured" / "data" / "b.csv").exists()
    pin = env.pin()
    assert pin.status == "proposed" and pin.revision_kind == "commit"
    assert (pin.approval.by, pin.approval.date, pin.approval.approved_revision) == (None, None, None)
    entries = {e.path: e for e in pin.entries}
    assert (entries["data/a.csv"].sha256_label, entries["data/a.csv"].sha256, entries["data/a.csv"].size) == (
        "computed_by_download", sha(BODY_A), len(BODY_A))
    assert entries["data/b.csv"].sha256_label == "lfs_sha256"


def test_capture_that_contradicts_a_published_hash_exits_4_and_leaves_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = spec_a(identifiers=(lfs(b"not the served bytes"),))
    env = make_env(tmp_path, [a], raw=True)
    before = tree(env.repo)
    assert env.run("capture", fetch_for(a)) == 4
    assert "data/a.csv" in capsys.readouterr().err
    assert tree(env.repo) == before


@pytest.mark.parametrize("kind", ["commit", "content_pinned"])
def test_failing_fetch_mid_capture_removes_everything_created(tmp_path: Path, kind: str) -> None:
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs, raw=True)
    before = tree(env.repo)
    assert env.run("capture", fetch_for(*specs, fail_url=URL_B), kind=kind) == 4
    assert tree(env.repo) == before


# ---------------------------------------------------------------- capture, content_pinned


def test_content_pinned_capture_uses_pending_then_one_rename_to_the_revision_folder(tmp_path: Path) -> None:
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs)
    pending = env.raw / "snapshots" / ".pending-pin-v1"
    seen: list[bool] = []

    def hook(url: str) -> None:
        if url == URL_B:
            seen.append((pending / ".captured" / "data" / "a.csv").is_file())

    assert env.run("capture", fetch_for(*specs, hook=hook), kind="content_pinned") == 0
    assert seen == [True]
    digest = oracle_hex([(s.path, s.url, s.body) for s in specs])
    final = env.raw / "snapshots" / digest
    assert not pending.exists()
    assert sorted(p.name for p in (env.raw / "snapshots").iterdir()) == [digest]
    assert (final / ".captured" / "data" / "a.csv").read_bytes() == BODY_A
    assert (final / ".captured" / "data" / "b.csv").read_bytes() == BODY_B
    pin = env.pin()
    assert pin.status == "proposed" and pin.revision_kind == "content_pinned"
    assert pin.revision == "content-sha256:" + digest and pin.manifest_format == "snapshot-manifest-v1"
    assert pin.revision_note == "synthetic note"
    assert {e.revision for e in pin.entries} == {pin.revision}
    assert {e.sha256_label for e in pin.entries} == {"computed_by_download"}
    assert (pin.approval.by, pin.approval.date, pin.approval.approved_revision) == (None, None, None)


def test_a_duplicate_snapshot_stops_and_leaves_the_pending_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs)
    assert env.run("capture", fetch_for(*specs), kind="content_pinned") == 0
    digest = oracle_hex([(s.path, s.url, s.body) for s in specs])
    before = tree(env.raw / "snapshots" / digest)
    second_out = tmp_path / "second.json"
    capsys.readouterr()
    assert env.run("capture", fetch_for(*specs), kind="content_pinned", pin_version="pin-v2", out=second_out) == 3
    assert "content equals an existing snapshot" in capsys.readouterr().err
    pending = env.raw / "snapshots" / ".pending-pin-v2"
    assert (pending / ".captured" / "data" / "a.csv").read_bytes() == BODY_A
    assert not second_out.exists()
    assert tree(env.raw / "snapshots" / digest) == before


def test_a_link_at_the_final_snapshot_path_is_refused_and_pending_stays(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs)
    digest = oracle_hex([(s.path, s.url, s.body) for s in specs])

    def inspector(path: Path) -> Inspection:
        if path.name == digest and path.parent.name == "snapshots":
            return Inspection(exists=True, is_link=True)
        return os_inspect(path)

    assert env.run("capture", fetch_for(*specs), kind="content_pinned", inspect=inspector) == 3
    assert "link" in capsys.readouterr().err
    pending = env.raw / "snapshots" / ".pending-pin-v1"
    assert (pending / ".captured" / "data" / "b.csv").read_bytes() == BODY_B
    assert not (env.raw / "snapshots" / digest).exists() and not env.pin_path.exists()


def test_an_existing_pin_file_is_never_overwritten(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()])
    env.pin_path.write_bytes(b"approved content")
    fetch = fetch_for(spec_a())
    before = tree(env.repo)
    assert env.run("capture", fetch) == 2
    assert "pin_file.json" in capsys.readouterr().err
    assert tree(env.repo) == before and fetch.calls == []
    assert not (env.repo / "data" / "raw").exists()


def test_raw_dir_is_not_an_option(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()])
    code = pin_study.main(env.args("capture", extra=("--raw-dir", str(tmp_path / "elsewhere"))), fetch=fetch_for(spec_a()))
    assert code == 2 and "--raw-dir" in capsys.readouterr().err
    assert not (tmp_path / "elsewhere").exists()


@pytest.mark.parametrize("bad", [
    ["--revision-kind", "content_pinned", "--revision", COMMIT, "--revision-note", "n"],
    ["--revision-kind", "content_pinned"],
    ["--revision-kind", "commit", "--revision", "main"],
])
def test_revision_options_are_validated(tmp_path: Path, bad: list[str]) -> None:
    env = make_env(tmp_path, [spec_a()])
    argv = ["--dataset-id", ID, "--mode", "list", "--root", str(env.repo), "--sources", str(env.sources),
            "--pin-version", "pin-v1", "--captured-by", "tester", *bad]
    assert pin_study.main(argv, fetch=fetch_for(spec_a())) == 2


# ---------------------------------------------------------------- the real fetch is built only after the checks


def test_the_real_fetch_is_used_only_after_the_gate_and_in_capture_only_after_the_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = spec_a(size=len(BODY_A))
    env = make_env(tmp_path, [a], checksum_covers=["data/a.csv"])
    seen: list[tuple[str, bool]] = []

    def spy(url: str, **kwargs: Any) -> Iterator[bytes]:
        seen.append((url, (env.repo / "data" / "raw").is_dir()))
        raise RuntimeError("sentinel")

    monkeypatch.setattr(pin_study, "default_fetch", spy)
    assert env.run("list") == 4  # the sentinel is a retrieval failure
    assert seen == [(CHK_URL, False)]  # list mode never creates data/raw/ (R3.40)
    seen.clear()
    (tmp_path / "second").mkdir()
    env2 = make_env(tmp_path / "second", [a], checksum_covers=["data/a.csv"])
    spy_seen: list[bool] = []

    def spy2(url: str, **kwargs: Any) -> Iterator[bytes]:
        spy_seen.append((env2.repo / "data" / "raw").is_dir())
        raise RuntimeError("sentinel")

    monkeypatch.setattr(pin_study, "default_fetch", spy2)
    assert env2.run("capture") == 4
    assert spy_seen == [True]  # capture creates data/raw/ before the first fetch, after all checks


def test_a_refused_run_never_reaches_the_real_fetch(tmp_path: Path, default_calls: list[str]) -> None:
    env = make_env(tmp_path, [spec_a()], checksum_covers=["data/a.csv"], status="unconfirmed")
    assert env.run("list") == 3
    assert default_calls == []


# ---------------------------------------------------------------- source scan


def test_the_script_has_no_network_library_and_no_subprocess() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    tree_ = ast.parse(source)
    modules: set[str] = set()
    for node in ast.walk(tree_):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    allowed = {"__future__", "argparse", "collections", "dataclasses", "datetime", "os", "pathlib", "re", "sys",
               "typing", "pydantic", "annotation_autopsy", "fetch_study"}
    assert modules <= allowed
    assert "subprocess" not in source
    assert violations("scripts/pin_study.py", scan_source(source)) == []


def test_the_script_file_is_utf8_without_bom_and_lf_only() -> None:
    data = SCRIPT.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data
    data.decode("utf-8")
    assert os.path.getsize(SCRIPT) > 0


# ---------------------------------------------------------------- task 5.13: streams, hosts, Capture_Records


class MapFetch:
    """Maps a URL to a factory of the object the fetch returns; records the requested URLs."""

    def __init__(self, factories: dict[str, Callable[[], Any]]) -> None:
        self.factories = factories
        self.calls: list[str] = []

    def __call__(self, url: str) -> Any:
        self.calls.append(url)
        return self.factories[url]()


def stream_of(body: bytes, **kwargs: Any) -> Stream:
    return Stream([body[:5], body[5:]], **kwargs)


def test_capture_writes_a_capture_record_with_the_stream_values(tmp_path: Path) -> None:
    env = make_env(tmp_path, [spec_a()])
    fetch = MapFetch({URL_A: lambda: stream_of(BODY_A, final_host="cdn.example.invalid", redirect_count=2)})
    assert env.run("capture", fetch) == 0
    record = read_capture_record(env.raw / ".captured" / "data" / "a.csv")
    assert record is not None
    assert (record.final_host, record.redirect_count, record.size, record.sha256) == (
        "cdn.example.invalid", 2, len(BODY_A), sha(BODY_A))
    assert (env.raw / ".captured" / "data" / "a.csv.capture.json").is_file()
    assert fetch.calls == [URL_A]


def test_a_later_failure_removes_the_captured_files_and_their_capture_records(tmp_path: Path) -> None:
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs, raw=True)
    seen: list[bool] = []

    def hook(url: str) -> None:
        if url == URL_B:
            seen.append((env.raw / ".captured" / "data" / "a.csv.capture.json").is_file())

    before = tree(env.repo)
    assert env.run("capture", fetch_for(*specs, fail_url=URL_B, hook=hook)) == 4
    assert seen == [] or seen == [True]
    assert tree(env.repo) == before
    assert not list(env.repo.rglob("*.capture.json"))


@pytest.mark.parametrize("mode", ["list", "capture"])
def test_the_proposed_pin_file_lists_the_exact_scope_decision_hosts(tmp_path: Path, mode: str) -> None:
    hosts = ["*.Example.invalid", "cdn.example.org"]
    a = spec_a(size=len(BODY_A), identifiers=(lfs(BODY_A),))
    env = make_env(tmp_path, [a], scope_hosts=hosts)
    assert env.run(mode, fetch_for(a)) == 0
    pin = env.pin()
    assert pin.allowed_redirect_hosts == hosts
    assert pin.status == "proposed" and pin.approval.approved_pin_sha256 is None


def test_the_empty_default_host_list_is_copied_as_empty(tmp_path: Path) -> None:
    a = spec_a(size=len(BODY_A), identifiers=(lfs(BODY_A),))
    env = make_env(tmp_path, [a])
    assert env.run("list", fetch_for(a)) == 0
    assert env.pin().allowed_redirect_hosts == []


def test_the_real_fetch_is_built_with_the_scope_decision_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hosts = ["*.example.invalid", "cdn.example.org"]
    a = spec_a(size=len(BODY_A))
    env = make_env(tmp_path, [a], checksum_covers=["data/a.csv"], scope_hosts=hosts)
    policies: list[Any] = []

    def spy(url: str, **kwargs: Any) -> Iterator[bytes]:
        policies.append(kwargs.get("policy"))
        return iter([checksum_text(a).encode("utf-8")])

    monkeypatch.setattr(pin_study, "default_fetch", spy)
    assert env.run("list") == 0
    assert len(policies) == 1 and tuple(policies[0].allowed_hosts) == tuple(hosts)
    assert "RedirectPolicy" in type(policies[0]).__name__


def test_a_refused_redirect_exits_4_and_names_the_host_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    a = spec_a(size=len(BODY_A))
    env = make_env(tmp_path, [a], checksum_covers=["data/a.csv"])

    def spy(url: str, **kwargs: Any) -> Iterator[bytes]:
        raise FetchError("retrieval failed from host evil.example.net: redirect refused")

    monkeypatch.setattr(pin_study, "default_fetch", spy)
    assert env.run("list") == 4
    err = capsys.readouterr().err
    assert "evil.example.net" in err and "FetchError" in err and "/files/" not in err
    assert not env.pin_path.exists()


@pytest.mark.parametrize("separator", ["  ", " *"])
def test_checksum_files_in_both_line_formats_are_accepted(tmp_path: Path, separator: str) -> None:
    a, b = spec_a(size=len(BODY_A)), spec_b(size=len(BODY_B))
    env = make_env(tmp_path, [a, b], checksum_covers=["data/a.csv", "data/b.csv"])
    text = "".join(f"{sha(s.body)}{separator}{s.path}\n" for s in (a, b))
    fetch = fetch_for(a, b, checksum=text)
    assert env.run("list", fetch) == 0
    pin = env.pin()
    assert {e.path: (e.sha256_label, e.sha256) for e in pin.entries} == {
        "data/a.csv": ("author_sha256_file", sha(BODY_A)), "data/b.csv": ("author_sha256_file", sha(BODY_B))}


def test_mixed_line_formats_in_one_checksum_file_are_accepted(tmp_path: Path) -> None:
    a, b = spec_a(size=len(BODY_A)), spec_b(size=len(BODY_B))
    env = make_env(tmp_path, [a, b], checksum_covers=["data/a.csv", "data/b.csv"])
    text = f"{sha(BODY_A)}  data/a.csv\n{sha(BODY_B)} *data/b.csv\n"
    assert env.run("list", fetch_for(a, b, checksum=text)) == 0


def test_a_malformed_checksum_line_exits_2_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = spec_a(size=len(BODY_A))
    env = make_env(tmp_path, [a], checksum_covers=["data/a.csv"])
    assert env.run("list", fetch_for(a, checksum=f"{sha(BODY_A)} data/a.csv\n")) == 2
    assert "checksum file 1" in capsys.readouterr().err and not env.pin_path.exists()


# ---- stream closure of the checksum reader


def checksum_env(tmp_path: Path) -> tuple[Env, Spec]:
    a = spec_a(size=len(BODY_A))
    return make_env(tmp_path, [a], checksum_covers=["data/a.csv"]), a


def test_a_checksum_stream_over_4_mib_is_closed_and_the_run_stops(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env, _ = checksum_env(tmp_path)
    big = Stream([b"x" * (1024 * 1024)] * 6)
    result = Result(big)
    fetch = MapFetch({CHK_URL: lambda: result})
    assert env.run("list", fetch) == 4
    assert big.closes == 1 and result.closes == 1
    assert big.index == 5  # stopped as soon as the limit was crossed
    err = capsys.readouterr().err
    assert "4 MiB" in err and "checksum file 1" in err and not env.pin_path.exists()


def test_a_checksum_stream_that_cannot_be_decoded_is_closed(tmp_path: Path) -> None:
    env, _ = checksum_env(tmp_path)
    stream = Stream([b"\xff\xfe\xfa"])
    assert env.run("list", MapFetch({CHK_URL: lambda: stream})) == 4
    assert stream.closes == 1


def test_a_close_error_never_hides_the_original_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env, _ = checksum_env(tmp_path)
    stream = Stream([b"x" * (5 * 1024 * 1024)], close_raises=True)
    assert env.run("list", MapFetch({CHK_URL: lambda: stream})) == 4
    err = capsys.readouterr().err
    assert "4 MiB" in err and MESSAGE_SECRET not in err and stream.closes == 1


def test_a_good_checksum_stream_is_closed_too(tmp_path: Path) -> None:
    env, a = checksum_env(tmp_path)
    stream = Stream([checksum_text(a).encode("utf-8")])
    assert env.run("list", MapFetch({CHK_URL: lambda: stream})) == 0
    assert stream.closes == 1


# ---- host-only error text (R4.4, R4.18)

SECRET_URL_TEXT = f"https://example.invalid/{PATH_SECRET}/a.csv?download={QUERY_SECRET}#{FRAGMENT_SECRET}"
INJECTED_TEXT = f"boom https://user:{MESSAGE_SECRET}@example.invalid/{PATH_SECRET}/a.csv?download={QUERY_SECRET}#{FRAGMENT_SECRET}"
ALL_SECRETS = (PATH_SECRET, QUERY_SECRET, FRAGMENT_SECRET, MESSAGE_SECRET)


def secret_env(tmp_path: Path, with_checksum: bool) -> tuple[Env, Spec]:
    spec = Spec("data/a.csv", SECRET_URL_TEXT, BODY_A, size=len(BODY_A))
    return make_env(tmp_path, [spec], checksum_covers=["data/a.csv"] if with_checksum else None), spec


def run_direct(env: Env, mode: str, fetch: Any) -> pin_study.Stop:
    namespace = pin_study._parser().parse_args(env.args(mode))
    with pytest.raises(pin_study.Stop) as info:
        pin_study._run(pin_study._check_settings(namespace), fetch, lambda: NOW, os_inspect, FakeGit())
    return info.value


def failures(url: str = SECRET_URL_TEXT) -> list[tuple[str, Callable[[], Any]]]:
    """Failures of the fetch; the FetchError text carries ``url``, the URL being fetched (scrubbed by the caller)."""
    return [
        ("call_error", lambda: (_ for _ in ()).throw(OSError(INJECTED_TEXT))),
        ("value_error", lambda: (_ for _ in ()).throw(ValueError(INJECTED_TEXT))),
        ("fetch_error", lambda: (_ for _ in ()).throw(FetchError(f"retrieval failed from {url}"))),
        ("mid_stream", lambda: Stream([b"id,"], error=OSError(INJECTED_TEXT), fail_after=1)),
    ]


@pytest.mark.parametrize("name", [n for n, _ in failures()])
@pytest.mark.parametrize("where", ["checksum", "capture"])
def test_no_secret_reaches_stderr_str_repr_or_the_formatted_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, where: str
) -> None:
    factory = dict(failures(CHK_URL if where == "checksum" else SECRET_URL_TEXT))[name]

    def build(folder: Path) -> tuple[Env, MapFetch]:
        folder.mkdir()
        env, spec = secret_env(folder, with_checksum=where == "checksum")
        good = checksum_text(spec).encode("utf-8")
        return env, MapFetch({CHK_URL: factory if where == "checksum" else (lambda: Stream([good])),
                              SECRET_URL_TEXT: factory})

    env, fetch = build(tmp_path / "direct")
    stop = run_direct(env, "capture", fetch)
    assert stop.code == 4 and stop.__cause__ is None
    assert "example.invalid" in stop.message
    for text in [*error_texts(stop), stop.message]:
        for secret in ALL_SECRETS:
            assert secret not in text
    env2, fetch2 = build(tmp_path / "main")  # the same run through main: no secret on stdout or stderr
    assert env2.run("capture", fetch2) == 4
    shown = capsys.readouterr()
    for secret in ALL_SECRETS:
        assert secret not in shown.out + shown.err
    assert not list(env2.repo.rglob("*.capture.json")) and not env2.pin_path.exists()


def test_read_text_error_has_no_chain_and_no_secret() -> None:
    def fetch(url: str) -> Any:
        raise OSError(INJECTED_TEXT)

    with pytest.raises(pin_study.ChecksumReadError) as info:
        pin_study._read_text(fetch, SECRET_URL_TEXT, "checksum file 1")
    assert info.value.__cause__ is None and info.value.__context__ is None
    for text in error_texts(info.value):
        for secret in ALL_SECRETS:
            assert secret not in text
    assert "example.invalid" in info.value.safe_message and "OSError" in info.value.safe_message
