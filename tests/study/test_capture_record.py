"""Capture_Record and the Provenance_Record fields ``final_host`` and ``redirect_count`` (R4.8, R4.20).

No network library is imported. The stream values come from iterator doubles with attributes.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings, strategies as st

from annotation_autopsy.ingest.study import download, pinning, snapshot
from annotation_autopsy.ingest.study.download import (
    CAPTURE_SUFFIX,
    CaptureRecord,
    DownloadError,
    adopt_captured,
    capture_one,
    capture_record_path,
    download_one,
    read_capture_record,
    rollback_captures,
)
from annotation_autopsy.ingest.study.snapshot import UnsafeDestinationError
from tests.support.stream_doubles import BODY, Fetcher, Stream, all_paths, fixed_clock, make_layout, pin_entry

NOW = fixed_clock(datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
URL = "https://example.org/data/a.csv"
SHA = hashlib.sha256(BODY).hexdigest()
PATH = "data/a.csv"


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    return make_layout(tmp_path)


def stream(final_host: object = "cdn.example.org", redirect_count: object = 2) -> Stream:
    return Stream([BODY[:5], BODY[5:]], final_host=final_host, redirect_count=redirect_count)


def capture(layout: tuple[Path, Path], fetch: Any = None, path: str = PATH) -> download.CaptureResult:
    anchor, root = layout
    return capture_one(path, URL, anchor, root, fetch if fetch is not None else Fetcher(stream()))


def provenance(layout: tuple[Path, Path], path: str = PATH) -> dict[str, Any]:
    return json.loads((layout[1] / (path + ".provenance.json")).read_text(encoding="utf-8"))


def adopt(layout: tuple[Path, Path], captured: Path) -> download.Provenance:
    anchor, root = layout
    record = adopt_captured(pin_entry(url=URL), anchor, root, captured, NOW)
    assert record is not None
    return record


# ---------------------------------------------------------------- write and read


def test_capture_writes_the_record_beside_the_file(layout: tuple[Path, Path]) -> None:
    result = capture(layout)
    record_file = capture_record_path(result.destination)
    assert record_file == result.destination.with_name("a.csv.capture.json")
    assert record_file.name.endswith(CAPTURE_SUFFIX)
    raw = record_file.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and raw.endswith(b"\n")
    assert json.loads(raw) == {"final_host": "cdn.example.org", "redirect_count": 2, "size": len(BODY), "sha256": SHA}
    assert list(json.loads(raw)) == sorted(json.loads(raw))  # sorted keys
    assert (result.final_host, result.redirect_count) == ("cdn.example.org", 2)
    assert read_capture_record(result.destination) == CaptureRecord("cdn.example.org", 2, len(BODY), SHA)


def test_record_holds_no_url_or_query(layout: tuple[Path, Path]) -> None:
    result = capture_one(PATH, "https://u:p@example.org/x?sig=querysecret42", *layout, Fetcher(stream()))
    text = capture_record_path(result.destination).read_text(encoding="utf-8")
    assert "querysecret42" not in text and "https://" not in text and "sig" not in text


def test_a_stream_without_attributes_gives_null_values(layout: tuple[Path, Path]) -> None:
    result = capture(layout, Fetcher([BODY]))
    assert json.loads(capture_record_path(result.destination).read_text(encoding="utf-8")) == {
        "final_host": None, "redirect_count": None, "size": len(BODY), "sha256": SHA}


@pytest.mark.parametrize(
    "final_host, redirect_count",
    [("https://x.org/p?sig=querysecret42", True), ("a b", -1), (["x"], "2"), (b"host", 1.5)],
)
def test_implausible_stream_values_are_not_recorded(
    layout: tuple[Path, Path], final_host: object, redirect_count: object
) -> None:
    result = capture(layout, Fetcher(stream(final_host, redirect_count)))
    assert (result.final_host, result.redirect_count) == (None, None)
    assert read_capture_record(result.destination) == CaptureRecord(None, None, len(BODY), SHA)


def test_a_missing_record_reads_as_none(tmp_path: Path) -> None:
    assert read_capture_record(tmp_path / "absent.csv") is None


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        "{}",
        json.dumps({"final_host": None, "redirect_count": None, "size": 1}),
        json.dumps({"final_host": None, "redirect_count": None, "size": 1, "sha256": "x" * 64}),
        json.dumps({"final_host": None, "redirect_count": None, "size": True, "sha256": SHA}),
        json.dumps({"final_host": None, "redirect_count": None, "size": -1, "sha256": SHA}),
        json.dumps({"final_host": 5, "redirect_count": None, "size": 1, "sha256": SHA}),
        json.dumps({"final_host": None, "redirect_count": "2", "size": 1, "sha256": SHA}),
        json.dumps({"final_host": None, "redirect_count": None, "size": 1, "sha256": SHA, "extra": 1}),
    ],
)
def test_an_unparseable_or_malformed_record_reads_as_none(tmp_path: Path, content: str) -> None:
    captured = tmp_path / "a.csv"
    capture_record_path(captured).write_text(content, encoding="utf-8")
    assert read_capture_record(captured) is None


def test_a_record_that_is_a_folder_reads_as_none(tmp_path: Path) -> None:
    captured = tmp_path / "a.csv"
    capture_record_path(captured).mkdir()
    assert read_capture_record(captured) is None


# ---------------------------------------------------------------- safe destination, rollback


def test_the_record_path_goes_through_safe_destination_before_anything_is_fetched(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    real = download.safe_destination

    def refuse_record(anchor: Path, root: Path, relative: str, inspect: Any = None) -> Path:
        if relative.endswith(CAPTURE_SUFFIX):
            raise UnsafeDestinationError(root / relative, "link")
        return real(anchor, root, relative) if inspect is None else real(anchor, root, relative, inspect)

    monkeypatch.setattr(download, "safe_destination", refuse_record)
    fetch = Fetcher(stream())
    with pytest.raises(UnsafeDestinationError):
        capture(layout, fetch)
    assert fetch.calls == [] and all_paths(layout[0]) == set()


def test_a_record_that_cannot_be_written_rolls_the_capture_back(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(path: Path, data: bytes) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(download, "write_bytes_atomic", boom)
    with pytest.raises(OSError, match="disk full"):
        capture(layout)
    assert all_paths(layout[0]) == set()


def test_rollback_removes_files_records_and_created_folders(layout: tuple[Path, Path]) -> None:
    results = [capture(layout, path="d/a.csv"), capture(layout, Fetcher(stream()), path="d/e/b.csv")]
    assert all(capture_record_path(r.destination).exists() for r in results)
    rollback_captures(results)
    assert all_paths(layout[0]) == set()


def test_a_capture_failure_leaves_no_record(layout: tuple[Path, Path]) -> None:
    with pytest.raises(download.CaptureMismatchError):
        capture_one(PATH, URL, *layout, Fetcher(stream()), expected_size=1)
    assert all_paths(layout[0]) == set()


# ---------------------------------------------------------------- capture to adoption (Property 40)


def test_adoption_keeps_the_values_of_a_matching_record_and_deletes_the_record(layout: tuple[Path, Path]) -> None:
    result = capture(layout)
    record = adopt(layout, result.destination)
    assert (record.final_host, record.redirect_count) == ("cdn.example.org", 2)
    stored = provenance(layout)
    assert stored["final_host"] == "cdn.example.org" and stored["redirect_count"] == 2
    assert not capture_record_path(result.destination).exists() and not result.destination.exists()
    assert (layout[1] / PATH).read_bytes() == BODY


@pytest.mark.parametrize("field", ["size", "sha256"])
def test_a_record_with_a_different_size_or_sha_gives_null_for_both(layout: tuple[Path, Path], field: str) -> None:
    result = capture(layout)
    path = capture_record_path(result.destination)
    data = json.loads(path.read_text(encoding="utf-8"))
    data[field] = data[field] + 1 if field == "size" else "0" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    record = adopt(layout, result.destination)
    assert (record.final_host, record.redirect_count) == (None, None)
    stored = provenance(layout)
    assert stored["final_host"] is None and stored["redirect_count"] is None
    assert not path.exists()


def test_a_missing_record_gives_null_for_both(layout: tuple[Path, Path]) -> None:
    result = capture(layout)
    capture_record_path(result.destination).unlink()
    record = adopt(layout, result.destination)
    assert (record.final_host, record.redirect_count) == (None, None)
    assert provenance(layout)["final_host"] is None


def test_an_unparseable_record_gives_null_for_both_and_is_not_an_error(layout: tuple[Path, Path]) -> None:
    result = capture(layout)
    capture_record_path(result.destination).write_text("garbage", encoding="utf-8")
    record = adopt(layout, result.destination)
    assert (record.final_host, record.redirect_count) == (None, None)


def test_a_refused_adoption_leaves_the_record_where_it_is(layout: tuple[Path, Path]) -> None:
    result = capture(layout)
    result.destination.write_bytes(b"changed")
    with pytest.raises(DownloadError, match="captured file"):
        adopt_captured(pin_entry(url=URL), *layout, result.destination, NOW)
    assert capture_record_path(result.destination).exists()


# Feature: study-datasets-collection, Property 40: Capture metadata is kept only when it matches
# Validates: Requirements 4.8, 4.20
@settings(max_examples=40, deadline=None)
@given(
    host=st.one_of(st.none(), st.from_regex(r"[a-z][a-z0-9-]{0,10}\.example\.org", fullmatch=True)),
    count=st.one_of(st.none(), st.integers(min_value=0, max_value=5)),
    size_delta=st.sampled_from([0, 1]),
    sha_changed=st.booleans(),
)
def test_property40_values_survive_adoption_only_when_size_and_sha_match(
    host: str | None, count: int | None, size_delta: int, sha_changed: bool
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        layout = make_layout(Path(folder))
        result = capture(layout, Fetcher(stream(host, count)))
        path = capture_record_path(result.destination)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["size"] += size_delta
        data["sha256"] = "0" * 64 if sha_changed else data["sha256"]
        path.write_text(json.dumps(data), encoding="utf-8")
        record = adopt(layout, result.destination)
        matches = size_delta == 0 and not sha_changed
        assert (record.final_host, record.redirect_count) == ((host, count) if matches else (None, None))
        assert not path.exists()


# ---------------------------------------------------------------- download_one and old records


def test_download_one_records_the_stream_values(layout: tuple[Path, Path]) -> None:
    record = download_one(pin_entry(url=URL), *layout, Fetcher(stream("files.example.org", 1)), NOW)
    assert (record.final_host, record.redirect_count) == ("files.example.org", 1)
    stored = provenance(layout)
    assert stored["final_host"] == "files.example.org" and stored["redirect_count"] == 1


def test_download_one_records_null_for_a_plain_fetch_result(layout: tuple[Path, Path]) -> None:
    record = download_one(pin_entry(url=URL), *layout, Fetcher([BODY]), NOW)
    assert (record.final_host, record.redirect_count) == (None, None)


def test_a_provenance_record_written_before_the_amendment_still_loads_and_stays_byte_identical(
    layout: tuple[Path, Path]
) -> None:
    anchor, root = layout
    entry = pin_entry(url=URL)
    download_one(entry, anchor, root, Fetcher([BODY]), NOW)
    record_file = root / (PATH + ".provenance.json")
    old = json.loads(record_file.read_text(encoding="utf-8"))
    del old["final_host"], old["redirect_count"]
    old_bytes = (json.dumps(old, indent=2) + "\n").encode("utf-8")
    record_file.write_bytes(old_bytes)
    fetch = Fetcher([BODY])
    record = download_one(entry, anchor, root, fetch, NOW)
    assert fetch.calls == [] and (record.final_host, record.redirect_count) == (None, None)
    assert record_file.read_bytes() == old_bytes


def test_a_record_with_other_final_host_or_count_still_matches_the_pin(layout: tuple[Path, Path]) -> None:
    entry = pin_entry(url=URL)
    record = download_one(entry, *layout, Fetcher(stream("a.example.org", 3)), NOW)
    other = download.Provenance(**{**record.__dict__, "final_host": "b.example.org", "redirect_count": 0})
    assert download._record_matches(record, entry) and download._record_matches(other, entry)


def test_final_host_and_redirect_count_are_in_no_hash_manifest_or_revision() -> None:
    for module in (snapshot, pinning):
        source = Path(module.__file__).read_text(encoding="utf-8")
        assert "final_host" not in source and "redirect_count" not in source
