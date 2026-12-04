"""Icon file checks for the live recorder extension (Requirements 3.15, 17.1, 17.2)."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ICON_DIR = ROOT / "extension" / "live-recorder" / "icons"
SIZES = (16, 32, 48, 128)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    out: list[tuple[bytes, bytes]] = []
    pos = len(PNG_SIGNATURE)
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF
        out.append((kind, body))
        pos += 12 + length
    return out


@pytest.mark.parametrize("size", SIZES)
def test_icon_is_valid_square_png(size: int) -> None:
    path = ICON_DIR / f"icon-{size}.png"
    assert path.is_file()
    data = path.read_bytes()
    assert data.startswith(PNG_SIGNATURE)
    chunks = _chunks(data)
    assert chunks[0][0] == b"IHDR"
    assert chunks[-1][0] == b"IEND"
    width, height = struct.unpack(">II", chunks[0][1][:8])
    assert (width, height) == (size, size)


def test_only_the_four_icons_are_present() -> None:
    names = sorted(p.name for p in ICON_DIR.iterdir())
    assert names == sorted(f"icon-{s}.png" for s in SIZES)


def test_no_icon_generator_dependency_in_requirements() -> None:
    for name in ("requirements.txt", "requirements-lock.txt"):
        text = (ROOT / name).read_text(encoding="utf-8").lower()
        for banned in ("cairosvg", "pillow", "cairocffi", "node"):
            assert banned not in text, f"{banned} named in {name}"
