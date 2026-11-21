"""Order of the checks in ``scripts/pin_study.py`` (task 5.13; R1.4, R1.12, R3.40, R3.41, R3.44, R3.51).

Every run uses a temporary repository, a fake fetch and a fake git runner. No real network, no real
git, and neither ``urllib.request`` nor ``urllib.error`` is imported. Property 41 (pin side):
``data/raw/`` is created last, only in capture mode, and never by a refused run.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import pin_study
from annotation_autopsy.ingest.study.docs import PinFile, read_document, write_document
from annotation_autopsy.ingest.study.pinning import pin_digest
from tests.fixtures.study_synthetic import dataset_record, licence_entry_data
from tests.study.test_pin_script import (  # noqa: F401  (default_calls is an autouse fixture)
    BODY_A,
    BODY_B,
    CHK_URL,
    ID,
    NOW,
    URL_A,
    Env,
    FakeFetch,
    FakeGit,
    Spec,
    checksum_text,
    default_calls,
    fetch_for,
    lfs,
    make_env,
    sha,
    spec_a,
    spec_b,
    tree,
)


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
    real_anchor, real_mkdir, real_makedirs = pin_study.ensure_anchor, os.mkdir, os.makedirs

    def anchor(*args: Any, **kwargs: Any) -> Path:
        spy.anchor_calls += 1
        return real_anchor(*args, **kwargs)

    def mkdir(path: Any, *args: Any, **kwargs: Any) -> None:
        spy.mkdirs.append(os.fspath(path))
        real_mkdir(path, *args, **kwargs)

    def makedirs(path: Any, *args: Any, **kwargs: Any) -> None:
        spy.mkdirs.append(os.fspath(path))
        real_makedirs(path, *args, **kwargs)

    monkeypatch.setattr(pin_study, "ensure_anchor", anchor)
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


# ---------------------------------------------------------------- the six licence cases (R1.10)


def licence_env(tmp_path: Path, case: str) -> Env:
    specs = [spec_a(), spec_b()]
    if case == "unconfirmed":
        return make_env(tmp_path, specs, status="unconfirmed")
    if case == "blocked":
        return make_env(tmp_path, specs, status="blocked")
    if case == "uncovered":
        return make_env(tmp_path, specs, entry_covers=["other-group"], file_entries=["no-such-entry"])
    if case == "missing_record":
        env = make_env(tmp_path, specs)
        (env.repo / "data" / "study_datasets" / ID / "dataset_record.json").unlink()
        return env
    folder = None
    if case == "incomplete_confirmed":
        env = make_env(tmp_path, specs, status="confirmed")
        entries = [licence_entry_data(status="confirmed", attribution=None)]
    else:  # two_entries_one_unconfirmed
        env = make_env(tmp_path, specs, status="confirmed", file_entries=["synthetic-entry-1", "synthetic-entry-2"])
        entries = [licence_entry_data(status="confirmed"),
                   licence_entry_data(entry_id="synthetic-entry-2", status="unconfirmed")]
    folder = env.repo / "data" / "study_datasets" / ID
    write_document(folder / "dataset_record.json", dataset_record(licence_entries=entries))
    return env


LICENCE_CASES = {
    "unconfirmed": 3,
    "blocked": 3,
    "missing_record": 2,  # the document cannot be read: exit 2 (step 1), before the gate
    "incomplete_confirmed": 3,
    "two_entries_one_unconfirmed": 3,
    "uncovered": 3,
}


@pytest.mark.parametrize("mode", ["list", "capture"])
@pytest.mark.parametrize("case", sorted(LICENCE_CASES))
def test_a_licence_refusal_creates_nothing_and_fetches_nothing(
    tmp_path: Path, spies: Spies, default_calls: list[str], mode: str, case: str
) -> None:
    env = licence_env(tmp_path, case)
    fetch = fetch_for(spec_a(), spec_b(), checksum="")
    before = tree(env.repo)
    spies.mkdirs.clear()
    assert env.run(mode, fetch) == LICENCE_CASES[case]
    assert_nothing_happened(env, before, spies, fetch, default_calls)


# ---------------------------------------------------------------- other refusals


def url_env(tmp_path: Path, url: str) -> Env:
    return make_env(tmp_path, [Spec("data/a.csv", url, BODY_A)])


def unsafe_paths_env(tmp_path: Path) -> Env:
    return make_env(tmp_path, [spec_a(), Spec("data/CON.txt", "https://example.invalid/c", b"c")])


def existing_out_env(tmp_path: Path) -> Env:
    env = make_env(tmp_path, [spec_a()])
    env.pin_path.write_bytes(b"approved content")
    return env


def unapproved_env(tmp_path: Path) -> Env:
    return make_env(tmp_path, [spec_a()], scope_extra={"data/a.csv": {"approval_required_for_download": True}})


def bad_pattern_env(tmp_path: Path) -> Env:
    env = make_env(tmp_path, [spec_a()])
    path = env.repo / "data" / "study_datasets" / ID / "scope_decision.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["allowed_redirect_hosts"] = ["*.com"]
    path.write_text(json.dumps(document), encoding="utf-8")
    return env


REFUSALS: dict[str, tuple[Callable[[Path], Env], int, tuple[str, ...]]] = {
    "token_suspected": (lambda p: url_env(p, "https://example.invalid/f/a.csv?sig=TOPSECRET"), 3, ("list", "capture")),
    "non_https": (lambda p: url_env(p, "http://example.invalid/f/a.csv"), 2, ("list", "capture")),
    "userinfo": (lambda p: url_env(p, "https://u:pw@example.invalid/f/a.csv"), 2, ("list", "capture")),
    "unsafe_paths": (unsafe_paths_env, 2, ("list", "capture")),
    "existing_out": (existing_out_env, 2, ("list", "capture")),
    "invalid_host_pattern": (bad_pattern_env, 2, ("list", "capture")),
    "unapproved_group": (unapproved_env, 3, ("capture",)),
}


@pytest.mark.parametrize(("name", "mode"), [(n, m) for n, (_, _, modes) in REFUSALS.items() for m in modes])
def test_a_refused_run_creates_nothing_under_data_and_never_fetches(
    tmp_path: Path, spies: Spies, default_calls: list[str], name: str, mode: str
) -> None:
    build, code, _ = REFUSALS[name]
    env = build(tmp_path)
    fetch = fetch_for(spec_a(), checksum="")
    before = tree(env.repo)
    spies.mkdirs.clear()
    assert env.run(mode, fetch) == code
    assert_nothing_happened(env, before, spies, fetch, default_calls)


@pytest.mark.parametrize("fail", ["untracked", "dirty", "unavailable", "not_tree"])
@pytest.mark.parametrize("mode", ["list", "capture"])
def test_an_uncommitted_scope_decision_is_refused_before_any_fetch_or_write(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str], fail: str, mode: str
) -> None:
    env = make_env(tmp_path, [spec_a()])
    fetch = fetch_for(spec_a(), checksum="")
    git = FakeGit(fail)
    before = tree(env.repo)
    spies.mkdirs.clear()
    assert env.run(mode, fetch, git=git) == 3
    err = capsys.readouterr().err
    assert "scope_decision.json" in err and "OSError" not in err and "synthetic:" not in err
    assert_nothing_happened(env, before, spies, fetch, default_calls)
    allowed = {("rev-parse", "--is-inside-work-tree"), ("ls-files", "--error-unmatch", "--"), ("status", "--porcelain", "--")}
    assert git.calls and all(call[:-1] in allowed or call in allowed for call in git.calls)


def test_the_commit_check_runs_after_the_documents_and_before_every_other_check(tmp_path: Path) -> None:
    env = unsafe_paths_env(tmp_path)  # would be exit 2 at step 4
    assert env.run("capture", fetch_for(spec_a()), git=FakeGit("dirty")) == 3
    (tmp_path / "second").mkdir()
    env2 = existing_out_env(tmp_path / "second")  # would be exit 2 at step 3
    assert env2.run("capture", fetch_for(spec_a()), git=FakeGit("dirty")) == 3


# ---------------------------------------------------------------- the successful order


def run_with_events(env: Env, mode: str, fetch_hook_events: list[str], monkeypatch: pytest.MonkeyPatch,
                    fetch: FakeFetch) -> int:
    def wrap(name: str, label: str) -> None:
        original = getattr(pin_study, name)

        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not fetch_hook_events or fetch_hook_events[-1] != label:
                fetch_hook_events.append(label)
            if label == "gate":
                assert not (env.repo / "data" / "raw").exists()
            return original(*args, **kwargs)

        monkeypatch.setattr(pin_study, name, wrapper)

    for name, label in (("scope_is_committed", "git"), ("check_path_set", "paths"), ("https_url_problem", "https"),
                        ("check_url_has_no_token", "token"), ("require_cleared", "gate"), ("ensure_anchor", "anchor")):
        wrap(name, label)
    return env.run(mode, fetch)


@pytest.mark.parametrize("mode", ["list", "capture"])
def test_the_checks_run_in_the_documented_order_and_the_anchor_comes_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spies: Spies, mode: str
) -> None:
    a = spec_a(size=len(BODY_A))
    env = make_env(tmp_path, [a], checksum_covers=["data/a.csv"] if mode == "list" else None)
    events: list[str] = []
    fetch = FakeFetch({URL_A: BODY_A, CHK_URL: checksum_text(a).encode("utf-8")},
                      hook=lambda url: events.append("fetch"))
    assert run_with_events(env, mode, events, monkeypatch, fetch) == 0
    expected = ["git", "paths", "https", "token", "gate"] + (["anchor"] if mode == "capture" else []) + ["fetch"]
    assert [e for i, e in enumerate(events) if i == 0 or e != events[i - 1]][: len(expected)] == expected
    assert spies.anchor_calls == (1 if mode == "capture" else 0)
    assert (env.repo / "data" / "raw").is_dir() == (mode == "capture")


def test_capture_creates_data_raw_only_after_every_check_and_before_the_first_fetch(tmp_path: Path, spies: Spies) -> None:
    env = make_env(tmp_path, [spec_a()])
    seen: list[bool] = []
    fetch = fetch_for(spec_a(), hook=lambda url: seen.append((env.repo / "data" / "raw").is_dir()))
    assert not (env.repo / "data" / "raw").exists()
    assert env.run("capture", fetch) == 0
    assert seen == [True] and spies.anchor_calls == 1


@pytest.mark.parametrize("outcome", ["writes_pin", "needs_capture", "content_pinned", "conflict", "read_failure",
                                     "unapproved_group"])
def test_list_mode_never_calls_the_anchor_or_creates_data_raw(tmp_path: Path, spies: Spies, outcome: str) -> None:
    a = spec_a(size=len(BODY_A), identifiers=(lfs(BODY_A),))
    kind, fetch = "commit", fetch_for(a)
    if outcome == "needs_capture":
        a = spec_a()
        fetch = fetch_for(a)
    if outcome == "content_pinned":
        kind = "content_pinned"
    code = 0
    extra: dict[str, Any] = {}
    if outcome == "conflict":
        a = spec_a(size=len(BODY_A), identifiers=(lfs(b"other"),))
        fetch, code = fetch_for(a, checksum=checksum_text(a)), 4
    if outcome == "read_failure":
        fetch, code = fetch_for(a, fail_url=CHK_URL), 4
    if outcome == "unapproved_group":
        extra = {"scope_extra": {"data/a.csv": {"approval_required_for_download": True}}}
    covers = ["data/a.csv"] if outcome in ("conflict", "read_failure") else None
    env = make_env(tmp_path, [a], checksum_covers=covers, **extra)
    before = tree(env.repo)
    spies.mkdirs.clear()
    assert env.run("list", fetch, kind=kind) == code
    assert not (env.repo / "data" / "raw").exists()
    assert spies.anchor_calls == 0
    assert [p for p in spies.made_under(env.repo) if "raw" in p] == []
    if outcome != "writes_pin":
        assert tree(env.repo) == before
    else:
        assert env.pin_path.exists()


# ---------------------------------------------------------------- digest mode (R3.51)


def owner_pin(tmp_path: Path, extra_digest: str | None = None) -> tuple[Path, dict[str, Any]]:
    """Propose a Pin_File through the script, then fill the approval metadata as the owner would."""
    a = spec_a(size=len(BODY_A), identifiers=(lfs(BODY_A),))
    (tmp_path / "pinned").mkdir()
    env = make_env(tmp_path / "pinned", [a])
    assert env.run("list", fetch_for(a)) == 0
    document = json.loads(env.pin_path.read_text(encoding="utf-8"))
    document["status"] = "approved"
    document["approval"].update(by="owner", date="2025-02-03", approved_revision=document["revision"])
    document["approval"]["approved_pin_sha256"] = extra_digest
    path = tmp_path / "owner_pin.json"
    path.write_text(json.dumps(document, indent=2), encoding="utf-8", newline="\n")
    return path, document


def oracle_digest(document: dict[str, Any]) -> str:
    copy = json.loads(json.dumps(document))
    copy["approval"].pop("approved_pin_sha256", None)
    text = json.dumps(copy, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("stored", [None, "0" * 64])
def test_digest_mode_prints_the_pin_digest_and_changes_nothing(
    tmp_path: Path, spies: Spies, default_calls: list[str], capsys: pytest.CaptureFixture[str], stored: str | None
) -> None:
    path, document = owner_pin(tmp_path, stored)
    git, fetch = FakeGit(), FakeFetch({})
    before = tree(tmp_path)
    capsys.readouterr()
    spies.mkdirs.clear()
    spies.anchor_calls = 0
    code = pin_study.main(["--dataset-id", ID, "--mode", "digest", "--pin-file", str(path)], fetch=fetch, git_runner=git)
    out = capsys.readouterr()
    assert code == 0 and out.err == ""
    assert out.out.strip() == pin_digest(read_document(path, PinFile)) == oracle_digest(document)
    assert tree(tmp_path) == before
    assert git.calls == [] and fetch.calls == [] and default_calls == []
    assert spies.anchor_calls == 0 and spies.mkdirs == []


def test_digest_mode_needs_no_scope_decision_and_no_other_option(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path, _ = owner_pin(tmp_path)
    empty_root = tmp_path / "nothing_here"
    capsys.readouterr()
    code = pin_study.main(["--dataset-id", ID, "--mode", "digest", "--pin-file", str(path), "--root", str(empty_root)])
    assert code == 0 and not empty_root.exists()
    assert len(capsys.readouterr().out.strip()) == 64


def test_digest_mode_never_approves_or_writes_the_digest(tmp_path: Path) -> None:
    path, _ = owner_pin(tmp_path)
    before = path.read_bytes()
    assert pin_study.main(["--dataset-id", ID, "--mode", "digest", "--pin-file", str(path)]) == 0
    assert path.read_bytes() == before


@pytest.mark.parametrize("problem", ["missing", "not_json", "invalid_model", "directory"])
def test_digest_mode_exits_2_for_a_missing_or_invalid_pin_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], problem: str
) -> None:
    path = tmp_path / "pin.json"
    if problem == "not_json":
        path.write_text("{not json", encoding="utf-8")
    elif problem == "invalid_model":
        path.write_text(json.dumps({"status": "approved"}), encoding="utf-8")
    elif problem == "directory":
        path.mkdir()
    assert pin_study.main(["--dataset-id", ID, "--mode", "digest", "--pin-file", str(path)]) == 2
    shown = capsys.readouterr()
    assert shown.out == "" and "ERROR" in shown.err


@pytest.mark.parametrize("argv", [
    ["--mode", "digest", "--pin-file", "x.json"],  # --dataset-id is still required
    ["--dataset-id", ID, "--mode", "digest"],  # --pin-file is required
    ["--dataset-id", "../bad", "--mode", "digest", "--pin-file", "x.json"],
])
def test_digest_mode_requires_dataset_id_and_pin_file(argv: list[str]) -> None:
    assert pin_study.main(argv) == 2


def test_pin_file_is_refused_in_the_other_modes(tmp_path: Path) -> None:
    env = make_env(tmp_path, [spec_a()])
    argv = env.args("list") + ["--pin-file", str(tmp_path / "x.json")]
    assert pin_study.main(argv, fetch=fetch_for(spec_a()), git_runner=FakeGit()) == 2


@pytest.mark.parametrize("mode", ["list", "capture"])
def test_list_and_capture_still_require_the_pin_options(mode: str, tmp_path: Path) -> None:
    assert pin_study.main(["--dataset-id", ID, "--mode", mode]) == 2


# ---------------------------------------------------------------- sources file (R3.53)


@pytest.mark.parametrize("key", ["allowed_redirect_hosts", "redirect_hosts", "extra"])
def test_the_sources_file_refuses_a_redirect_host_key_or_any_unknown_key(tmp_path: Path, key: str) -> None:
    env = make_env(tmp_path, [spec_a()])
    document = json.loads(env.sources.read_text(encoding="utf-8"))
    document[key] = ["*.example.invalid"]
    env.sources.write_text(json.dumps(document), encoding="utf-8")
    fetch = fetch_for(spec_a())
    assert env.run("capture", fetch) == 2
    assert fetch.calls == [] and not (env.repo / "data" / "raw").exists()


def test_the_module_docstring_states_the_order_modes_and_sources_rules() -> None:
    text = pin_study.__doc__ or ""
    for phrase in ("digest", "ensure_anchor", "never an approval", "uncommitted by default", "no query and no fragment",
                   "no credential", "no signed URL", "owner has reviewed", "committed content", "does not approve any redirect host",
                   "NO redirect-host key", "https_url_problem", "exit 3 naming the file"):
        assert phrase in " ".join(text.split()) or phrase in text, phrase
    assert "committed" in (pin_study.SourcesFile.__doc__ or "") and "never" in (pin_study.SourcesFile.__doc__ or "")
