"""Tests of the Sources_File ``.gitignore`` line and its commit conditions (task 5.15, R3.53).

Pure text checks. No git call, no network.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import pin_study
from annotation_autopsy.ingest.study.pinning import check_url_has_no_token
from tests.support.gitignore_text import gitignore_covers

ROOT = Path(__file__).resolve().parents[2]
LINE = "data/study_datasets/*/pin_sources.json"
CAVEAT_SENTENCE = re.compile(r"does not make a URL safe to publish", re.IGNORECASE)


def _lines() -> list[str]:
    return (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


def _help_text() -> str:
    for action in pin_study._parser()._actions:
        if "--sources" in action.option_strings:
            return action.help or ""
    raise AssertionError("no --sources option")


def _docstring() -> str:
    return pin_study.SourcesFile.__doc__ or ""


def _flat(text: str) -> str:
    return " ".join(text.split())


# ---------------------------------------------------------------- .gitignore


def test_gitignore_contains_the_exact_line() -> None:
    assert LINE in _lines()


@pytest.mark.parametrize("dataset_id", ["helpsteer3", "goemotions", "a", "x_y-1"])
def test_helper_covers_pin_sources_of_any_dataset(dataset_id: str) -> None:
    assert gitignore_covers(_lines(), f"data/study_datasets/{dataset_id}/pin_sources.json")


@pytest.mark.parametrize(
    "path",
    [
        "data/study_datasets/helpsteer3/pin_file.json",
        "data/study_datasets/helpsteer3/dataset_record.json",
        "data/study_datasets/helpsteer3/scope_decision.json",
        "data/study_datasets/helpsteer3/field_mapping.md",
        "data/study_datasets/helpsteer3/pin_sources.json.bak",
        "data/study_datasets/helpsteer3/sub/pin_sources.json",
        "data/study_datasets/pin_sources.json",
        "data/samples/helpsteer3/pin_sources.json",
        "other/study_datasets/helpsteer3/pin_sources.json",
    ],
)
def test_helper_does_not_cover_other_paths(path: str) -> None:
    assert not gitignore_covers(_lines(), path)


def test_helper_skips_comments_and_blank_lines() -> None:
    lines = ["# data/a/b.json", "", "   ", "data/a/*.json"]
    assert gitignore_covers(lines, "data/a/b.json")
    assert not gitignore_covers(["# data/a/b.json", ""], "data/a/b.json")


def test_helper_star_stays_inside_one_segment() -> None:
    assert not gitignore_covers(["data/*/f.json"], "data/a/b/f.json")


@pytest.mark.parametrize(
    "path",
    ["data/study_datasets/", "data/samples/", "data/simulated/plans/", "results/study_datasets_validation/"],
)
def test_gitignore_does_not_list_committed_folders(path: str) -> None:
    stripped = {line.strip() for line in _lines()}
    assert path not in stripped and path.rstrip("/") not in stripped


# ---------------------------------------------------------------- documentation


def test_docstring_names_every_commit_condition() -> None:
    text = _flat(_docstring())
    for needle in (
        "never an approval",
        "Uncommitted by default",
        "pin_sources.json",
        "differently named file is not covered",
        "no query and no fragment",
        "no_query",
        "no credential, no signed URL and no other sensitive query value",
        "the owner has reviewed every URL",
        "never committed anywhere",
    ):
        assert needle in text, needle


@pytest.mark.parametrize("source", ["docstring", "help"])
def test_caveat_is_stated_and_no_safe_to_publish_claim(source: str) -> None:
    text = _flat(_docstring() if source == "docstring" else _help_text())
    assert CAVEAT_SENTENCE.search(text)
    assert "necessary, not sufficient" in text
    assert "owner's review decides" in text
    rest = CAVEAT_SENTENCE.sub("", text).lower()
    assert "safe to publish" not in rest
    assert "safe to commit" not in rest
    assert "is safe" not in rest


def test_help_text_names_commit_conditions() -> None:
    text = _flat(_help_text())
    for needle in ("never an approval", "pin_sources.json", "no query and no fragment", "never committed anywhere"):
        assert needle in text, needle


# ---------------------------------------------------------------- committed Sources_Files


def committed_sources_problems(root: Path) -> list[str]:
    """Problems of every ``pin_sources.json`` below ``root`` (pure scan, no git call)."""
    problems: list[str] = []
    for file in sorted(root.rglob("pin_sources.json")):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            problems.append(f"{file.name}: unreadable")
            continue
        urls = [f["url"] for f in data.get("files", [])] + [c["url"] for c in data.get("checksum_files", [])]
        for url in urls:
            try:
                verdict = check_url_has_no_token(url)
            except Exception:
                verdict = "unparsable"
            if verdict != "no_query":
                problems.append(f"{file.parent.name}: url check {verdict}")
    return problems


def test_no_committed_sources_file_has_query_or_credential() -> None:
    assert committed_sources_problems(ROOT / "data" / "study_datasets") == []


def test_scan_detects_query_userinfo_and_credential_names(tmp_path: Path) -> None:
    for name, url in (
        ("q", "https://example.org/a.csv?download=1"),
        ("u", "https://user:pw@example.org/a.csv"),
        ("t", "https://example.org/a.csv?token=abc"),
        ("f", "https://example.org/a.csv#frag"),
    ):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "pin_sources.json").write_text(json.dumps({"files": [{"url": url}], "checksum_files": []}))
    assert len(committed_sources_problems(tmp_path)) == 4


def test_scan_passes_clean_file(tmp_path: Path) -> None:
    (tmp_path / "pin_sources.json").write_text(
        json.dumps({"files": [{"url": "https://example.org/a.csv"}], "checksum_files": [{"url": "https://example.org/s"}]})
    )
    assert committed_sources_problems(tmp_path) == []
