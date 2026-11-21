"""Destination preflight of ``scripts/download_study.py`` (design C3 step 8b, Property 44; R3.36, R3.37, R3.40, R3.42).

An injected ``Inspector`` marks destinations unsafe, so these tests run on every OS without any link
privilege. A fake fetch records its calls and the module-level ``default_fetch`` is a spy (autouse fixture
of ``test_download_script``); no real network is used. Neither ``urllib.request`` nor ``urllib.error`` is
imported here. No test claims preservation under a simulated race (R3.42).
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import download_study
from annotation_autopsy.ingest.study.download import CAPTURED_DIR, PinEntry
from annotation_autopsy.ingest.study.snapshot import Inspection, os_inspect
from tests.study.test_download_script import (  # noqa: F401  (default_calls is an autouse fixture)
    BODY_A,
    BODY_B,
    ID,
    URL_A,
    URL_B,
    Env,
    Spec,
    default_calls,
    fetch_for,
    make_env,
    sha,
    spec_a,
    tree,
)

SECRET = "SECRETPATHVALUE"
KINDS = ("raw", "captured", "capture_record", "provenance")
SUFFIX = {"raw": "", "captured": "", "capture_record": ".capture.json", "provenance": ".provenance.json"}


def relative(kind: str, path: str) -> str:
    """Destination of ``path`` below the Raw_File root, for one destination kind."""
    prefix = f"{CAPTURED_DIR}/" if kind in ("captured", "capture_record") else ""
    return prefix + path + SUFFIX[kind]


def secret_spec_b() -> Spec:
    return Spec("data/b.csv", f"https://example.invalid/files/{SECRET}/b.csv", BODY_B)


class Marking:
    """Inspector that reports a link at chosen destinations and records the paths it refused."""

    def __init__(self, env: Env, targets: list[tuple[str, str]]) -> None:
        base = env.root.relative_to(env.repo).as_posix()
        self.tails = {f"{base}/{relative(kind, path)}" for kind, path in targets}
        self.hits: list[str] = []
        self.armed = True

    def __call__(self, path: Path) -> Inspection:
        if self.armed and any(path.as_posix().endswith(t) for t in self.tails):
            self.hits.append(str(path))
            return Inspection(exists=True, is_link=True)
        return os_inspect(path)

    def needles(self) -> list[str]:
        return [ascii(p) for p in dict.fromkeys(self.hits)]


def two_files(tmp_path: Path, kind: str = "commit", raw: bool = True) -> Env:
    return make_env(tmp_path, [spec_a(), secret_spec_b()], kind=kind, raw=raw)


def assert_refused_whole_run(env: Env, before: dict[str, bytes | None], fetch: Any, default_calls: list[str],
                             created_raw: bool) -> None:
    expected = dict(before)
    if created_raw:
        expected["data/raw"] = None  # only ensure_anchor may have created it
    assert tree(env.repo) == expected
    assert fetch.calls == [] and default_calls == []


# ---------------------------------------------------------------- the four destination kinds, both roots


@pytest.mark.parametrize("revision_kind", ["commit", "content_pinned"])
@pytest.mark.parametrize("raw_exists", [True, False])
@pytest.mark.parametrize("unsafe_kind", KINDS)
def test_unsafe_destination_of_the_second_file_refuses_the_whole_run(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str],
    unsafe_kind: str, raw_exists: bool, revision_kind: str,
) -> None:
    env = two_files(tmp_path, revision_kind, raw_exists)
    before = tree(env.repo)
    inspector = Marking(env, [(unsafe_kind, "data/b.csv")])
    fetch = fetch_for(*env.specs)
    assert env.run(fetch, inspect=inspector) == 3
    err = capsys.readouterr().err
    assert_refused_whole_run(env, before, fetch, default_calls, created_raw=not raw_exists)
    assert not env.raw.exists() or not (env.root / "data").exists()  # the valid first file was not downloaded
    assert inspector.hits and all(n in err for n in inspector.needles())
    assert "data/b.csv" in err and "link" in err
    assert SECRET not in err and "https://" not in err and "example.invalid" not in err


def test_all_unsafe_destinations_are_listed(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = two_files(tmp_path)
    before = tree(env.repo)
    inspector = Marking(env, [("raw", "data/b.csv"), ("provenance", "data/a.csv"), ("captured", "data/a.csv")])
    fetch = fetch_for(*env.specs)
    assert env.run(fetch, inspect=inspector) == 3
    err = capsys.readouterr().err
    assert_refused_whole_run(env, before, fetch, default_calls, created_raw=False)
    assert len(inspector.needles()) == 3 and all(n in err for n in inspector.needles())
    assert err.count("reason link") == 3
    assert "data/a.csv" in err and "data/b.csv" in err and SECRET not in err


def test_an_inspection_error_other_than_not_found_is_refused(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    env = two_files(tmp_path)
    before = tree(env.repo)
    tail = f"{env.root.relative_to(env.repo).as_posix()}/data/b.csv.provenance.json"

    def inspector(path: Path) -> Inspection:
        if path.as_posix().endswith(tail):
            raise PermissionError(path)
        return os_inspect(path)

    fetch = fetch_for(*env.specs)
    assert env.run(fetch, inspect=inspector) == 3
    err = capsys.readouterr().err
    assert_refused_whole_run(env, before, fetch, default_calls, created_raw=False)
    assert "cannot_inspect" in err and "data/b.csv" in err


# ---------------------------------------------------------------- missing chains, no effect, safe run


def test_missing_chain_parts_are_accepted_and_the_preflight_creates_nothing(tmp_path: Path) -> None:
    env = make_env(tmp_path, [spec_a(), secret_spec_b()], kind="content_pinned")
    entries = [PinEntry(s.path, s.url, len(s.body), sha(s.body), "computed_by_download", "rev", "pin-v1")
               for s in env.specs]
    before = tree(env.repo)
    download_study._preflight(entries, env.repo / "data" / "raw", env.root, os_inspect)
    assert tree(env.repo) == before
    assert not env.raw.exists()


def test_a_safe_run_downloads_every_file(tmp_path: Path, default_calls: list[str]) -> None:
    env = two_files(tmp_path)
    fetch = fetch_for(*env.specs)
    assert env.run(fetch) == 0
    assert sorted(fetch.calls) == sorted([URL_A, secret_spec_b().url])
    assert (env.root / "data" / "a.csv").read_bytes() == BODY_A and default_calls == []


def test_a_licence_refusal_leaves_data_raw_missing(tmp_path: Path, default_calls: list[str]) -> None:
    env = make_env(tmp_path, [spec_a(), secret_spec_b()], status="unconfirmed", raw=False)
    fetch = fetch_for(*env.specs)
    assert env.run(fetch) == 3
    assert not (env.repo / "data" / "raw").exists() and fetch.calls == []


# ---------------------------------------------------------------- order


def test_the_preflight_runs_after_ensure_anchor_and_before_the_fetch_is_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = two_files(tmp_path)
    events: list[str] = []
    real_anchor, real_pre, real_fetch = download_study.ensure_anchor, download_study._preflight, download_study._gated_fetch

    def anchor(*a: Any, **k: Any) -> Path:
        events.append("anchor")
        return real_anchor(*a, **k)

    def pre(*a: Any, **k: Any) -> None:
        events.append("preflight")
        real_pre(*a, **k)

    def build(*a: Any, **k: Any) -> Any:
        events.append("fetch_built")
        return real_fetch(*a, **k)

    monkeypatch.setattr(download_study, "ensure_anchor", anchor)
    monkeypatch.setattr(download_study, "_preflight", pre)
    monkeypatch.setattr(download_study, "_gated_fetch", build)
    assert env.run(fetch_for(*env.specs)) == 0
    assert events == ["anchor", "preflight", "fetch_built"]


def test_a_refused_preflight_never_builds_the_fetch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = two_files(tmp_path)
    built: list[int] = []
    monkeypatch.setattr(download_study, "_gated_fetch", lambda *a, **k: built.append(1))
    assert env.run(fetch_for(*env.specs), inspect=Marking(env, [("raw", "data/b.csv")])) == 3
    assert built == []


# ---------------------------------------------------------------- per-file checks stay (R3.42)


def arm_after_preflight(monkeypatch: pytest.MonkeyPatch, inspector: Marking) -> None:
    """The inspector answers safe during the preflight and unsafe from the first later check."""
    real_pre = download_study._preflight
    inspector.armed = False

    def pre(*a: Any, **k: Any) -> None:
        real_pre(*a, **k)
        inspector.armed = True

    monkeypatch.setattr(download_study, "_preflight", pre)


def test_a_destination_unsafe_after_the_preflight_fails_that_file_and_the_others_continue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env = two_files(tmp_path)
    inspector = Marking(env, [("raw", "data/a.csv")])
    arm_after_preflight(monkeypatch, inspector)
    fetch = fetch_for(*env.specs)
    assert env.run(fetch, inspect=inspector) == 3
    err = capsys.readouterr().err
    assert inspector.hits and "data/a.csv" in err and "link" in err and SECRET not in err
    assert fetch.calls == [secret_spec_b().url]
    assert (env.root / "data" / "b.csv").read_bytes() == BODY_B
    assert not (env.root / "data" / "a.csv").exists() and not (env.root / "data" / "a.csv.provenance.json").exists()


def test_late_unsafe_second_file_keeps_the_verified_first_file_and_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env = two_files(tmp_path)
    (env.root / "data").mkdir(parents=True)
    (env.root / "data" / "a.csv").write_bytes(BODY_A)  # an existing verified Raw_File
    inspector = Marking(env, [("provenance", "data/b.csv")])
    arm_after_preflight(monkeypatch, inspector)
    fetch = fetch_for(*env.specs)
    assert env.run(fetch, inspect=inspector) == 3
    assert "data/b.csv" in capsys.readouterr().err
    assert (env.root / "data" / "a.csv").read_bytes() == BODY_A
    files = sorted(p.name for p in (env.root / "data").iterdir())
    # b.csv was verified and moved into place before its provenance check failed (existing per-file order);
    # no temp file and no unsafe provenance record remain
    assert files == ["a.csv", "a.csv.provenance.json", "b.csv"], files


# ---------------------------------------------------------------- Property 44


@settings(max_examples=25, deadline=None)
@given(
    marked=st.sets(st.tuples(st.sampled_from(KINDS), st.sampled_from(["data/a.csv", "data/b.csv"]))),
    revision_kind=st.sampled_from(["commit", "content_pinned"]),
)
def test_property_44_preflight_refuses_the_whole_run_before_any_effect(
    marked: set[tuple[str, str]], revision_kind: str
) -> None:
    """**Validates: Requirements 3.36, 3.37, 3.40, 3.42, 4.3, 4.6**"""
    import contextlib
    import io

    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()) as buffer:
        env = two_files(Path(tmp), revision_kind)
        before = tree(env.repo)
        inspector = Marking(env, sorted(marked))
        fetch = fetch_for(*env.specs)
        code = env.run(fetch, inspect=inspector)
        err = buffer.getvalue()
        if marked:
            assert code == 3
            assert fetch.calls == [] and tree(env.repo) == before
            assert all(n in err for n in inspector.needles()) and SECRET not in err
        else:
            assert code == 0 and len(fetch.calls) == 2
