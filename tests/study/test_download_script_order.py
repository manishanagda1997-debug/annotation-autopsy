"""Order of the checks in ``scripts/download_study.py`` (task 5.14; R1.4, R1.12, R3.40, R3.41, R3.45 to R3.50, R4.4, R4.8, R4.15, R4.16, R4.18 to R4.21).

Every run uses a temporary repository, synthetic documents and a fake fetch. No real network is used:
the module-level ``default_fetch`` of the script is a spy (autouse fixture of ``test_download_script``)
and the study ``no_real_network`` guard is active. Neither ``urllib.request`` nor ``urllib.error`` is
imported here. Property 41 (download side): ``data/raw/`` is created last and never by a refused run;
``ensure_anchor`` is not called by any refused run.

No test claims preservation under a simulated race (R3.42).
"""

from __future__ import annotations

import json
import os
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

import download_study
import fetch_study
from annotation_autopsy.ingest.study.docs import PinFile, write_document
from annotation_autopsy.ingest.study import pinning
from annotation_autopsy.ingest.study.download import DownloadError, PinEntry, download_one
from tests.fixtures.study_synthetic import dataset_record, licence_entry_data
from tests.study.test_download_script import (  # noqa: F401  (default_calls is an autouse fixture)
    BODY_A,
    BODY_B,
    ID,
    NOW,
    URL_A,
    URL_B,
    DefaultCalls,
    Env,
    FakeFetch,
    Spec,
    archive_extra,
    default_calls,
    fetch_for,
    make_env,
    pin_data,
    sha,
    spec_a,
    spec_b,
    tree,
)
from tests.support.study_pin_digest import oracle_digest

DOI = "10.5281/zenodo.1234567"
OTHER_HOST = "evil.example.org"


class Spies:
    """Records ``ensure_anchor`` calls and every folder creation while a test runs."""

    def __init__(self) -> None:
        self.anchor_calls = 0
        self.mkdirs: list[str] = []

    def made_under(self, folder: Path) -> list[str]:
        return [p for p in self.mkdirs if str(folder) in p]


@pytest.fixture(autouse=True)
def spies(monkeypatch: pytest.MonkeyPatch) -> Spies:
    spy = Spies()
    real_anchor, real_mkdir, real_makedirs = download_study.ensure_anchor, os.mkdir, os.makedirs

    def anchor(*args: Any, **kwargs: Any) -> Path:
        spy.anchor_calls += 1
        return real_anchor(*args, **kwargs)

    def mkdir(path: Any, *args: Any, **kwargs: Any) -> None:
        spy.mkdirs.append(os.fspath(path))
        real_mkdir(path, *args, **kwargs)

    def makedirs(path: Any, *args: Any, **kwargs: Any) -> None:
        spy.mkdirs.append(os.fspath(path))
        real_makedirs(path, *args, **kwargs)

    monkeypatch.setattr(download_study, "ensure_anchor", anchor)
    monkeypatch.setattr(os, "mkdir", mkdir)
    monkeypatch.setattr(os, "makedirs", makedirs)
    return spy


def assert_nothing_happened(env: Env, before: dict[str, bytes | None], spies: Spies, fetch: FakeFetch,
                            default_calls: list[str]) -> None:
    assert not (env.repo / "data" / "raw").exists()
    assert tree(env.repo) == before
    assert fetch.calls == [] and default_calls == []
    assert spies.anchor_calls == 0
    assert spies.made_under(env.repo) == []


def run_refused(env: Env, code: int, spies: Spies, default_calls: list[str],
                capsys: pytest.CaptureFixture[str]) -> str:
    """Run without and with an injected fetch: the same exit code, nothing created, nothing fetched."""
    before = tree(env.repo)
    errors: list[str] = []
    for injected in (None, fetch_for(*env.specs)):
        spies.mkdirs.clear()
        fetch = injected if injected is not None else fetch_for(*env.specs)
        assert env.run(injected) == code
        assert_nothing_happened(env, before, spies, fetch, default_calls)
        errors.append(capsys.readouterr().err)
    assert errors[0] == errors[1]
    return errors[0]


# ---------------------------------------------------------------- pin mutations (each re-computes the Pin_Digest when asked)


def redigest(data: dict[str, Any]) -> None:
    data["approval"]["approved_pin_sha256"] = oracle_digest(data)


def to_doi(data: dict[str, Any]) -> None:
    data["revision_kind"] = "doi"
    data["revision"] = DOI
    data["approval"]["approved_revision"] = DOI
    for entry in data["entries"]:
        entry["revision"] = DOI


def wrong_digest(data: dict[str, Any]) -> None:
    data["approval"]["approved_pin_sha256"] = "0" * 64


def missing_digest(data: dict[str, Any]) -> None:
    data["approval"]["approved_pin_sha256"] = None


def doi_then(change: Callable[[dict[str, Any]], None]) -> Callable[[dict[str, Any]], None]:
    def mutate(data: dict[str, Any]) -> None:
        to_doi(data)
        redigest(data)
        change(data)

    return mutate


def set_scope_hosts(env: Env, hosts: list[str]) -> None:
    path = env.folder / "scope_decision.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["allowed_redirect_hosts"] = hosts
    path.write_text(json.dumps(document), encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- the six licence cases (R1.4, R1.10)


def licence_env(tmp_path: Path, case: str) -> Env:
    specs = [spec_a(), spec_b()]
    if case == "unconfirmed":
        return make_env(tmp_path, specs, status="unconfirmed", raw=False)
    if case == "blocked":
        return make_env(tmp_path, specs, status="blocked", raw=False)
    if case == "uncovered":
        return make_env(tmp_path, specs, entry_covers=["other-group"], file_entries=["no-such-entry"], raw=False)
    if case == "missing_record":
        env = make_env(tmp_path, specs, raw=False)
        (env.folder / "dataset_record.json").unlink()
        return env
    if case == "incomplete_confirmed":
        env = make_env(tmp_path, specs, status="confirmed", raw=False)
        entries = [licence_entry_data(status="confirmed", attribution=None)]
    else:  # two_entries_one_unconfirmed
        env = make_env(tmp_path, specs, status="confirmed", file_entries=["synthetic-entry-1", "synthetic-entry-2"],
                       raw=False)
        entries = [licence_entry_data(status="confirmed"),
                   licence_entry_data(entry_id="synthetic-entry-2", status="unconfirmed")]
    write_document(env.folder / "dataset_record.json", dataset_record(licence_entries=entries))
    return env


LICENCE_CASES = {
    "unconfirmed": 3,
    "blocked": 3,
    "missing_record": 2,  # the document cannot be read: exit 2 (step 1), before the gate
    "incomplete_confirmed": 3,
    "two_entries_one_unconfirmed": 3,
    "uncovered": 3,
}


@pytest.mark.parametrize("case", sorted(LICENCE_CASES))
def test_a_licence_refusal_creates_nothing_and_builds_no_fetch(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str], case: str
) -> None:
    run_refused(licence_env(tmp_path, case), LICENCE_CASES[case], spies, default_calls, capsys)


# ---------------------------------------------------------------- other refusals


def pin_case(mutate: Callable[[dict[str, Any]], None] | None = None, *, kind: str = "commit",
             **kwargs: Any) -> Callable[[Path], tuple[Env, str]]:
    """Environment whose approved Pin_File is changed by ``mutate``; the second value is the expected text."""

    def build(tmp_path: Path) -> tuple[Env, str]:
        env = make_env(tmp_path, [spec_a(), spec_b()], kind=kind if kind != "doi" else "commit", raw=False)
        env.write_pin(mutate, **kwargs)
        return env, ""

    return build


def non_https_env(tmp_path: Path) -> tuple[Env, str]:
    spec = Spec("data/a.csv", "http://example.invalid/files/a.csv", BODY_A)
    return make_env(tmp_path, [spec], raw=False), "Pin_File URL refused"


def host_list_differs_env(tmp_path: Path) -> tuple[Env, str]:
    env = make_env(tmp_path, [spec_a(), spec_b()], raw=False)
    set_scope_hosts(env, ["cdn.example.invalid"])  # the Pin_File (digest valid) has an empty list
    return env, "allowed_redirect_hosts"


def tampered_hosts_env(tmp_path: Path) -> tuple[Env, str]:
    env = make_env(tmp_path, [spec_a(), spec_b()], raw=False)
    env.write_pin(lambda d: d.update(allowed_redirect_hosts=["evil.example.org"]))  # stale digest
    return env, "allowed_redirect_hosts"


def unapproved_group_env(tmp_path: Path) -> tuple[Env, str]:
    archive = Spec("archive/screens.zip", "https://example.invalid/files/screens.zip", b"zip-bytes")
    env = make_env(tmp_path, [spec_a(), archive], scope_extra=archive_extra(), raw=False)
    return env, "screenshot-archive"


def revision_mismatch(data: dict[str, Any]) -> None:
    other = "content-sha256:" + "1" * 64
    data["revision"] = other
    data["approval"]["approved_revision"] = other
    for entry in data["entries"]:
        entry["revision"] = other
    redigest(data)  # the digest is valid: only the recomputed Revision differs


REFUSALS: dict[str, tuple[Callable[[Path], tuple[Env, str]], int]] = {
    "non_https_url": (non_https_env, 3),
    "tampered_host_list_stale_digest": (tampered_hosts_env, 3),
    "host_list_differs_from_scope": (host_list_differs_env, 3),
    "commit_wrong_digest": (pin_case(wrong_digest), 3),
    "commit_missing_digest": (pin_case(missing_digest), 3),
    "doi_wrong_digest": (pin_case(doi_then(wrong_digest)), 3),
    "doi_missing_digest": (pin_case(doi_then(missing_digest)), 3),
    "content_pinned_wrong_digest": (pin_case(wrong_digest, kind="content_pinned"), 3),
    "content_pinned_missing_digest": (pin_case(missing_digest, kind="content_pinned"), 3),
    "unapproved_pin": (pin_case(status="proposed"), 3),
    "revision_mismatch": (pin_case(revision_mismatch, kind="content_pinned"), 3),
    "unapproved_group": (unapproved_group_env, 3),
}


@pytest.mark.parametrize("name", sorted(REFUSALS))
def test_a_refused_run_creates_nothing_under_data_never_calls_the_anchor_and_never_fetches(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str], name: str
) -> None:
    build, code = REFUSALS[name]
    env, needle = build(tmp_path)
    err = run_refused(env, code, spies, default_calls, capsys)
    assert needle in err and "ERROR" in err


@pytest.mark.parametrize(("kind", "change", "words"), [
    ("commit", missing_digest, ("approved_pin_sha256 is missing", "recomputed Pin_Digest")),
    ("commit", wrong_digest, ("differs from the recomputed Pin_Digest", "0" * 64)),
    ("content_pinned", missing_digest, ("approved_pin_sha256 is missing", "recomputed Pin_Digest")),
    ("content_pinned", wrong_digest, ("differs from the recomputed Pin_Digest", "0" * 64)),
])
def test_a_digest_refusal_names_the_stored_and_recomputed_values(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str], kind: str,
    change: Callable[[dict[str, Any]], None], words: tuple[str, ...]
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()], kind=kind, raw=False)
    env.write_pin(change)
    err = run_refused(env, 3, spies, default_calls, capsys)
    for word in words:
        assert word in err


def test_the_url_check_runs_before_the_licence_gate(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    spec = Spec("data/a.csv", "http://example.invalid/files/a.csv", BODY_A)
    env = make_env(tmp_path, [spec], status="unconfirmed", raw=False)
    err = run_refused(env, 3, spies, default_calls, capsys)
    assert "Pin_File URL refused" in err and "example.invalid" in err and "licence gate refused" not in err


def test_the_licence_gate_runs_before_the_full_pin_check(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()], status="blocked", raw=False)
    env.write_pin(status="proposed")  # would also be refused by check_pin_file
    err = run_refused(env, 3, spies, default_calls, capsys)
    assert "licence gate refused" in err and "Pin_File refused" not in err


def test_the_pin_check_runs_before_the_anchor_even_when_data_is_missing(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()], raw=False)
    env.write_pin(status="proposed")
    (env.repo / "data" / "raw").mkdir()  # an existing data/raw is not touched either
    before = tree(env.repo)
    assert env.run(fetch_for(spec_a())) == 3
    assert "Pin_File refused" in capsys.readouterr().err and tree(env.repo) == before and spies.anchor_calls == 0


# ---------------------------------------------------------------- the successful order


def test_the_checks_run_in_the_documented_order_and_data_raw_is_created_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spies: Spies
) -> None:
    env = make_env(tmp_path, [spec_a()], kind="content_pinned", raw=False)
    events: list[tuple[str, bool]] = []
    raw = env.repo / "data" / "raw"

    def wrap(name: str, label: str) -> None:
        original = getattr(download_study, name)

        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not events or events[-1][0] != label:
                events.append((label, raw.exists()))
            return original(*args, **kwargs)

        monkeypatch.setattr(download_study, name, wrapper)

    for name, label in (("check_path_set", "paths"), ("pin_url_problems", "urls"), ("require_cleared", "gate"),
                        ("check_pin_file", "pin"), ("_restrict", "restrict"),
                        ("_refuse_unapproved_groups", "groups"), ("ensure_anchor", "anchor"),
                        ("raw_root", "raw_root"), ("make_gated_fetch", "gated")):
        wrap(name, label)
    inner = fetch_for(spec_a())

    def fetch(url: str) -> Iterator[bytes]:
        events.append(("fetch", raw.exists()))
        return inner(url)

    assert not raw.exists()
    assert env.run(fetch) == 0
    labels = [label for label, _ in events]
    assert labels == ["paths", "urls", "gate", "pin", "restrict", "groups", "anchor", "raw_root", "gated", "fetch"]
    assert [exists for label, exists in events if label not in ("raw_root", "gated", "fetch")] == [False] * 7
    assert all(exists for label, exists in events if label in ("raw_root", "gated", "fetch"))
    assert spies.anchor_calls == 1 and raw.is_dir()


def test_raw_root_follows_the_repository_root_not_the_anchor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = make_env(tmp_path, [spec_a()], raw=False)
    seen: list[Path] = []
    original = download_study.raw_root

    def spy(paths: Any, dataset_id: str, pin: Any) -> Path:
        seen.append(paths.root)
        return original(paths, dataset_id, pin)

    monkeypatch.setattr(download_study, "raw_root", spy)
    assert env.run(fetch_for(spec_a())) == 0
    assert seen == [env.repo] and (env.raw / "data" / "a.csv").read_bytes() == BODY_A


# ---------------------------------------------------------------- the real fetch is built with the Pin_File policy


@pytest.mark.parametrize("hosts", [[], ["*.example.invalid", "cdn.example.org"]])
def test_the_real_fetch_gets_a_redirect_policy_from_the_pin_file_list(
    tmp_path: Path, default_calls: DefaultCalls, hosts: list[str]
) -> None:
    env = make_env(tmp_path, [spec_a()], raw=False)
    set_scope_hosts(env, hosts)

    def with_hosts(data: dict[str, Any]) -> None:
        data["allowed_redirect_hosts"] = hosts
        redigest(data)

    env.write_pin(with_hosts)
    assert env.run(None) == 4  # the spy raises: that failure is a retrieval error
    assert default_calls == [URL_A]
    assert default_calls.kwargs == [{"policy": fetch_study.RedirectPolicy(allowed_hosts=tuple(hosts))}]


# ---------------------------------------------------------------- provenance (R4.8, R4.20)


class Stream:
    """A fake stream with the attributes of ``FetchStream``; ``final_url`` is never read by the script."""

    final_url = "https://cdn.example.invalid/real/PATHSECRET?sig=SIGNEDSECRET"

    def __init__(self, body: bytes, host: str | None, count: int | None) -> None:
        self._chunks = iter([body[:4], body[4:]])
        self.final_host = host
        self.redirect_count = count

    def __iter__(self) -> Stream:
        return self

    def __next__(self) -> bytes:
        return next(self._chunks)

    def close(self) -> None:
        return None


def provenance(env: Env, path: str = "data/a.csv") -> dict[str, Any]:
    return json.loads((env.root / (path + ".provenance.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("kind", ["commit", "content_pinned"])
def test_an_ordinary_download_records_final_host_and_redirect_count_from_the_stream(
    tmp_path: Path, kind: str
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()], kind=kind)
    streams = {URL_A: Stream(BODY_A, "cdn.example.invalid", 2), URL_B: Stream(BODY_B, None, None)}
    assert env.run(lambda url: streams[url]) == 0
    first, second = provenance(env), provenance(env, "data/b.csv")
    assert first["final_host"] == "cdn.example.invalid" and first["redirect_count"] == 2
    assert second["final_host"] is None and second["redirect_count"] is None
    for path in env.raw.rglob("*"):
        if path.is_file():
            text = path.read_bytes()
            assert b"SIGNEDSECRET" not in text and b"PATHSECRET" not in text


def write_capture(env: Env, body: bytes, record: dict[str, Any] | None) -> Path:
    captured = env.root / ".captured" / "data" / "a.csv"
    captured.parent.mkdir(parents=True)
    captured.write_bytes(body)
    if record is not None:
        captured.with_name("a.csv.capture.json").write_text(json.dumps(record), encoding="utf-8", newline="\n")
    return captured


@pytest.mark.parametrize("kind", ["commit", "content_pinned"])
def test_an_adopted_captured_file_takes_the_values_of_its_matching_capture_record(tmp_path: Path, kind: str) -> None:
    env = make_env(tmp_path, [spec_a()], kind=kind)
    captured = write_capture(env, BODY_A, {"final_host": "cdn.example.invalid", "redirect_count": 3,
                                           "size": len(BODY_A), "sha256": sha(BODY_A)})
    fetch = fetch_for(spec_a())
    assert env.run(fetch) == 0
    assert fetch.calls == []
    record = provenance(env)
    assert record["final_host"] == "cdn.example.invalid" and record["redirect_count"] == 3
    assert not captured.exists() and not captured.with_name("a.csv.capture.json").exists()


def test_a_capture_record_that_does_not_match_the_file_gives_null_values(tmp_path: Path) -> None:
    env = make_env(tmp_path, [spec_a()])
    write_capture(env, BODY_A, {"final_host": "cdn.example.invalid", "redirect_count": 3,
                                "size": len(BODY_A), "sha256": "0" * 64})
    assert env.run(fetch_for(spec_a())) == 0
    record = provenance(env)
    assert record["final_host"] is None and record["redirect_count"] is None


# ---------------------------------------------------------------- redirect refusal during a download (R4.16, R4.4)


def test_a_refused_redirect_exits_4_naming_only_the_host_and_keeps_existing_files_identical(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a(), spec_b()], raw=False)
    assert env.run(fetch_for(spec_a(), spec_b(), missing=(URL_B,))) == 4  # a.csv is stored, b.csv is not
    capsys.readouterr()
    before = tree(env.repo)
    assert (env.raw / "data" / "a.csv").read_bytes() == BODY_A

    def refused(url: str) -> Iterator[bytes]:
        fetch_study.check_redirect("example.invalid", f"https://{OTHER_HOST}/p/PATHSECRET?sig=QUERYSECRET",
                                   fetch_study.RedirectPolicy())
        raise AssertionError("unreachable")

    assert env.run(refused) == 4
    err = capsys.readouterr().err
    assert OTHER_HOST in err and "data/b.csv" in err
    for secret in ("PATHSECRET", "QUERYSECRET", "/p/", "sig="):
        assert secret not in err
    assert tree(env.repo) == before
    assert not [p for p in tree(env.repo) if p.endswith(".part")]


# ---------------------------------------------------------------- no URL path, query, fragment or user information in any output


PATH_SECRET, QUERY_SECRET, USER_SECRET = "PATHSECRET", "QUERYSECRET", "USERSECRET"
SECRETS = (PATH_SECRET, QUERY_SECRET, USER_SECRET, "pw" + USER_SECRET)


def assert_no_secret(*texts: str) -> None:
    for text in texts:
        for secret in SECRETS:
            assert secret not in text, secret


def exception_texts(exc: BaseException) -> tuple[str, str, str]:
    return str(exc), repr(exc), "".join(traceback.format_exception(exc))


FAILURES: dict[str, Callable[[str], Callable[[str], Any]]] = {
    "runtime_error": lambda secret: _raising(RuntimeError(secret)),
    "os_error": lambda secret: _raising(OSError(secret)),
    "value_error": lambda secret: _raising(ValueError(secret)),
    "mid_stream": lambda secret: _mid_stream(secret),
}


def _raising(exc: BaseException) -> Callable[[str], Any]:
    def fetch(url: str) -> Any:
        raise exc

    return fetch


def _mid_stream(secret: str) -> Callable[[str], Any]:
    def fetch(url: str) -> Iterator[bytes]:
        def chunks() -> Iterator[bytes]:
            yield b"id"
            raise OSError(secret)

        return chunks()

    return fetch


SECRET_URL = f"https://example.invalid/files/{PATH_SECRET}/a.csv?v={QUERY_SECRET}"  # "v" is not a credential name
TOKEN_URL = f"https://{USER_SECRET}:pw{USER_SECRET}@example.invalid/files/{PATH_SECRET}/a.csv?sig={QUERY_SECRET}"


def secret_env(tmp_path: Path) -> tuple[Env, Spec]:
    spec = Spec("data/a.csv", SECRET_URL, BODY_A, url_check="query_confirmed_by_owner")
    env = make_env(tmp_path, [spec], raw=False)
    env.write_pin(confirmed=(SECRET_URL,))
    return env, spec


@pytest.mark.parametrize("name", sorted(FAILURES))
def test_a_failing_download_prints_the_host_and_never_a_path_query_or_injected_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    env, spec = secret_env(tmp_path)
    injected = f"boom {SECRET_URL} https://{USER_SECRET}:pw{USER_SECRET}@example.invalid/ {PATH_SECRET} {QUERY_SECRET}"
    assert env.run(FAILURES[name](injected)) == 4
    shown = capsys.readouterr()
    assert "data/a.csv" in shown.err and "example.invalid" in shown.err
    assert_no_secret(shown.err, shown.out)
    # the library error behind the message: str, repr and the formatted traceback
    entry = PinEntry("data/a.csv", SECRET_URL, len(BODY_A), sha(BODY_A), "computed_by_download", "c" * 40, "pin-v1")
    with pytest.raises(DownloadError) as caught:
        download_one(entry, env.repo / "data" / "raw", env.repo / "data" / "raw" / "other", FAILURES[name](injected),
                     lambda: NOW)
    assert_no_secret(*exception_texts(caught.value))
    assert caught.value.__cause__ is None and caught.value.__context__ is None


def test_a_secret_in_a_refused_pin_url_is_not_printed(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    url = f"https://{USER_SECRET}:pw{USER_SECRET}@example.invalid/files/{PATH_SECRET}/a.csv?sig={QUERY_SECRET}"
    spec = Spec("data/a.csv", url, BODY_A, url_check="query_confirmed_by_owner")
    env = make_env(tmp_path, [spec], raw=False)
    err = run_refused(env, 3, spies, default_calls, capsys)
    assert "example.invalid" in err and "Pin_File URL refused" in err
    assert_no_secret(err)
    pin = PinFile.model_validate(pin_data([spec]))
    with pytest.raises(download_study.Stop) as caught:
        download_study._check_urls(pin)
    assert_no_secret(*exception_texts(caught.value))


@pytest.mark.parametrize("url", [
    f"https://example.invalid/files/{PATH_SECRET}/a.csv?sig={QUERY_SECRET}",
    TOKEN_URL,
])
def test_a_token_suspected_pin_url_refusal_shows_the_host_only(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str], url: str
) -> None:
    spec = Spec("data/a.csv", url, BODY_A, url_check="query_confirmed_by_owner")
    env = make_env(tmp_path, [spec], raw=False)
    env.write_pin(confirmed=(url,))
    err = run_refused(env, 3, spies, default_calls, capsys)
    assert "data/a.csv" in err and "example.invalid" in err
    assert_no_secret(err)
    for text in ("/files/", "sig=", "'sig'", "parameter names", "a.csv?"):
        assert text not in err.replace("data/a.csv", "")
    problems = pinning._url_problems(PinFile.model_validate(pin_data([spec])).entries[0],
                                     PinFile.model_validate(pin_data([spec])).approval)
    assert problems and "example.invalid" in problems[0]
    assert_no_secret(str(problems), repr(problems))


def test_an_unexpected_exception_is_shown_by_its_type_name_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, [spec_a()], raw=False)

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"{SECRET_URL} {USER_SECRET}")

    monkeypatch.setattr(download_study, "check_pin_file", broken)
    assert env.run(fetch_for(spec_a())) == 4
    shown = capsys.readouterr()
    assert "RuntimeError" in shown.err
    assert_no_secret(shown.err, shown.out)
    assert not (env.repo / "data" / "raw").exists()


# ---------------------------------------------------------------- the module docstring


def test_the_module_docstring_states_the_new_order_the_exit_codes_and_the_limits() -> None:
    text = " ".join((download_study.__doc__ or "").split())
    for phrase in ("pin_url_problems", "require_cleared", "ONLY NOW ``ensure_anchor``", "never from ``anchor.parent.parent``",
                   "RedirectPolicy(allowed_hosts=<Pin_File allowed_redirect_hosts>)", "make_gated_fetch",
                   "creates nothing under ``data/``", "No git check", "S14", "integrity check", "not a signature",
                   "approves licence status only", "must equal the committed Scope_Decision's list", "R3.42",
                   "type name", "refused redirect", "Capture_Record"):
        assert phrase in text, phrase
    assert text.index("pin_url_problems") < text.index("require_cleared") < text.index("ONLY NOW ``ensure_anchor``")
