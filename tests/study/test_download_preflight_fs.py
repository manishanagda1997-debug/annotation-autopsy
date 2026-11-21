"""Destination preflight of ``scripts/download_study.py`` with real links (design C3 step 8b, Property 44).

A symbolic link or a Windows junction is placed at a destination of the SECOND file. Where the machine
does not allow the link, the test is skipped with a visible reason. A fake fetch records its calls and the
module-level ``default_fetch`` is a spy; no real network is used. Neither ``urllib.request`` nor
``urllib.error`` is imported here. No test claims preservation under a simulated race (R3.42).
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.download import CAPTURED_DIR
from tests.study.test_download_script import (  # noqa: F401  (default_calls is an autouse fixture)
    BODY_B,
    Env,
    default_calls,
    fetch_for,
    make_env,
    spec_a,
    tree,
)
from tests.study.test_download_preflight import SECRET, secret_spec_b


def _probe_symlink() -> str | None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "t"
        target.mkdir()
        try:
            os.symlink(target, Path(tmp) / "l", target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            return f"symlink not permitted on this machine: {exc}"
    return None


_SYMLINK_SKIP = _probe_symlink()
needs_symlink = pytest.mark.skipif(_SYMLINK_SKIP is not None, reason=_SYMLINK_SKIP or "")
needs_junction = pytest.mark.skipif(sys.platform != "win32", reason="junctions exist on Windows only")


def symlink_to(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, link, target_is_directory=target.is_dir())


def junction_to(link: Path, target: Path) -> None:
    import _winapi  # type: ignore[import-not-found]

    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        _winapi.CreateJunction(str(target), str(link))
    except OSError as exc:
        pytest.skip(f"junction not permitted on this machine: {exc}")


# the destination of the second file, per kind, below the Raw_File root
PLACES = {
    "raw": "data/b.csv",
    "provenance": "data/b.csv.provenance.json",
    "captured": f"{CAPTURED_DIR}/data/b.csv",
    "capture_record": f"{CAPTURED_DIR}/data/b.csv.capture.json",
}


def run_case(tmp_path: Path, make_link: Callable[[Path, Path], None], kind: str, revision_kind: str,
             default_calls: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    env: Env = make_env(tmp_path, [spec_a(), secret_spec_b()], kind=revision_kind)
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_bytes(BODY_B)
    link = env.root / PLACES[kind]
    make_link(link, sentinel if kind != "raw" else outside)
    before = tree(tmp_path)
    fetch = fetch_for(*env.specs)
    assert env.run(fetch) == 3
    err = capsys.readouterr().err
    assert fetch.calls == [] and default_calls == []
    assert tree(tmp_path) == before  # nothing created, written or downloaded (data/raw/ existed already)
    assert sentinel.read_bytes() == BODY_B
    assert "data/b.csv" in err and "link" in err
    assert SECRET not in err and "https://" not in err
    assert not (env.root / "data" / "a.csv").exists()  # the valid first file was not downloaded


@pytest.mark.parametrize("revision_kind", ["commit", "content_pinned"])
@pytest.mark.parametrize("kind", list(PLACES))
@needs_symlink
def test_a_real_symlink_at_a_destination_of_the_second_file(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], kind: str, revision_kind: str
) -> None:
    run_case(tmp_path, symlink_to, kind, revision_kind, default_calls, capsys)


@pytest.mark.parametrize("revision_kind", ["commit", "content_pinned"])
@pytest.mark.parametrize("kind", ["raw", "captured"])
@needs_junction
def test_a_real_junction_at_a_directory_destination(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str], kind: str, revision_kind: str
) -> None:
    # a junction can only point to a directory: it takes the place of the file destination
    run_case(tmp_path, lambda link, target: junction_to(link, target if target.is_dir() else target.parent),
             kind, revision_kind, default_calls, capsys)
