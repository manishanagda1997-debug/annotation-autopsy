"""Tests of ``scripts/download_study.py`` (task 5.7). No real network, ever.

Every run uses a temporary repository root ``tmp_path/repo``, synthetic documents and a fake fetch
(a callable ``url -> Iterable[bytes]``). The module-level ``default_fetch`` of the script is replaced
by a spy for the whole file, so a test that fails to inject a fetch can never reach a real URL. No
test claims preservation under a simulated race (R3.42).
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

import download_study
from annotation_autopsy.ingest.study.docs import PinFile, ScopeDecision, write_document
from annotation_autopsy.ingest.study.snapshot import Inspection, os_inspect
from tests.fixtures.study_synthetic import (
    dataset_record,
    licence_entry_data,
    pin_entry_data,
    pin_file_data,
    scope_decision,
    scope_file_data,
)
from tests.support.network_scan import scan_source, violations
from tests.support.study_pin_digest import data_with_digest, oracle_digest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "download_study.py"
ID = "synthetic-dataset"
URL_A = "https://example.invalid/files/a.csv"
URL_B = "https://example.invalid/files/b.csv"
BODY_A = b"id,label\n1,a\n"
BODY_B = b"id,label\n2,b\n3,c\n"
NOW = datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
COMMIT = "c" * 40
GROUP = "synthetic-group-1"
ARCHIVE_GROUP = "screenshot-archive"


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


@dataclass(frozen=True)
class Spec:
    path: str
    url: str
    body: bytes
    url_check: str = "no_query"


def spec_a(**changes: Any) -> Spec:
    return Spec("data/a.csv", URL_A, BODY_A, **changes)


def spec_b(**changes: Any) -> Spec:
    return Spec("data/b.csv", URL_B, BODY_B, **changes)


def oracle_hex(items: list[tuple[str, str, bytes]]) -> str:
    """Independent oracle of the Content_Pinned_Revision: sha256 of the canonical manifest bytes."""
    entries = sorted(
        ({"path": p, "sha256": sha(b), "size": len(b), "url": u} for p, u, b in items),
        key=lambda e: e["path"].encode("utf-8"),
    )
    text = json.dumps({"entries": entries, "format": "snapshot-manifest-v1"}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def revision_of(specs: list[Spec], kind: str) -> str:
    if kind == "commit":
        return COMMIT
    return "content-sha256:" + oracle_hex([(s.path, s.url, s.body) for s in specs])


class FakeFetch:
    """Serves bodies in two chunks, records every requested URL, can be missing a URL or fail mid-stream."""

    def __init__(self, bodies: dict[str, bytes], missing: tuple[str, ...] = (), fail_mid: str | None = None) -> None:
        self.bodies = bodies
        self.missing = missing
        self.fail_mid = fail_mid
        self.calls: list[str] = []

    def _broken(self, body: bytes) -> Iterator[bytes]:
        yield body[:5]
        raise OSError("synthetic failure in the middle of the stream")

    def __call__(self, url: str) -> Iterator[bytes]:
        self.calls.append(url)
        if url in self.missing:
            raise FileNotFoundError("404")
        body = self.bodies[url]
        if url == self.fail_mid:
            return self._broken(body)
        return iter([body[:5], body[5:]])


def fetch_for(*specs: Spec, **kwargs: Any) -> FakeFetch:
    return FakeFetch({s.url: s.body for s in specs}, **kwargs)


def pin_data(specs: list[Spec], kind: str = "commit", status: str = "approved",
             confirmed: tuple[str, ...] = ()) -> dict[str, Any]:
    revision = revision_of(specs, kind)
    pinned = kind == "content_pinned"
    entries = [
        pin_entry_data(path=s.path, url=s.url, size=len(s.body), sha256=sha(s.body),
                       sha256_label="computed_by_download", identifiers=[], unclassified=[],
                       url_check=s.url_check, revision=revision)
        for s in specs
    ]
    if status == "approved":
        approval = {"by": "owner", "date": "2025-01-01", "approved_revision": revision,
                    "confirmed_query_urls": list(confirmed)}
    else:
        approval = {"by": None, "date": None, "approved_revision": None, "confirmed_query_urls": []}
    data = pin_file_data(pin_version="pin-v1", scope_version="scope-v1", status=status, revision_kind=kind,
                         revision=revision, manifest_format="snapshot-manifest-v1" if pinned else None,
                         revision_note="synthetic note" if pinned else None, approval=approval, entries=entries)
    return data_with_digest(data) if status == "approved" else data


@dataclass
class Env:
    repo: Path
    specs: list[Spec]
    kind: str = "commit"
    extra: list[str] = field(default_factory=list)

    @property
    def raw(self) -> Path:
        return self.repo / "data" / "raw" / ID

    @property
    def folder(self) -> Path:
        return self.repo / "data" / "study_datasets" / ID

    @property
    def pin_path(self) -> Path:
        return self.folder / "pin_file.json"

    @property
    def root(self) -> Path:
        """Folder of the Raw_Files of the approved pin."""
        if self.kind == "content_pinned":
            return self.raw / "snapshots" / revision_of(self.specs, self.kind).split(":")[1]
        return self.raw

    def write_pin(self, mutate: Callable[[dict[str, Any]], None] | None = None, **kwargs: Any) -> None:
        data = pin_data(self.specs, self.kind, **kwargs)
        if mutate is not None:
            mutate(data)
        write_document(self.pin_path, PinFile.model_validate(data))

    def args(self, extra: tuple[str, ...] = ()) -> list[str]:
        return ["--dataset-id", ID, "--root", str(self.repo), *extra]

    def run(self, fetch: Any = None, inspect: Any = os_inspect, extra: tuple[str, ...] = ()) -> int:
        return download_study.main(self.args(extra), fetch=fetch, now=lambda: NOW, inspect=inspect)


def make_env(tmp_path: Path, specs: list[Spec], *, kind: str = "commit", status: str = "confirmed",
             entry_covers: list[str] | None = None, file_entries: list[str] | None = None, raw: bool = True,
             scope_extra: dict[str, dict[str, Any]] | None = None, scope_version: str = "scope-v1",
             entry_changes: dict[str, Any] | None = None, pin: bool = True) -> Env:
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    if raw:
        (repo / "data" / "raw").mkdir()
    env = Env(repo, specs, kind)
    entry = licence_entry_data(status=status, covers=entry_covers or [GROUP, ARCHIVE_GROUP], **(entry_changes or {}))
    write_document(env.folder / "dataset_record.json", dataset_record(licence_entries=[entry]))
    extra = scope_extra or {}
    files = [
        scope_file_data(path=s.path, licence_entries=file_entries or ["synthetic-entry-1"], **extra.get(s.path, {}))
        for s in specs
    ]
    skip = scope_file_data(path="data/skip.csv", role="exclude", licence_entries=[], reason="synthetic-reason")
    write_document(env.folder / "scope_decision.json", scope_decision(scope_version=scope_version, files=[*files, skip]))
    if pin:
        env.write_pin()
    return env


def tree(folder: Path) -> dict[str, bytes | None]:
    return {p.relative_to(folder).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in sorted(folder.rglob("*"))}


class DefaultCalls(list):  # type: ignore[type-arg]
    """URLs requested from the spy of ``default_fetch``; ``kwargs`` holds the keyword arguments of each call."""

    def __init__(self) -> None:
        super().__init__()
        self.kwargs: list[dict[str, Any]] = []


@pytest.fixture(autouse=True)
def default_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the real ``default_fetch`` of the script with a spy that records and raises.

    Task 5.14: the script now passes ``policy=`` (the Pin_File redirect policy), so the spy takes keywords.
    """
    calls = DefaultCalls()

    def spy(url: str, **kwargs: Any) -> Iterator[bytes]:
        calls.append(url)
        calls.kwargs.append(kwargs)
        raise RuntimeError("sentinel: the real fetch must not be used in a test")

    monkeypatch.setattr(download_study, "default_fetch", spy)
    return calls


def assert_refused(env: Env, code: int, default_calls: list[str], capsys: pytest.CaptureFixture[str],
                   *needles: str, inspect: Any = os_inspect) -> str:
    """Run without and with an injected fetch: same exit code, no fetch, the whole tree unchanged."""
    before = tree(env.repo)
    assert env.run(None, inspect=inspect) == code
    assert default_calls == []
    first = capsys.readouterr().err
    fetch = fetch_for(*env.specs)
    assert env.run(fetch, inspect=inspect) == code
    assert fetch.calls == []
    assert tree(env.repo) == before
    err = capsys.readouterr().err
    for needle in needles:
        assert needle in first and needle in err
    return err


# ---------------------------------------------------------------- documents and the path list


@pytest.mark.parametrize("missing", ["dataset_record.json", "scope_decision.json", "pin_file.json"])
def test_a_missing_document_exits_2_and_creates_nothing(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], missing: str
) -> None:
    env = make_env(tmp_path, [spec_a()], raw=False)
    (env.folder / missing).unlink()
    err = assert_refused(env, 2, default_calls, capsys, missing)
    assert "ERROR" in err
    assert not (env.repo / "data" / "raw").exists()


def test_an_invalid_pin_file_exits_2(tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()])
    env.pin_path.write_text("{not json", encoding="utf-8")
    assert_refused(env, 2, default_calls, capsys, "pin_file.json")


def test_bad_path_list_creates_nothing_and_names_every_path_and_rule(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    specs = [spec_a(), Spec("data/CON.txt", "https://example.invalid/c", b"c"),
             Spec("data/Dup.csv", "https://example.invalid/d1", b"d"), Spec("data/dup.csv", "https://example.invalid/d2", b"e")]
    env = make_env(tmp_path, specs, raw=False)
    assert_refused(env, 2, default_calls, capsys, "CON.txt", "reserved_name", "case_collision", "Dup.csv", "dup.csv")
    assert not (env.repo / "data" / "raw").exists()


def test_a_bad_pin_entry_path_exits_2_before_the_anchor(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()], raw=False)
    env.write_pin(lambda d: d["entries"][1].update(path="data/../b.csv"))
    assert_refused(env, 2, default_calls, capsys, "Pin_File entries", "b.csv")
    assert not (env.repo / "data" / "raw").exists()


def test_missing_data_folder_stops_with_exit_3_naming_data(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()], raw=False)

    def inspector(path: Path) -> Inspection:
        if path.name == "data" and path.parent.name == "repo":
            raise FileNotFoundError(path)
        return os_inspect(path)

    assert_refused(env, 3, default_calls, capsys, "missing_data_dir", inspect=inspector)


def test_a_link_at_data_raw_is_refused(tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()])

    def inspector(path: Path) -> Inspection:
        if path.name == "raw":
            return Inspection(exists=True, is_link=True, is_dir=True)
        return os_inspect(path)

    assert_refused(env, 3, default_calls, capsys, "link", inspect=inspector)


def test_an_inspection_error_on_data_raw_fails_closed(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()])

    def inspector(path: Path) -> Inspection:
        if path.name == "raw":
            raise PermissionError(path)
        return os_inspect(path)

    assert_refused(env, 3, default_calls, capsys, "cannot_inspect", inspect=inspector)


# ---------------------------------------------------------------- licence gate


@pytest.mark.parametrize("case", ["unconfirmed", "blocked", "uncovered", "incomplete"])
def test_licence_refusal_builds_no_fetch_and_changes_nothing(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], case: str
) -> None:
    kwargs: dict[str, Any] = {"status": case}
    if case == "uncovered":
        kwargs = {"entry_covers": ["other-group"], "file_entries": ["no-such-entry"]}
    if case == "incomplete":
        kwargs = {"status": "confirmed", "entry_changes": {"attribution": None}}
    env = make_env(tmp_path, [spec_a(), spec_b()], **kwargs)
    err = assert_refused(env, 3, default_calls, capsys, "licence gate refused", ID, "data/a.csv")
    if case in ("unconfirmed", "blocked"):
        assert case in err
    if case == "incomplete":
        assert "attribution" in err


def test_the_gate_refuses_before_existing_raw_files_are_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()], status="unconfirmed")
    assert env.run(fetch_for(spec_a())) == 3  # nothing exists yet; create the file after the first refusal
    (env.raw / "data").mkdir(parents=True)
    (env.raw / "data" / "a.csv").write_bytes(BODY_A)
    opened: list[str] = []
    real_open = Path.open

    def spy(self: Path, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(self))
        return real_open(self, *args, **kwargs)

    before = tree(env.raw)
    monkeypatch.setattr(Path, "open", spy)
    assert env.run(None) == 3
    monkeypatch.setattr(Path, "open", real_open)
    assert [p for p in opened if str(env.raw) in p] == []
    assert tree(env.raw) == before and default_calls == []
    assert "licence gate refused" in capsys.readouterr().err


# ---------------------------------------------------------------- pin checks


def test_a_proposed_pin_is_refused(tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()])
    env.write_pin(status="proposed")
    assert_refused(env, 3, default_calls, capsys, "unapproved", "Pin_File refused")


def test_a_pin_for_another_scope_version_is_refused(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()], scope_version="scope-v2")
    assert_refused(env, 3, default_calls, capsys, "scope_version")


def _entry(**changes: Any) -> Callable[[dict[str, Any]], None]:
    return lambda d: d["entries"][0].update(changes)


def _top(**changes: Any) -> Callable[[dict[str, Any]], None]:
    return lambda d: d.update(changes)


def _approved(value: str) -> Callable[[dict[str, Any]], None]:
    return lambda d: d["approval"].update(approved_revision=value)


PINNED_TAMPERS: dict[str, Callable[[dict[str, Any]], None]] = {
    "entry_hash": _entry(sha256="0" * 64),
    "entry_size": _entry(size=999),
    "entry_path": _entry(path="data/zz.csv"),
    "entry_url": _entry(url="https://example.invalid/files/other.csv"),
    "entry_revision": _entry(revision="content-sha256:" + "3" * 64),
    "top_revision": _top(revision="content-sha256:" + "1" * 64),
    "approved_revision": _approved("content-sha256:" + "2" * 64),
}
COMMIT_TAMPERS: dict[str, Callable[[dict[str, Any]], None]] = {
    "entry_path": _entry(path="data/zz.csv"),
    "entry_revision": _entry(revision="d" * 40),
    "top_revision": _top(revision="d" * 40),
    "approved_revision": _approved("d" * 40),
}


@pytest.mark.parametrize("name", sorted(PINNED_TAMPERS))
def test_a_tampered_content_pinned_pin_is_refused_before_any_fetch(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], name: str
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()], kind="content_pinned")
    env.write_pin(PINNED_TAMPERS[name])
    err = assert_refused(env, 3, default_calls, capsys, "Pin_File refused")
    if name in ("entry_hash", "entry_size", "entry_url", "top_revision", "approved_revision"):
        assert "recomputed manifest revision" in err
        assert revision_of(env.specs, "content_pinned") in err
    assert not (env.raw / "snapshots").exists()


@pytest.mark.parametrize("name", sorted(COMMIT_TAMPERS))
def test_a_tampered_commit_pin_is_refused_before_any_fetch(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], name: str
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()])
    env.write_pin(COMMIT_TAMPERS[name])
    assert_refused(env, 3, default_calls, capsys, "Pin_File refused")


def test_a_changed_entry_hash_of_a_commit_pin_is_caught_by_the_download_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()])

    def change_hash_and_redigest(data: dict[str, Any]) -> None:
        _entry(sha256="0" * 64)(data)  # the owner changed the entry AND recomputed the digest
        data["approval"]["approved_pin_sha256"] = oracle_digest(data)

    env.write_pin(change_hash_and_redigest)
    before = tree(env.repo)
    fetch = fetch_for(spec_a(), spec_b())
    assert env.run(fetch) == 4
    err = capsys.readouterr().err
    assert "sha256 expected " + "0" * 64 in err and sha(BODY_A) in err
    assert not (env.raw / "data" / "a.csv").exists()
    assert not [p for p in tree(env.repo) if p.endswith(".part")]
    assert (env.raw / "data" / "b.csv").read_bytes() == BODY_B
    assert set(tree(env.repo)) - set(before) == {
        "data/raw/synthetic-dataset", "data/raw/synthetic-dataset/data", "data/raw/synthetic-dataset/data/b.csv",
        "data/raw/synthetic-dataset/data/b.csv.provenance.json"}


def test_a_url_with_a_query_needs_confirmation(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    url = "https://example.invalid/files/a.csv?download=1"
    spec = Spec("data/a.csv", url, BODY_A, url_check="query_confirmed_by_owner")
    env = make_env(tmp_path, [spec])
    assert_refused(env, 3, default_calls, capsys, "confirmed_query_urls")
    env.write_pin(confirmed=(url,))
    fetch = fetch_for(spec)
    assert env.run(fetch) == 0
    assert fetch.calls == [url] and (env.raw / "data" / "a.csv").read_bytes() == BODY_A


@pytest.mark.parametrize(("url", "needle"), [
    ("https://example.invalid/files/a.csv?sig=SECRETVALUE", "credential"),
    # task 5.14: a URL with user information is now refused by the URL rule (step 3), before the licence gate
    ("https://user:pw0rd@example.invalid/files/a.csv", "user information"),
])
def test_a_token_suspected_url_is_refused_without_naming_values(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], url: str, needle: str
) -> None:
    spec = Spec("data/a.csv", url, BODY_A)
    env = make_env(tmp_path, [spec])
    err = assert_refused(env, 3, default_calls, capsys, needle)
    assert "SECRETVALUE" not in err and "pw0rd" not in err


def test_a_pin_entry_outside_the_scope_is_refused(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()])
    extra = Spec("data/skip.csv", "https://example.invalid/files/skip.csv", b"skip")
    env.specs = [spec_a(), extra]
    env.write_pin()
    env.specs = [spec_a()]
    assert_refused(env, 3, default_calls, capsys, "data/skip.csv", "not collect")


def test_a_collect_file_missing_from_the_pin_is_refused(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()])
    env.specs = [spec_a()]
    env.write_pin()
    env.specs = [spec_a(), spec_b()]
    assert_refused(env, 3, default_calls, capsys, "data/b.csv", "no Pin_File entry")


# ---------------------------------------------------------------- approval-required groups


def archive_extra(approval: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    return {"archive/screens.zip": {"group": ARCHIVE_GROUP, "approval_required_for_download": True, "approval": approval}}


def test_an_approval_required_group_without_approval_is_refused_before_any_byte(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    archive = Spec("archive/screens.zip", "https://example.invalid/files/screens.zip", b"zip-bytes")
    env = make_env(tmp_path, [spec_a(), archive], scope_extra=archive_extra())
    assert_refused(env, 3, default_calls, capsys, ARCHIVE_GROUP, "archive/screens.zip", "approval")
    assert not (env.raw / "data").exists()


def test_an_approval_required_group_with_a_recorded_approval_is_downloaded(tmp_path: Path) -> None:
    archive = Spec("archive/screens.zip", "https://example.invalid/files/screens.zip", b"zip-bytes")
    env = make_env(tmp_path, [spec_a(), archive], scope_extra=archive_extra({"by": "owner", "date": "2025-01-01"}))
    fetch = fetch_for(spec_a(), archive)
    assert env.run(fetch) == 0
    assert (env.raw / "archive" / "screens.zip").read_bytes() == b"zip-bytes"


def test_the_group_refusal_helper_names_the_group() -> None:
    files = [scope_file_data(path="x/y.zip", group=ARCHIVE_GROUP, approval_required_for_download=True)]
    scope = ScopeDecision.model_validate({"scope_version": "scope-v1", "source_type": "t", "files": files})
    with pytest.raises(download_study.Stop) as caught:
        download_study._refuse_unapproved_groups(list(scope.files))
    assert caught.value.code == 3 and ARCHIVE_GROUP in caught.value.message and "x/y.zip" in caught.value.message


def test_the_restriction_helper_refuses_a_mismatch_and_never_skips_silently() -> None:
    scope = scope_decision(files=[scope_file_data(path="data/a.csv"), scope_file_data(path="data/b.csv")])
    collect = [f for f in scope.files if f.role == "collect"]
    pin = PinFile.model_validate(pin_data([spec_a(), Spec("data/c.csv", "https://example.invalid/c", b"c")]))
    with pytest.raises(download_study.Stop) as caught:
        download_study._restrict(collect, pin)
    assert caught.value.code == 3
    assert "data/c.csv" in caught.value.message and "data/b.csv" in caught.value.message
    same = PinFile.model_validate(pin_data([spec_a(), spec_b()]))
    assert [e.path for e in download_study._restrict(collect, same)] == ["data/a.csv", "data/b.csv"]


# ---------------------------------------------------------------- success paths


def test_commit_pin_downloads_byte_for_byte_and_writes_provenance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()], raw=False)
    fetch = fetch_for(spec_a(), spec_b())
    assert env.run(fetch) == 0
    assert fetch.calls == [URL_A, URL_B]
    assert (env.raw / "data" / "a.csv").read_bytes() == BODY_A
    assert (env.raw / "data" / "b.csv").read_bytes() == BODY_B
    record = json.loads((env.raw / "data" / "a.csv.provenance.json").read_text(encoding="utf-8"))
    assert record["source_url"] == URL_A and record["revision"] == COMMIT and record["pin_version"] == "pin-v1"
    assert record["observed_sha256"] == sha(BODY_A) == record["expected_sha256"]
    assert record["sha256_label"] == "computed_by_download" and record["retrieved_at_utc"] == "2025-01-02T03:04:05Z"
    out = capsys.readouterr().out.splitlines()
    assert out == [f"OK data/a.csv: {len(BODY_A)} bytes, sha256 {sha(BODY_A)}",
                   f"OK data/b.csv: {len(BODY_B)} bytes, sha256 {sha(BODY_B)}"]
    assert not [p for p in tree(env.repo) if p.endswith(".part")]


def test_content_pinned_files_land_in_the_snapshot_folder_of_the_independent_oracle(tmp_path: Path) -> None:
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs, kind="content_pinned")
    assert env.run(fetch_for(*specs)) == 0
    digest = oracle_hex([(s.path, s.url, s.body) for s in specs])
    assert sorted(p.name for p in (env.raw / "snapshots").iterdir()) == [digest]
    snapshot = env.raw / "snapshots" / digest
    assert (snapshot / "data" / "a.csv").read_bytes() == BODY_A
    assert (snapshot / "data" / "b.csv.provenance.json").is_file()
    assert not (env.raw / "data").exists()
    record = json.loads((snapshot / "data" / "a.csv.provenance.json").read_text(encoding="utf-8"))
    assert record["revision"] == "content-sha256:" + digest


def test_a_second_run_verifies_without_fetching_and_changes_nothing(tmp_path: Path) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()])
    assert env.run(fetch_for(spec_a(), spec_b())) == 0
    before = tree(env.repo)
    fetch = fetch_for(spec_a(), spec_b())
    assert env.run(fetch) == 0
    assert fetch.calls == [] and tree(env.repo) == before


def test_an_existing_file_with_wrong_bytes_is_reported_and_left_while_others_proceed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()])
    (env.raw / "data").mkdir(parents=True)
    wrong = b"id,label\n9,z\n"
    (env.raw / "data" / "a.csv").write_bytes(wrong)
    fetch = fetch_for(spec_a(), spec_b())
    assert env.run(fetch) == 4
    err = capsys.readouterr().err
    assert "data/a.csv" in err and f"sha256 expected {sha(BODY_A)}, observed {sha(wrong)}" in err
    assert (env.raw / "data" / "a.csv").read_bytes() == wrong
    assert not (env.raw / "data" / "a.csv.provenance.json").exists()
    assert fetch.calls == [URL_B] and (env.raw / "data" / "b.csv").read_bytes() == BODY_B


@pytest.mark.parametrize("kind", ["commit", "content_pinned"])
def test_a_captured_quarantine_file_is_adopted_without_the_network(tmp_path: Path, kind: str) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()], kind=kind)
    captured = env.root / ".captured" / "data" / "a.csv"
    captured.parent.mkdir(parents=True)
    captured.write_bytes(BODY_A)
    fetch = fetch_for(spec_a(), spec_b())
    assert env.run(fetch) == 0
    assert fetch.calls == [URL_B]
    assert (env.root / "data" / "a.csv").read_bytes() == BODY_A
    record = json.loads((env.root / "data" / "a.csv.provenance.json").read_text(encoding="utf-8"))
    assert record["source_url"] == URL_A and record["retrieved_at_utc"] == "2025-01-02T03:04:05Z"


def test_a_captured_file_that_does_not_match_the_pin_is_reported_and_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()])
    captured = env.raw / ".captured" / "data" / "a.csv"
    captured.parent.mkdir(parents=True)
    captured.write_bytes(b"not the pinned bytes")
    fetch = fetch_for(spec_a())
    assert env.run(fetch) == 4
    assert "captured file failed verification" in capsys.readouterr().err
    assert captured.read_bytes() == b"not the pinned bytes" and not (env.raw / "data" / "a.csv").exists()
    assert fetch.calls == []


# ---------------------------------------------------------------- failures leave nothing behind


def other_specs() -> list[Spec]:
    return [spec_a(), Spec("other/deep/b.csv", URL_B, BODY_B)]


def only_a_is_left(env: Env) -> None:
    assert set(tree(env.raw)) == {"data", "data/a.csv", "data/a.csv.provenance.json"}
    assert (env.raw / "data" / "a.csv").read_bytes() == BODY_A


def test_a_hash_mismatch_leaves_no_temp_file_and_no_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    specs = other_specs()
    env = make_env(tmp_path, specs)
    fetch = FakeFetch({URL_A: BODY_A, URL_B: b"X" * len(BODY_B)})
    assert env.run(fetch) == 4
    err = capsys.readouterr().err
    assert "other/deep/b.csv" in err and f"sha256 expected {sha(BODY_B)}" in err
    only_a_is_left(env)


def test_a_failure_in_the_middle_of_a_stream_leaves_no_temp_file_and_no_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, other_specs())
    assert env.run(fetch_for(*env.specs, fail_mid=URL_B)) == 4
    assert "other/deep/b.csv" in capsys.readouterr().err
    only_a_is_left(env)


def test_a_missing_remote_file_is_reported_with_exit_4(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, other_specs())
    assert env.run(fetch_for(*env.specs, missing=(URL_B,))) == 4
    assert "other/deep/b.csv" in capsys.readouterr().err
    only_a_is_left(env)


def test_a_changed_or_missing_remote_never_alters_an_existing_snapshot(tmp_path: Path) -> None:
    specs = [spec_a(), spec_b()]
    env = make_env(tmp_path, specs, kind="content_pinned")
    assert env.run(fetch_for(*specs)) == 0
    before = tree(env.repo)
    changed = FakeFetch({URL_A: b"changed remote bytes", URL_B: b"changed remote bytes 2"})
    assert env.run(changed) == 0
    assert changed.calls == [] and tree(env.repo) == before
    gone = fetch_for(*specs, missing=(URL_A, URL_B))
    assert env.run(gone) == 0
    assert gone.calls == [] and tree(env.repo) == before


def test_an_unsafe_destination_from_the_start_refuses_the_whole_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Changed with the destination preflight (step 8b): an unsafe destination no longer lets the others proceed.

    The old behaviour (only that file fails) is kept for a destination that turns unsafe AFTER the preflight;
    that case is tested in ``test_download_preflight.py``.
    """
    env = make_env(tmp_path, [spec_a(), spec_b()])

    def inspector(path: Path) -> Inspection:
        if path.name == "a.csv":
            return Inspection(exists=True, is_link=True)
        return os_inspect(path)

    fetch = fetch_for(spec_a(), spec_b())
    assert env.run(fetch, inspect=inspector) == 3
    err = capsys.readouterr().err
    assert "data/a.csv" in err and "link" in err
    assert fetch.calls == []
    assert not (env.raw / "data").exists()


# ---------------------------------------------------------------- options


def test_raw_dir_is_not_an_option(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = make_env(tmp_path, [spec_a()])
    fetch = fetch_for(spec_a())
    assert env.run(fetch, extra=("--raw-dir", str(tmp_path / "elsewhere"))) == 2
    assert "--raw-dir" in capsys.readouterr().err
    assert not (tmp_path / "elsewhere").exists() and fetch.calls == []


def test_a_missing_or_unsafe_dataset_id_exits_2(tmp_path: Path) -> None:
    assert download_study.main(["--root", str(tmp_path)]) == 2
    assert download_study.main(["--dataset-id", "../x", "--root", str(tmp_path)]) == 2


def test_a_pin_file_option_selects_another_pin(tmp_path: Path) -> None:
    env = make_env(tmp_path, [spec_a()])
    other = env.folder / "other_pin.json"
    other.write_bytes(env.pin_path.read_bytes())
    env.pin_path.unlink()
    fetch = fetch_for(spec_a())
    assert env.run(fetch, extra=("--pin-file", str(other))) == 0
    assert (env.raw / "data" / "a.csv").read_bytes() == BODY_A


# ---------------------------------------------------------------- the real fetch is built only after the checks


def test_the_real_fetch_is_used_only_after_the_checks_and_its_failure_is_a_retrieval_error(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()])
    assert env.run(None) == 4
    assert default_calls == [URL_A]
    err = capsys.readouterr().err
    assert "data/a.csv" in err and "RuntimeError" in err and "sentinel" not in err  # type name only (R4.18)
    assert not (env.raw / "data").exists() and not [p for p in tree(env.repo) if p.endswith(".part")]


def test_the_real_fetch_reaches_only_pinned_urls(default_calls: list[str]) -> None:
    pin = PinFile.model_validate(pin_data([spec_a()]))
    gated = download_study._gated_fetch(None, download_study._download_entries(pin, pin.entries))
    with pytest.raises(Exception, match="not the URL of a cleared file"):
        gated("https://example.invalid/files/other.csv")
    assert default_calls == []
    with pytest.raises(RuntimeError, match="sentinel"):
        gated(URL_A)
    assert default_calls == [URL_A]


# ---------------------------------------------------------------- source scan


def test_the_script_has_no_network_library_and_no_subprocess() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    syntax = ast.parse(source)
    modules: set[str] = set()
    for node in ast.walk(syntax):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    allowed = {"__future__", "argparse", "collections", "dataclasses", "datetime", "pathlib", "sys",
               "annotation_autopsy", "fetch_study"}
    assert modules <= allowed
    assert "subprocess" not in source
    assert violations("scripts/download_study.py", scan_source(source)) == []
    assert 'add_argument("--raw-dir"' not in source


def test_the_script_file_is_utf8_without_bom_and_lf_only() -> None:
    data = SCRIPT.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data
    data.decode("utf-8")
    assert os.path.getsize(SCRIPT) > 0
