"""Pin route decisions, checksum parsing, proposed Pin_File building and raw_root (R3.4 to R3.14).

No network and no file access: every input is built in memory.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.docs import PinCapture, ScopeDecision
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import (
    CapturedFile,
    FileListing,
    PinError,
    PinSettings,
    build_proposed_pin_file,
    check_pin_file,
    decide_pin_route,
    parse_checksum_file,
    pin_url_problems,
    raw_root,
)
from tests.fixtures.study_synthetic import pin_file, scope_decision, scope_file_data

SHA_1 = hashlib.sha256(b"one").hexdigest()
SHA_2 = hashlib.sha256(b"two").hexdigest()
GIT_BLOB = "e" * 40
XET = "d" * 64
COMMIT = "c" * 40
CAPTURE = PinCapture(captured_at_utc="synthetic-time", tool_revision="synthetic-rev", captured_by="synthetic-person")


def listing(path: str = "synthetic/file.csv", size: int | None = 3, identifiers=(), unclassified=()) -> FileListing:
    return FileListing(path, "https://example.invalid/" + path, size, tuple(identifiers), tuple(unclassified))


def settings(kind: str = "content_pinned", revision: str | None = None) -> PinSettings:
    note = "synthetic-note" if kind == "content_pinned" else None
    return PinSettings("pin-v1", kind, revision, CAPTURE, note)  # type: ignore[arg-type]


def scope_of(*paths: str) -> ScopeDecision:
    files = [scope_file_data(path=p) for p in paths]
    files.append(scope_file_data(path="synthetic/skip.csv", role="exclude", licence_entries=[], reason="synthetic-reason"))
    return scope_decision(files=files)


# ---------------------------------------------------------------- route table


def test_lfs_sha256_with_size_is_published() -> None:
    decision = decide_pin_route(listing(identifiers=[("lfs_sha256", SHA_1)]))
    assert (decision.route, decision.sha256, decision.label, decision.problems) == (
        "published_sha256", SHA_1, "lfs_sha256", ())


def test_author_sha256_file_with_size_is_published() -> None:
    decision = decide_pin_route(listing(identifiers=[("author_sha256_file", SHA_2)]))
    assert (decision.route, decision.sha256, decision.label) == ("published_sha256", SHA_2, "author_sha256_file")


@pytest.mark.parametrize("kind,value", [("git_blob_id", GIT_BLOB), ("xet_hash", XET)])
def test_git_blob_or_xet_alone_needs_capture(kind: str, value: str) -> None:
    decision = decide_pin_route(listing(identifiers=[(kind, value)]))
    assert (decision.route, decision.sha256, decision.label) == ("needs_pin_capture", None, None)


def test_unclassified_host_values_stay_unclassified() -> None:
    item = listing(unclassified=[("md5", "0" * 32), ("etag", SHA_1)])
    decision = decide_pin_route(item)
    assert decision.route == "needs_pin_capture" and decision.sha256 is None
    assert item.unclassified == (("md5", "0" * 32), ("etag", SHA_1))


def test_four_types_mixed_give_per_file_routes() -> None:
    listings = {
        "a": listing("a", identifiers=[("lfs_sha256", SHA_1), ("git_blob_id", GIT_BLOB)]),
        "b": listing("b", identifiers=[("git_blob_id", GIT_BLOB)]),
        "c": listing("c", identifiers=[("xet_hash", XET)], unclassified=[("etag", "x")]),
        "d": listing("d", identifiers=[("author_sha256_file", SHA_2), ("xet_hash", XET)]),
    }
    routes = {k: decide_pin_route(v).route for k, v in listings.items()}
    assert routes == {"a": "published_sha256", "b": "needs_pin_capture", "c": "needs_pin_capture", "d": "published_sha256"}


def test_published_sha_without_size_needs_capture() -> None:
    assert decide_pin_route(listing(size=None, identifiers=[("lfs_sha256", SHA_1)])).route == "needs_pin_capture"


def test_differing_published_values_give_a_problem_and_capture() -> None:
    decision = decide_pin_route(listing(identifiers=[("lfs_sha256", SHA_1), ("author_sha256_file", SHA_2)]))
    assert decision.route == "needs_pin_capture" and decision.sha256 is None and decision.problems


def test_equal_published_values_are_accepted() -> None:
    decision = decide_pin_route(listing(identifiers=[("lfs_sha256", SHA_1), ("author_sha256_file", SHA_1)]))
    assert decision.route == "published_sha256" and decision.problems == ()


@pytest.mark.parametrize("value", [SHA_1.upper(), SHA_1[:-1], "g" * 64])
def test_malformed_published_value_is_not_accepted(value: str) -> None:
    decision = decide_pin_route(listing(identifiers=[("lfs_sha256", value)]))
    assert decision.route == "needs_pin_capture" and decision.sha256 is None and decision.problems


# ---------------------------------------------------------------- checksum file


def test_parse_checksum_file_good_lines() -> None:
    text = f"{SHA_1}  data/a.csv\n{SHA_2} *b c.csv\r\n\n"
    assert parse_checksum_file(text) == {"data/a.csv": SHA_1, "b c.csv": SHA_2}


def test_parse_checksum_file_keeps_paths_as_given() -> None:
    assert parse_checksum_file(f"{SHA_1}  ./Data/A.CSV") == {"./Data/A.CSV": SHA_1}


def test_parse_checksum_file_empty_text() -> None:
    assert parse_checksum_file("") == {}


@pytest.mark.parametrize(
    "bad,number",
    [
        (f"{SHA_1}  ok.csv\nnot a checksum line", 2),
        (f"{SHA_1[:-1]}  short.csv", 1),
        (f"{SHA_1}  ", 1),
        (f"{SHA_1} nospace-marker", 1),
        (f"{SHA_1}\tfile.csv", 1),
        (f"{SHA_1.upper()}  upper.csv", 1),
        ("   ", 1),
    ],
)
def test_parse_checksum_file_rejects_malformed_line(bad: str, number: int) -> None:
    with pytest.raises(PinError, match=f"line {number}"):
        parse_checksum_file(bad)


def test_parse_checksum_file_rejects_duplicate_path() -> None:
    with pytest.raises(PinError, match="line 2.*line 1"):
        parse_checksum_file(f"{SHA_1}  a.csv\n{SHA_2}  a.csv\n")


# ---------------------------------------------------------------- building a proposed pin


def captured_for(*names: str) -> dict[str, CapturedFile]:
    return {n: CapturedFile(len(n), hashlib.sha256(n.encode()).hexdigest()) for n in names}


def oracle_revision(rows: list[tuple[str, str, int, str]]) -> str:
    entries = [{"path": p, "sha256": h, "size": s, "url": u} for p, h, s, u in sorted(rows, key=lambda r: r[0].encode())]
    text = json.dumps({"entries": entries, "format": "snapshot-manifest-v1"}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "content-sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_content_pinned_revision_equals_independent_oracle() -> None:
    names = ["b/two.csv", "a/one.csv", "a/\u00e9.csv"]
    listings = [listing(n, size=None, unclassified=[("etag", "e")]) for n in names]
    pin = build_proposed_pin_file(scope_of(*names), listings, captured_for(*names), settings())
    rows = [(n, hashlib.sha256(n.encode()).hexdigest(), len(n), "https://example.invalid/" + n) for n in names]
    assert pin.revision == oracle_revision(rows)
    assert pin.status == "proposed" and pin.revision_kind == "content_pinned"
    assert pin.manifest_format == "snapshot-manifest-v1"
    assert {e.revision for e in pin.entries} == {pin.revision}
    assert {e.sha256_label for e in pin.entries} == {"computed_by_download"}
    assert pin.approval.by is None and pin.approval.date is None and pin.approval.approved_revision is None


def test_only_collect_files_are_pinned() -> None:
    scope = scope_of("a.csv")
    listings = [listing("a.csv", size=None), listing("synthetic/skip.csv", size=None), listing("other.csv", size=None)]
    pin = build_proposed_pin_file(scope, listings, captured_for("a.csv", "synthetic/skip.csv"), settings())
    assert [e.path for e in pin.entries] == ["a.csv"]


def test_status_is_proposed_for_every_kind() -> None:
    lfs = listing("a.csv", identifiers=[("lfs_sha256", SHA_1)])
    commit = build_proposed_pin_file(scope_of("a.csv"), [lfs], {}, settings("commit", COMMIT))
    doi = build_proposed_pin_file(scope_of("a.csv"), [lfs], {}, settings("doi", "10.5281/zenodo.1234"))
    assert (commit.status, doi.status) == ("proposed", "proposed")
    assert commit.manifest_format is None and commit.entries[0].sha256_label == "lfs_sha256"
    assert commit.entries[0].sha256 == SHA_1 and commit.entries[0].revision == COMMIT


def test_git_blob_and_xet_never_fill_the_sha256_field() -> None:
    items = [
        listing("a.csv", size=5, identifiers=[("git_blob_id", GIT_BLOB)]),
        listing("b.csv", size=5, identifiers=[("xet_hash", XET)], unclassified=[("md5", "0" * 32)]),
    ]
    pin = build_proposed_pin_file(scope_of("a.csv", "b.csv"), items, captured_for("a.csv", "b.csv"), settings("commit", COMMIT))
    for entry in pin.entries:
        assert entry.sha256 not in {GIT_BLOB, XET, "0" * 32}
        assert entry.sha256_label == "computed_by_download"
    assert [i.type for i in pin.entries[0].identifiers] == ["git_blob_id"]
    assert [(u.kind, u.value) for u in pin.entries[1].unclassified] == [("md5", "0" * 32)]


def test_content_pinned_ignores_a_published_label_and_uses_the_computed_value() -> None:
    names = ["a.csv"]
    cap = {"a.csv": CapturedFile(5, SHA_1)}
    item = listing("a.csv", size=5, identifiers=[("lfs_sha256", SHA_1)])
    pin = build_proposed_pin_file(scope_of(*names), [item], cap, settings())
    assert pin.entries[0].sha256_label == "computed_by_download"
    bad = {"a.csv": CapturedFile(5, SHA_2)}
    with pytest.raises(PinError, match="differs from the published"):
        build_proposed_pin_file(scope_of(*names), [item], bad, settings())


def test_url_is_kept_byte_for_byte() -> None:
    url = "HTTPS://Example.invalid:443/a%C3%A9/f.csv?download=1&x=%2f#part"
    item = FileListing("a.csv", url, None, (), ())
    pin = build_proposed_pin_file(scope_of("a.csv"), [item], captured_for("a.csv"), settings())
    assert pin.entries[0].url == url and pin.entries[0].url_check == "query_confirmed_by_owner"
    assert pin.approval.confirmed_query_urls == []


def test_missing_capture_listing_or_bad_inputs_raise_with_the_path() -> None:
    scope = scope_of("a.csv", "b.csv")
    with pytest.raises(PinError, match="a.csv.*needs a capture"):
        build_proposed_pin_file(scope, [listing("a.csv", size=None), listing("b.csv", size=None)], captured_for("b.csv"), settings())
    with pytest.raises(PinError, match="b.csv.*no listing"):
        build_proposed_pin_file(scope, [listing("a.csv", size=None)], captured_for("a.csv", "b.csv"), settings())
    with pytest.raises(PinError, match="listed 2 times"):
        build_proposed_pin_file(scope, [listing("a.csv"), listing("a.csv")], {}, settings())


def test_token_url_and_bad_revision_are_refused() -> None:
    token = FileListing("a.csv", "https://example.invalid/a.csv?sig=abc", None, (), ())
    with pytest.raises(PinError, match="credential") as info:
        build_proposed_pin_file(scope_of("a.csv"), [token], captured_for("a.csv"), settings())
    assert "abc" not in str(info.value)
    lfs = listing("a.csv", identifiers=[("lfs_sha256", SHA_1)])
    for kind, revision in [("commit", "main"), ("commit", None), ("doi", COMMIT)]:
        with pytest.raises(PinError):
            build_proposed_pin_file(scope_of("a.csv"), [lfs], {}, settings(kind, revision))
    with pytest.raises(PinError, match="computed from the entries"):
        build_proposed_pin_file(scope_of("a.csv"), [listing("a.csv", size=None)], captured_for("a.csv"), settings("content_pinned", "content-sha256:" + SHA_1))


def test_unapproved_download_group_is_refused_by_build() -> None:
    files = [scope_file_data(path="a.csv", group="big-group", approval_required_for_download=True)]
    scope = scope_decision(files=files)
    with pytest.raises(PinError, match="big-group"):
        build_proposed_pin_file(scope, [listing("a.csv", size=None)], captured_for("a.csv"), settings())


def test_bad_path_set_is_refused_before_anything_else() -> None:
    scope = scope_of("a.csv", "A.csv")
    with pytest.raises(PinError, match="case_collision"):
        build_proposed_pin_file(scope, [], {}, settings())


# ---------------------------------------------------------------- raw_root


def test_raw_root_for_commit_and_doi_is_the_dataset_folder(tmp_path: Path) -> None:
    paths = StudyPaths(tmp_path)
    for kind, revision in (("commit", COMMIT), ("doi", "10.5281/zenodo.1")):
        pin = pin_file(revision_kind=kind, revision=revision, manifest_format=None, revision_note=None)
        assert raw_root(paths, "ds1", pin) == tmp_path / "data" / "raw" / "ds1"


def test_raw_root_for_content_pinned_uses_the_revision_hex(tmp_path: Path) -> None:
    pin = pin_file(revision="content-sha256:" + SHA_1)
    assert raw_root(StudyPaths(tmp_path), "ds1", pin) == tmp_path / "data" / "raw" / "ds1" / "snapshots" / SHA_1


@pytest.mark.parametrize("revision", ["main", "content-sha256:" + SHA_1[:-1], "content-sha256:" + SHA_1.upper(), SHA_1])
def test_raw_root_rejects_a_malformed_content_revision(tmp_path: Path, revision: str) -> None:
    pin = pin_file().model_copy(update={"revision": revision})
    with pytest.raises(PinError):
        raw_root(StudyPaths(tmp_path), "ds1", pin)


def test_raw_root_rejects_an_unsafe_dataset_id(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        raw_root(StudyPaths(tmp_path), "../x", pin_file())


# Property 2 (pin route is decided per file) is appended below by task 5.2.

# Feature: study-datasets-collection, Property 2: Pin route is decided per file
# Validates: Requirements 3.4, 3.5, 3.6, 3.12, 3.13, 3.14

HEX = "0123456789abcdef"
HOST = "https://one-host.invalid/"
hex64 = st.text(alphabet=HEX, min_size=64, max_size=64)
hex40 = st.text(alphabet=HEX, min_size=40, max_size=40)
bad_sha = st.one_of(
    st.text(alphabet=HEX, min_size=0, max_size=63),
    st.text(alphabet=HEX, min_size=65, max_size=70),
    hex64.map(lambda s: "A" + s[1:]),
    st.just("g" * 64),
)
file_names = st.lists(st.text(alphabet="abcdefgh", min_size=1, max_size=4), min_size=2, max_size=5, unique=True)
sizes = st.one_of(st.none(), st.integers(min_value=0, max_value=10**6))
host_values = st.lists(
    st.tuples(st.sampled_from(["md5", "etag", "x-checksum"]), st.one_of(hex40, hex64, st.text(max_size=8))),
    max_size=2,
)
sha_identifier = st.tuples(st.sampled_from(["lfs_sha256", "author_sha256_file"]), st.one_of(hex64, bad_sha))
other_identifier = st.one_of(
    st.tuples(st.just("git_blob_id"), st.one_of(hex40, hex64)),
    st.tuples(st.just("xet_hash"), hex64),
)
any_identifiers = st.lists(st.one_of(sha_identifier, other_identifier), max_size=4)


def _well_formed(value: str) -> bool:
    return len(value) == 64 and all(ch in HEX for ch in value)


def oracle_route(item: FileListing) -> str:
    """Independent rule: exactly one distinct well-formed SHA-256 identifier of THIS file and a size."""
    values = {v for k, v in item.identifiers if k in ("lfs_sha256", "author_sha256_file") and _well_formed(v)}
    size_ok = type(item.size) is int and item.size >= 0
    return "published_sha256" if len(values) == 1 and size_ok else "needs_pin_capture"


@st.composite
def shared_host_listings(draw: st.DrawFn, names: list[str] | None = None) -> list[FileListing]:
    chosen = names if names is not None else draw(file_names)
    return [
        FileListing(n, HOST + n, draw(sizes), tuple(draw(any_identifiers)), tuple(draw(host_values)))
        for n in chosen
    ]


@given(first=shared_host_listings(), other=shared_host_listings(), data=st.data())
def test_route_is_decided_by_the_file_alone_on_a_shared_host(first, other, data) -> None:
    expected = {item.path: oracle_route(item) for item in first}
    shuffled = data.draw(st.permutations(first))
    assert {i.path: decide_pin_route(i).route for i in shuffled} == expected
    renamed = [FileListing("z/" + i.path, HOST + "z/" + i.path, i.size, i.identifiers, i.unclassified) for i in other]
    mixed = [*renamed, *shuffled]
    assert {i.path: decide_pin_route(i).route for i in mixed if not i.path.startswith("z/")} == expected
    for item in mixed:
        decision = decide_pin_route(item)
        assert decision.route == oracle_route(item)
        assert (decision.sha256 is not None) == (decision.route == "published_sha256")


@given(
    identifiers=st.lists(other_identifier, max_size=4),
    unclassified=host_values,
    size=sizes,
)
def test_non_sha256_values_never_satisfy_the_sha256(identifiers, unclassified, size) -> None:
    item = FileListing("a.csv", HOST + "a.csv", size, tuple(identifiers), tuple(unclassified))
    decision = decide_pin_route(item)
    assert (decision.route, decision.sha256, decision.label) == ("needs_pin_capture", None, None)
    values = {v for _, v in identifiers} | {v for _, v in unclassified}
    assert decision.sha256 not in values


checksum_paths = st.lists(
    # R3.52: a path never starts with a space (that would make a third space after the hash)
    st.text(alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\r\n"), min_size=1, max_size=8)
    .filter(lambda p: not p.startswith(" ")),
    min_size=1,
    max_size=5,
    unique=True,
)


@given(paths=checksum_paths, digests=st.lists(hex64, min_size=5, max_size=5), marks=st.lists(st.sampled_from([" ", "*"]), min_size=5, max_size=5), tail=st.sampled_from(["", "\n"]))
def test_parse_checksum_file_returns_exactly_the_generated_mapping(paths, digests, marks, tail) -> None:
    expected = dict(zip(paths, digests))
    text = "\n".join(f"{expected[p]} {marks[i]}{p}" for i, p in enumerate(paths)) + tail
    assert parse_checksum_file(text) == expected


@st.composite
def bad_checksum_text(draw: st.DrawFn) -> tuple[str, int]:
    paths = draw(st.lists(st.text(alphabet="abcdef/.", min_size=1, max_size=5), min_size=1, max_size=4, unique=True))
    digest = draw(hex64)
    good = [f"{digest}  {p}" for p in paths]
    kind = draw(st.sampled_from(["short", "upper", "no_path", "tab", "duplicate"]))
    bad = {
        "short": digest[:63] + "  x.csv",
        "upper": "A" + digest[1:] + "  x.csv",
        "no_path": digest + "  ",
        "tab": digest + "\tx.csv",
        "duplicate": f"{digest}  {paths[0]}",
    }[kind]
    return "\n".join([*good, bad]), len(good) + 1


@given(case=bad_checksum_text())
def test_parse_checksum_file_rejects_a_malformed_line_naming_it(case) -> None:
    text, number = case
    with pytest.raises(PinError, match=rf"^checksum file line {number}:"):
        parse_checksum_file(text)


proposed_file = st.fixed_dictionaries(
    {
        "kind": st.sampled_from(["lfs_sha256", "author_sha256_file", "git_blob_id", "xet_hash", "none"]),
        "size": st.integers(min_value=0, max_value=1000),
        "published": hex64,
        "computed": hex64,
        "with_capture": st.booleans(),
    }
)


def _proposed_inputs(names: list[str], specs: list[dict]):
    listings: list[FileListing] = []
    captured: dict[str, CapturedFile] = {}
    expected: dict[str, tuple[str, str]] = {}
    for name, spec in zip(names, specs):
        kind = spec["kind"]
        ids = [] if kind == "none" else [(kind, GIT_BLOB if kind == "git_blob_id" else spec["published"])]
        if kind == "xet_hash":
            ids = [(kind, XET)]
        item = listing(name, size=spec["size"], identifiers=ids)
        listings.append(item)
        if kind in ("lfs_sha256", "author_sha256_file"):
            expected[name] = (spec["published"], kind)
            if spec["with_capture"]:
                captured[name] = CapturedFile(spec["size"], spec["published"])
        else:
            expected[name] = (spec["computed"], "computed_by_download")
            captured[name] = CapturedFile(spec["size"], spec["computed"])
    return listings, captured, expected


@given(names=st.lists(st.text(alphabet="abcdefgh", min_size=1, max_size=4), min_size=1, max_size=4, unique=True), data=st.data())
def test_proposed_pin_is_proposed_labelled_per_file_and_never_trusted(names, data) -> None:
    paths = [f"d/{n}.csv" for n in names]
    specs = [data.draw(proposed_file) for _ in paths]
    listings, captured, expected = _proposed_inputs(paths, specs)
    scope = scope_of(*paths)
    pin = build_proposed_pin_file(scope, listings, captured, settings("commit", COMMIT))
    assert pin.status == "proposed"
    assert (pin.approval.by, pin.approval.date, pin.approval.approved_revision) == (None, None, None)
    assert pin.approval.confirmed_query_urls == []
    assert [e.path for e in pin.entries] == paths
    for entry in pin.entries:
        assert (entry.sha256, entry.sha256_label) == expected[entry.path]
    assert any("status is 'proposed'" in problem for problem in check_pin_file(pin, scope))


@given(published=hex64, computed=hex64, size=st.integers(min_value=0, max_value=1000), kind=st.sampled_from(["commit", "content_pinned"]), source=st.sampled_from(["lfs_sha256", "author_sha256_file"]))
def test_a_published_sha256_that_differs_from_the_capture_is_refused(published, computed, size, kind, source) -> None:
    if published == computed:
        computed = ("0" if published[0] != "0" else "1") + published[1:]
    item = listing("a.csv", size=size, identifiers=[(source, published)])
    revision = COMMIT if kind == "commit" else None
    with pytest.raises(PinError, match=r"a\.csv.*differs from the published"):
        build_proposed_pin_file(scope_of("a.csv"), [item], {"a.csv": CapturedFile(size, computed)}, settings(kind, revision))


# ---------------------------------------------------------------- task 5.9: URL part of the check, proposed pin fields


def _pin_with_url(url: str):
    pin = build_proposed_pin_file(scope_of("a.csv"), [listing("a.csv", size=None)], captured_for("a.csv"), settings())
    entry = pin.entries[0].model_copy(update={"url": url})
    return pin.model_copy(update={"entries": [entry]})


def test_proposed_pin_has_the_new_fields_empty() -> None:
    pin = build_proposed_pin_file(scope_of("a.csv"), [listing("a.csv", size=None)], captured_for("a.csv"), settings())
    assert pin.allowed_redirect_hosts == [] and pin.approval.approved_pin_sha256 is None


def test_pin_url_problems_is_empty_for_https_urls() -> None:
    assert pin_url_problems(_pin_with_url("https://example.invalid/a.csv")) == []


@pytest.mark.parametrize("url", ["http://example.invalid/a.csv", "ftp://example.invalid/a", "https://127.0.0.1/a",
                                 "https://example.invalid:8443/a", "https://user:pw@example.invalid/a", "synthetic-url"])
def test_pin_url_problems_names_the_entry_and_never_the_path_or_credentials(url: str) -> None:
    problems = pin_url_problems(_pin_with_url(url))
    assert len(problems) == 1 and "a.csv" in problems[0]
    assert "pw" not in problems[0]
    assert any("entry 'a.csv'" in p for p in check_pin_file(_pin_with_url(url), scope_of("a.csv")))
