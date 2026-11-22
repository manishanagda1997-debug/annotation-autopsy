"""Tests for the DICES worker split (R16) and Property 19. Fixtures and temporary folders only."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.reference.cohorts import CohortSet, ReadmeSource, write_cohort_file
from annotation_autopsy.reference.dices_split import (
    RECORD_FILE_NAME,
    SPLIT_FILE_NAME,
    DicesSplitError,
    build_dices_split,
    generate_dices_split,
)

REPO = Path(__file__).resolve().parents[2]
REAL_COHORT_FILE = REPO / "data" / "cohorts" / "dices350_cohorts.json"
SOURCE = ReadmeSource("https://example.invalid/readme", "0" * 40, "1" * 64)
REVISION = "a" * 40
SEED = 20261121
CLOCK_1 = lambda: datetime(2026, 11, 21, 8, 0, 0, tzinfo=timezone.utc)  # noqa: E731
CLOCK_2 = lambda: datetime(2026, 11, 22, 9, 30, 0, tzinfo=timezone.utc)  # noqa: E731


def synthetic_cohorts() -> CohortSet:
    retained = tuple(f"0{i:04d}" for i in range(104))  # leading zeros on purpose
    removed = tuple(f"R{i:03d}" for i in range(19))
    return CohortSet(retained, removed, retained + removed)


def make_git(status: str = ""):
    def run(args):
        if args[0] == "rev-parse":
            return REVISION + "\n"
        return status

    return run


def porcelain(*entries: tuple[str, str]) -> str:
    return "".join(f"{status} {path}\0" for status, path in entries)


class Env:
    def __init__(self, root: Path, cohorts: CohortSet | None = None) -> None:
        self.root = root
        self.cohort_file = root / "data" / "cohorts" / "dices350_cohorts.json"
        self.out_dir = root / "data" / "cohorts"
        self.evidence = root / "results" / "dices_validation" / "dices350_validation_evidence.json"
        write_cohort_file(self.cohort_file, cohorts or synthetic_cohorts(), SOURCE)
        self.evidence.parent.mkdir(parents=True)
        self.write_evidence(hashlib.sha256(self.cohort_file.read_bytes()).hexdigest())

    def write_evidence(self, sha: str) -> None:
        self.evidence.write_bytes(json.dumps({"dataset": {"cohort_file_sha256": sha}}).encode("utf-8"))

    def run(self, git=None, seed: int = SEED, now=CLOCK_1):
        return generate_dices_split(
            self.root, self.cohort_file, self.evidence, self.out_dir, seed, git or make_git(), now
        )

    @property
    def split_path(self) -> Path:
        return self.out_dir / SPLIT_FILE_NAME

    @property
    def record_path(self) -> Path:
        return self.out_dir / RECORD_FILE_NAME


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def load_split(env: Env) -> dict:
    return json.loads(env.split_path.read_text(encoding="utf-8"))


def test_dices_split_sizes_fixed(env: Env) -> None:
    real_before = REAL_COHORT_FILE.read_bytes() if REAL_COHORT_FILE.exists() else None
    env.run()
    sizes = load_split(env)["group_sizes"]
    assert sizes["retained_104"] == {"development": 52, "evaluation": 52}
    assert sizes["removed_19"] == {"development": 9, "evaluation": 10}
    after = REAL_COHORT_FILE.read_bytes() if REAL_COHORT_FILE.exists() else None
    assert after == real_before


def test_cohort_file_hash_unchanged_and_partition(env: Env) -> None:
    before = hashlib.sha256(env.cohort_file.read_bytes()).hexdigest()
    env.run()
    assert hashlib.sha256(env.cohort_file.read_bytes()).hexdigest() == before
    groups = load_split(env)["groups"]
    everyone = synthetic_cohorts().all_123
    assert sorted(groups["development"] + groups["evaluation"]) == sorted(everyone)
    assert not set(groups["development"]) & set(groups["evaluation"])
    assert all(isinstance(r, str) for r in groups["development"])
    assert any(r.startswith("0") for r in groups["development"] + groups["evaluation"])


def test_split_file_content_and_location(env: Env) -> None:
    env.run()
    text = env.split_path.read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["seed"] == SEED
    assert data["method"] == "sha256-order-v1"
    assert data["cohort_file_sha256"] == hashlib.sha256(env.cohort_file.read_bytes()).hexdigest()
    assert "human participants flagged by the dataset authors for quality concerns" in text
    assert "bot" not in text.lower()
    assert "generated_at" not in text and "revision" not in text
    assert {p.name for p in env.out_dir.iterdir() if p.is_dir()} == set()
    record = json.loads(env.record_path.read_text(encoding="utf-8"))
    assert record["generation_base_revision"] == REVISION
    assert record["generated_at_utc"] == "2026-11-21T08:00:00Z"
    assert record["entries"][0]["sha256"] == hashlib.sha256(env.split_path.read_bytes()).hexdigest()
    assert b"\r" not in env.split_path.read_bytes() and not env.split_path.read_bytes().startswith(b"\xef\xbb\xbf")


def test_rerun_same_inputs_is_byte_identical_and_writes_nothing(env: Env) -> None:
    assert env.run().written is True
    split_bytes, record_bytes = env.split_path.read_bytes(), env.record_path.read_bytes()
    assert env.run(now=CLOCK_2).written is False
    assert env.split_path.read_bytes() == split_bytes
    assert env.record_path.read_bytes() == record_bytes


def test_different_seed_refuses_and_keeps_existing_split(env: Env) -> None:
    env.run()
    before = (env.split_path.read_bytes(), env.record_path.read_bytes())
    with pytest.raises(DicesSplitError, match="different content"):
        env.run(seed=SEED + 1)
    assert (env.split_path.read_bytes(), env.record_path.read_bytes()) == before


def test_bad_cohort_file_leaves_existing_split_unchanged(env: Env) -> None:
    env.run()
    before = env.split_path.read_bytes()
    env.write_evidence("f" * 64)
    with pytest.raises(DicesSplitError, match="fails its recorded hash"):
        env.run()
    assert env.split_path.read_bytes() == before


def test_missing_cohort_file_and_fresh_run_writes_nothing(env: Env) -> None:
    env.cohort_file.unlink()
    with pytest.raises(DicesSplitError, match="missing"):
        env.run()
    assert not env.split_path.exists() and not env.record_path.exists()


def test_wrong_cohort_counts_refused(tmp_path: Path) -> None:
    small = CohortSet(("a", "b"), ("c",), ("a", "b", "c"))
    bad = Env(tmp_path, small)
    with pytest.raises(DicesSplitError, match="expected 104"):
        bad.run()
    assert not bad.split_path.exists()


@pytest.mark.parametrize(
    "path",
    [
        "src/annotation_autopsy/reference/cohorts.py",
        "scripts/build_dices_split.py",
        "requirements.txt",
        "requirements-lock.txt",
        ".gitattributes",
        "data/cohorts/dices350_cohorts.json",
    ],
)
@pytest.mark.parametrize("status", [" M", "??"])
def test_dirty_guarded_path_refused_and_named(env: Env, path: str, status: str) -> None:
    with pytest.raises(DicesSplitError) as caught:
        env.run(git=make_git(porcelain((status, path))))
    assert path in str(caught.value)
    assert not env.split_path.exists() and not env.record_path.exists()


def test_unrelated_dirty_files_not_refused(env: Env) -> None:
    status = porcelain((" M", "README.md"), ("??", "notes/todo.txt"), ("??", "data/cohorts/dices350_worker_split.json"))
    assert env.run(git=make_git(status)).written is True


def test_script_default_seed_and_main(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("build_dices_split_under_test", REPO / "scripts" / "build_dices_split.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.DEFAULT_SEED == 20261121
    env = Env(tmp_path)
    argv = [
        "--repo-root", str(env.root), "--cohort-file", str(env.cohort_file),
        "--evidence", str(env.evidence), "--out-dir", str(env.out_dir),
    ]
    assert module.main(argv, git=make_git()) == 0
    assert load_split(env)["seed"] == 20261121
    assert module.main(argv, git=make_git(porcelain((" M", "requirements.txt")))) == 2


# Property 19: DICES split is a cohort-stratified partition.
# **Validates: Requirements 16.3, 16.4, 16.5, 16.9, 16.10**
RATER_ID = st.text(alphabet="0123456789abcXYZ", min_size=1, max_size=6)


@st.composite
def two_cohorts(draw) -> CohortSet:
    ids = draw(st.lists(RATER_ID, min_size=0, max_size=40, unique=True))
    cut = draw(st.integers(min_value=0, max_value=len(ids)))
    return CohortSet(tuple(ids[:cut]), tuple(ids[cut:]), tuple(ids))


@settings(max_examples=100, deadline=None)
@given(cohorts=two_cohorts(), seed=st.integers(min_value=-(2**40), max_value=2**40))
def test_property_19_cohort_stratified_partition(cohorts: CohortSet, seed: int) -> None:
    first = build_dices_split(cohorts, "c" * 64, seed)
    assert first == build_dices_split(cohorts, "c" * 64, seed)
    for name in ("retained_104", "removed_19"):
        members = cohorts.members(name)
        dev, ev = first.development[name], first.evaluation[name]
        assert sorted(dev + ev) == sorted(members)
        assert len(dev) == len(members) // 2
        assert 0 <= len(ev) - len(dev) <= 1
    assert set(first.group_ids("development")).isdisjoint(first.group_ids("evaluation"))
    assert sorted(first.group_ids("development") + first.group_ids("evaluation")) == sorted(cohorts.all_123)
    assert all(isinstance(r, str) for r in first.group_ids("development") + first.group_ids("evaluation"))


def test_property_19_real_sizes() -> None:
    split = build_dices_split(synthetic_cohorts(), "c" * 64, SEED)
    assert (len(split.development["retained_104"]), len(split.evaluation["retained_104"])) == (52, 52)
    assert (len(split.development["removed_19"]), len(split.evaluation["removed_19"])) == (9, 10)
