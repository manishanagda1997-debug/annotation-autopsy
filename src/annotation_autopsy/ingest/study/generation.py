"""Shared core of the study-dataset generators (task-sample, worker-file, splitter).

One normal run, in this order (design C9): (1) the route is taken from the Dataset_Record
``worker_id_basis`` (a missing basis refuses the run); (2) the generation guard; (3) the
no-overwrite check on the paths this generator owns, by existence only; (4) the
Generation_Base_Revision is read BEFORE any write; (5) the caller's pure ``compute`` builds the
bytes of the data files; (6) SHA-256 of each data file; (7) data files, then the record, are
written atomically. If any step after the first write fails, everything this run wrote, and any
folder it created, is removed again.

Only ``verify_generation`` (the verification rerun, R12.26) reads a generation record, to compare it; the
splitter's hash check is in ``splitting_input``. Each generator owns a fixed set of files and
never checks, touches or replaces the files of another generator (R12.25).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, TypeVar

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.identity import GitRunner, format_utc, read_revision
from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.checks.base import resolve_figures
from annotation_autopsy.ingest.study.docs import (
    GROUP_LEVEL_STATEMENT,
    DatasetRecord,
    DocumentError,
    GroupLevelDataset,
    PinFile,
    SamplingPlan,
    ScopeDecision,
    SplitPlan,
    SplitVolumeRule,
    WorkerIdBasis,
    read_document,
)
from annotation_autopsy.ingest.study.download import PinEntry, verify_raw
from annotation_autopsy.ingest.study.evidence import HELPSTEER3_LABEL
from annotation_autopsy.ingest.study.field_mapping import (
    TASK_ID_BASIS_CONTENT_HASH,
    StudyMapping,
    StudyMappingError,
    read_study_mapping,
)
from annotation_autopsy.ingest.study.guard import GuardError, GuardSpec, existing_paths, guarded_changes
from annotation_autopsy.ingest.study.licence import decide_route
from annotation_autopsy.ingest.study.paths import (
    HASH_RECORD_NAME,
    SAMPLE_GENERATION_RECORD_NAME,
    SPLIT_GENERATION_RECORD_NAME,
    StudyPaths,
    check_dataset_id,
    check_plan_version,
)
from annotation_autopsy.ingest.study.records import GenerationRecord, RecordEntry, RecordError, read_record, write_record
from annotation_autopsy.ingest.study.pinning import PinError, raw_root
from annotation_autopsy.ingest.study.pinning import check_pin_file
from annotation_autopsy.ingest.study.mobilejudgebench import (
    DATASET_ID as MOBILEJUDGEBENCH_ID,
    EligibilityError as MobileJudgeBenchEligibilityError,
    read_eligibility,
    verify_eligibility_sources,
)
from annotation_autopsy.ingest.study.mobilejudgebench_sampling import (
    MobileJudgeBenchSamplingError,
    draw_eligible_task_sample,
)
from annotation_autopsy.ingest.study.sampling import (
    SamplingPlanError,
    SplitLeakError,
    Table,
    build_task_records,
    compare_author_counts,
    draw_task_sample,
    draw_worker_sample,
    eligible_tasks,
    final_comparison_items,
    validate_plan_against_mapping,
)
from annotation_autopsy.ingest.study.script_steps import Stop, build_settings, check_gates, check_paths, read_documents
from annotation_autopsy.ingest.study.snapshot import UnsafeDestinationError, ensure_anchor, os_inspect
from annotation_autopsy.ingest.study.splitting import (
    DICES_DATASET_ID,
    Dices350SplitRefused,
    SplitRefused,
    check_split_conditions,
    row_counts,
    split_workers,
)
from annotation_autopsy.ingest.study.splitting_input import WorkerCountFileError, verify_worker_count_file
from annotation_autopsy.ingest.study.tables import SimulatedRecordError, read_shared_table, read_table
from annotation_autopsy.ingest.study.worker_ids import (
    VolumeRuleError,
    assign_volume_groups,
    check_volume_rule,
    count_tasks,
    is_usable_worker_id,
)

Route = Literal["hash_only", "committed"]
GeneratorKind = Literal["task_sample", "worker_file", "splitter"]
Clock = Callable[[], datetime]

TASK_SAMPLE_FILE = "task_sample.json"
FINAL_COMPARISON_FILE = "final_comparison_sample.json"
TEST_ITEM_COUNT_FIGURE = "test_item_count"
WORKER_SAMPLE_FILE = "worker_sample.json"
WORKER_COUNTS_FILE = "worker_counts.json"
WORKER_SPLIT_FILE = "worker_split.json"


class GenerationError(Exception):
    """A generation run is refused or failed. ``paths`` names the paths involved, if any."""

    def __init__(self, message: str, paths: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.paths: tuple[str, ...] = paths


@dataclass(frozen=True)
class GenerationSpec:
    kind: GeneratorKind
    dataset_id: str
    plan_version: str
    plan_file: str
    """Repository-relative path of the plan file (``/``-separated); a dirty plan blocks the run."""
    plan_sha256: str
    seed: int
    route: Route | None = None
    """Required for ``worker_file`` and ``splitter``; ignored by ``task_sample``."""
    include_final_comparison: bool = False
    """task_sample only: the dataset also owns ``final_comparison_sample.json`` (PrivacyAlign)."""


@dataclass(frozen=True)
class OwnedFiles:
    data: Mapping[str, Path]
    record: Path

    def all_paths(self) -> list[Path]:
        return [*self.data.values(), self.record]


@dataclass(frozen=True)
class GenerationResult:
    data_paths: tuple[Path, ...]
    record_path: Path
    generation_base_revision: str
    generated_at_utc: str


def route_from_record(record: DatasetRecord | None) -> Route:
    """Route from the Dataset_Record ``worker_id_basis``; a missing or group-level basis refuses (R20.22)."""
    if record is None:
        raise GenerationError("the Dataset_Record is missing, so the route cannot be decided")
    if not isinstance(record.worker_id_basis, WorkerIdBasis):
        raise GenerationError(
            f"the Dataset_Record of {record.dataset_id} has no Worker_ID_Basis, so no worker-ID file is generated"
        )
    return decide_route(record)


def _record_name(kind: GeneratorKind, route: Route | None) -> str:
    if kind == "task_sample":
        return SAMPLE_GENERATION_RECORD_NAME
    return HASH_RECORD_NAME if route == "hash_only" else SPLIT_GENERATION_RECORD_NAME


def owned_files(layout: StudyPaths, spec: GenerationSpec) -> OwnedFiles:
    """The data files and the record that ``spec.kind`` owns for its plan version, at their route paths."""
    dataset, version = spec.dataset_id, spec.plan_version
    if spec.kind != "task_sample" and spec.route not in ("hash_only", "committed"):
        raise GenerationError(f"the {spec.kind} generator needs a route (hash_only or committed)")
    if spec.kind == "task_sample":
        names = (TASK_SAMPLE_FILE, FINAL_COMPARISON_FILE) if spec.include_final_comparison else (TASK_SAMPLE_FILE,)
        folder = layout.samples_version_folder(dataset, version)
    else:
        names = (WORKER_SAMPLE_FILE, WORKER_COUNTS_FILE) if spec.kind == "worker_file" else (WORKER_SPLIT_FILE,)
        if spec.route == "hash_only":
            folder = layout.processed_version_folder(dataset, version)
        elif spec.kind == "worker_file":
            folder = layout.samples_version_folder(dataset, version)
        else:
            folder = layout.cohorts_version_folder(dataset, version)
    record = layout.generation_record_path(dataset, version, _record_name(spec.kind, spec.route))
    return OwnedFiles({name: folder / name for name in names}, record)


def check_guard(git: GitRunner, spec: GenerationSpec) -> None:
    """Refuse, naming each path, if a guarded path has uncommitted changes or git cannot run."""
    guard = GuardSpec(dataset_id=spec.dataset_id, plan_file=spec.plan_file)
    try:
        changed = guarded_changes(git, guard)
    except GuardError as exc:
        raise GenerationError(str(exc), tuple(exc.paths)) from exc
    if changed:
        raise GenerationError("uncommitted changes in guarded paths: " + ", ".join(changed), tuple(changed))


def check_no_overwrite(owned: OwnedFiles) -> None:
    """Refuse, naming each owned path that already exists. Existence only, no file is opened."""
    present = existing_paths(owned.all_paths())
    if present:
        names = tuple(p.as_posix() for p in present)
        raise GenerationError("already exists, a normal run does not overwrite: " + ", ".join(names), names)


def _missing_dirs(folder: Path) -> list[Path]:
    """Folders from the outermost missing one down to ``folder``."""
    missing: list[Path] = []
    current = folder
    while not current.exists():
        missing.append(current)
        current = current.parent
    return list(reversed(missing))


def _cleanup(written: list[Path], created_dirs: list[Path]) -> None:
    for path in written:
        path.unlink(missing_ok=True)
    for folder in reversed(created_dirs):
        try:
            folder.rmdir()
        except OSError:
            pass


def _render(owned: OwnedFiles, files: Mapping[str, bytes]) -> dict[str, bytes]:
    if set(files) != set(owned.data):
        raise GenerationError(
            f"the generator produced {sorted(files)} but owns {sorted(owned.data)}; nothing was written"
        )
    return {name: bytes(files[name]) for name in owned.data}


def _write_all(owned: OwnedFiles, data: Mapping[str, bytes], record: GenerationRecord) -> list[Path]:
    written: list[Path] = []
    created: list[Path] = []
    try:
        for folder in dict.fromkeys([*(p.parent for p in owned.data.values()), owned.record.parent]):
            for new_folder in _missing_dirs(folder):
                new_folder.mkdir()
                created.append(new_folder)
        for name, path in owned.data.items():
            write_bytes_atomic(path, data[name])
            written.append(path)
        write_record(owned.record, record)
        written.append(owned.record)
    except BaseException:
        _cleanup(written, created)
        raise
    return written


def run_generation(
    layout: StudyPaths,
    spec: GenerationSpec,
    git: GitRunner,
    now: Clock,
    compute: Callable[[], Mapping[str, bytes]],
) -> GenerationResult:
    """One normal generation run (steps 2 to 7 of design C9); the route is already in ``spec``."""
    owned = owned_files(layout, spec)
    check_guard(git, spec)
    check_no_overwrite(owned)
    try:
        revision = read_revision(git)
    except Exception as exc:
        raise GenerationError(f"the Generation_Base_Revision cannot be read: {exc}") from exc
    data = _render(owned, compute())
    entries = tuple(
        RecordEntry(name, hashlib.sha256(content).hexdigest(), spec.seed) for name, content in data.items()
    )
    record = GenerationRecord(
        spec.dataset_id, spec.plan_version, spec.plan_sha256, revision, format_utc(now()), entries
    )
    _write_all(owned, data, record)
    return GenerationResult(tuple(owned.data.values()), owned.record, revision, record.generated_at_utc)


# ---------------------------------------------------------------- drivers of the three generator scripts (task 8.14)
#
# Each driver reads its inputs, builds the bytes of the files its generator owns with the pure sampling and
# splitting functions, and hands them to ``run_generation``. A driver never reads a generation record, except
# that the splitter's one read goes through ``verify_worker_count_file``. No driver opens a research-only file.

EXIT_OK = 0
EXIT_INPUT = 2
EXIT_REFUSED = 3
EXIT_COUNT_FILE = 4
EXIT_VERIFICATION = 4  # design error table: a rerun mismatch, a changed raw file and a Worker_Count_File problem all exit 4

SAMPLING_PLAN_FILE = "sampling_plan.json"
SPLIT_PLAN_FILE = "split_plan.json"
_DATASET_RECORD_FILE = "dataset_record.json"
_FIELD_MAPPING_FILE = "field_mapping.md"
_SHARED_TABLE_FILE = "shared_table.csv"
_LOAD_CHECKS_FILE = "load_checks.json"
_VALIDATION_REPORT_FILE = "validation_report.json"
_RAW_CHECK_ID = "raw_files_match_pin"
_MAPPING_CHECK_NAME = "mapping.complete"

PlanT = TypeVar("PlanT", SamplingPlan, SplitPlan)


class InputError(GenerationError):
    """A required input is missing or invalid (exit code 2). Nothing was written."""


class RawVerificationError(GenerationError):
    """The Raw_Files could not be re-verified against the Pin_File. ``code`` is the exit code (2, 3 or 4)."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class GroupLevelStop(Exception):
    """The dataset has no usable individual worker ID. Not an error: the script prints the statement and writes nothing."""

    def __init__(self) -> None:
        super().__init__(GROUP_LEVEL_STATEMENT)


@dataclass(frozen=True)
class DriverOutcome:
    result: GenerationResult
    notes: tuple[str, ...]


def classify_failure(exc: BaseException) -> tuple[int, str]:
    """Exit code and one-line message of a failed run. Unexpected errors show the type name only."""
    if isinstance(exc, WorkerCountFileError):
        return EXIT_COUNT_FILE, str(exc)
    if isinstance(exc, RawVerificationError):
        return exc.code, str(exc)
    if isinstance(exc, InputError):
        return EXIT_INPUT, str(exc)
    if isinstance(exc, (GenerationError, SplitRefused, SplitLeakError)):
        return EXIT_REFUSED, str(exc)
    return EXIT_INPUT, f"unexpected failure ({type(exc).__name__})"


def _relative(layout: StudyPaths, path: Path) -> str:
    return path.relative_to(layout.root).as_posix()


def _check_names(dataset_id: str, plan_version: str, prefix: str) -> None:
    try:
        check_dataset_id(dataset_id)
        check_plan_version(plan_version)
    except ValueError as exc:
        raise InputError(str(exc)) from exc
    if not plan_version.startswith(prefix):
        raise InputError(f"plan version {plan_version!r} must start with {prefix!r}")


def _json_bytes(payload: Mapping[str, Any]) -> bytes:
    """Canonical JSON: sorted keys, 2-space indent, UTF-8 without BOM, LF, one trailing newline."""
    return (json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"{path.name} is missing or is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise InputError(f"{path.name} is not a JSON object")
    return payload


def _dataset_record(layout: StudyPaths, dataset_id: str) -> DatasetRecord:
    path = layout.study_dir(dataset_id) / _DATASET_RECORD_FILE
    try:
        record = read_document(path, DatasetRecord)
    except DocumentError as exc:
        raise InputError(str(exc)) from exc
    if record.dataset_id != dataset_id:
        raise InputError(f"the Dataset_Record names dataset {record.dataset_id!r}, not {dataset_id!r}")
    return record


def _load_plan(layout: StudyPaths, dataset_id: str, plan_version: str, file_name: str, model: type[PlanT]) -> tuple[PlanT, str, str]:
    """The plan, the SHA-256 of its bytes and its repository-relative path. Reads only."""
    path = layout.plan_version_folder(dataset_id, plan_version) / file_name
    relative = _relative(layout, path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise InputError(f"the plan file is missing or unreadable: {relative}") from exc
    try:
        plan = read_document(path, model)
    except DocumentError as exc:
        raise InputError(str(exc)) from exc
    if plan.dataset_id != dataset_id or plan.plan_version != plan_version:
        raise InputError(f"{relative} names dataset {plan.dataset_id!r} and version {plan.plan_version!r}")
    return plan, hashlib.sha256(raw).hexdigest(), relative


def _field_mapping(layout: StudyPaths, dataset_id: str) -> StudyMapping:
    try:
        return read_study_mapping(layout.study_dir(dataset_id) / _FIELD_MAPPING_FILE)
    except StudyMappingError as exc:
        raise InputError("Field_Mapping invalid: " + "; ".join(exc.problems)) from exc
    except OSError as exc:
        raise InputError(f"the Field_Mapping cannot be read ({type(exc).__name__})") from exc


def _processed_dir(layout: StudyPaths, dataset_id: str) -> Path:
    return layout.data / "processed" / check_dataset_id(dataset_id)


def _check_status(report: Mapping[str, Any], key: str, name: str) -> bool:
    checks = report.get("checks")
    if not isinstance(checks, list):
        return False
    return any(isinstance(c, dict) and c.get(key) == name and c.get("status") == "pass" for c in checks)


def _raw_files_verified(processed: Path, dataset_id: str) -> bool:
    """True when the loader recorded that every Raw_File matched its pin. A missing file is an input error."""
    report = _read_json_object(processed / _LOAD_CHECKS_FILE)
    return report.get("dataset_id") == dataset_id and _check_status(report, "id", _RAW_CHECK_ID)


def _mapping_check_passed(processed: Path) -> bool:
    path = processed / _VALIDATION_REPORT_FILE
    if not path.is_file():
        return False
    return _check_status(_read_json_object(path), "name", _MAPPING_CHECK_NAME)


# R22.3: every sample file of helpsteer3 carries this label. Other datasets' sample files are unchanged.
SAMPLE_FILE_LABELS: Mapping[str, str] = {"helpsteer3": HELPSTEER3_LABEL}


def sample_identity(processed: Path, dataset_id: str) -> dict[str, Any]:
    """Extra keys of a Task_Sample whose task IDs are Derived_Task_IDs, and the label a dataset requires.

    Empty for every dataset whose load uses source task IDs and needs no label, so their sample files keep their
    bytes. A Derived_Task_ID is valid only within one Revision (R6.14), so such a sample also names the Revision and
    the task ID basis; ``check_sample_revision`` refuses it against a Pin_File of another Revision.
    """
    extra: dict[str, Any] = {}
    if dataset_id in SAMPLE_FILE_LABELS:
        extra["label"] = SAMPLE_FILE_LABELS[dataset_id]
    report = _read_json_object(processed / _LOAD_CHECKS_FILE)
    bases = report.get("task_id_basis")
    if bases:
        revision = report.get("revision")
        value = revision.get("value") if isinstance(revision, dict) else None
        if not isinstance(value, str) or not value:
            raise GenerationError("the load records Derived_Task_IDs but no Revision")
        extra["revision"] = value
        extra["task_id_basis"] = bases
    return extra


def judgement_rows(shared: Table, task_ids: set[str]) -> int:
    """Number of Shared_Table rows (judgements) that belong to the given tasks."""
    if "task_id" not in shared.columns:
        return 0
    column = shared.columns.index("task_id")
    return sum(1 for row in shared.rows if row[column] in task_ids)


def check_sample_revision(sample: Mapping[str, Any], pin_revision: str) -> None:
    """Refuse a Task_Sample that names a Revision other than the Pin_File's (R6.14)."""
    named = sample.get("revision")
    if named is not None and named != pin_revision:
        raise GenerationError(f"the sample names Revision {named!r}, but the Pin_File has {pin_revision!r}")


def _require_verified_load(processed: Path, dataset_id: str) -> None:
    if not _raw_files_verified(processed, dataset_id):
        raise GenerationError("the Raw_Files are not recorded as verified against the Pin_File by the loader")


def _read_shared(layout: StudyPaths, dataset_id: str) -> Table:
    """The Shared_Table only. A simulated record in it is refused (R13.6)."""
    try:
        columns, rows = read_shared_table(_processed_dir(layout, dataset_id) / _SHARED_TABLE_FILE)
    except (LoadError, SimulatedRecordError) as exc:
        raise InputError(str(exc)) from exc
    return Table(columns, tuple(rows))


def _read_tables(layout: StudyPaths, dataset_id: str, mapping: StudyMapping) -> tuple[Table, dict[str, Table]]:
    """Shared_Table and the Linked_Tables of the mapping. No model table and no research-only file is opened."""
    processed = _processed_dir(layout, dataset_id)
    shared = _read_shared(layout, dataset_id)
    try:
        linked: dict[str, Table] = {}
        for name in sorted(mapping.linked_tables):
            path = processed / f"linked_{name}.csv"
            if path.is_file():
                linked_columns_, linked_rows = read_table(path)
                linked[name] = Table(linked_columns_, tuple(linked_rows))
    except LoadError as exc:
        raise InputError(str(exc)) from exc
    return shared, linked


def _worker_task_pairs(shared: Table) -> list[tuple[str | None, str | None]]:
    w, t = shared.columns.index("worker_id"), shared.columns.index("task_id")
    return [(row[w], row[t]) for row in shared.rows]


def _plan_meta(plan: SamplingPlan | SplitPlan, plan_sha256: str) -> dict[str, Any]:
    return {"dataset_id": plan.dataset_id, "method": plan.method, "plan_version": plan.plan_version, "plan_sha256": plan_sha256}


VOLUME_RULE_FIELDS: tuple[str, ...] = ("kind", "tie_rule", "low_max", "medium_max")


def _rule_record(rule: SplitVolumeRule) -> dict[str, Any]:
    """The Volume_Group rule as the split file records it. The bounds appear only for kind ``bounds``,
    so the file of a tercile plan keeps the bytes it had before the Split_Plan carried bounds."""
    record: dict[str, Any] = {"kind": rule.kind, "tie_rule": rule.tie_rule}
    if rule.low_max is not None or rule.medium_max is not None:
        record.update({"low_max": rule.low_max, "medium_max": rule.medium_max})
    return record


def _shortfall_rows(items: Sequence[Any]) -> list[dict[str, Any]]:
    return [{"name": s.name, "planned": s.planned, "available": s.available} for s in items]


# ---------------------------------------------------------------- task-sample generator


def generate_task_sample(
    layout: StudyPaths,
    dataset_id: str,
    plan_version: str,
    git: GitRunner,
    now: Clock,
    out_layout: StudyPaths | None = None,
) -> DriverOutcome:
    """Task_Sample, the Final_Comparison_Sample when the plan enables it, and the Sample_Generation_Record (R11, R25).

    ``out_layout`` (verification rerun only) redirects where the files are written; every input is still read from ``layout``.

    The author-reported test-item count comes only from the Dataset_Record figures with id
    ``test_item_count`` (``resolve_figures``). It is compared with the generated count and reported;
    it never changes the sampled items (R10.6, R25.16).
    """
    _check_names(dataset_id, plan_version, "sampling-")
    record = _dataset_record(layout, dataset_id)
    plan, plan_sha, plan_file = _load_plan(layout, dataset_id, plan_version, SAMPLING_PLAN_FILE, SamplingPlan)
    mapping = _field_mapping(layout, dataset_id)
    final_enabled = plan.final_comparison_sample.enabled
    spec = GenerationSpec("task_sample", dataset_id, plan_version, plan_file, plan_sha, plan.task_sample.seed, None, final_enabled)
    notes: list[str] = []

    def compute() -> dict[str, bytes]:
        try:
            validate_plan_against_mapping(plan, mapping, record)
        except SamplingPlanError as exc:
            raise InputError(f"the Sampling_Plan cannot be applied: {exc}") from exc
        _require_verified_load(_processed_dir(layout, dataset_id), dataset_id)
        shared, linked = _read_tables(layout, dataset_id, mapping)
        try:
            if dataset_id == MOBILEJUDGEBENCH_ID:
                study_dir = layout.study_dir(dataset_id)
                try:
                    scope = read_document(study_dir / "scope_decision.json", ScopeDecision)
                    pin = read_document(study_dir / "pin_file.json", PinFile)
                    eligibility = read_eligibility(_processed_dir(layout, dataset_id) / "eligibility.json")
                    pin_problems = check_pin_file(pin, scope)
                    if pin_problems:
                        raise InputError("the MobileJudgeBench Pin_File differs from its Scope_Decision")
                    verify_eligibility_sources(layout, pin, eligibility)
                    if eligibility.revision != pin.revision:
                        raise InputError("eligibility.json and the approved Pin_File name different revisions")
                    drawn = draw_eligible_task_sample(
                        build_task_records(shared, linked, plan), eligibility.eligible_ids, plan, scope
                    )
                except (DocumentError, MobileJudgeBenchEligibilityError, MobileJudgeBenchSamplingError) as exc:
                    raise InputError(f"MobileJudgeBench eligibility cannot be applied: {exc}") from exc
            else:
                drawn = draw_task_sample(eligible_tasks(shared, linked, plan), plan)
        except SamplingPlanError as exc:
            raise InputError(f"the Sampling_Plan cannot be applied: {exc}") from exc
        except SplitLeakError as exc:
            raise GenerationError(str(exc)) from exc
        meta = _plan_meta(plan, plan_sha)
        identity = sample_identity(_processed_dir(layout, dataset_id), dataset_id)
        if TASK_ID_BASIS_CONTENT_HASH in dict(identity.get("task_id_basis") or {}).values():
            # One Content_Task_ID can hold several judgements; every judgement of a selected task belongs to it.
            identity["judgement_rows"] = judgement_rows(shared, {t.task_id for t in drawn.selected})
        files = {
            TASK_SAMPLE_FILE: _json_bytes(
                {
                    **meta,
                    **identity,
                    "seed": plan.task_sample.seed,
                    "sample_size": plan.task_sample.sample_size,
                    "allocation": plan.task_sample.allocation,
                    "strata_fields": list(plan.task_sample.strata_fields),
                    "unallocated": drawn.unallocated,
                    "shortfalls": _shortfall_rows(drawn.shortfalls),
                    "tasks": [
                        {"task_id": t.task_id, "stratum": t.stratum, "has_human_reason": t.has_human_reason}
                        for t in drawn.selected
                    ],
                }
            )
        }
        notes.append(f"selected {len(drawn.selected)} tasks")
        notes.extend(f"shortfall in stratum {s.name}: planned {s.planned}, available {s.available}" for s in drawn.shortfalls)
        if final_enabled:
            final = final_comparison_items(build_task_records(shared, linked, plan), plan)
            comparisons = compare_author_counts(len(final.items), resolve_figures(record, TEST_ITEM_COUNT_FIGURE))
            files[FINAL_COMPARISON_FILE] = _json_bytes(
                {
                    **meta,
                    "final_splits": list(plan.final_comparison_sample.final_splits),
                    "author_count_available": bool(comparisons),
                    "author_count_comparisons": [c.to_json() for c in comparisons],
                    "item_count": len(final.items),
                    "items": [
                        {"task_id": t.task_id, "author_split": t.author_split, "has_human_reason": t.has_human_reason}
                        for t in final.items
                    ],
                }
            )
            notes.append(f"final comparison items {len(final.items)}")
            if not comparisons:
                notes.append("no author-reported test count is available in the Dataset_Record")
            for c in comparisons:
                verdict = "matches" if c.matches else "differs from"
                notes.append(
                    f"author-reported test count {c.reported_value} {c.unit} (version {c.version}, "
                    f"{c.definition_status}, source {c.author_source}) {verdict} the generated count {c.generated_count}"
                )
        return files

    result = run_generation(out_layout or layout, spec, git, now, compute)
    return DriverOutcome(result, tuple(notes))


# ---------------------------------------------------------------- worker-file generator


def generate_worker_files(
    layout: StudyPaths,
    dataset_id: str,
    plan_version: str,
    git: GitRunner,
    now: Clock,
    out_layout: StudyPaths | None = None,
) -> DriverOutcome:
    """Worker_Sample, Worker_Count_File and their record (R12). A group-level dataset raises ``GroupLevelStop``.

    ``out_layout`` is used only by the verification rerun: files are written there, inputs are read from ``layout``.
    """
    _check_names(dataset_id, plan_version, "sampling-")
    record = _dataset_record(layout, dataset_id)
    if isinstance(record.worker_id_basis, GroupLevelDataset):
        raise GroupLevelStop()
    route = route_from_record(record)
    plan, plan_sha, plan_file = _load_plan(layout, dataset_id, plan_version, SAMPLING_PLAN_FILE, SamplingPlan)
    mapping = _field_mapping(layout, dataset_id)
    try:
        validate_plan_against_mapping(plan, mapping, record)
    except SamplingPlanError as exc:
        raise InputError(f"the Sampling_Plan cannot be applied: {exc}") from exc
    _require_verified_load(_processed_dir(layout, dataset_id), dataset_id)
    shared, linked = _read_tables(layout, dataset_id, mapping)
    pairs = _worker_task_pairs(shared)
    if not any(is_usable_worker_id(worker) for worker, _ in pairs):
        raise GroupLevelStop()
    eligible = frozenset(t.task_id for t in eligible_tasks(shared, linked, plan))
    tallied = count_tasks(pairs, eligible)
    counts = dict(tallied.counts)
    try:
        groups = assign_volume_groups(counts, plan.volume_group_rule)
    except VolumeRuleError as exc:
        raise InputError(f"the Volume_Group rule cannot be applied: {exc}") from exc
    drawn = draw_worker_sample(counts, groups, plan)
    meta = {**_plan_meta(plan, plan_sha), "seed": plan.worker_sample.seed}
    files = {
        WORKER_SAMPLE_FILE: _json_bytes(
            {
                **meta,
                "counts": {
                    "excluded_rows": tallied.excluded_rows,
                    "workers": len(counts),
                    "shortfalls": _shortfall_rows(drawn.shortfalls),
                },
                "rows": [{"worker_id": w.worker_id, "group": w.group, "task_count": w.task_count} for w in drawn.selected],
            }
        ),
        WORKER_COUNTS_FILE: _json_bytes({**meta, "rows": [{"worker_id": w, "task_count": counts[w]} for w in sorted(counts)]}),
    }
    spec = GenerationSpec("worker_file", dataset_id, plan_version, plan_file, plan_sha, plan.worker_sample.seed, route)
    result = run_generation(out_layout or layout, spec, git, now, lambda: files)
    notes = [f"selected {len(drawn.selected)} workers of {len(counts)}", f"rows excluded for an unusable worker ID: {tallied.excluded_rows}"]
    notes.extend(f"shortfall in group {s.name}: planned {s.planned}, available {s.available}" for s in drawn.shortfalls)
    return DriverOutcome(result, tuple(notes))


# ---------------------------------------------------------------- splitter


def _counts_from_file(data: bytes, dataset_id: str) -> dict[str, int]:
    try:
        payload = json.loads(data.decode("utf-8"))
        rows = payload["rows"]
        counts = {row["worker_id"]: row["task_count"] for row in rows}
        valid = payload["dataset_id"] == dataset_id and all(isinstance(k, str) and type(v) is int for k, v in counts.items())
    except (ValueError, KeyError, TypeError) as exc:
        raise InputError("the Worker_Count_File is not in the expected shape") from exc
    if not valid or len(counts) != len(rows):
        raise InputError("the Worker_Count_File is not in the expected shape")
    return counts


def generate_worker_split(
    layout: StudyPaths,
    dataset_id: str,
    plan_version: str,
    git: GitRunner,
    now: Clock,
    out_layout: StudyPaths | None = None,
) -> DriverOutcome:
    """Dataset_Worker_Split_File and its record (R20). ``dices350`` is refused first; group-level raises ``GroupLevelStop``.

    ``out_layout`` is used only by the verification rerun: the file is written there, inputs (including the
    Worker_Count_File and its stored SHA-256 check) are read from ``layout``.
    """
    if dataset_id.strip().lower() == DICES_DATASET_ID:
        raise Dices350SplitRefused()
    _check_names(dataset_id, plan_version, "split-")
    record = _dataset_record(layout, dataset_id)
    if isinstance(record.worker_id_basis, GroupLevelDataset):
        raise GroupLevelStop()
    route = route_from_record(record)
    plan, plan_sha, plan_file = _load_plan(layout, dataset_id, plan_version, SPLIT_PLAN_FILE, SplitPlan)
    sampling, _, _ = _load_plan(layout, dataset_id, plan.sampling_plan_version, SAMPLING_PLAN_FILE, SamplingPlan)
    sampling_rule, own = sampling.volume_group_rule, plan.volume_group_rule
    for field in VOLUME_RULE_FIELDS:
        theirs, mine = getattr(sampling_rule, field), getattr(own, field)
        if theirs != mine:
            raise InputError(
                f"the Split_Plan and the Sampling_Plan carry different Volume_Group rules: "
                f"{field} is {mine!r} in the Split_Plan and {theirs!r} in the Sampling_Plan"
            )
    try:
        check_volume_rule(own)
    except VolumeRuleError as exc:
        raise InputError(f"the Volume_Group rule cannot be applied: {exc}") from exc
    counts_owner = owned_files(layout, GenerationSpec("worker_file", dataset_id, sampling.plan_version, "", "0" * 64, 0, route))
    counts_path = counts_owner.data[WORKER_COUNTS_FILE]
    spec = GenerationSpec("splitter", dataset_id, plan_version, plan_file, plan_sha, plan.seed, route)

    def compute() -> dict[str, bytes]:
        counts_bytes = verify_worker_count_file(counts_path, counts_owner.record)
        counts = _counts_from_file(counts_bytes, dataset_id)
        processed = _processed_dir(layout, dataset_id)
        workers = [worker for worker, _ in _worker_task_pairs(_read_shared(layout, dataset_id))]
        check_split_conditions(
            dataset_id,
            layout.root,
            licences_confirmed=all(e.status == "confirmed" for e in record.licence_entries),
            raw_files_verified=_raw_files_verified(processed, dataset_id),
            mapping_check_passed=_mapping_check_passed(processed),
            plan_committed=True,  # the guard of this run already refused a modified or untracked plan
            usable_worker_rows=sum(1 for w in workers if is_usable_worker_id(w)),
        )
        try:
            split = split_workers(counts, own, plan.seed, plan.odd_count_rule)
        except VolumeRuleError as exc:
            raise InputError(f"the Volume_Group rule cannot be applied: {exc}") from exc
        sides = {
            group: {"development": list(split.development[group]), "evaluation": list(split.evaluation[group])}
            for group in split.development
        }
        return {
            WORKER_SPLIT_FILE: _json_bytes(
                {
                    **_plan_meta(plan, plan_sha),
                    "seed": plan.seed,
                    "sampling_plan_version": sampling.plan_version,
                    "worker_count_file_sha256": hashlib.sha256(counts_bytes).hexdigest(),
                    "odd_count_rule": plan.odd_count_rule,
                    "volume_group_rule": _rule_record(own),
                    "group_sizes": split.group_sizes(),
                    "row_counts": asdict(row_counts(workers, split)),
                    "groups": sides,
                }
            )
        }

    result = run_generation(out_layout or layout, spec, git, now, compute)
    return DriverOutcome(result, ("split written",))


# ---------------------------------------------------------------- verification rerun (task 8.16)

_RAW_PROBLEM_CODES = {
    "missing": EXIT_INPUT,
    "size": EXIT_VERIFICATION,
    "sha256": EXIT_VERIFICATION,
    "not_file": EXIT_VERIFICATION,
    "unsafe": EXIT_REFUSED,
}
_RAW_CODE_PRECEDENCE = (EXIT_REFUSED, EXIT_VERIFICATION, EXIT_INPUT)  # worst first when kinds are mixed


def _raw_pin_entries(layout: StudyPaths, dataset_id: str) -> tuple[list[PinEntry], Path, Path]:
    """Approved Pin_File entries of the collected Raw_Files, the anchor and ``raw_root``. Reads documents only.

    Uses the same steps as ``load_study.py`` (documents, path lists, licence and Pin_File gates). A refusal
    keeps its exit code: 2 for a missing or invalid document, 3 for a gate or an unsafe anchor.
    """
    try:
        docs = read_documents(build_settings(dataset_id, layout.root, None, None))
        check_paths(docs)
        check_gates(docs)
    except Stop as stop:
        raise RawVerificationError(stop.code, f"raw files not re-verified: {stop.message}") from stop
    try:
        anchor = ensure_anchor(layout.root, False, os_inspect)
        root = raw_root(layout, dataset_id, docs.pin)
    except (UnsafeDestinationError, PinError) as exc:
        raise RawVerificationError(EXIT_REFUSED, f"raw files not re-verified: {exc}") from exc
    wanted = {f.path for f in docs.collect}
    entries = [
        PinEntry(e.path, e.url, e.size, e.sha256, e.sha256_label, e.revision, docs.pin.pin_version)
        for e in docs.pin.entries
        if e.path in wanted
    ]
    return entries, anchor, root


def verify_raw_files(layout: StudyPaths, dataset_id: str) -> None:
    """Re-verify the collected Raw_Files against the approved Pin_File (design step 2 of the rerun). Writes nothing.

    ``load_checks.json`` is not consulted. The hashing is ``download.verify_raw``. Problem kinds map to exit
    codes: missing 2; size, sha256 and not_file 4; unsafe 3. With mixed kinds the code is 3 before 4 before 2.
    Every problem file is named in the message.
    """
    entries, anchor, root = _raw_pin_entries(layout, dataset_id)
    problems = verify_raw(entries, anchor, root)
    if not problems:
        return
    codes = {_RAW_PROBLEM_CODES.get(p.kind, EXIT_VERIFICATION) for p in problems}
    code = next(c for c in _RAW_CODE_PRECEDENCE if c in codes)
    text = "; ".join(f"{p.path}: {p.kind} (expected {p.expected}, observed {p.observed})" for p in problems)
    raise RawVerificationError(code, f"Raw_Files do not match the Pin_File, nothing regenerated: {text}")


_DRIVERS: dict[GeneratorKind, Callable[..., DriverOutcome]] = {
    "task_sample": generate_task_sample,
    "worker_file": generate_worker_files,
    "splitter": generate_worker_split,
}


@dataclass(frozen=True)
class RerunResult:
    """Outcome for one regenerated data file. ``problems`` is empty exactly when the file matches.

    ``expected_sha256`` is the value stored in the existing record entry, ``regenerated_sha256`` the value
    of the file regenerated in the temporary folder, ``disk_sha256`` the value of the existing output file
    (``None`` when it is missing).
    """

    file: str
    path: str
    expected_sha256: str | None
    regenerated_sha256: str
    disk_sha256: str | None
    problems: tuple[str, ...]

    @property
    def matches(self) -> bool:
        return not self.problems


def _sha_or_none(path: Path) -> tuple[bytes | None, str | None]:
    try:
        data = path.read_bytes()
    except OSError:
        return None, None
    return data, hashlib.sha256(data).hexdigest()


def _compare_file(rel: str, regenerated: bytes, disk_path: Path, record: GenerationRecord | None, record_rel: str) -> RerunResult:
    name = disk_path.name
    new_sha = hashlib.sha256(regenerated).hexdigest()
    disk_bytes, disk_sha = _sha_or_none(disk_path)
    entry = record.entry_for(name) if record is not None else None
    problems: list[str] = []
    if disk_bytes is None:
        problems.append(f"{rel}: the existing file is missing (expected sha256 {new_sha}, observed missing)")
    elif disk_bytes != regenerated:
        problems.append(f"{rel}: bytes differ (expected sha256 {new_sha}, observed {disk_sha})")
    if entry is None:
        problems.append(f"{rel}: no record entry in {record_rel} (expected sha256 {new_sha}, observed missing)")
    elif entry.sha256 != new_sha:
        problems.append(f"{rel}: record differs (expected sha256 {entry.sha256}, observed {new_sha})")
    return RerunResult(name, rel, entry.sha256 if entry else None, new_sha, disk_sha, tuple(problems))


def verify_generation(
    kind: GeneratorKind,
    layout: StudyPaths,
    git: GitRunner,
    dataset_id: str,
    plan_version: str,
    now: Clock,
) -> list[RerunResult]:
    """Regenerate one plan version in a temporary folder and compare it with the files on disk (R12.26).

    The same guard as a generation run applies (inside the driver). The files are written only to a
    folder made by ``tempfile.mkdtemp`` outside the repository, which is deleted in ``finally``. Records
    are read from disk as they are, and git is never asked whether they are committed. Nothing in the
    repository is created or changed. A mismatch is reported in the results and the caller decides the
    exit code. For the splitter the Worker_Count_File check
    of R20.29 runs first, inside the driver.

    Before anything is regenerated, and before the temporary folder exists, the Raw_Files are re-verified
    against the Pin_File with ``verify_raw_files`` (design step 2). A failure raises
    ``RawVerificationError`` and nothing is written or created.
    """
    driver = _DRIVERS[kind]
    verify_raw_files(layout, dataset_id)
    temp = Path(tempfile.mkdtemp(prefix="aa-rerun-")).resolve()
    try:
        if temp.is_relative_to(layout.root.resolve()):
            raise GenerationError("the temporary folder lies inside the repository, so the rerun is refused")
        outcome = driver(layout, dataset_id, plan_version, git, now, StudyPaths(temp))
        record_rel = outcome.result.record_path.relative_to(temp).as_posix()
        disk_record_path = layout.root / record_rel
        try:
            record: GenerationRecord | None = read_record(disk_record_path) if disk_record_path.is_file() else None
        except RecordError as exc:
            raise GenerationError(f"the existing record {record_rel} cannot be used: {exc}") from exc
        results = []
        for path in outcome.result.data_paths:
            rel = path.relative_to(temp).as_posix()
            results.append(_compare_file(rel, path.read_bytes(), layout.root / rel, record, record_rel))
        return results
    finally:
        shutil.rmtree(temp, ignore_errors=True)
