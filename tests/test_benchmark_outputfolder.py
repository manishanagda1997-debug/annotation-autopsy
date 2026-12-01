"""Property 6: output folder confinement (task 5.4; Req 3.4, 3.6, 3.7)."""
from __future__ import annotations

import argparse
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.benchmark.tools.layout import FIXED_NAMES, ROUND_NAMES, LayoutName
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder

NAMES = st.one_of(
    st.sampled_from(sorted(FIXED_NAMES)).map(LayoutName.fixed),
    st.builds(LayoutName.for_round, st.sampled_from(sorted(ROUND_NAMES)), st.integers(1, 9999)),
)


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else b"<dir>") for p in sorted(root.rglob("*"))}


@settings(max_examples=60, deadline=None)
@given(name=NAMES, exists=st.booleans(), folder_exists=st.booleans(), create=st.booleans(), overwrite=st.booleans())
def test_writes_stay_in_the_folder_and_respect_the_flags(tmp_path_factory: pytest.TempPathFactory, name: LayoutName, exists: bool,
                                                         folder_exists: bool, create: bool, overwrite: bool) -> None:
    root = tmp_path_factory.mktemp("confine")
    (root / "sibling").mkdir()
    (root / "sibling" / "keep.txt").write_bytes(b"keep\n")
    folder = root / "out"
    if folder_exists:
        folder.mkdir()
        if exists:
            (folder / name).write_bytes(b"old\n")
    outside_before = {k: v for k, v in _tree(root).items() if not k.startswith("out")}
    args = argparse.Namespace(output_folder=folder, create_output_folder=create, overwrite=overwrite)
    try:
        OutputFolder.open(args).write(name, b"new\n")
        written = True
    except BenchmarkError:
        written = False
    after = _tree(root)
    assert {k: v for k, v in after.items() if not k.startswith("out")} == outside_before
    expected = (folder_exists or create) and (not (folder_exists and exists) or overwrite)
    assert written == expected
    if written:
        assert (folder / name).read_bytes() == b"new\n"
        assert set(after) - set(outside_before) <= {"out", f"out/{name}"}
    elif folder_exists and exists:
        assert (folder / name).read_bytes() == b"old\n"
    elif not folder_exists:
        assert not folder.exists()


def test_a_folder_at_the_name_is_refused_even_with_overwrite(tmp_path: Path) -> None:
    from annotation_autopsy.benchmark.tools.layout import LayoutName
    from annotation_autopsy.benchmark.tools.output import BenchmarkError
    from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder

    (tmp_path / "case_input.json").mkdir()
    folder = OutputFolder(tmp_path, overwrite=True)
    with pytest.raises(BenchmarkError):
        folder.check_writable(LayoutName.fixed("case_input.json"))
    with pytest.raises(BenchmarkError):
        folder.write(LayoutName.fixed("case_input.json"), b"x")
    assert (tmp_path / "case_input.json").is_dir()
