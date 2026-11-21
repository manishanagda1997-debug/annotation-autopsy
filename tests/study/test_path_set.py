"""Cross-OS tests of the whole-list path check (R3.33, R3.34)."""

from __future__ import annotations

import builtins
import os
import pathlib
import random

import pytest

from annotation_autopsy.ingest.study.snapshot import check_path_set


def pairs(problems: list, rule: str) -> set[tuple[str, str | None]]:
    return {(p.path, p.other_path) for p in problems if p.rule == rule}


def test_empty_list_is_fine() -> None:
    assert check_path_set([]) == []


def test_clean_list_is_fine() -> None:
    assert check_path_set(["data/a.csv", "data/b.csv", "goemotions_1.csv"]) == []


def test_case_collision_names_both_paths() -> None:
    problems = check_path_set(["A.csv", "a.csv"])
    assert pairs(problems, "case_collision") == {
        (ascii("A.csv"), ascii("a.csv")),
        (ascii("a.csv"), ascii("A.csv")),
    }


def test_different_directories_do_not_collide() -> None:
    assert check_path_set(["data/Dir/x", "data/dir/y"]) == []


def test_case_collision_in_directory_part() -> None:
    problems = check_path_set(["data/Dir/x", "data/dir/x"])
    assert len(pairs(problems, "case_collision")) == 2


def test_casefold_is_stricter_than_windows() -> None:
    # str.casefold maps U+00DF to "ss"; Windows treats the two names as different.
    assert "\u00df".casefold() == "ss"
    problems = check_path_set(["data/\u00df.csv", "data/ss.csv"])
    assert len(pairs(problems, "case_collision")) == 2


@pytest.mark.parametrize("paths", [["a", "a/b"], ["A", "a/b"], ["a/b", "a/b/c/d"]])
def test_file_directory_conflict(paths: list[str]) -> None:
    problems = check_path_set(paths)
    conflicts = pairs(problems, "file_directory_conflict")
    file_path, user = (paths[0], paths[1])
    assert (ascii(file_path), ascii(user)) in conflicts
    assert (ascii(user), ascii(file_path)) in conflicts


def test_exact_duplicates() -> None:
    problems = check_path_set(["a.csv", "b.csv", "a.csv"])
    assert pairs(problems, "duplicate") == {(ascii("a.csv"), ascii("a.csv"))}
    assert not pairs(problems, "case_collision")


def test_text_rule_problems_are_included() -> None:
    problems = check_path_set(["ok.csv", "CON.txt"])
    assert [(p.path, p.rule) for p in problems] == [(ascii("CON.txt"), "reserved_name")]


def test_lone_surrogate_in_a_list_is_safe() -> None:
    problems = check_path_set(["data/\ud800.csv", "data/\ud800.csv"])
    assert {"lone_surrogate", "duplicate"} <= {p.rule for p in problems}
    for p in problems:
        repr(p).encode("utf-8")


def test_result_is_independent_of_order() -> None:
    paths = ["A.csv", "a.csv", "x", "x/y", "X/Z", "CON", "d/e", "d/e", "q\\r", "\u00df", "ss"]
    expected = check_path_set(paths)
    assert expected
    rng = random.Random(0)
    for _ in range(20):
        shuffled = paths[:]
        rng.shuffle(shuffled)
        assert check_path_set(shuffled) == expected


def test_no_file_system_or_network_io(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("file-system call in check_path_set")

    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(os, "mkdir", forbidden)
    monkeypatch.setattr(os, "makedirs", forbidden)
    monkeypatch.setattr(os, "stat", forbidden)
    monkeypatch.setattr(os, "lstat", forbidden)
    monkeypatch.setattr(pathlib.Path, "mkdir", forbidden)
    monkeypatch.setattr(pathlib.Path, "open", forbidden)
    monkeypatch.setattr(pathlib.Path, "exists", forbidden)
    import socket

    monkeypatch.setattr(socket, "socket", forbidden)
    problems = check_path_set(["A", "a/b", "x.csv", "X.CSV", "COM1"])
    assert problems


# ---------------------------------------------------------------- reserved suffixes (R4.20, task 5.9)


@pytest.mark.parametrize(
    "path",
    ["data/a.capture.json", "data/a.provenance.json", "A.CAPTURE.JSON", "x/B.Provenance.Json", ".capture.json",
     "data/a.csv.capture.json", "data/a.csv.provenance.json"],
)
def test_reserved_suffixes_are_refused_in_any_letter_case(path: str) -> None:
    problems = check_path_set([path])
    assert {(p.path, p.rule) for p in problems} == {(ascii(path), "reserved_suffix")}


@pytest.mark.parametrize(
    "path",
    ["data/a.capture.json.csv", "data/capture.json", "data/provenance.json", "data/a.capture_json", "data/a.json",
     "data/a-capture.json.txt", "data/acapture.jsonl"],
)
def test_ordinary_names_that_only_look_similar_are_accepted(path: str) -> None:
    assert check_path_set([path]) == []


def test_a_reserved_suffix_is_reported_even_in_a_longer_list() -> None:
    problems = check_path_set(["data/a.csv", "data/b.capture.json", "data/c.csv"])
    assert [(p.path, p.rule) for p in problems] == [(ascii("data/b.capture.json"), "reserved_suffix")]
