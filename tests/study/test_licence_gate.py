"""Example tests of the licence gate (task 3.2).

Every refusal case passes a fetch that fails the test when called and a factory spy that
records whether any fetch object was built.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

import annotation_autopsy.ingest.study.licence as licence_module
from annotation_autopsy.ingest.study.docs import DatasetRecord, DocumentError, LicenceEntry, ScopeDecision, read_document
from annotation_autopsy.ingest.study.licence import (
    LicenceRefused,
    UnclearedUrlError,
    gate_files,
    is_complete_confirmed,
    make_gated_fetch,
    require_cleared,
)
from tests.fixtures import study_synthetic as fx

FILE = "synthetic/file.csv"
URL = "synthetic-url/file.csv"
REQUIRED_FIELDS = ["source_url", "checked_on", "recorded_by", "recorded_on", "attribution"]


def _record(*entries: dict[str, Any]) -> DatasetRecord:
    return fx.dataset_record(licence_entries=list(entries))


def _confirmed(**overrides: Any) -> dict[str, Any]:
    return fx.licence_entry_data(status="confirmed", **overrides)


class Spy:
    """Records construction of fetch objects; the fetch it builds fails the test when called."""

    def __init__(self) -> None:
        self.built = 0
        self.calls = 0

    def fetch(self, url: str) -> Iterable[bytes]:
        self.calls += 1
        pytest.fail(f"fetch called for {url}")

    def factory(self) -> Callable[[str], Iterable[bytes]]:
        self.built += 1
        return self.fetch


def run_download(record: DatasetRecord | None, scope: ScopeDecision | None, files: list[str], spy: Spy) -> bytes:
    """The order a script follows: gate first, then build the fetch, then wrap it."""
    cleared = require_cleared(record, scope, files, dataset_id="synthetic-dataset")
    gated = make_gated_fetch(spy.factory(), {f: URL for f in cleared})
    return b"".join(gated(URL))


def _assert_refused(record: DatasetRecord | None, scope: ScopeDecision | None, files: list[str] | None = None) -> LicenceRefused:
    spy = Spy()
    with pytest.raises(LicenceRefused) as info:
        run_download(record, scope, files or [FILE], spy)
    assert spy.built == 0
    assert spy.calls == 0
    return info.value


def test_unconfirmed_refused_and_error_names_dataset_file_status() -> None:
    error = _assert_refused(_record(fx.licence_entry_data(status="unconfirmed")), fx.scope_decision())
    text = str(error)
    assert "synthetic-dataset" in text and FILE in text and "unconfirmed" in text


def test_blocked_refused_and_error_names_status() -> None:
    error = _assert_refused(_record(fx.licence_entry_data(status="blocked")), fx.scope_decision())
    assert "blocked" in str(error) and FILE in str(error)


def test_missing_record_none_refused() -> None:
    error = _assert_refused(None, fx.scope_decision())
    assert "Dataset_Record" in str(error) and "synthetic-dataset" in str(error)


def test_missing_record_file_refused(tmp_path: Path) -> None:
    with pytest.raises(DocumentError):
        read_document(tmp_path / "dataset_record.json", DatasetRecord)
    # A script turns the reader error into None; the gate then refuses.
    _assert_refused(None, fx.scope_decision())


def test_missing_scope_refused() -> None:
    error = _assert_refused(_record(_confirmed()), None)
    assert "Scope_Decision" in str(error)


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_incomplete_confirmed_refused(field: str) -> None:
    error = _assert_refused(_record(_confirmed(**{field: None})), fx.scope_decision())
    assert field in str(error) and "confirmed" in str(error)


def test_is_complete_confirmed_examples() -> None:
    assert is_complete_confirmed(LicenceEntry.model_validate(_confirmed()))
    assert not is_complete_confirmed(LicenceEntry.model_validate(fx.licence_entry_data(status="unconfirmed")))
    assert not is_complete_confirmed(LicenceEntry.model_validate(_confirmed(attribution=None)))


def test_two_entries_one_unconfirmed_refused_and_names_only_the_bad_one() -> None:
    record = _record(_confirmed(), fx.licence_entry_data(entry_id="synthetic-entry-2", status="unconfirmed"))
    scope = fx.scope_decision(files=[fx.scope_file_data(licence_entries=["synthetic-entry-1", "synthetic-entry-2"])])
    error = _assert_refused(record, scope)
    assert error.refusals[0].entries == (("synthetic-entry-2", "unconfirmed"),)


def test_file_covered_by_no_entry_refused() -> None:
    record = _record(_confirmed(covers=["synthetic-other-group"]))
    scope = fx.scope_decision(files=[fx.scope_file_data(licence_entries=["synthetic-entry-9"])])
    error = _assert_refused(record, scope)
    assert "no licence entry covers" in str(error) and FILE in str(error)


def test_file_not_in_scope_refused() -> None:
    error = _assert_refused(_record(_confirmed(covers=["synthetic/other.csv"])), fx.scope_decision(), ["synthetic/other.csv"])
    assert "Scope_Decision" in str(error)


def test_fully_confirmed_record_passes_and_reaches_only_its_url() -> None:
    record, scope = _record(_confirmed()), fx.scope_decision()
    assert gate_files(record, scope, [FILE]) == []
    assert require_cleared(record, scope, [FILE]) == frozenset({FILE})
    seen: list[str] = []

    def fetch(url: str) -> Iterable[bytes]:
        seen.append(url)
        return [b"ok"]

    gated = make_gated_fetch(fetch, {FILE: URL})
    assert b"".join(gated(URL)) == b"ok"
    assert seen == [URL]


def test_gated_fetch_refuses_uncleared_url_without_calling_fetch() -> None:
    spy = Spy()
    gated = make_gated_fetch(spy.fetch, {FILE: URL})
    with pytest.raises(UnclearedUrlError):
        gated("synthetic-url/other.csv")
    assert spy.calls == 0


def test_empty_file_list_refused() -> None:
    with pytest.raises(LicenceRefused):
        require_cleared(_record(_confirmed()), fx.scope_decision(), [])


def test_listing_read_is_gated_by_its_data_files() -> None:
    # A listing or checksum read passes the data files it describes through the same call (R1.12).
    spy = Spy()
    with pytest.raises(LicenceRefused):
        require_cleared(_record(fx.licence_entry_data()), fx.scope_decision(), [FILE])
    assert spy.built == 0



def _licence_tree() -> ast.Module:
    return ast.parse(Path(licence_module.__file__).read_text(encoding="utf-8"))


def test_licence_module_has_no_dataset_specific_branch() -> None:
    source = Path(licence_module.__file__).read_text(encoding="utf-8")
    for dataset_id in (
        "agentrewardbench",
        "helpsteer3",
        "privacyalign",
        "mobilejudgebench",
        "summarize_from_feedback",
        "measuring_hate_speech",
        "goemotions",
        "dices",
    ):
        assert dataset_id not in source.lower()
    for node in ast.walk(_licence_tree()):
        if isinstance(node, ast.Compare):
            assert "dataset_id" not in ast.unparse(node)


def test_licence_module_imports_nothing_network_related() -> None:
    banned = {"urllib", "socket", "http", "requests", "httpx", "ssl", "ftplib", "aiohttp", "huggingface_hub"}
    for node in ast.walk(_licence_tree()):
        if isinstance(node, ast.Import):
            roots = {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots = {(node.module or "").split(".")[0]}
        else:
            continue
        assert not roots & banned


def test_licence_module_never_writes_a_document() -> None:
    forbidden = {"write_text", "write_bytes", "write_document", "write_atomic", "write_bytes_atomic"}
    for node in ast.walk(_licence_tree()):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        assert name not in forbidden
        if name == "open":
            args = [ast.unparse(a) for a in node.args[1:]] + [ast.unparse(k.value) for k in node.keywords if k.arg == "mode"]
            assert not any(any(c in a for c in "wax+") for a in args)


# ---------------------------------------------------------------- Property 1 (task 3.3)

from dataclasses import dataclass  # noqa: E402
import builtins  # noqa: E402
import hashlib  # noqa: E402

from hypothesis import given, strategies as st  # noqa: E402

from annotation_autopsy.ingest.study.licence import GateRefusal  # noqa: E402

_NULLABLE_FIELDS = ("source_url", "checked_on", "recorded_by", "recorded_on", "attribution")
_FILES = ("synthetic/f0.csv", "synthetic/f1.csv", "synthetic/f2.csv", "synthetic/f3.csv")
_GROUPS = ("synthetic-g0", "synthetic-g1")
_ENTRY_IDS = ("synthetic-e0", "synthetic-e1", "synthetic-e2", "synthetic-e3", "synthetic-e-absent")
_NOT_IN_SCOPE = "synthetic/not-in-scope.csv"


@dataclass(frozen=True)
class GateCase:
    """Plain data from which the record, the scope and the oracle are all built."""

    entries: tuple[tuple[str, tuple[str, ...], str, frozenset[str]], ...]  # id, covers, status, removed fields
    groups: tuple[str, ...]  # group of each file in _FILES
    listed: tuple[tuple[str, ...], ...]  # licence_entries listed by each scope file
    request: tuple[str, ...]


@st.composite
def gate_cases(draw: st.DrawFn) -> GateCase:
    entries = tuple(
        (
            entry_id,
            tuple(draw(st.lists(st.sampled_from(_FILES + _GROUPS), min_size=1, max_size=3, unique=True))),
            draw(st.sampled_from(("confirmed", "confirmed", "unconfirmed", "blocked"))),
            frozenset(draw(st.lists(st.sampled_from(_NULLABLE_FIELDS), max_size=2, unique=True))),
        )
        for entry_id in _ENTRY_IDS[:4]
        if draw(st.booleans())
    ) or (("synthetic-e0", (_FILES[0],), "confirmed", frozenset()),)
    groups = tuple(draw(st.sampled_from(_GROUPS)) for _ in _FILES)
    listed = tuple(tuple(draw(st.lists(st.sampled_from(_ENTRY_IDS), min_size=1, max_size=2, unique=True))) for _ in _FILES)
    request = tuple(draw(st.lists(st.sampled_from(_FILES + (_NOT_IN_SCOPE,)), min_size=1, max_size=4, unique=True)))
    return GateCase(entries, groups, listed, request)


def _build(case: GateCase, dataset_id: str) -> tuple[DatasetRecord, ScopeDecision]:
    licence = []
    for entry_id, covers, status, removed in case.entries:
        data = fx.licence_entry_data(entry_id=entry_id, covers=list(covers), status=status)
        licence.append({**data, **{name: None for name in removed}})
    files = [
        fx.scope_file_data(path=path, group=group, licence_entries=list(ids))
        for path, group, ids in zip(_FILES, case.groups, case.listed, strict=True)
    ]
    return (
        fx.dataset_record(dataset_id=dataset_id, licence_entries=licence),
        fx.scope_decision(files=files),
    )


def _oracle_refused(case: GateCase) -> set[str]:
    """Files that must be refused, computed from the case data alone."""
    refused: set[str] = set()
    for file in case.request:
        if file not in _FILES:
            refused.add(file)
            continue
        index = _FILES.index(file)
        covering = [
            (status, removed)
            for entry_id, covers, status, removed in case.entries
            if file in covers or case.groups[index] in covers or entry_id in case.listed[index]
        ]
        if not covering or any(status != "confirmed" or removed for status, removed in covering):
            refused.add(file)
    return refused


# Feature: study-datasets-collection, Property 1: Licence gate refuses unless every covering entry is a complete confirmed entry
@given(case=gate_cases(), other_id=st.sampled_from(("synthetic-other-dataset", "synthetic-dataset-2")))
def test_property_licence_gate_refuses_unless_every_covering_entry_is_complete_confirmed(case: GateCase, other_id: str) -> None:
    record, scope = _build(case, "synthetic-dataset")
    expected_refused = _oracle_refused(case)
    files = list(case.request)
    spy = Spy()

    if expected_refused:
        with pytest.raises(LicenceRefused) as info:
            run_download(record, scope, files, spy)
        assert spy.built == 0 and spy.calls == 0
        refusals: list[GateRefusal] = info.value.refusals
        assert {r.file for r in refusals} == expected_refused
        assert {r.file for r in gate_files(record, scope, files)} == expected_refused
        text = str(info.value)
        assert "synthetic-dataset" in text and all(f in text for f in expected_refused)
        verdict: tuple[str, frozenset[str]] = ("refused", frozenset(expected_refused))
    else:
        cleared = require_cleared(record, scope, files)
        assert cleared == frozenset(files) and gate_files(record, scope, files) == []
        urls = {f: f"synthetic-url/{f}" for f in cleared}
        seen: list[str] = []

        def fetch(url: str) -> Iterable[bytes]:
            seen.append(url)
            return [b"ok"]

        gated = make_gated_fetch(fetch, urls)
        for url in sorted(urls.values()):
            assert b"".join(gated(url)) == b"ok"
        for other_file in set(_FILES) - set(cleared):
            with pytest.raises(UnclearedUrlError):
                gated(f"synthetic-url/{other_file}")
        assert sorted(seen) == sorted(urls.values())
        verdict = ("cleared", frozenset(cleared))

    # R1.7: the same data under another Dataset_ID gives the same verdict.
    other_record, other_scope = _build(case, other_id)
    try:
        other_verdict: tuple[str, frozenset[str]] = ("cleared", require_cleared(other_record, other_scope, files))
    except LicenceRefused as error:
        assert other_id in str(error)
        other_verdict = ("refused", frozenset(r.file for r in error.refusals))
    assert other_verdict == verdict


def test_gate_runs_before_existing_files_are_verified(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """R1.8: a refused dataset with files already on disk is refused before any file is opened."""
    folder = tmp_path / "raw" / "synthetic-dataset"
    folder.mkdir(parents=True)
    (folder / "file.csv").write_bytes(b"a,b\n1,2\n")
    opened: list[str] = []
    real_open, real_path_open, real_sha256 = builtins.open, Path.open, hashlib.sha256

    def spy_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    def spy_path_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(self))
        return real_path_open(self, *args, **kwargs)

    def spy_sha256(*args: Any, **kwargs: Any) -> Any:
        opened.append("sha256")
        return real_sha256(*args, **kwargs)

    def verify_existing() -> bytes:
        return hashlib.sha256((folder / "file.csv").read_bytes()).digest()

    def script(record: DatasetRecord) -> bytes:
        require_cleared(record, fx.scope_decision(), [FILE])
        return verify_existing()

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "open", spy_path_open)
    monkeypatch.setattr(hashlib, "sha256", spy_sha256)
    with pytest.raises(LicenceRefused):
        script(_record(fx.licence_entry_data(status="unconfirmed")))
    assert opened == []
    # Control: with a confirmed entry the same script does reach the file.
    script(_record(_confirmed()))
    assert opened


# ---------------------------------------------------------------- download gate ignores the route fields

_ROUTE_ONLY_NAMES = (
    "permits_redistribution",
    "id_classification",
    "committed_route_justification",
    "acknowledges_",
    "committed_route_gaps",
    "decide_route",
)


def test_download_gate_ignores_redistribution_permission() -> None:
    """Redistribution permission is a condition for committing IDs, not for downloading data."""
    scope = fx.scope_decision()
    results = []
    for permits in (True, False, None):
        for classification in ("pseudonymous", "other", "unknown"):
            entry = _confirmed(permits_redistribution=permits)
            basis = fx.worker_id_basis_data(id_classification=classification, licence_entry="synthetic-entry-1")
            record = fx.dataset_record(licence_entries=[entry], worker_id_basis=basis)
            results.append(
                (
                    is_complete_confirmed(record.licence_entries[0]),
                    gate_files(record, scope, [FILE]),
                    require_cleared(record, scope, [FILE]),
                )
            )
    assert results[0] == (True, [], frozenset({FILE}))
    assert all(result == results[0] for result in results)


def test_download_gate_source_does_not_mention_route_fields() -> None:
    gate_names = {"is_complete_confirmed", "gate_files", "require_cleared", "make_gated_fetch"}
    parts: list[str] = []
    for node in _licence_tree().body:
        if isinstance(node, ast.FunctionDef) and node.name in gate_names:
            parts.append(ast.unparse(node))
        elif isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "_REQUIRED_FIELDS" for t in node.targets):
            parts.append(ast.unparse(node))
        elif isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "_REQUIRED_FIELDS":
            parts.append(ast.unparse(node))
    assert len(parts) == len(gate_names) + 1
    source = "\n".join(parts)
    for name in _ROUTE_ONLY_NAMES:
        assert name not in source


# ---------------------------------------------------------------- host-only text and stream pass-through (task 5.11)

_SECRET_URL = "https://usersecret42:passsecret42@example.org/pathsecret42/f.csv?token=querysecret42#fragsecret42"
_SECRET_PARTS = ("usersecret42", "passsecret42", "pathsecret42", "querysecret42", "fragsecret42")


def test_uncleared_url_error_names_the_host_only() -> None:
    gated = make_gated_fetch(Spy().fetch, {FILE: "https://example.org/cleared.csv"})
    with pytest.raises(UnclearedUrlError) as info:
        gated(_SECRET_URL)
    text, shown = str(info.value), repr(info.value)
    assert "example.org" in text and "not the URL of a cleared file" in text
    assert not [s for s in _SECRET_PARTS if s in text or s in shown]
    assert "https://" not in text
    assert info.value.safe_message == text


def test_uncleared_url_error_for_an_unparseable_url_does_not_echo_it() -> None:
    gated = make_gated_fetch(Spy().fetch, {})
    with pytest.raises(UnclearedUrlError) as info:
        gated("https://[pathsecret42/querysecret42")
    assert "<unparseable URL>" in str(info.value) and "secret42" not in str(info.value)


def test_licence_refused_text_contains_no_url() -> None:
    error = _assert_refused(_record(fx.licence_entry_data(status="unconfirmed", source_url="https://example.org/licence")), fx.scope_decision())
    assert "https://" not in str(error) and "https://" not in repr(error)


class _StreamWithAttributes:
    """A fetch result that carries ``final_host``, ``redirect_count`` and ``close`` like a FetchStream."""

    final_host = "cdn.example.org"
    redirect_count = 2

    def __init__(self) -> None:
        self.closed = 0

    def __iter__(self) -> _StreamWithAttributes:
        return self

    def __next__(self) -> bytes:
        raise StopIteration

    def close(self) -> None:
        self.closed += 1


def test_gated_fetch_returns_the_inner_stream_object_itself() -> None:
    inner = _StreamWithAttributes()
    gated = make_gated_fetch(lambda url: inner, {FILE: URL})
    result = gated(URL)
    assert result is inner
    assert (result.final_host, result.redirect_count) == ("cdn.example.org", 2)  # type: ignore[attr-defined]
    result.close()  # type: ignore[attr-defined]
    assert inner.closed == 1


def test_gated_fetch_passes_a_plain_list_through_unchanged() -> None:
    chunks = [b"a", b"b"]
    assert make_gated_fetch(lambda url: chunks, {FILE: URL})(URL) is chunks


def test_the_gate_approves_licence_status_only() -> None:
    doc = " ".join((make_gated_fetch.__doc__ or "").split())
    assert "LICENCE STATUS only" in doc
