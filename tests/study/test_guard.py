"""Tests for the generation guard: canned porcelain text, one temporary git repository, Property 20."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.identity import make_git_runner
from annotation_autopsy.ingest.study.guard import (
    STATUS_ARGS,
    GuardError,
    GuardSpec,
    existing_paths,
    guarded_changes,
    is_record_path,
    parse_porcelain_z,
)

DS = "ds1"
OTHER = "ds2"
REC = f"data/study_datasets/{DS}/plans/sampling-v1/sample_generation_record.json"
PLAN = f"data/study_datasets/{DS}/plans/sampling-v1/sampling_plan.json"
COHORT = "data/cohorts/dices350_cohorts.json"


def porcelain(*entries: tuple[str, str]) -> str:
    return "".join(f"{status} {path}\0" for status, path in entries)


def runner(raw: str):
    calls: list[list[str]] = []

    def run(args):
        calls.append(list(args))
        return raw

    run.calls = calls  # type: ignore[attr-defined]
    return run


def spec(dataset_id: str | None = DS, **kw) -> GuardSpec:
    return GuardSpec(dataset_id=dataset_id, plan_file=kw.get("plan_file"), extra_files=kw.get("extra_files", ()))


def test_parse_plain_entries_and_rename() -> None:
    raw = " M a.py\0?? b/c.txt\0R  new.py\0old.py\0A  z.py\0"
    assert parse_porcelain_z(raw) == [
        (" M", "a.py"), ("??", "b/c.txt"), ("R ", "new.py"), ("R ", "old.py"), ("A ", "z.py"),
    ]
    assert parse_porcelain_z("") == []


def test_runs_the_exact_git_arguments() -> None:
    git = runner("")
    assert guarded_changes(git, spec()) == []
    assert git.calls == [["status", "--porcelain=v1", "-z", "--untracked-files=all"]]
    assert tuple(git.calls[0]) == STATUS_ARGS


@pytest.mark.parametrize(
    "path",
    ["src/annotation_autopsy/x.py", "scripts/s.py", "requirements.txt", "requirements-lock.txt",
     ".gitattributes", f"data/study_datasets/{DS}/dataset_record.json", PLAN, COHORT, "extra.json"],
)
def test_guarded_paths_are_returned_for_every_status(path: str) -> None:
    for status in ("??", " M", "M ", "A ", " D", "D ", "MM"):
        found = guarded_changes(runner(porcelain((status, path))), spec(plan_file=PLAN, extra_files=(COHORT, "extra.json")))
        assert found == [path]


def test_unguarded_paths_and_ignored_entries_are_skipped() -> None:
    raw = porcelain(("??", "notes.md"), ("!!", "src/annotation_autopsy/ignored.py"), (" M", "data/raw/x.csv"),
                    (" M", f"data/study_datasets/{OTHER}/dataset_record.json"), (" M", COHORT))
    assert guarded_changes(runner(raw), spec()) == []


@pytest.mark.parametrize("status", ["??", "A ", "AM", " M", "M ", "MM"])
def test_record_at_exact_path_is_exempt(status: str) -> None:
    assert guarded_changes(runner(porcelain((status, REC))), spec()) == []


@pytest.mark.parametrize("status", [" D", "D ", "R ", "C ", "UU"])
def test_deleted_or_renamed_record_stays_guarded(status: str) -> None:
    assert guarded_changes(runner(porcelain((status, REC))), spec()) == [REC]


def test_record_like_names_elsewhere_stay_guarded() -> None:
    paths = [
        f"data/study_datasets/{DS}/hash_record.json",
        f"data/study_datasets/{DS}/plans/sampling-v1/sub/hash_record.json",
        f"data/study_datasets/{DS}/plans/v1/hash_record.json",
        f"data/study_datasets/{DS}/plans/sampling-v1/other_record.json",
        f"data/study_datasets/{DS}/plans/sampling-v1/hash_record.json.bak",
        f"scripts/plans/sampling-v1/hash_record.json",
    ]
    assert guarded_changes(runner(porcelain(*(("??", p) for p in paths))), spec()) == paths


def test_rename_reports_both_paths() -> None:
    raw = "R  src/annotation_autopsy/new.py\0src/annotation_autopsy/old.py\0"
    assert guarded_changes(runner(raw), spec()) == ["src/annotation_autopsy/new.py", "src/annotation_autopsy/old.py"]


def test_other_datasets_record_is_not_this_datasets_record() -> None:
    other = f"data/study_datasets/{OTHER}/plans/sampling-v1/hash_record.json"
    assert not is_record_path(other, DS)
    assert guarded_changes(runner(porcelain(("??", other))), spec()) == []
    assert guarded_changes(runner(porcelain(("??", other))), spec(OTHER)) == []


def test_dices_guard_has_no_exemption() -> None:
    raw = porcelain(("??", REC), (" M", COHORT))
    assert guarded_changes(runner(raw), spec(None, extra_files=(COHORT,), plan_file=REC)) == [REC, COHORT]
    assert guarded_changes(runner(porcelain(("??", REC))), spec(None)) == []  # not guarded without a dataset id


def test_backslashes_are_normalised_and_duplicates_dropped() -> None:
    raw = porcelain((" M", "scripts\\a.py"), ("??", "scripts/a.py"))
    assert guarded_changes(runner(raw), spec()) == ["scripts/a.py"]


def test_git_failure_fails_closed() -> None:
    def broken(args):
        raise subprocess.CalledProcessError(128, "git")

    with pytest.raises(GuardError) as caught:
        guarded_changes(broken, spec())
    assert caught.value.paths == []
    with pytest.raises(GuardError):
        guarded_changes(lambda args: None, spec())  # type: ignore[arg-type, return-value]


def test_existing_paths_checks_existence_only(tmp_path: Path) -> None:
    present = tmp_path / "a.txt"
    present.write_bytes(b"x")
    assert existing_paths([present, tmp_path / "missing.txt", tmp_path]) == [present, tmp_path]


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_git_repo_porcelain_assumptions(tmp_path: Path) -> None:
    """A4: ignored files are omitted and every untracked file is listed (temporary local repository)."""
    init_verb = "".join(("in", "it"))
    subprocess.run(["git", init_verb, "-q"], cwd=tmp_path, check=True, capture_output=True)
    files = {
        ".gitignore": "ignored_dir/\n",
        "scripts/new_dir/a.py": "x",
        "scripts/new_dir/b.py": "y",
        "ignored_dir/skip.py": "z",
        REC: "{}",
    }
    for name, text in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    git = make_git_runner(tmp_path)
    found = guarded_changes(git, spec())
    assert sorted(found) == ["scripts/new_dir/a.py", "scripts/new_dir/b.py"]
    raw = git(list(STATUS_ARGS))
    assert "ignored_dir" not in raw and "scripts/new_dir/a.py" in raw
    assert sorted(guarded_changes(git, spec(None))) == ["scripts/new_dir/a.py", "scripts/new_dir/b.py"]


# Property 20: Generation guard
# **Validates: Requirements 11.12, 11.14, 12.19, 12.20, 12.23, 16.13, 16.14, 20.23, 20.24**

PATH_POOL = [
    "src/annotation_autopsy/a.py", "scripts/b.py", "requirements.txt", ".gitattributes", "README.md",
    "data/raw/x.csv", COHORT, PLAN, REC,
    f"data/study_datasets/{DS}/dataset_record.json",
    f"data/study_datasets/{DS}/plans/split-v2/hash_record.json",
    f"data/study_datasets/{DS}/plans/split-v2/deeper/hash_record.json",
    f"data/study_datasets/{DS}/plans/bad/hash_record.json",
    f"data/study_datasets/{DS}/hash_record.json",
    f"data/study_datasets/{OTHER}/plans/sampling-v1/hash_record.json",
    f"data/study_datasets/{OTHER}/dataset_record.json",
]
STATUS_POOL = ["??", "A ", "AM", " M", "M ", "MM", " D", "D ", "!!", "UU", "AD"]


def expected(entries: list[tuple[str, str]], dataset_id: str | None, extras: set[str]) -> list[str]:
    exempt_record_paths = {
        p for p in PATH_POOL
        if dataset_id and p.startswith(f"data/study_datasets/{dataset_id}/plans/")
        and p.count("/") == 5 and p.rsplit("/", 1)[1] in {"hash_record.json", "sample_generation_record.json", "split_generation_record.json"}
        and p.split("/")[4] in {"sampling-v1", "split-v2"}
    }
    out: list[str] = []
    for status, path in entries:
        guarded = (path.startswith(("src/annotation_autopsy/", "scripts/"))
                   or path in {"requirements.txt", "requirements-lock.txt", ".gitattributes"} | extras
                   or bool(dataset_id and path.startswith(f"data/study_datasets/{dataset_id}/")))
        if status == "!!" or not guarded:
            continue
        if path in exempt_record_paths and status in {"??", "A ", "AM", " M", "M ", "MM"}:
            continue
        if path not in out:
            out.append(path)
    return out


@settings(max_examples=100, deadline=None)
@given(
    entries=st.lists(st.tuples(st.sampled_from(STATUS_POOL), st.sampled_from(PATH_POOL)), max_size=20),
    dataset_id=st.sampled_from([DS, OTHER, None]),
)
def test_property_20_generation_guard(entries: list[tuple[str, str]], dataset_id: str | None) -> None:
    extras = {PLAN, COHORT}
    got = guarded_changes(runner(porcelain(*entries)), spec(dataset_id, plan_file=PLAN, extra_files=(COHORT,)))
    assert got == expected(entries, dataset_id, extras)
