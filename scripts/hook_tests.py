"""Focused tests for the save hook (.kiro/hooks/fast-tests-on-save.json).

Usage: python scripts/hook_tests.py [saved file path]

The hook passes the saved file as JSON on standard input (key ``file_path``); a path argument is used
instead when given. Runs tests/test_project_hygiene.py plus the tests for the area of the saved file:
- model_answers area (src/annotation_autopsy/model_answers/, tests/model_answers/,
  scripts/run_model_answers.py, scripts/compare_model_answers.py, scripts/model_transport.py):
  tests/model_answers; while that folder holds no test_*.py file yet, only the hygiene test runs
- app area (src/annotation_autopsy/app/, src/annotation_autopsy/report/, tests/app/, tests/dossier/,
  the app test helpers in tests/support/, tests/test_build_demo_samples_script.py,
  scripts/build_demo_samples.py, scripts/run_app.py):
  tests/app, tests/dossier and tests/test_build_demo_samples_script.py, without the six whole-journey
  modules test_journey.py, test_journey_decisions.py, test_wording_and_tone.py, test_escaping.py,
  test_boundaries.py and test_a11y_screens.py (they still run in the full suite at the end of each task)
- study area (src/annotation_autopsy/ingest/study/, tests/study/, tests/fixtures/study_*,
  tests/support/study_*): no extra tests (the study tests take over two minutes; the full suite covers them)
- anything else: the one top-level test file named after the saved file (tests/test_x.py or
  tests/test_x_*.py for x.py; a saved top-level test file matches itself). With no match, more than one
  match, several source modules named x.py, or a path that cannot be read: all top-level tests/test_*.py

Real-data tests are excluded and the light Hypothesis profile is used. The hook system has no setting
that prevents overlapping runs, so this script takes a non-blocking lock: while one run is active, a
second run exits at once with status 0 and says so. Standard library only.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[1]
HYGIENE = "tests/test_project_hygiene.py"
APP_TESTS = ("tests/app", "tests/dossier", "tests/test_build_demo_samples_script.py")
# Whole-journey modules: they walk every sample and take most of the app area's time. The hook leaves
# them out; they still run in the full suite at the end of each task.
HOOK_SKIPPED_APP_TESTS = (
    "tests/app/test_journey.py",
    "tests/app/test_journey_decisions.py",
    "tests/app/test_wording_and_tone.py",
    "tests/app/test_escaping.py",
    "tests/app/test_boundaries.py",
    "tests/app/test_a11y_screens.py",
)
APP_PREFIXES = ("src/annotation_autopsy/app/", "src/annotation_autopsy/report/", "tests/app/", "tests/dossier/")
APP_FILES = frozenset(
    {
        "tests/test_build_demo_samples_script.py",
        "scripts/build_demo_samples.py",
        "scripts/run_app.py",
        "tests/support/dossier_tools.py",
        "tests/support/decision_tools.py",
        "tests/support/vm_tools.py",
        "tests/support/web_tools.py",
        "tests/support/expected_copy.py",
        "tests/support/expected_fields.py",
        "tests/support/expected_matrix.py",
        "tests/support/expected_q20.py",
        "tests/support/a11y_html.py",
        "tests/support/contrast.py",
        "tests/support/journey_tools.py",
        "tests/support/page_corpus.py",
    }
)
MODEL_ANSWERS_TESTS = "tests/model_answers"
MODEL_ANSWERS_PREFIXES = ("src/annotation_autopsy/model_answers/", "tests/model_answers/")
MODEL_ANSWERS_FILES = frozenset(
    {
        "scripts/run_model_answers.py",
        "scripts/compare_model_answers.py",
        "scripts/model_transport.py",
    }
)
STUDY_PREFIXES = ("src/annotation_autopsy/ingest/study/", "tests/study/", "tests/fixtures/study_", "tests/support/study_")
PYTEST_OPTIONS = ("-m", "not real_data", "--hypothesis-profile=hook", "-q", "-p", "no:cacheprovider")


def relative_path(raw: str, root: Path = REPO_ROOT) -> str | None:
    """The saved file as a repository-relative POSIX path, or None when it cannot be read."""
    text = raw.strip().strip('"')
    if not text or "{{" in text:
        return None
    path = Path(text)
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(root.resolve())
        except ValueError:
            return None
    return PurePosixPath(*path.parts).as_posix()


def area_of(rel: str | None) -> str:
    if rel is None:
        return "other"
    if rel in MODEL_ANSWERS_FILES or rel.startswith(MODEL_ANSWERS_PREFIXES):
        return "model_answers"
    if rel in APP_FILES or rel.startswith(APP_PREFIXES):
        return "app"
    if rel.startswith(STUDY_PREFIXES):
        return "study"
    return "other"


def top_level_tests(root: Path = REPO_ROOT) -> tuple[str, ...]:
    return tuple(f"tests/{p.name}" for p in sorted((root / "tests").glob("test_*.py")))


def matching_tests(rel: str | None, root: Path = REPO_ROOT) -> tuple[tuple[str, ...], bool]:
    """Top-level test files named after the saved file, in name order, and whether the name is ambiguous.

    A saved top-level test file matches itself. A saved module ``x.py`` matches ``tests/test_x.py`` and
    ``tests/test_x_*.py``. The name is ambiguous when more than one source or script module is called
    ``x.py`` (for example two ``loader.py`` files): then the name does not say which module a test covers.
    """
    if rel is None or not rel.endswith(".py"):
        return (), False
    path = PurePosixPath(rel)
    if path.parent.as_posix() == "tests" and path.name.startswith("test_"):
        return ((rel,) if (root / rel).is_file() else ()), False
    stem = path.stem
    candidates = sorted({*(root / "tests").glob(f"test_{stem}.py"), *(root / "tests").glob(f"test_{stem}_*.py")})
    modules = [*(root / "src").rglob(f"{stem}.py"), *(root / "scripts").glob(f"{stem}.py")]
    return tuple(f"tests/{p.name}" for p in candidates), len(modules) > 1


def other_area_tests(rel: str | None, root: Path = REPO_ROOT) -> tuple[str, ...]:
    """The one matching test file. No match, more than one match or an ambiguous name: the full top-level set."""
    found, ambiguous = matching_tests(rel, root)
    return found if len(found) == 1 and not ambiguous else top_level_tests(root)


def model_answers_tests(root: Path = REPO_ROOT) -> tuple[str, ...]:
    """The Stage 4 test folder, or nothing while it holds no test file (pytest fails on a missing folder)."""
    folder = root / MODEL_ANSWERS_TESTS
    return (MODEL_ANSWERS_TESTS,) if folder.is_dir() and any(folder.rglob("test_*.py")) else ()


def test_targets(area: str, root: Path = REPO_ROOT, rel: str | None = None) -> tuple[str, ...]:
    """Hygiene first, then the area's tests, without duplicates."""
    if area == "model_answers":
        extra: tuple[str, ...] = model_answers_tests(root)
    elif area == "app":
        extra = APP_TESTS
    elif area == "study":
        extra = ()
    else:
        extra = other_area_tests(rel, root)
    return tuple(dict.fromkeys((HYGIENE, *extra)))


def ignored_options(area: str) -> tuple[str, ...]:
    """``--ignore`` options for the whole-journey modules, which the app area leaves to the full suite."""
    return tuple(f"--ignore={path}" for path in HOOK_SKIPPED_APP_TESTS) if area == "app" else ()


def lock_path(root: Path = REPO_ROOT) -> Path:
    digest = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"annotation-autopsy-hook-{digest}.lock"


def try_lock(path: Path) -> int | None:
    """An open, locked file descriptor, or None when another run holds the lock."""
    fd = os.open(path, os.O_CREAT | os.O_RDWR)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def log_run(raw: str, area: str, outcome: str, root: Path = REPO_ROOT) -> None:
    """One line per run in the temporary folder, so it can be checked what the hook passed in."""
    from datetime import datetime

    line = f"{datetime.now().isoformat(timespec='seconds')}\t{outcome}\t{area}\t{raw}\n"
    with open(lock_path(root).with_suffix(".log"), "a", encoding="utf-8") as handle:
        handle.write(line)


def read_stdin(timeout: float = 2.0) -> str:
    """Text the hook passes on standard input, or "" if none arrives within ``timeout`` seconds."""
    if sys.stdin is None or sys.stdin.isatty():
        return ""
    import threading

    chunks: list[str] = []
    reader = threading.Thread(target=lambda: chunks.append(sys.stdin.read()), daemon=True)
    reader.start()
    reader.join(timeout)
    return chunks[0] if chunks else ""


def path_from_payload(text: str, root: Path = REPO_ROOT) -> tuple[str | None, list[str]]:
    """The saved file named in the hook's JSON payload, and the payload's top-level keys.

    The documentation says the payload carries the saved file path but does not name the key. The observed
    payload holds ``cwd``, ``file_path``, ``hook_event_name`` and ``session_id``; ``file_path`` is used
    first. Otherwise every string value is checked and the first one that names a file of this
    repository is used.
    """
    import json

    try:
        payload = json.loads(text)
    except ValueError:
        return None, []
    keys = sorted(payload) if isinstance(payload, dict) else []
    if isinstance(payload, dict) and isinstance(payload.get("file_path"), str):
        named = relative_path(payload["file_path"], root)
        if named is not None:
            return named, keys
    stack: list[object] = [payload]
    while stack:
        value = stack.pop(0)
        if isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
        elif isinstance(value, str) and value.endswith((".py", ".ini")):
            rel = relative_path(value, root)
            if rel is not None and (root / rel).is_file():
                return rel, keys
    return None, keys


def main(argv: Sequence[str] | None = None, stdin_text: str | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    raw = args[0] if args else ""
    rel = relative_path(raw) if args else None
    keys: list[str] = []
    if rel is None:
        rel, keys = path_from_payload(read_stdin() if stdin_text is None else stdin_text)
        raw = f"stdin keys={','.join(keys)} path={rel}"
    area = area_of(rel)
    fd = try_lock(lock_path())
    if fd is None:
        log_run(raw, area, "skipped")
        print("hook tests skipped: a previous hook run is still active")
        return 0
    log_run(raw, area, "started")
    try:
        targets = test_targets(area, REPO_ROOT, rel)
        print(f"hook tests for {rel or 'an unknown path'} (area: {area}): {' '.join(targets)}", flush=True)
        return subprocess.run([sys.executable, "-m", "pytest", *targets, *ignored_options(area), *PYTEST_OPTIONS], cwd=REPO_ROOT, check=False).returncode
    finally:
        os.close(fd)


if __name__ == "__main__":
    raise SystemExit(main())
