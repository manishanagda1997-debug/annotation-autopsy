"""Load the raw files of an approved Pin_File into ``data/processed/<id>/`` (design C5, task 6.18).

A thin wrapper around ``ingest.study.loader.load_dataset``. It reads no network and writes only
below ``<root>/data/processed/<id>/``. The research-only attribute file is written to
``<root>/data/processed/<id>/<id>_attributes_research_only.csv`` (the name is built here, in the
script, so the scans can check the real name); the loader writes it and never reads it.

Order (a refused run writes nothing; steps 1 to 5 never create ``data/``, ``data/raw/`` or output)
---------------------------------------------------------------------------------------------------
1. read the Dataset_Record, the Scope_Decision, the Pin_File and the Field_Mapping
   (missing or invalid: exit 2);
2. ``check_path_set`` on the ``collect`` paths and on the Pin_File entry paths (any problem: exit 2);
3. the licence gate ``require_cleared`` (refusal: exit 3);
4. ``check_pin_file``: the Pin_File must be approved and consistent with the Scope_Decision
   (refusal: exit 3);
5. ``ensure_anchor`` with creation switched off (a link, a missing ``data/`` or a missing
   ``data/raw/``: exit 3), then ``raw_root(pin)`` computed from ``<root>/data/raw``;
6. ``load_dataset``: it checks every raw file against its Pin_File entry before it reads a record.
   A file listed in the Pin_File but missing from an existing ``data/raw/`` is a missing input
   (exit 2). A file that is present but differs from the pinned size or SHA-256 is a verification
   mismatch (exit 4). Then it checks headers and records (a problem in the mapping, a header or a
   record: exit 2).

For ``mobilejudgebench`` only (task 18.13), before step 6 the script also builds the eligibility and reads the
archives of the committed Task_Sample: the IDs come from ``task_sample.json`` (checked against the committed
Sampling_Plan), the archives from the Dataset_Record's ``sampled_screenshot_archives`` with the path, size and
SHA-256 of their approved Pin_File entries. Only ``trajectory.json`` and ``ui_elements.json`` of the sampled
trajectories are read, with ``tarfile``, without extraction; no image member is opened. A record/pin
disagreement or an invalid sample is exit 2, an archive of another format exit 2, an archive that differs from
its pin exit 4. After step 6 the archive-read counts (``mobilejudgebench.*``) are added to the ``counts`` of
``load_checks.json`` and the shortfall IDs with their reasons to its ``mobilejudgebench_archive_read`` key.
Shortfalls are recorded, never replaced. Only counts are printed.

Command line
------------
``--dataset-id ID``   required
``--root DIR``        repository root (default: the real one); there is no ``--raw-dir`` option
``--pin-file FILE``   default ``<root>/data/study_datasets/<id>/pin_file.json``
``--mapping FILE``    default ``<root>/data/study_datasets/<id>/field_mapping.md``

Exit codes: 0 ok; 2 a document is missing or invalid, an unsafe path list, a Pin_File file missing
from an existing ``data/raw/``, a mapping, header or record problem; 3 refused by a gate (licence,
Pin_File not approved or inconsistent, link, missing ``data/`` or ``data/raw/``); 4 a raw file
differs from the pin.

A missing ``data/raw/`` directory is exit 3 (the anchor check refuses). The loader raises
``MissingRawFileError`` for a pinned file that is absent (this script maps it to exit 2) and
``RawFileError`` for a file that differs from the pin (exit 4). Any other ``LoadError`` is exit 2.

The documents, gates, path checks, anchor check, exit codes and ``Stop`` are shared with
``validate_study.py`` through ``annotation_autopsy.ingest.study.script_steps``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
import sys

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.loader import LoadError  # noqa: E402
from annotation_autopsy.ingest.study.mobilejudgebench import (  # noqa: E402
    DATASET_ID as MOBILEJUDGEBENCH_ID,
    EligibilityError,
    build_eligibility,
    write_eligibility,
)
from annotation_autopsy.ingest.study.loader import (  # noqa: E402
    LoadSummary,
    MissingRawFileError,
    RawFileError,
    load_dataset,
)
from annotation_autopsy.ingest.study.mobilejudgebench_pipeline import (  # noqa: E402
    ARCHIVE_READ_KEY,
    ArchiveMismatchError,
    MobileJudgeBenchLoadError,
    MobileJudgeBenchLoadResult,
    archive_read_counts,
    archive_read_section,
    count_image_fields,
    load_sampled_trajectories,
    sampled_archives,
)
from annotation_autopsy.ingest.study.archives import ArchiveFormatError  # noqa: E402
from annotation_autopsy.ingest.study.docs import SamplingPlan, read_document  # noqa: E402
from annotation_autopsy.ingest.fileio import write_bytes_atomic  # noqa: E402
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.pinning import PinError, raw_root  # noqa: E402
from annotation_autopsy.ingest.study.script_steps import (  # noqa: E402
    EXIT_GATE,
    EXIT_INVALID,
    EXIT_MISMATCH,
    EXIT_OK,
    Documents,
    Settings,
    Stop,
    build_settings,
    check_anchor,
    check_gates,
    check_paths,
    read_documents,
)
from annotation_autopsy.ingest.study.snapshot import Inspector, os_inspect  # noqa: E402


MOBILEJUDGEBENCH_PLAN_VERSION = "sampling-v1"
"""The Sampling_Plan version whose Task_Sample the Dataset_Record's sampled archives were recorded for (task 18.8)."""


def attributes_file_name(dataset_id: str) -> str:
    """Name of the research-only attribute file (built here, not in ``src/``)."""
    return f"{dataset_id}_attributes_research_only.csv"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="load_study.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--pin-file", type=Path)
    parser.add_argument("--mapping", type=Path)
    return parser


def _load(s: Settings, docs: Documents) -> LoadSummary:
    paths = StudyPaths(s.root)
    attributes = paths.data / "processed" / s.dataset_id / attributes_file_name(s.dataset_id)
    try:
        return load_dataset(paths, s.dataset_id, docs.mapping, docs.record, docs.scope, docs.pin, attributes_path=attributes)
    except PinError as exc:
        raise Stop(EXIT_GATE, str(exc)) from exc
    except MissingRawFileError as exc:  # before RawFileError: it is a subclass
        raise Stop(EXIT_INVALID, str(exc)) from exc
    except RawFileError as exc:
        raise Stop(EXIT_MISMATCH, str(exc)) from exc
    except LoadError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc


def sampled_trajectory_ids(paths: StudyPaths, dataset_id: str) -> list[str]:
    """Task IDs of the committed Task_Sample, checked against the committed Sampling_Plan."""
    plan_path = paths.plan_version_folder(dataset_id, MOBILEJUDGEBENCH_PLAN_VERSION) / "sampling_plan.json"
    sample_path = paths.samples_version_folder(dataset_id, MOBILEJUDGEBENCH_PLAN_VERSION) / "task_sample.json"
    try:
        plan_bytes = plan_path.read_bytes()
        plan = read_document(plan_path, SamplingPlan)
        payload = json.loads(sample_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Stop(EXIT_INVALID, "the Sampling_Plan or task_sample.json is missing or invalid") from exc
    tasks = payload.get("tasks") if isinstance(payload, dict) else None
    if not isinstance(tasks, list):
        raise Stop(EXIT_INVALID, "task_sample.json has no task list")
    if (payload.get("plan_version") != MOBILEJUDGEBENCH_PLAN_VERSION
            or payload.get("plan_sha256") != hashlib.sha256(plan_bytes).hexdigest()
            or payload.get("seed") != plan.task_sample.seed):
        raise Stop(EXIT_INVALID, "task_sample.json does not match the committed Sampling_Plan")
    ids = [task.get("task_id") for task in tasks if isinstance(task, dict)]
    if len(ids) != len(tasks) or any(type(item) is not str for item in ids) or len(ids) != len(set(ids)):
        raise Stop(EXIT_INVALID, "task_sample.json has an invalid or repeated task ID list")
    return ids  # type: ignore[return-value]


def read_sampled_archives(s: Settings, docs: Documents) -> MobileJudgeBenchLoadResult:
    """Read only the Permitted_Members of the sampled trajectories (no extraction, no image member)."""
    paths = StudyPaths(s.root)
    ids = sampled_trajectory_ids(paths, s.dataset_id)
    try:
        archives = sampled_archives(docs.pin, docs.record, ids, raw_root(paths, s.dataset_id, docs.pin))
        result = load_sampled_trajectories(archives, ids, docs.mapping)
    except PinError as exc:
        raise Stop(EXIT_GATE, str(exc)) from exc
    except ArchiveFormatError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    except ArchiveMismatchError as exc:  # before MobileJudgeBenchLoadError: it is a subclass
        raise Stop(EXIT_MISMATCH, str(exc)) from exc
    except MobileJudgeBenchLoadError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    return result


def merge_archive_read(output_dir: Path, result: MobileJudgeBenchLoadResult) -> dict[str, int]:
    """Add the archive-read counts and the shortfall section to ``load_checks.json`` (atomic rewrite)."""
    checks_path = output_dir / "load_checks.json"
    document = json.loads(checks_path.read_text(encoding="utf-8"))
    counts = archive_read_counts(result, count_image_fields(result.model_inputs))
    document.setdefault("counts", {}).update(counts)
    document[ARCHIVE_READ_KEY] = archive_read_section(result)
    data = (json.dumps(document, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    write_bytes_atomic(checks_path, data)
    return counts


def _run(s: Settings, inspect: Inspector) -> int:
    docs = read_documents(s)
    check_paths(docs)
    check_gates(docs)
    check_anchor(s.root, inspect)
    eligibility = None
    archive_read = None
    if s.dataset_id == MOBILEJUDGEBENCH_ID:
        try:
            eligibility = build_eligibility(StudyPaths(s.root), docs.pin, docs.record, docs.mapping)
        except EligibilityError as exc:
            raise Stop(EXIT_INVALID, str(exc)) from exc
        archive_read = read_sampled_archives(s, docs)
    summary = _load(s, docs)
    archive_counts = merge_archive_read(summary.output_dir, archive_read) if archive_read is not None else {}
    for name in summary.written:
        print(f"OK {name}")
    for key, value in sorted({**summary.counts, **archive_counts}.items()):
        print(f"count {key}: {value}")
    if eligibility is not None:
        write_eligibility(summary.output_dir / "eligibility.json", eligibility)
        print("OK eligibility.json")
        for code, count in sorted(eligibility.counts.reason_counts.items()):
            print(f"count eligibility.{code}: {count}")
        for name in ("annotation_rows", "unique_annotation_ids", "duplicate_annotation_rows",
                     "checksum_trajectory_ids", "checksum_only_trajectory_ids", "eligible_trajectory_ids",
                     "excluded_trajectory_ids"):
            print(f"count eligibility.{name}: {getattr(eligibility.counts, name)}")
        print(f"count eligibility.metadata_archive_member_count: {eligibility.metadata_archive_member_count}")
    return EXIT_OK


def main(argv: Sequence[str] | None = None, inspect: Inspector = os_inspect) -> int:
    """Run the script and return the exit code."""
    try:
        namespace = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_INVALID
    code = EXIT_INVALID
    try:
        settings = build_settings(namespace.dataset_id, namespace.root, namespace.pin_file, namespace.mapping)
        return _run(settings, inspect)
    except Stop as stop:
        code, message = stop.code, stop.message
    except Exception as exc:  # unexpected: the type name only
        message = f"unexpected failure ({type(exc).__name__})"
    print(f"ERROR {message}", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
