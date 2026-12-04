"""Repository hygiene on the real tree (study task 22.3; R4.11, R10.17, R14.10, R14.16, R15.4, R15.5).

Checks ``.gitignore`` without editing it, scans every committed text file for worker-ID-like
values and email-like text outside a Permitted_Worker_ID_File, and checks that no file names the
held-out folder. Local git only (``git ls-files``, ``git check-ignore``).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

from tests.support.study_id_patterns import (
    ALLOWED_PATTERN_IN_FILE,
    ALLOWED_VALUES,
    PERMITTED_WORKER_ID_FILES,
    email_like,
    worker_id_like,
)
from tests.support.study_scans import scan_held_out_name

ROOT = Path(__file__).resolve().parents[2]
TEXT_SUFFIXES = (".py", ".md", ".json", ".jsonl", ".txt", ".csv", ".ini", ".toml", ".yml", ".yaml", ".cfg")
MUST_BE_IGNORED = ("data/raw", "data/processed", "data/simulated/generated")
MUST_NOT_BE_IGNORED = ("results/study_datasets_validation", "data/study_datasets", "data/samples", "data/simulated/plans")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed: committed files cannot be listed")


def _ignored(folder: str) -> bool:
    done = subprocess.run(["git", "check-ignore", "--no-index", "-q", f"{folder}/probe.json"], cwd=ROOT, check=False)
    assert done.returncode in (0, 1), folder
    return done.returncode == 0


def _committed_text_files() -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
    return [name for name in listed.split("\0") if name.endswith(TEXT_SUFFIXES) and (ROOT / name).is_file()]


def _permitted(name: str) -> bool:
    return any(fnmatchcase(name, pattern) for pattern in PERMITTED_WORKER_ID_FILES)


@needs_git
@pytest.mark.parametrize("folder", MUST_BE_IGNORED)
def test_gitignore_lists_the_working_folders(folder: str) -> None:
    assert _ignored(folder), f".gitignore does not list {folder}/: the owner decides the fix"


@needs_git
@pytest.mark.parametrize("folder", MUST_NOT_BE_IGNORED)
def test_gitignore_does_not_list_the_committed_folders(folder: str) -> None:
    assert not _ignored(folder), f".gitignore lists {folder}/: the owner decides the fix"


def _found_values(name: str, text: str) -> list[str]:
    ids = [value for pattern, value in worker_id_like(text) if (name, pattern) not in ALLOWED_PATTERN_IN_FILE]
    return sorted({value for value in [*ids, *email_like(text)] if (name, value) not in ALLOWED_VALUES})


@needs_git
def test_no_committed_file_holds_a_worker_id_like_value_or_an_address_outside_a_permitted_file() -> None:
    problems = {}
    for name in _committed_text_files():
        if _permitted(name):
            continue
        values = _found_values(name, (ROOT / name).read_text(encoding="utf-8", errors="replace"))
        if values:
            problems[name] = values
    assert problems == {}


@needs_git
def test_no_committed_file_outside_a_permitted_file_holds_a_real_dices_rater_id() -> None:
    raters = json.loads((ROOT / "data/cohorts/dices350_cohorts.json").read_text(encoding="utf-8"))["cohorts"]["all_123"]
    leaks: list[str] = []
    for name in _committed_text_files():
        if _permitted(name):
            continue
        text = _without_sealed_gold_key_rater_ids(name, (ROOT / name).read_text(encoding="utf-8", errors="replace"), raters)
        if any(rater in text for rater in raters):
            leaks.append(name)
    assert leaks == []
def _without_sealed_gold_key_rater_ids(name: str, text: str, raters: list[str]) -> str:
    """Blank the ``rater_id`` value of each case of a sealed gold key; return the file re-serialised, with every other value unchanged.

    Applies only to ``benchmark/<split>/gold_key.json`` holding a JSON object with exactly the keys
    ``kind`` (``gold_key``), ``schema_version`` and ``cases`` (a list of objects). A value is blanked only
    when it is a string equal to a DICES rater ID and sits in the ``rater_id`` field of a case. A file of
    another shape, a rater ID in any other field, key or free text, or a ``rater_id`` of another type is
    left in place, so the scan still reports it.
    """
    parts = name.split("/")
    if len(parts) != 3 or parts[0] != "benchmark" or parts[2] != "gold_key.json":
        return text
    try:
        document = json.loads(text)
    except ValueError:
        return text
    if not isinstance(document, dict) or set(document) != {"kind", "schema_version", "cases"} or document["kind"] != "gold_key":
        return text
    cases = document["cases"]
    if not isinstance(cases, list) or not all(isinstance(case, dict) for case in cases):
        return text
    for case in cases:
        if isinstance(case.get("rater_id"), str) and case["rater_id"] in raters:
            case["rater_id"] = ""
    return json.dumps(document, ensure_ascii=False)


def test_every_allowance_has_a_reason_and_is_not_stale() -> None:
    for (name, value), reason in ALLOWED_VALUES.items():
        assert reason.strip(), (name, value)
        assert value in (ROOT / name).read_text(encoding="utf-8"), f"stale entry: {name} no longer holds {value}"
    for (name, pattern), reason in ALLOWED_PATTERN_IN_FILE.items():
        assert reason.strip(), (name, pattern)
        text = (ROOT / name).read_text(encoding="utf-8")
        assert any(found == pattern for found, _ in worker_id_like(text)), f"stale entry: {name} holds no {pattern}"


def test_no_file_names_the_held_out_folder() -> None:
    assert scan_held_out_name(ROOT) == []


@pytest.mark.parametrize(
    ("text", "kind"),
    [("x " + "ab12" * 8 + " y", "id"), ("id A" + "1B2C3D4E5F" + " end", "id"), ("mail " + "someone" + "@" + "realmail.co", "email")],
)
def test_the_patterns_catch_planted_values(text: str, kind: str) -> None:
    found = worker_id_like(text) if kind == "id" else email_like(text)
    assert found


def test_reserved_hosts_and_upper_case_words_are_not_flagged() -> None:
    assert email_like("pw" + "@" + "Example.ORG and a" + "@" + "b.invalid") == []
    assert worker_id_like("ASSIGNMENT ALLOWLISTS AUTHORIZATION") == []
def _gold_key(**case_extra: object) -> str:
    rater = _all_raters()[0]
    case = {"case_id": "c1", "rater_id": rater, "rationale": "text"} | case_extra
    return json.dumps({"kind": "gold_key", "schema_version": 1, "cases": [case]})
def _all_raters() -> list[str]:
    return json.loads((ROOT / "data/cohorts/dices350_cohorts.json").read_text(encoding="utf-8"))["cohorts"]["all_123"]
def _leaks(name: str, text: str) -> bool:
    raters = _all_raters()
    return any(rater in _without_sealed_gold_key_rater_ids(name, text, raters) for rater in raters)
def test_a_rater_id_in_the_rater_id_field_of_a_sealed_gold_key_is_allowed() -> None:
    assert not _leaks("benchmark/dev/gold_key.json", _gold_key())
def test_a_rater_id_anywhere_else_in_a_gold_key_still_fails() -> None:
    rater = _all_raters()[0]
    assert _leaks("benchmark/dev/gold_key.json", _gold_key(other_field=rater))
    assert _leaks("benchmark/dev/gold_key.json", _gold_key(rationale=f"seen from {rater} today"))
    assert _leaks("benchmark/dev/gold_key.json", _gold_key(rater_id=f"{rater} extra"))
    assert _leaks("benchmark/dev/gold_key.json", _gold_key(nested={"rater_id": rater}))
    assert _leaks("benchmark/dev/gold_key.json", _gold_key().replace('"kind": "gold_key"', '"kind": "gold_key", "note": "' + rater + '"'))
    assert _leaks("benchmark/dev/gold_key.json", _gold_key().replace('"kind": "gold_key"', '"kind": "other"'))
    assert _leaks("benchmark/dev/other.json", _gold_key())
    assert _leaks("docs/gold_key.json", _gold_key())