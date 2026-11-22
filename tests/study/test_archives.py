"""Archive reader tests (Requirements 23.12, 23.16, 23.17, 23.19, 23.20 to 23.27)."""

from __future__ import annotations

import gzip
import io
import tarfile
import tempfile
from collections.abc import Mapping
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.archives import (
    ArchiveFormatError,
    ArchiveReadError,
    open_archive,
    read_permitted,
)

IMAGE_EXTENSIONS = (
    "png", "jpg", "jpeg", "webp", "gif", "bmp", "tiff", "heic", "svg",
    "tif", "ico", "avif", "jfif", "heif",
)
OTHER_EXTENSIONS = ("txt", "csv", "bin", "md", "xml")
IMAGE_MARKER = b"IMAGEBYTES"
PERMITTED_NAMES = ("trajectory.json", "ui_elements.json")


def build_archive(
    tmp_path: Path, members: Mapping[str, bytes], kind: str, name: str | None = None
) -> Path:
    """Write a ``.tar`` or ``.tar.gz`` fixture holding ``members`` into ``tmp_path``."""
    target = tmp_path / (name or f"fixture.{kind}")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:") as archive:
        for member_name, data in members.items():
            info = tarfile.TarInfo(member_name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    raw = buffer.getvalue()
    target.write_bytes(gzip.compress(raw) if kind == "tar.gz" else raw)
    return target


class CountingFile:
    """File wrapper that counts the bytes returned by ``read``."""

    def __init__(self, path: Path) -> None:
        self._file = path.open("rb")
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        data = self._file.read(size)
        self.bytes_read += len(data)
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._file.seek(offset, whence)

    def tell(self) -> int:
        return self._file.tell()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> CountingFile:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@pytest.fixture
def opened_members(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Names passed to ``TarFile.extractfile`` (the only way the reader opens a member)."""
    names: list[str] = []
    original = tarfile.TarFile.extractfile

    def spy(self: tarfile.TarFile, member: object) -> object:
        names.append(member.name if isinstance(member, tarfile.TarInfo) else str(member))
        return original(self, member)  # type: ignore[arg-type]

    monkeypatch.setattr(tarfile.TarFile, "extractfile", spy)
    for forbidden in ("extract", "extractall"):
        def fail(*_a: object, _n: str = forbidden, **_k: object) -> None:
            raise AssertionError(f"{_n} must never be called")
        monkeypatch.setattr(tarfile.TarFile, forbidden, fail)
    return names


def fixture_members() -> dict[str, bytes]:
    members: dict[str, bytes] = {
        "t1/trajectory.json": b'{"goal": "one"}',
        "t1/ui_elements.json": b'{"ui": 1}',
        "t2/trajectory.json": b'{"goal": "two"}',
        "t2/ui_elements.json": b'{"ui": 2}',
        "t1/trajectory.json.bak": b"not permitted",
        "other/trajectory.json": b"wrong folder",
    }
    for index, ext in enumerate(IMAGE_EXTENSIONS):
        members[f"t1/screen{index}.{ext}"] = IMAGE_MARKER + b"x" * 5000
        members[f"t2/screen{index}.{ext.upper()}"] = IMAGE_MARKER + b"y" * 5000
    for index, ext in enumerate(OTHER_EXTENSIONS):
        members[f"t1/file{index}.{ext}"] = b"other" * 100
    return members


@pytest.mark.parametrize("kind", ["tar", "tar.gz"])
def test_reads_exactly_permitted_members(
    tmp_path: Path, kind: str, opened_members: list[str]
) -> None:
    members = fixture_members()
    path = build_archive(tmp_path, members, kind)
    permitted = {
        "t1/trajectory.json": "t1",
        "t1/ui_elements.json": "t1",
        "t2/trajectory.json": "t2",
        "t2/ui_elements.json": "t2",
    }
    handle = open_archive(path, kind)  # type: ignore[arg-type]
    result = dict(read_permitted(handle, permitted, 1000))
    assert result == {name: members[name] for name in permitted}
    assert sorted(opened_members) == sorted(permitted)
    present = {name.rsplit(".", 1)[-1].lower() for name in members}
    assert {e for e in IMAGE_EXTENSIONS} <= present
    assert not any(IMAGE_MARKER in data for data in result.values())


@pytest.mark.parametrize("kind", ["tar", "tar.gz"])
def test_no_image_member_is_opened(
    tmp_path: Path, kind: str, opened_members: list[str]
) -> None:
    members = fixture_members()
    path = build_archive(tmp_path, members, kind)
    permitted = {name: "t1" for name in members if name.startswith("t1/") and name.endswith(".json")}
    list(read_permitted(open_archive(path, kind), permitted, 1000))  # type: ignore[arg-type]
    extensions = {name.rsplit(".", 1)[-1].lower() for name in opened_members}
    assert extensions == {"json"}


def test_plain_tar_does_not_read_other_member_data(tmp_path: Path) -> None:
    members = fixture_members()
    path = build_archive(tmp_path, members, "tar")
    counters: list[CountingFile] = []

    def opener() -> CountingFile:
        counters.append(CountingFile(path))
        return counters[-1]

    handle = open_archive(path, "tar", opener=opener)  # type: ignore[arg-type]
    counters.clear()
    permitted = {"t1/trajectory.json": "t1"}
    result = dict(read_permitted(handle, permitted, 1000))
    assert result == {"t1/trajectory.json": members["t1/trajectory.json"]}
    other_bytes = sum(len(d) for n, d in members.items() if n not in permitted)
    assert other_bytes > 100_000
    assert len(counters) == 1
    # Headers (512 bytes each) plus the one permitted member; never the other data.
    assert counters[0].bytes_read <= 512 * (len(members) + 4) + 1024


@pytest.mark.parametrize(
    ("kind", "actual"), [("tar", "tar.gz"), ("tar.gz", "tar")]
)
def test_wrong_format_raises_with_archive_name(tmp_path: Path, kind: str, actual: str) -> None:
    path = build_archive(tmp_path, {"a/trajectory.json": b"{}"}, actual, name="named_archive.bin")
    with pytest.raises(ArchiveFormatError, match="named_archive.bin"):
        open_archive(path, kind)  # type: ignore[arg-type]


def test_non_tar_content_raises(tmp_path: Path) -> None:
    path = tmp_path / "junk.tar"
    path.write_bytes(b"this is not a tar archive" * 100)
    with pytest.raises(ArchiveFormatError, match="junk.tar"):
        open_archive(path, "tar")
    gz = tmp_path / "junk.tar.gz"
    gz.write_bytes(gzip.compress(b"not a tar archive" * 100))
    with pytest.raises(ArchiveFormatError, match="junk.tar.gz"):
        open_archive(gz, "tar.gz")


def test_unreadable_member_cases_raise(tmp_path: Path) -> None:
    path = build_archive(tmp_path, {"a/trajectory.json": b"x" * 50}, "tar")
    with pytest.raises(ArchiveReadError, match="larger than 10"):
        list(read_permitted(open_archive(path, "tar"), {"a/trajectory.json": "a"}, 10))


def test_missing_permitted_member_yields_nothing(tmp_path: Path) -> None:
    path = build_archive(tmp_path, {"a/trajectory.json": b"{}"}, "tar.gz")
    handle = open_archive(path, "tar.gz")
    assert list(read_permitted(handle, {"b/trajectory.json": "b"}, 100)) == []


# --- Property 29 -----------------------------------------------------------------------------


@st.composite
def archive_cases(draw: st.DrawFn) -> tuple[dict[str, bytes], dict[str, str]]:
    folders = draw(st.lists(st.sampled_from(["t1", "t2", "t3", "deep/t4"]), min_size=1, unique=True))
    filenames = list(PERMITTED_NAMES) + [
        f"shot.{ext}" for ext in IMAGE_EXTENSIONS
    ] + [f"note.{ext}" for ext in OTHER_EXTENSIONS] + ["trajectory.json.png", "ui_elements.json.bak"]
    members: dict[str, bytes] = {}
    for folder in folders:
        for filename in draw(st.lists(st.sampled_from(filenames), unique=True, max_size=len(filenames))):
            ext = filename.rsplit(".", 1)[-1]
            if ext in IMAGE_EXTENSIONS:
                data = IMAGE_MARKER + draw(st.binary(max_size=40))
            else:
                data = b"data:" + draw(st.binary(max_size=40))
            members[f"{folder}/{filename}"] = data
    existing_permit = [n for n in members if n.rsplit("/", 1)[-1] in PERMITTED_NAMES]
    chosen = draw(st.lists(st.sampled_from(existing_permit), unique=True)) if existing_permit else []
    permitted = {name: name.rsplit("/", 1)[0] for name in chosen}
    return members, permitted


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(case=archive_cases(), kind=st.sampled_from(["tar", "tar.gz"]))
def test_property_29_archive_reading_uses_permit_list(
    case: tuple[dict[str, bytes], dict[str, str]], kind: str, opened_members: list[str]
) -> None:
    """**Validates: Requirements 23.12, 23.16, 23.17, 23.19, 23.22, 23.25, 23.26, 23.27**"""
    members, permitted = case
    opened_members.clear()
    with tempfile.TemporaryDirectory() as folder:
        path = build_archive(Path(folder), members, kind)
        handle = open_archive(path, kind)  # type: ignore[arg-type]
        result = dict(read_permitted(handle, permitted, 10_000))
    assert result == {name: members[name] for name in permitted}
    assert sorted(opened_members) == sorted(permitted)
    for name, data in result.items():
        assert IMAGE_MARKER not in data
        assert name.rsplit(".", 1)[-1] not in IMAGE_EXTENSIONS
