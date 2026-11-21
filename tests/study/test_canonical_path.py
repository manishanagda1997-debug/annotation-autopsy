"""Cross-OS tests of the pure path rules (R3.28 to R3.32, R3.38 a and b).

No OS path library is used here: the rules are text rules and must not depend on the platform.
"""

from __future__ import annotations

import ast
import inspect

import pytest

from annotation_autopsy.ingest.study import snapshot
from annotation_autopsy.ingest.study.snapshot import (
    ManifestError,
    canonical_path,
    canonical_path_problems,
)

# Purity is checked per function (by name), not per module import: tasks 4.2 and 4.3 add
# file-system code to the same module, so a module-wide import check would conflict later.
PURE_FUNCTIONS = (
    "canonical_path_problems",
    "canonical_path",
    "check_path_set",
    "_prefix_problems",
    "_segment_problems",
    "_problem",
    "_fold",
    "_esc",
)
FORBIDDEN_NAMES = {"os", "pathlib", "ntpath", "posixpath", "Path", "open", "print", "input"}


def rules(path: str) -> set[str]:
    return {p.rule for p in canonical_path_problems(path)}


def test_pure_functions_use_no_path_library_or_io() -> None:
    tree = ast.parse(inspect.getsource(snapshot))
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    for name in PURE_FUNCTIONS:
        used = {n.id for n in ast.walk(functions[name]) if isinstance(n, ast.Name)}
        assert not used & FORBIDDEN_NAMES, (name, used & FORBIDDEN_NAMES)


@pytest.mark.parametrize(
    "path", ["data/a.csv", "goemotions_1.csv", "a", "dir/sub dir/file.v1.tar.gz", "a.b/c..d", "é.csv", "data/\U0001F600.csv", "a/.hidden", "console/x", "COM10.txt", "lpt0"]
)
def test_accepted_paths(path: str) -> None:
    assert canonical_path_problems(path) == []
    assert canonical_path(path) == path


def test_empty_path() -> None:
    assert rules("") == {"empty_path"}


def test_backslash() -> None:
    assert "backslash" in rules("data\\a.csv")


@pytest.mark.parametrize("path", ["C:", "C:name", "c:/a", "Z:a/b"])
def test_drive_qualified(path: str) -> None:
    assert "drive_qualified" in rules(path)


def test_absolute() -> None:
    assert rules("/etc/a.csv") == {"absolute"}


@pytest.mark.parametrize("path", ["//server/share/a", "\\\\server\\share"])
def test_unc(path: str) -> None:
    assert "unc" in rules(path)


@pytest.mark.parametrize(
    ("path", "rule"),
    [
        ("a//b", "empty_segment"),
        ("a/", "empty_segment"),
        ("a/./b", "dot_segment"),
        ("./a", "dot_segment"),
        ("a/../b", "dotdot_segment"),
        ("..", "dotdot_segment"),
    ],
)
def test_empty_dot_dotdot_segments(path: str, rule: str) -> None:
    assert rules(path) == {rule}


@pytest.mark.parametrize("ch", list('<>:"|?*'))
def test_reserved_characters(ch: str) -> None:
    problems = canonical_path_problems(f"data/a{ch}b.csv")
    assert any(p.rule == "reserved_character" and p.segment == ascii("a" + ch + "b.csv") for p in problems)
    assert any(f"U+{ord(ch):04X}" in (p.detail or "") for p in problems)


@pytest.mark.parametrize("cp", [0x00, 0x01, 0x1F, 0x7F, 0x80, 0x9F])
def test_control_characters(cp: int) -> None:
    problems = canonical_path_problems(f"data/a{chr(cp)}b")
    assert any(p.rule == "control_character" and f"U+{cp:04X}" in (p.detail or "") for p in problems)


DEVICE_BASES = (
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + [f"COM{n}" for n in range(1, 10)]
    + [f"LPT{n}" for n in range(1, 10)]
    + [f"{b}{s}" for b in ("COM", "LPT") for s in ("\u00b9", "\u00b2", "\u00b3")]
)


@pytest.mark.parametrize("base", DEVICE_BASES)
@pytest.mark.parametrize("variant", ["upper", "lower", "mixed"])
@pytest.mark.parametrize("ext", ["", ".txt", ".tar.gz"])
def test_every_device_name_as_file_and_directory(base: str, variant: str, ext: str) -> None:
    name = {"upper": base.upper(), "lower": base.lower(), "mixed": base.capitalize()}[variant]
    assert "reserved_name" in rules(f"data/{name}{ext}")
    assert "reserved_name" in rules(f"data/{name}{ext}/file.csv")


@pytest.mark.parametrize(
    "path",
    [
        "con", "Aux.txt", "NUL.tar.gz", "COM1", "com9.csv", "LPT3.log",
        "COM\u00b9.txt", "COM\u00b2.txt", "COM\u00b3.txt", "LPT\u00b9", "LPT\u00b2", "LPT\u00b3",
        "lpt\u00b3", "CONIN$", "CONOUT$", "CON .txt", "con .tar.gz", "data/CON/file.csv",
    ],
)
def test_named_device_cases(path: str) -> None:
    assert "reserved_name" in rules(path)


@pytest.mark.parametrize("path", ["data/a ", "data/a ", "data/a /b.csv"])
def test_trailing_space(path: str) -> None:
    assert "trailing_space" in rules(path)


@pytest.mark.parametrize("path", ["data/a.", "data/a./b.csv"])
def test_trailing_dot(path: str) -> None:
    assert "trailing_dot" in rules(path)


@pytest.mark.parametrize("path", ["data/\ud800.csv", "data/\udfff", "\udc00"])
def test_lone_surrogate_rejected(path: str) -> None:
    problems = canonical_path_problems(path)
    assert "lone_surrogate" in {p.rule for p in problems}
    with pytest.raises(ManifestError) as excinfo:
        canonical_path(path)
    message = str(excinfo.value)
    message.encode("utf-8")
    assert message.isascii()
    assert "lone_surrogate" in message
    for p in problems:
        repr(p).encode("utf-8")
        p.path.encode("utf-8")


def test_astral_and_non_ascii_accepted() -> None:
    assert canonical_path("data/\U0001F600") == "data/\U0001F600"
    assert canonical_path("\u00e9.csv") == "\u00e9.csv"


def test_every_problem_names_path_and_rule() -> None:
    path = "a\\b/CON/x?y/z "
    problems = canonical_path_problems(path)
    assert {"backslash", "reserved_name", "reserved_character", "trailing_space"} <= {p.rule for p in problems}
    for p in problems:
        assert p.path == ascii(path)
        assert p.rule
    with pytest.raises(ManifestError) as excinfo:
        canonical_path(path)
    assert ascii(path) in str(excinfo.value)
    for rule in ("backslash", "reserved_name", "reserved_character", "trailing_space"):
        assert rule in str(excinfo.value)
