"""Project hygiene: pins, lock helpers, forbidden imports and references.

Hypothesis uses reproducible examples (derandomize=True) from conftest.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from make_lock import LockError, freeze_matches_lock, lock_contains_pins, parse_pins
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
    assert set(pins) == {"pandas", "pytest", "hypothesis"}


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


def test_no_pyarrow_import() -> None:
    offenders = [str(p) for r in ROOTS for p in r.rglob("*.py") if any(i.split(".")[0] == "pyarrow" for i in _imports(p))]
    assert offenders == []


def test_no_network_client_outside_the_downloader() -> None:
    downloader = REPO_ROOT / "scripts" / "download_dices.py"
    offenders = {
        str(p.relative_to(REPO_ROOT)): sorted(i for i in _imports(p) if i in NETWORK_MODULES or i.split(".")[0] in NETWORK_MODULES - {"urllib.request", "http.client"})
        for r in (REPO_ROOT / "src", REPO_ROOT / "scripts")
        for p in r.rglob("*.py")
        if p != downloader
    }
    assert {k: v for k, v in offenders.items() if v} == {}


def test_no_reference_to_the_held_out_folder() -> None:
    files = [p for r in ROOTS for p in r.rglob("*.py")]
    files += [REPO_ROOT / n for n in ("pytest.ini", "requirements.txt") if (REPO_ROOT / n).exists()]
    files += list((REPO_ROOT / ".kiro" / "hooks").glob("*.json"))
    offenders = [str(p.relative_to(REPO_ROOT)) for p in files if HELD_OUT in p.read_text(encoding="utf-8").lower()]
    assert offenders == []