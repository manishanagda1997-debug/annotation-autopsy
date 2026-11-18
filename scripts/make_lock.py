"""Generate and verify requirements-lock.txt in fresh Python 3.13 virtual environments.

Standard library only. Both environments are created in temporary folders
outside the repository and removed afterwards. The lock file is written only
when the full test suite passes in the first environment. This script installs
packages from the network.

Usage: python scripts/make_lock.py [make|verify|both]   (default: both)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
REQUIREMENTS = REPO_ROOT / "requirements.txt"
LOCK_FILE = REPO_ROOT / "requirements-lock.txt"
_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;#]+)$")


class LockError(Exception):
    """A step of the lock procedure failed. The lock file is not written or replaced."""


def normalise(name: str) -> str:
    """PEP 503 name normalisation."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_pins(text: str) -> dict[str, str]:
    """``name==version`` lines to {normalised name: version}. Blank and comment lines are skipped."""
    pins: dict[str, str] = {}
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _PIN.fullmatch(line)
        if match is None:
            raise LockError(f"not an exact pin: {line!r}")
        pins[normalise(match.group(1))] = match.group(2)
    return pins


def lock_contains_pins(lock: dict[str, str], pins: dict[str, str]) -> list[str]:
    """Pinned names that are missing from the lock or have a different version there."""
    return sorted(name for name, version in pins.items() if lock.get(name) != version)


def freeze_matches_lock(freeze_text: str, lock_text: str) -> bool:
    """True when both hold the same package names and versions."""
    return parse_pins(freeze_text) == parse_pins(lock_text)


def _python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _run(args: Sequence[str | Path], step: str) -> str:
    done = subprocess.run([str(a) for a in args], cwd=REPO_ROOT, capture_output=True, text=True)
    if done.returncode != 0:
        raise LockError(f"{step} failed (exit {done.returncode}):\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}")
    return done.stdout


def _remove_quietly(folder: Path) -> None:
    """Remove a temporary folder. A failure here must not hide the error that caused the cleanup."""
    try:
        shutil.rmtree(folder)
    except Exception:
        pass


def _fresh_env(requirements: Path) -> tuple[Path, Path]:
    """Create a temporary environment and install ``requirements``. On any failure the folder is removed."""
    if sys.version_info[:2] != (3, 13):
        raise LockError(f"Python 3.13 is required, this is {sys.version.split()[0]}")
    folder = Path(tempfile.mkdtemp(prefix="aa-lock-"))
    try:
        if REPO_ROOT in folder.parents:
            raise LockError("the temporary environment must be outside the repository")
        venv = folder / "venv"
        _run([sys.executable, "-m", "venv", venv], "create virtual environment")
        python = _python(venv)
        _run([python, "-m", "pip", "install", "--disable-pip-version-check", "-r", requirements], f"install {requirements.name}")
    except BaseException:
        _remove_quietly(folder)
        raise
    return folder, python


def _test_and_freeze(python: Path) -> str:
    _run([python, "-m", "pytest", "-q", "-p", "no:cacheprovider"], "full test suite")
    return _run([python, "-m", "pip", "freeze", "--disable-pip-version-check"], "pip freeze")


def make_lock() -> str:
    """Install requirements.txt in a fresh environment, run the suite, then write the freeze output."""
    folder, python = _fresh_env(REQUIREMENTS)
    try:
        freeze = _test_and_freeze(python)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    missing = lock_contains_pins(parse_pins(freeze), parse_pins(REQUIREMENTS.read_text(encoding="utf-8")))
    if missing:
        raise LockError("direct pins missing from the freeze output: " + ", ".join(missing))
    text = freeze.replace("\r\n", "\n")
    LOCK_FILE.write_bytes(text.encode("utf-8"))
    return text


def verify_lock() -> None:
    """Install the lock file in a second fresh environment; its freeze must match and the suite must pass."""
    folder, python = _fresh_env(LOCK_FILE)
    try:
        freeze = _test_and_freeze(python)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if not freeze_matches_lock(freeze, LOCK_FILE.read_text(encoding="utf-8")):
        raise LockError("the second environment's freeze output differs from requirements-lock.txt")


MODES: tuple[str, ...] = ("make", "verify", "both")
USAGE = "usage: python scripts/make_lock.py [make|verify|both]   (default: both)"


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) > 1 or (args and args[0] not in MODES):
        print(USAGE, file=sys.stderr)
        return 2
    mode = args[0] if args else "both"
    try:
        if mode in ("make", "both"):
            make_lock()
            print(f"OK wrote {LOCK_FILE.name}")
        if mode in ("verify", "both"):
            verify_lock()
            print(f"OK {LOCK_FILE.name} recreates the tested environment")
    except LockError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())