"""Project hygiene: pins, lock helpers, forbidden imports and references.

Hypothesis uses reproducible examples (derandomize=True) from conftest.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import make_lock as ml
from make_lock import LockError, freeze_matches_lock, lock_contains_pins, parse_pins
from tests.support.protected_scan import files_under, offending_paths, protected_names
from tests.support.pins import SCAN_ROOTS, find_pin_mismatches, first_party_names, imported_top_level_names, third_party_distributions

REPO_ROOT = Path(__file__).resolve().parents[1]
ROOTS = [REPO_ROOT / r for r in SCAN_ROOTS]
NETWORK_MODULES = {"urllib.request", "http.client", "socket", "ssl", "ftplib", "smtplib", "requests", "httpx", "urllib3", "aiohttp"}
HELD_OUT = "autopsy" + "-heldout"  # built here so this file does not itself name the folder

dist = st.sampled_from(["pandas", "pytest", "hypothesis", "numpy", "pydantic", "requests"])


# Feature: dices-data-foundation, Property 30: The import scan reports exactly the pin mismatches
@given(imported=st.sets(dist), pinned=st.sets(dist))
def test_import_scan_reports_exact_mismatches(imported: set[str], pinned: set[str]) -> None:
    unpinned, unused = find_pin_mismatches(imported, pinned)
    assert unpinned == {d for d in imported if d not in pinned}
    assert unused == {d for d in pinned if d not in imported}


name = st.from_regex(r"[a-z][a-z0-9]{0,6}(-[a-z0-9]{1,4})?", fullmatch=True)  # already PEP 503 normalised
version = st.from_regex(r"[0-9]{1,3}(\.[0-9]{1,3}){0,2}", fullmatch=True)


# Feature: dices-data-foundation, Property 31: Lock comparison helpers are exact
@given(lock=st.dictionaries(name, version, max_size=6), pins=st.dictionaries(name, version, max_size=4), crlf=st.booleans())
def test_lock_helpers_are_exact(lock: dict[str, str], pins: dict[str, str], crlf: bool) -> None:
    newline = "\r\n" if crlf else "\n"
    lock_text = newline.join(f"{n}=={v}" for n, v in lock.items()) + newline
    assert parse_pins(lock_text) == lock
    assert (lock_contains_pins(lock, pins) == []) == all(lock.get(n) == v for n, v in pins.items())
    freeze_text = "\n".join(f"{n}=={v}" for n, v in reversed(list(lock.items())))
    assert freeze_matches_lock(freeze_text, lock_text)
    if lock:
        first = next(iter(lock))
        assert not freeze_matches_lock(freeze_text.replace(f"{first}=={lock[first]}", f"{first}==999.0"), lock_text)


def test_requirements_pins_are_exact_and_match_imports() -> None:
    text = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8")
    pins = parse_pins(text)
    imported = third_party_distributions(imported_top_level_names(ROOTS), first_party_names(ROOTS))
    assert find_pin_mismatches(imported, set(pins)) == (set(), set())
    assert set(pins) == {"pandas", "pytest", "hypothesis", "pydantic", "flask", "jinja2", "werkzeug", "pyarrow", "coverage"}


def test_non_exact_pin_is_rejected() -> None:
    with pytest.raises(LockError):
        parse_pins("pandas>=3\n")


def test_lock_file_contains_every_pin_when_present() -> None:
    lock = REPO_ROOT / "requirements-lock.txt"
    if not lock.exists():
        pytest.skip("requirements-lock.txt has not been generated yet")
    pins = parse_pins((REPO_ROOT / "requirements.txt").read_text(encoding="utf-8"))
    assert lock_contains_pins(parse_pins(lock.read_text(encoding="utf-8")), pins) == []


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
    return found


PYARROW_ALLOWED = {
    REPO_ROOT / "src" / "annotation_autopsy" / "ingest" / "study" / "parquet.py",
    REPO_ROOT / "tests" / "study" / "test_parquet.py",
}


def test_no_pyarrow_import() -> None:
    offenders = [
        str(p) for r in ROOTS for p in r.rglob("*.py")
        if p not in PYARROW_ALLOWED and any(i.split(".")[0] == "pyarrow" for i in _imports(p))
    ]
    assert offenders == []


def test_no_network_client_outside_the_downloader() -> None:
    downloaders = {
        REPO_ROOT / "scripts" / "download_dices.py",
        REPO_ROOT / "scripts" / "fetch_study.py",
        REPO_ROOT / "scripts" / "model_transport.py",
    }
    offenders = {
        str(p.relative_to(REPO_ROOT)): sorted(i for i in _imports(p) if i in NETWORK_MODULES or i.split(".")[0] in NETWORK_MODULES - {"urllib.request", "http.client"})
        for r in (REPO_ROOT / "src", REPO_ROOT / "scripts")
        for p in r.rglob("*.py")
        if p not in downloaders
    }
    assert {k: v for k, v in offenders.items() if v} == {}


# Docs this feature adds under docs/ and benchmark/ (benchmark/protocol.md, an existing project document that may
# state the folder's role, is not scanned). Each new document of dev-benchmark-tools is added here.
BENCHMARK_DOCS: tuple[str, ...] = ("docs/benchmark_tools.md",)


def held_out_scan_files() -> list[Path]:
    """Every file the held-out-folder scan reads (dev-benchmark-tools design, Mechanism 4)."""
    files = [p for r in ROOTS for p in r.rglob("*.py")]
    files += [REPO_ROOT / n for n in ("pytest.ini", "requirements.txt", "requirements-lock.txt") if (REPO_ROOT / n).exists()]
    files += list((REPO_ROOT / ".kiro" / "hooks").glob("*.json"))
    files += files_under(REPO_ROOT / ".kiro" / "specs" / "dev-benchmark-tools")
    files += files_under(REPO_ROOT / "benchmark" / "config") + files_under(REPO_ROOT / "benchmark" / "dev")
    files += [REPO_ROOT / n for n in BENCHMARK_DOCS]
    return files


def test_no_reference_to_the_held_out_folder() -> None:
    assert HELD_OUT in protected_names()
    offenders = [str(p.relative_to(REPO_ROOT)) for p in offending_paths(held_out_scan_files())]
    assert offenders == []


def test_the_held_out_scan_covers_the_benchmark_lists() -> None:
    files = {p.relative_to(REPO_ROOT).as_posix() for p in held_out_scan_files()}
    assert "requirements-lock.txt" in files
    assert {".kiro/specs/dev-benchmark-tools/design.md", ".kiro/specs/dev-benchmark-tools/tasks.md"} <= files
    assert "src/annotation_autopsy/benchmark/vocab.py" in files and "benchmark/protocol.md" not in files

# ---------------------------------------------------------------- make_lock.py: arguments and cleanup (no network, no venvs)


@pytest.fixture()
def fake_steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(ml, "make_lock", lambda: calls.append("make") or "")
    monkeypatch.setattr(ml, "verify_lock", lambda: calls.append("verify"))
    return calls


@pytest.mark.parametrize("argv", [["mak"], ["make", "verify"], ["both", "both"], [""]])
def test_bad_arguments_print_usage_and_exit_2(argv: list[str], fake_steps: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert ml.main(argv) == 2
    assert capsys.readouterr().err.startswith("usage: python scripts/make_lock.py")
    assert fake_steps == []


@pytest.mark.parametrize(("argv", "expected"), [([], ["make", "verify"]), (["make"], ["make"]), (["verify"], ["verify"]), (["both"], ["make", "verify"])])
def test_valid_modes_run_the_right_steps(argv: list[str], expected: list[str], fake_steps: list[str]) -> None:
    assert ml.main(argv) == 0
    assert fake_steps == expected


def test_no_arguments_on_the_command_line_means_both(fake_steps: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ml.sys, "argv", ["make_lock.py"])
    assert ml.main() == 0
    assert fake_steps == ["make", "verify"]


def _fake_failure(step: str):
    def run(args, name: str) -> str:
        if name.startswith(step):
            raise LockError(f"{name} failed (fake)")
        return ""

    return run


@pytest.mark.parametrize("failing", ["outside-repository check", "create virtual environment", "install"])
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_fresh_env_removes_folder_and_keeps_the_original_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failing: str, cleanup_fails: bool
) -> None:
    folder = tmp_path / "aa-lock-fake"
    folder.mkdir()
    (folder / "partial").write_text("x", encoding="utf-8")
    monkeypatch.setattr(ml.tempfile, "mkdtemp", lambda prefix: str(folder))
    if failing == "outside-repository check":
        monkeypatch.setattr(ml, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(ml, "_run", lambda args, name: pytest.fail("no step may run after the check fails"))
        expected = "outside the repository"
    else:
        monkeypatch.setattr(ml, "_run", _fake_failure(failing))
        expected = f"{failing}.* failed \\(fake\\)"
    removed: list[Path] = []
    real_rmtree = ml.shutil.rmtree

    def rmtree(path) -> None:
        removed.append(Path(path))
        if cleanup_fails:
            raise PermissionError("cleanup failed (fake)")
        real_rmtree(path)

    monkeypatch.setattr(ml.shutil, "rmtree", rmtree)
    with pytest.raises(LockError, match=expected):
        ml._fresh_env(Path("requirements.txt"))
    assert removed == [folder]
    assert folder.exists() == cleanup_fails