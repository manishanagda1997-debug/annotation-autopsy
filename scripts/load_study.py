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
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.pinning import PinError  # noqa: E402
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


def _run(s: Settings, inspect: Inspector) -> int:
    docs = read_documents(s)
    check_paths(docs)
    check_gates(docs)
    check_anchor(s.root, inspect)
    eligibility = None
    if s.dataset_id == MOBILEJUDGEBENCH_ID:
        try:
            eligibility = build_eligibility(StudyPaths(s.root), docs.pin, docs.record, docs.mapping)
        except EligibilityError as exc:
            raise Stop(EXIT_INVALID, str(exc)) from exc
    summary = _load(s, docs)
    for name in summary.written:
        print(f"OK {name}")
    for key, value in sorted(summary.counts.items()):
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
