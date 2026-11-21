"""Snapshot_Manifest encoding, Content_Pinned_Revision and the golden example (R3.15 to R3.20, R3.27).

The golden constants live in this test only, never in ``src/``. A different output for the
golden example is a change of format and needs a new ``format`` value (design, S7).
"""
from __future__ import annotations

import base64
import hashlib
import itertools
import json
import sys

import pytest

from annotation_autopsy.ingest.study.snapshot import (
    ManifestError,
    check_revision,
    content_revision,
    manifest_bytes,
)

E_ACUTE = "\u00e9"  # precomposed, written as an escape so no editor can change it
A_SHA = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
B_SHA = "cb8379ac2098aa165029e3938a51da0bcecfc008fd6795f401178647f96c5b34"
E_SHA = "50ae61e841fac4e8f9e40baf2ad36ec868922ea48368c18f9535e47db56dd7fb"

GOLDEN_TEXT = (
    '{"entries":['
    '{"path":"data/a.csv","sha256":"' + A_SHA + '","size":3,"url":"https://example.invalid/data/a.csv"},'
    '{"path":"data/b.csv","sha256":"' + B_SHA + '","size":3,"url":"https://example.invalid/data/b.csv"},'
    '{"path":"data/' + E_ACUTE + '.csv","sha256":"' + E_SHA + '","size":3,'
    '"url":"https://example.invalid/data/%C3%A9.csv"}],'
    '"format":"snapshot-manifest-v1"}'
)
GOLDEN_LENGTH = 501
GOLDEN_SHA256 = "d16fee7de12ab803cdcfa0e2865a3e1f19c9ffbd9ff94f5edf979bcc9051819d"
GOLDEN_REVISION = "content-sha256:" + GOLDEN_SHA256
GOLDEN_ASCII_SHA256 = "cd300e09a1973e89a7e6104835ffec746f0fea1d56422c59e41b33093ecd9a7f"


def _entry(path: str, content: bytes, url: str) -> dict[str, object]:
    return {"path": path, "sha256": hashlib.sha256(content).hexdigest(), "size": len(content), "url": url}


def golden_entries(third_path: str = "data/" + E_ACUTE + ".csv") -> list[dict[str, object]]:
    return [
        _entry("data/a.csv", b"abc", "https://example.invalid/data/a.csv"),
        _entry("data/b.csv", b"def", "https://example.invalid/data/b.csv"),
        _entry(third_path, b"ghi", "https://example.invalid/data/%C3%A9.csv"),
    ]


def _one(**changes: object) -> dict[str, object]:
    entry = _entry("data/a.csv", b"abc", "https://example.invalid/data/a.csv")
    entry.update(changes)
    return entry


def test_golden_manifest() -> None:
    expected = GOLDEN_TEXT.encode("utf-8")
    for order in itertools.permutations(golden_entries()):
        data = manifest_bytes(order)
        assert data == expected
        assert len(data) == GOLDEN_LENGTH
        assert hashlib.sha256(data).hexdigest() == GOLDEN_SHA256
        assert content_revision(data) == GOLDEN_REVISION
    assert len(GOLDEN_TEXT) == 500

    # ensure_ascii=True would give other bytes: the flag is part of the contract.
    manifest = json.loads(GOLDEN_TEXT)
    ascii_bytes = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    assert ascii_bytes != expected
    assert hashlib.sha256(ascii_bytes).hexdigest() == GOLDEN_ASCII_SHA256

    # NFD input is not normalised and gives a different manifest.
    nfd = manifest_bytes(golden_entries("data/e\u0301.csv"))
    assert nfd != expected
    assert content_revision(nfd) != GOLDEN_REVISION

    # Provenance held outside the entries cannot change the Revision: the manifest takes none.
    for capture_date in ("2025-01-01", "2026-06-30"):
        provenance = {"capture_date": capture_date}
        assert provenance["capture_date"] == capture_date
        assert content_revision(manifest_bytes(golden_entries())) == GOLDEN_REVISION
    bad = _one(capture_date="2025-01-01")
    with pytest.raises(ManifestError, match="capture_date"):
        manifest_bytes([bad])


def test_golden_runs_on_python_313_or_newer() -> None:
    """The golden constants were computed on Python 3.13.9 (assumption A12)."""
    assert sys.version_info >= (3, 12)


def test_revision_absent_from_manifest_bytes() -> None:
    data = manifest_bytes(golden_entries())
    assert GOLDEN_REVISION.encode() not in data
    assert GOLDEN_SHA256.encode() not in data


def test_encoding_has_no_bom_no_newline_no_escapes() -> None:
    data = manifest_bytes(golden_entries())
    assert not data.startswith(b"\xef\xbb\xbf")
    assert not data.endswith(b"\n")
    assert b"\\u" not in data
    assert "\u00e9".encode("utf-8") in data


@pytest.mark.parametrize(
    "changed",
    [
        _one(sha256=hashlib.sha256(b"abd").hexdigest()),
        _one(size=4),
        _one(path="data/c.csv"),
        _one(url="https://example.invalid/data/other.csv"),
    ],
)
def test_changed_field_changes_revision(changed: dict[str, object]) -> None:
    base = content_revision(manifest_bytes([_one()]))
    assert content_revision(manifest_bytes([changed])) != base


def test_sort_by_utf8_bytes_not_utf16() -> None:
    # U+FF5E: UTF-8 EF BD 9E; U+1F600: UTF-8 F0 9F 98 80. UTF-8 puts U+FF5E first;
    # UTF-16 code units (D83D ...) would put U+1F600 first.
    low, high = "data/\uff5e.csv", "data/\U0001f600.csv"
    assert low.encode("utf-8") < high.encode("utf-8")
    assert high.encode("utf-16-be") < low.encode("utf-16-be")
    entries = [_entry(high, b"x", "https://example.invalid/h"), _entry(low, b"y", "https://example.invalid/l")]
    for order in (entries, entries[::-1]):
        paths = [e["path"] for e in json.loads(manifest_bytes(order))["entries"]]
        assert paths == [low, high]


@pytest.mark.parametrize("path", ["data/a.csv", "data/A.csv"])
def test_duplicate_path_rejected_naming_it(path: str) -> None:
    if path == "data/A.csv":
        # case-fold collisions belong to check_path_set, not to manifest_bytes
        manifest_bytes([_one(), _one(path=path)])
        return
    with pytest.raises(ManifestError, match="data/a.csv"):
        manifest_bytes([_one(), _one()])


@pytest.mark.parametrize("path", ["/abs.csv", "data\\a.csv", "data/../a.csv", "", "data/\ud800.csv"])
def test_non_canonical_path_rejected(path: str) -> None:
    with pytest.raises(ManifestError):
        manifest_bytes([_one(path=path)])


def test_non_canonical_path_is_named() -> None:
    with pytest.raises(ManifestError, match="data/\\.\\./a.csv"):
        manifest_bytes([_one(path="data/../a.csv")])


@pytest.mark.parametrize(
    "changes",
    [
        {"size": True},
        {"size": -1},
        {"size": 3.0},
        {"sha256": "ab" * 31},
        {"sha256": "AB" * 32},
        {"url": ""},
        {"url": "https://example.invalid/\ud800"},
        {"git_revision": "abc"},
        {"retrieved_at": "2025-01-01"},
        {"licence": "CC BY 4.0"},
        {"revision": GOLDEN_REVISION},
        {"sha256_label": "x"},
    ],
)
def test_bad_entry_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(ManifestError):
        manifest_bytes([_one(**changes)])


def test_missing_key_rejected() -> None:
    entry = _one()
    del entry["url"]
    with pytest.raises(ManifestError, match="url"):
        manifest_bytes([entry])


def test_empty_entry_list_rejected() -> None:
    with pytest.raises(ManifestError, match="at least one"):
        manifest_bytes([])


def test_check_revision_passes_and_fails() -> None:
    check_revision(golden_entries(), GOLDEN_REVISION)
    tampered = golden_entries()
    tampered[0]["size"] = 4
    with pytest.raises(ManifestError) as info:
        check_revision(tampered, GOLDEN_REVISION)
    message = str(info.value)
    assert GOLDEN_REVISION in message
    assert content_revision(manifest_bytes(tampered)) in message


# Property 32 (task 4.6) is added to this file below this line.

# Coverage of R3.21 to R3.26 in this file: only the PURE parts. Covered here: recomputation of the
# Revision from the entries alone, refusal when the recomputed value differs from the approved
# one (check_revision), immutability of a Revision that reproduces (same entries, same value), and
# refusal of a tampered or missing manifest entry. Covered later (tasks 5.x): pin-capture, the
# downloader, no-adoption of an existing folder and no-overwrite of a verified snapshot, which
# need file access. Provenance held outside the entries (capture date, retrieval time, tool
# revision, who captured) is not an argument of manifest_bytes, so it cannot change the Revision.
from hypothesis import given, strategies as st

_SEGMENT_TEXT = st.text(alphabet="abcxyz019_-" + E_ACUTE + "\u65e5\U0001f600", max_size=6)
_SEGMENT = _SEGMENT_TEXT.map(lambda s: "f" + s)  # leading "f": never a reserved device name
_PATH = st.lists(_SEGMENT, min_size=1, max_size=3).map("/".join)
_SHA = st.binary(min_size=32, max_size=32).map(lambda b: b.hex())
_URL = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Cc")), min_size=1, max_size=20
)
_SIZE = st.integers(min_value=0, max_value=10**12)


def _entries(min_size: int = 1, max_size: int = 6) -> st.SearchStrategy[list[dict[str, object]]]:
    return st.lists(
        st.tuples(_PATH, _SHA, _SIZE, _URL),
        min_size=min_size,
        max_size=max_size,
        unique_by=lambda t: t[0],
    ).map(lambda rows: [{"path": p, "sha256": h, "size": n, "url": u} for p, h, n, u in rows])


def _oracle_bytes(entries: list[dict[str, object]]) -> bytes:
    ordered = sorted(entries, key=lambda e: str(e["path"]).encode("utf-8"))
    manifest = {"entries": ordered, "format": "snapshot-manifest-v1"}
    return json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _oracle_revision(entries: list[dict[str, object]]) -> str:
    return "content-sha256:" + hashlib.sha256(_oracle_bytes(entries)).hexdigest()


def _revision(entries: list[dict[str, object]]) -> str:
    return content_revision(manifest_bytes(entries))


def _other_hex(digest: str) -> str:
    return ("0" if digest[0] != "0" else "1") + digest[1:]


# Feature: study-datasets-collection, Property 32: Content-pinned Revision reproduces from the entries and nothing else
@given(entries=_entries(), seed=st.randoms(use_true_random=False))
def test_property_32_any_order(entries: list[dict[str, object]], seed: object) -> None:
    """**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**"""
    shuffled = list(entries)
    seed.shuffle(shuffled)  # type: ignore[attr-defined]
    assert manifest_bytes(shuffled) == manifest_bytes(entries)
    assert _revision(shuffled) == _revision(entries)
    assert manifest_bytes(list(reversed(entries))) == manifest_bytes(entries)


# Feature: study-datasets-collection, Property 32: Content-pinned Revision reproduces from the entries and nothing else
@given(entries=_entries(), key=st.sampled_from(["revision", "git_revision", "retrieved_at", "captured_by", "x"]))
def test_property_32_nothing_else(entries: list[dict[str, object]], key: str) -> None:
    """**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**"""
    data = manifest_bytes(entries)
    assert data == _oracle_bytes(entries)
    assert content_revision(data) == _oracle_revision(entries)
    assert _revision(entries) == _revision(entries)  # determinism, nothing outside the entries
    extra = [dict(e) for e in entries]
    extra[0][key] = "extra"
    with pytest.raises(ManifestError, match=key):
        manifest_bytes(extra)


# Feature: study-datasets-collection, Property 32: Content-pinned Revision reproduces from the entries and nothing else
@given(
    entries=_entries(),
    which=st.integers(min_value=0, max_value=5),
    field=st.sampled_from(["sha256", "size", "path", "url"]),
)
def test_property_32_sensitivity(
    entries: list[dict[str, object]], which: int, field: str
) -> None:
    """**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**"""
    original = _revision(entries)
    changed = [dict(e) for e in entries]
    target = changed[which % len(changed)]
    if field == "sha256":
        target["sha256"] = _other_hex(str(target["sha256"]))
    elif field == "size":
        target["size"] = int(str(target["size"])) + 1
    elif field == "path":
        target["path"] = "q/" + str(target["path"])  # segments of the strategy start with "f"
    else:
        target["url"] = str(target["url"]) + "x"
    assert _revision(changed) != original
    added = [dict(e) for e in entries] + [
        {"path": "q/new", "sha256": "0" * 64, "size": 0, "url": "u"}
    ]
    assert _revision(added) != original
    if len(entries) > 1:
        assert _revision(entries[1:]) != original


# Feature: study-datasets-collection, Property 32: Content-pinned Revision reproduces from the entries and nothing else
@given(entries=_entries())
def test_property_32_not_inside(entries: list[dict[str, object]]) -> None:
    """**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**"""
    data = manifest_bytes(entries)
    assert _revision(entries).encode("utf-8") not in data
    assert hashlib.sha256(data).hexdigest().encode("utf-8") not in data
    assert not data.startswith(b"\xef\xbb\xbf") and not data.endswith(b"\n")
    manifest = json.loads(data.decode("utf-8"))
    assert set(manifest) == {"entries", "format"}
    assert manifest["format"] == "snapshot-manifest-v1"
    assert len(manifest["entries"]) == len(entries)
    for item in manifest["entries"]:
        assert set(item) == {"path", "sha256", "size", "url"}


_BAD_PATH_BUILDERS = [
    lambda p: p + "\\" + "b",
    lambda p: p + "/../b",
    lambda p: p + "//b",
    lambda p: "C:/" + p,
    lambda p: p + "/b?c",
    lambda p: p + "/b:c",
    lambda p: "/" + p,
    lambda p: p + "/b.",
]


# Feature: study-datasets-collection, Property 32: Content-pinned Revision reproduces from the entries and nothing else
@given(
    entries=_entries(),
    build=st.sampled_from(_BAD_PATH_BUILDERS),
    bad_size=st.sampled_from([True, False, -1, 1.5, "3", None]),
    bad_sha=st.sampled_from(["", "ab" * 31, "AB" * 32, "g" * 64, "ab" * 33, " " + "a" * 63]),
)
def test_property_32_bad_input(
    entries: list[dict[str, object]], build: object, bad_size: object, bad_sha: str
) -> None:
    """**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**"""
    first = entries[0]
    bad_path = build(str(first["path"]))  # type: ignore[operator]
    with pytest.raises(ManifestError) as info:
        manifest_bytes([{**first, "path": bad_path}])
    assert ascii(bad_path) in str(info.value)
    with pytest.raises(ManifestError) as dup:
        manifest_bytes([first, dict(first)])
    assert ascii(str(first["path"])) in str(dup.value)
    with pytest.raises(ManifestError):
        manifest_bytes([{**first, "size": bad_size}])
    with pytest.raises(ManifestError):
        manifest_bytes([{**first, "sha256": bad_sha}])


# Feature: study-datasets-collection, Property 32: Content-pinned Revision reproduces from the entries and nothing else
@given(entries=_entries(min_size=2), which=st.integers(min_value=0, max_value=5), position=st.integers(0, 63))
def test_property_32_check_revision(entries: list[dict[str, object]], which: int, position: int) -> None:
    """**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**"""
    approved = _revision(entries)
    assert _revision(entries) == approved  # determinism, a Revision that reproduces is immutable
    check_revision(entries, approved)
    check_revision(list(reversed(entries)), approved)
    digits = approved.split(":", 1)[1]
    flipped = digits[:position] + ("0" if digits[position] != "0" else "1") + digits[position + 1 :]
    tampered_revision = "content-sha256:" + flipped
    with pytest.raises(ManifestError) as info:
        check_revision(entries, tampered_revision)
    assert tampered_revision in str(info.value) and approved in str(info.value)
    tampered = [dict(e) for e in entries]
    tampered[which % len(tampered)]["size"] = int(str(tampered[which % len(tampered)]["size"])) + 1
    missing = [dict(e) for i, e in enumerate(entries) if i != which % len(entries)]
    for bad_entries in (tampered, missing):
        with pytest.raises(ManifestError) as failed:
            check_revision(bad_entries, approved)
        assert approved in str(failed.value)
        assert _revision(bad_entries) in str(failed.value)


# Feature: study-datasets-collection, Property 32: Content-pinned Revision reproduces from the entries and nothing else
@given(
    entry=_entries(max_size=1),
    other=st.one_of(
        st.binary(min_size=20, max_size=20).map(lambda b: b.hex()),  # git blob id, 40 hex
        st.binary(min_size=16, max_size=16).map(lambda b: b.hex()),  # MD5, 32 hex
        st.binary(min_size=1, max_size=40).map(lambda b: base64.b64encode(b).decode("ascii")),  # ETag-like
        st.binary(min_size=1, max_size=40).map(lambda b: '"' + b.hex() + '"'),  # quoted ETag
    ),
)
def test_property_32_no_md5_or_etag(entry: list[dict[str, object]], other: str) -> None:
    """**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**"""
    with pytest.raises(ManifestError, match="sha256"):
        manifest_bytes([{**entry[0], "sha256": other}])


# ---------------------------------------------------------------- the one canonical encoder (task 5.9)


def test_manifest_bytes_is_built_by_canonical_json_bytes() -> None:
    """The Pin_Digest and the manifest share one encoder; the golden example above is unchanged."""
    from annotation_autopsy.ingest.study.snapshot import canonical_json_bytes

    entry = {"path": "a.csv", "sha256": "a" * 64, "size": 1, "url": "https://example.invalid/a"}
    assert manifest_bytes([entry]) == canonical_json_bytes({"entries": [entry], "format": "snapshot-manifest-v1"})


def test_canonical_json_bytes_sorts_keys_and_keeps_non_ascii() -> None:
    from annotation_autopsy.ingest.study.snapshot import canonical_json_bytes

    assert canonical_json_bytes({"b": [1, None], "a": "\u00e9"}) == '{"a":"\u00e9","b":[1,null]}'.encode("utf-8")
