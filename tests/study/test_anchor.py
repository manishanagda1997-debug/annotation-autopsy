"""Anchor tests (R3.40, R3.41): injected inspector and spy make_dir, cross-OS, no real links."""
from __future__ import annotations

import ast
import inspect as pyinspect
import re
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study import snapshot
from annotation_autopsy.ingest.study.snapshot import (
    Inspection,
    UnsafeDestinationError,
    ensure_anchor,
)

FOLDER = Inspection(exists=True, is_dir=True)
LINK = Inspection(exists=True, is_link=True, is_dir=True)
REPARSE = Inspection(exists=True, is_reparse_point=True, is_dir=True)


class FakeInspector:
    """Maps path -> Inspection or exception; every other path is missing."""

    def __init__(self, table: dict[Path, Inspection | Exception]) -> None:
        self.table = table

    def __call__(self, path: Path) -> Inspection:
        entry = self.table.get(path)
        if entry is None:
            raise FileNotFoundError(str(path))
        if isinstance(entry, Exception):
            raise entry
        return entry


class SpyMakeDir:
    """Records calls; optionally registers the new folder in the fake inspector."""

    def __init__(
        self,
        fake: FakeInspector | None = None,
        result: Inspection = FOLDER,
        error: Exception | None = None,
    ) -> None:
        self.calls: list[Path] = []
        self.fake = fake
        self.result = result
        self.error = error

    def __call__(self, path: Path) -> None:
        self.calls.append(path)
        if self.error is not None:
            raise self.error
        if self.fake is not None:
            self.fake.table[path] = self.result


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return Path(snapshot._realpath(tmp_path))


def _data(root: Path) -> Path:
    return root / "data"


def _raw(root: Path) -> Path:
    return root / "data" / "raw"


def _refused(root: Path, fake: FakeInspector, spy: SpyMakeDir, ok: bool = True) -> UnsafeDestinationError:
    with pytest.raises(UnsafeDestinationError) as caught:
        ensure_anchor(root, ok, fake, spy)
    return caught.value


def test_existing_folders_pass_and_return_resolved_anchor(root: Path) -> None:
    spy = SpyMakeDir()
    fake = FakeInspector({_data(root): FOLDER, _raw(root): FOLDER})
    assert ensure_anchor(root, False, fake, spy) == _raw(root)
    assert spy.calls == []


def test_missing_raw_is_created_after_whole_list_ok_and_inspected_again(root: Path) -> None:
    fake = FakeInspector({_data(root): FOLDER})
    spy = SpyMakeDir(fake)
    assert ensure_anchor(root, True, fake, spy) == _raw(root)
    assert spy.calls == [_raw(root)]


def test_missing_raw_without_whole_list_ok_creates_nothing(root: Path) -> None:
    fake = FakeInspector({_data(root): FOLDER})
    spy = SpyMakeDir(fake)
    error = _refused(root, fake, spy, ok=False)
    assert error.reason == "whole_list_not_ok"
    assert spy.calls == []
    assert _raw(root) not in fake.table


@pytest.mark.parametrize("ok", [True, False])
def test_missing_data_stops_and_is_never_created(root: Path, ok: bool) -> None:
    fake = FakeInspector({})
    spy = SpyMakeDir(fake)
    error = _refused(root, fake, spy, ok)
    assert error.reason == "missing_data_dir"
    assert "data" in error.path
    assert spy.calls == []


@pytest.mark.parametrize("link", [LINK, REPARSE])
def test_data_link_is_refused(root: Path, link: Inspection) -> None:
    spy = SpyMakeDir()
    error = _refused(root, FakeInspector({_data(root): link, _raw(root): FOLDER}), spy)
    assert error.reason == "link"
    assert "data" in error.path
    assert spy.calls == []


@pytest.mark.parametrize("link", [LINK, REPARSE])
def test_raw_link_is_refused(root: Path, link: Inspection) -> None:
    spy = SpyMakeDir()
    error = _refused(root, FakeInspector({_data(root): FOLDER, _raw(root): link}), spy)
    assert error.reason == "link"
    assert "raw" in error.path
    assert spy.calls == []


def test_raw_that_is_a_file_is_refused(root: Path) -> None:
    fake = FakeInspector({_data(root): FOLDER, _raw(root): Inspection(exists=True)})
    assert _refused(root, fake, SpyMakeDir()).reason == "not_directory"


@pytest.mark.parametrize("which", ["data", "raw"])
@pytest.mark.parametrize("exc", [PermissionError("denied"), OSError("broken")])
def test_uninspectable_anchor_fails_closed(root: Path, which: str, exc: OSError) -> None:
    table: dict[Path, Inspection | Exception] = {_data(root): FOLDER, _raw(root): FOLDER}
    table[_data(root) if which == "data" else _raw(root)] = exc
    spy = SpyMakeDir()
    assert _refused(root, FakeInspector(table), spy).reason == "cannot_inspect"
    assert spy.calls == []


def test_raw_resolving_outside_the_repository_is_refused(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = root.parent / "elsewhere"
    real = snapshot._realpath

    def fake_realpath(path: Path) -> Path:
        return outside if Path(path) == _raw(root) else real(path)

    monkeypatch.setattr(snapshot, "_realpath", fake_realpath)
    fake = FakeInspector({_data(root): FOLDER, _raw(root): FOLDER})
    assert _refused(root, fake, SpyMakeDir()).reason == "outside_anchor"


def test_resolve_error_fails_closed(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(path: Path) -> Path:
        raise OSError("cannot resolve")

    monkeypatch.setattr(snapshot, "_realpath", boom)
    spy = SpyMakeDir()
    error = _refused(root, FakeInspector({_data(root): FOLDER, _raw(root): FOLDER}), spy)
    assert error.reason == "cannot_resolve"
    assert spy.calls == []


def test_recheck_after_creation_stops_on_a_link(root: Path) -> None:
    fake = FakeInspector({_data(root): FOLDER})
    spy = SpyMakeDir(fake, result=LINK)
    assert _refused(root, fake, spy).reason == "link"
    assert len(spy.calls) == 1


def test_file_exists_error_from_make_dir_is_an_error(root: Path) -> None:
    fake = FakeInspector({_data(root): FOLDER})
    spy = SpyMakeDir(fake, error=FileExistsError("race"))
    assert _refused(root, fake, spy).reason == "created_concurrently"


def test_other_make_dir_error_is_an_error(root: Path) -> None:
    fake = FakeInspector({_data(root): FOLDER})
    spy = SpyMakeDir(fake, error=PermissionError("no"))
    assert _refused(root, fake, spy).reason == "cannot_create"


def test_creation_is_not_recursive() -> None:
    source = pyinspect.getsource(snapshot)
    assert "makedirs" not in source
    assert "parents=True" not in pyinspect.getsource(ensure_anchor)


_STUDY_DIR = Path(snapshot.__file__).parent
_SCRIPTS = sorted((_STUDY_DIR.parents[3] / "scripts").glob("*study*.py"))


def _scan_files() -> list[Path]:
    return sorted(_STUDY_DIR.glob("*.py")) + _SCRIPTS


def test_no_raw_dir_option_or_environment_variable_in_study_code() -> None:
    option = re.compile(r"""['"]--(raw|raw-dir|raw_dir|data-dir|data_dir|anchor)\b""")
    env = re.compile(r"""(environ|getenv)[^\n]*(RAW|DATA)""", re.IGNORECASE)
    for path in _scan_files():
        text = path.read_text(encoding="utf-8")
        ast.parse(text)
        assert not option.search(text), path
        assert not env.search(text), path


def test_scan_does_not_flag_a_root_option() -> None:
    option = re.compile(r"""['"]--(raw|raw-dir|raw_dir|data-dir|data_dir|anchor)\b""")
    assert not option.search("parser.add_argument('--root')")
    assert option.search("parser.add_argument('--raw-dir')")