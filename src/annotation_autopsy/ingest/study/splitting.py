"""Dataset worker split (R20, design C10). Pure functions plus the refusal checks.

The DICES split of R16 is built only by ``reference/dices_split.py``; this module refuses the
Dataset_ID ``dices350`` (R20.13). Workers are divided by Worker_Key, stratified by Volume_Group,
each group shuffled with ``order_by_seed``. No demographic field, research-only file, score or
timing value is read. Nothing here writes a file.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.study.paths import check_dataset_id
from annotation_autopsy.ingest.study.worker_ids import (
    VOLUME_GROUPS,
    VolumeGroup,
    VolumeRule,
    assign_volume_groups,
    is_usable_worker_id,
)
from annotation_autopsy.reference.dices_split import order_by_seed

__all__ = [
    "ODD_RULE_DEFAULT",
    "DICES_DATASET_ID",
    "SplitRefused",
    "Dices350SplitRefused",
    "GroupLevelDatasetRefused",
    "WorkerSplit",
    "RowCounts",
    "order_by_seed",
    "split_group",
    "split_workers",
    "row_counts",
    "check_split_conditions",
]

ODD_RULE_DEFAULT = "first_odd_group_extra_to_development_then_alternate"
DICES_DATASET_ID = "dices350"


class SplitRefused(Exception):
    """The splitter refuses to run. ``unmet`` names each unmet condition. Nothing is written."""

    def __init__(self, unmet: Sequence[str]) -> None:
        self.unmet = tuple(unmet)
        super().__init__("; ".join(self.unmet))


class Dices350SplitRefused(SplitRefused):
    """The dataset splitter was asked for DICES-350; its split is built only by ``build_dices_split`` (R20.13)."""

    def __init__(self) -> None:
        super().__init__(["the dataset splitter does not apply to dices350; the DICES split of R16 is built by build_dices_split"])


class GroupLevelDatasetRefused(SplitRefused):
    """No row has a Usable_Worker_ID: the dataset is a Group_Level_Dataset (R20.10)."""

    def __init__(self) -> None:
        super().__init__(["Group_Level_Dataset: no row has a Usable_Worker_ID, so no worker split is written"])


@dataclass(frozen=True)
class WorkerSplit:
    """Development and evaluation Worker_Keys per Volume_Group, each side in shuffled order."""

    development: Mapping[VolumeGroup, tuple[str, ...]]
    evaluation: Mapping[VolumeGroup, tuple[str, ...]]

    def group_sizes(self) -> dict[str, dict[str, int]]:
        return {g: {"development": len(self.development[g]), "evaluation": len(self.evaluation[g])} for g in VOLUME_GROUPS}

    def development_keys(self) -> list[str]:
        return [w for g in VOLUME_GROUPS for w in self.development[g]]

    def evaluation_keys(self) -> list[str]:
        return [w for g in VOLUME_GROUPS for w in self.evaluation[g]]


@dataclass(frozen=True)
class RowCounts:
    """Counts of R20.18. ``excluded`` is every row that is not in the split."""

    total: int
    usable: int
    unusable: int
    unique_workers: int
    included: int
    excluded: int


def split_group(ids: Sequence[str], seed: int, label: str, development_size: int) -> tuple[list[str], list[str]]:
    """Shuffle ``ids`` with ``order_by_seed`` and give the first ``development_size`` to development."""
    if not 0 <= development_size <= len(ids):
        raise ValueError(f"development_size {development_size} is outside 0..{len(ids)}")
    ordered = order_by_seed(ids, seed, label)
    return ordered[:development_size], ordered[development_size:]


def split_workers(counts: Mapping[str, int], rule: VolumeRule, seed: int, odd_rule: str = ODD_RULE_DEFAULT) -> WorkerSplit:
    """Split every Worker_Key into development or evaluation within its Volume_Group (R20.4, R20.6, R20.7).

    The two sides of a group differ by at most one. The extra Worker_Key of the first odd-sized
    group in the order low, medium, high goes to development; later odd-sized groups alternate.
    """
    if odd_rule != ODD_RULE_DEFAULT:
        raise SplitRefused([f"odd-count rule {odd_rule!r} is not supported; expected {ODD_RULE_DEFAULT!r}"])
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise SplitRefused(["the seed must be an integer"])
    groups = assign_volume_groups(counts, rule)
    development: dict[VolumeGroup, tuple[str, ...]] = {}
    evaluation: dict[VolumeGroup, tuple[str, ...]] = {}
    extra_to_development = True
    for group in VOLUME_GROUPS:
        members = [w for w in counts if groups[w] == group]
        size = len(members) // 2
        if len(members) % 2 == 1:
            size += 1 if extra_to_development else 0
            extra_to_development = not extra_to_development
        development[group], evaluation[group] = (tuple(side) for side in split_group(members, seed, group, size))
    return WorkerSplit(development, evaluation)


def row_counts(worker_ids: Iterable[str | None], split: WorkerSplit) -> RowCounts:
    """Row counts for the split file and the Validation_Report (R20.18)."""
    keys = set(split.development_keys()) | set(split.evaluation_keys())
    total = usable = included = 0
    workers: set[str] = set()
    for worker in worker_ids:
        total += 1
        if is_usable_worker_id(worker) and worker is not None:
            usable += 1
            workers.add(worker)
            included += worker in keys
    return RowCounts(total, usable, total - usable, len(workers), included, total - included)


def _result_files_for(repo_root: Path, dataset_id: str) -> list[str]:
    needle = dataset_id.lower()
    found: list[str] = []
    for results in sorted((repo_root / "experiments").glob("*/results")):
        for path in sorted(results.rglob("*")):
            relative = path.relative_to(repo_root).as_posix()
            if needle in relative.lower():
                found.append(relative)
    return found


def check_split_conditions(
    dataset_id: str,
    repo_root: Path,
    *,
    licences_confirmed: bool,
    raw_files_verified: bool,
    mapping_check_passed: bool,
    plan_committed: bool,
    usable_worker_rows: int,
) -> None:
    """Raise ``SplitRefused`` naming every unmet condition of R20.2, R20.3 and R20.10; else return.

    ``dices350`` is refused first with ``Dices350SplitRefused``. A dataset with no usable worker
    ID raises ``GroupLevelDatasetRefused``. The check only reads; it writes nothing (R20.11).
    """
    if dataset_id.strip().lower() == DICES_DATASET_ID:
        raise Dices350SplitRefused()
    check_dataset_id(dataset_id)
    if usable_worker_rows <= 0:
        raise GroupLevelDatasetRefused()
    unmet: list[str] = []
    for ok, text in (
        (licences_confirmed, "a Licence_Entry covering the Raw_Files is not confirmed"),
        (raw_files_verified, "the Raw_Files are not collected and verified against the Pin_File"),
        (mapping_check_passed, "the Field_Mapping check has not passed"),
        (plan_committed, "the Split_Plan is not committed"),
    ):
        if not ok:
            unmet.append(text)
    results = _result_files_for(repo_root, dataset_id)
    if results:
        unmet.append("a results file for this Dataset_ID exists under experiments/: " + ", ".join(results))
    if unmet:
        raise SplitRefused(unmet)
