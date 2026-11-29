"""The approved ``structure.md`` layout matches the paths the code writes and the ignore rules (task 22.5, R18.5).

The test checks the real paths: the path builders and script constants against the documented
folders, the committed or ignored status of each documented folder through ``git check-ignore``,
and the plan-version folders of the files that exist today. Local git only, no network.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

import build_dices_split
from annotation_autopsy.ingest.study.paths import StudyPaths, check_plan_version
from annotation_autopsy.reference import dices_split

ROOT = Path(__file__).resolve().parents[2]
STRUCTURE = (ROOT / ".kiro" / "steering" / "structure.md").read_text(encoding="utf-8")
FLAT = " ".join(STRUCTURE.split())

IGNORED = ("data/raw", "data/processed", "data/simulated/generated")
COMMITTED = (
    "data/study_datasets",
    "data/samples",
    "data/simulated/plans",
    "data/model_answers",
    "data/pattern_analysis",
    "data/cohorts",
    "results/dices_validation",
    "results/study_datasets_validation",
    "results/model_answers",
    "results/pattern_analysis",
    "experiments/fairness_check",
)
STAGE5_SOURCE = ("src/annotation_autopsy/activity", "src/annotation_autopsy/patterns", "src/annotation_autopsy/research")

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed: ignore status cannot be checked")


def _ignored(relative_folder: str) -> bool:
    probe = f"{relative_folder}/probe.json"
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", probe], cwd=ROOT, capture_output=True, check=False
    )
    if result.returncode not in (0, 1):
        raise AssertionError(f"git check-ignore failed for {probe}: {result.stderr!r}")
    return result.returncode == 0


# ---------------------------------------------------------------- the documented text


@pytest.mark.parametrize("folder", (*IGNORED, *COMMITTED))
def test_every_folder_with_a_status_is_named_in_the_footer(folder: str) -> None:
    assert f"`{folder}/`" in FLAT


@pytest.mark.parametrize("name", ("activity/", "patterns/", "pattern_analysis/", "study/", "fairness_check/"))
def test_the_approved_blocks_are_in_the_tree(name: str) -> None:
    assert re.search(rf"[├└]── {re.escape(name)}", STRUCTURE), name


# ---------------------------------------------------------------- committed and ignored status


@needs_git
@pytest.mark.parametrize("folder", IGNORED)
def test_documented_working_folders_are_ignored(folder: str) -> None:
    assert _ignored(folder), folder


@needs_git
@pytest.mark.parametrize("folder", COMMITTED + STAGE5_SOURCE + ("experiments/fairness_check/results",))
def test_documented_committed_folders_are_not_ignored(folder: str) -> None:
    assert not _ignored(folder), folder


@needs_git
def test_fairness_group_keys_and_simulated_records_stay_ignored() -> None:
    assert _ignored("data/processed/fairness_check")
    assert _ignored("data/simulated/generated/development")


# ---------------------------------------------------------------- paths the code writes


def test_study_path_builders_match_the_documented_version_folders() -> None:
    paths = StudyPaths(Path("/repo"))
    assert paths.samples_version_folder("goemotions", "sampling-v1") == Path("/repo/data/samples/goemotions/sampling-v1")
    assert paths.cohorts_version_folder("goemotions", "split-v1") == Path("/repo/data/cohorts/goemotions/split-v1")
    assert paths.processed_version_folder("goemotions", "split-v1") == Path("/repo/data/processed/goemotions/split-v1")
    assert paths.plan_version_folder("goemotions", "split-v1") == Path("/repo/data/study_datasets/goemotions/plans/split-v1")
    assert paths.raw_dir("goemotions") == Path("/repo/data/raw/goemotions")
    assert paths.dices_cohorts_dir == Path("/repo/data/cohorts")


def test_dices_split_writes_directly_into_the_cohorts_folder() -> None:
    assert build_dices_split.OUT_DIR == ROOT / "data" / "cohorts"
    assert dices_split.SPLIT_FILE_NAME in STRUCTURE
    assert dices_split.RECORD_FILE_NAME in STRUCTURE


def test_existing_study_samples_and_splits_sit_in_plan_version_folders() -> None:
    found = [*ROOT.glob("data/samples/*/*/*.json"), *ROOT.glob("data/processed/*/split-v*/*.json")]
    for path in found:
        check_plan_version(path.parent.name)
    assert not list(ROOT.glob("data/samples/*/*.json")), "a sample file sits outside a plan-version folder"
