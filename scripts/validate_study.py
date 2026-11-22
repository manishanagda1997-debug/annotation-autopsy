"""Validate one study dataset: run every check, write the working reports, publish on a clean full pass.

The study-dataset version of ``validate_dices.py`` (design C7, task 7.7). It reads no network and
never opens a research-only file or any demographic field.

Order
-----
1. read the Dataset_Record, Scope_Decision, Pin_File and Field_Mapping (missing or invalid: exit 2);
2. ``check_path_set``, the licence gate and ``check_pin_file`` (a refusal: exit 3);
3. the anchor check with creation switched off (a link or a missing ``data/raw/`` directory: exit 3);
4. the loader output ``load_checks.json`` must exist (missing: exit 2);
5. every collected Raw_File must exist in the existing raw directory (a missing file: exit 2) and
   match the pinned size and SHA-256 (a difference: exit 4). These are the same meanings as in
   ``load_study.py``;
6. run the whole catalogue; a check that raises becomes ``fail``;
7. fingerprint the Raw_Files and ``load_checks.json`` again (a change during the run: exit 4);
8. write the working JSON and Markdown reports, always, whatever the statuses are;
9. exit 1 if any check failed;
10. otherwise collect the identity and publish the Evidence_Summary through the gate. A refusal
    (dirty tree, unverified input, git failure, fixture run) leaves the evidence folder untouched
    and exits 3.

When a Raw_File is missing, differs from the pin, or changes during the run, the existing working
reports of the dataset are removed so that an older report cannot look current. The evidence
folder is not touched on these paths.

The second fingerprint check is an extra safeguard. It detects a change between the first and
second fingerprints. It does not rule out a change made and reverted between them, or one made
after the second check.

Command line
------------
``--dataset-id ID``   required
``--root DIR``        repository root (default: the real one)
``--pin-file FILE``   default ``<root>/data/study_datasets/<id>/pin_file.json``
``--mapping FILE``    default ``<root>/data/study_datasets/<id>/field_mapping.md``
``--fixture-run``     run the checks but never publish (exit 3 after a clean pass)

Exit codes: 0 all checks passed and evidence published; 1 a check failed; 2 an input is missing
or invalid; 3 a gate refused (licence, pin file, anchor, or publishing); 4 a Raw_File differs
from its pin or changed during validation.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.evidence import EvidenceError  # noqa: E402
from annotation_autopsy.ingest.fileio import sha256_file  # noqa: E402
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult  # noqa: E402
from annotation_autopsy.ingest.study.checks.catalogue import (  # noqa: E402
    build_full_catalogue,
    run_catalogue,
    working_exit_code,
    working_report_paths,
    write_working_report,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext  # noqa: E402
from annotation_autopsy.ingest.study.checks.generic import suspicious_value_counts  # noqa: E402
from annotation_autopsy.ingest.study.identity import (  # noqa: E402
    GitRunner,
    StudyIdentity,
    collect_study_identity,
    input_problems_study,
    make_git_runner,
)
from annotation_autopsy.ingest.identity import utc_now  # noqa: E402
from annotation_autopsy.ingest.study.docs import PinEntry  # noqa: E402
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.pinning import raw_root  # noqa: E402
from annotation_autopsy.ingest.study.publish import PublishRefused, publish_study_evidence  # noqa: E402
from annotation_autopsy.ingest.study.snapshot import Inspector, os_inspect  # noqa: E402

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

EXIT_CHECK_FAILED = 1
LOAD_CHECKS_NAME = "load_checks.json"

Fingerprint = tuple[int, str]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="validate_study.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--pin-file", type=Path)
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--fixture-run", action="store_true")
    return parser


def fingerprint(path: Path) -> Fingerprint:
    """Size and SHA-256 of a file."""
    return path.stat().st_size, sha256_file(path)


def collected_entries(docs: Documents) -> list[PinEntry]:
    """Pin_File entries of the collected files, in the order of the Scope_Decision."""
    by_path = {e.path: e for e in docs.pin.entries}
    return [by_path[f.path] for f in docs.collect if f.path in by_path]


def pin_problems(base: Path, entries: Sequence[PinEntry]) -> tuple[list[str], list[str]]:
    """(missing files, files that differ from the pin) among the collected Raw_Files."""
    missing: list[str] = []
    differing: list[str] = []
    for entry in entries:
        path = base.joinpath(*entry.path.split("/"))
        if not path.is_file():
            missing.append(entry.path)
        elif fingerprint(path) != (entry.size, entry.sha256):
            differing.append(entry.path)
    return missing, differing


def watched_files(base: Path, entries: Sequence[PinEntry], processed: Path) -> dict[str, Path]:
    """Files whose fingerprints must not change while the checks run."""
    files = {f"Raw_File {e.path}": base.joinpath(*e.path.split("/")) for e in entries}
    files["load checks"] = processed / LOAD_CHECKS_NAME
    return files


def take_fingerprints(files: Mapping[str, Path]) -> dict[str, Fingerprint | None]:
    """Fingerprint of each file, or None when it cannot be read."""
    taken: dict[str, Fingerprint | None] = {}
    for label, path in files.items():
        try:
            taken[label] = fingerprint(path)
        except OSError:
            taken[label] = None
    return taken


def changed_inputs(files: Mapping[str, Path], initial: Mapping[str, Fingerprint | None]) -> list[str]:
    """Labels of the files whose fingerprint now differs from the initial one."""
    return [label for label, first in initial.items() if take_fingerprints({label: files[label]})[label] != first]


def invalidate_working_reports(paths: StudyPaths, dataset_id: str) -> list[Path]:
    """Remove the working JSON and Markdown reports, if present. Nothing else is touched."""
    removed = []
    for path in working_report_paths(paths, dataset_id):
        if path.is_file():
            path.unlink()
            removed.append(path)
    return removed


def _stop_without_report(paths: StudyPaths, dataset_id: str, problem: str, code: int) -> Stop:
    removed = invalidate_working_reports(paths, dataset_id)
    note = " Existing working reports removed." if removed else ""
    return Stop(code, f"{problem}. No report written.{note}")


def _context(s: Settings, docs: Documents, base: Path, processed: Path) -> StudyCheckContext:
    return StudyCheckContext(s.dataset_id, docs.record, docs.scope, docs.pin, docs.mapping, base, processed)


def _run_checks(s: Settings, docs: Documents, base: Path, processed: Path) -> list[StudyCheckResult]:
    try:
        specs = build_full_catalogue(s.dataset_id)
    except ValueError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    return run_catalogue(specs, _context(s, docs, base, processed))


def _verify_inputs(paths: StudyPaths, s: Settings, entries: Sequence[PinEntry], base: Path, processed: Path) -> None:
    if not (processed / LOAD_CHECKS_NAME).is_file():
        raise Stop(EXIT_INVALID, f"missing input: {processed / LOAD_CHECKS_NAME}")
    missing, differing = pin_problems(base, entries)
    if missing:
        raise _stop_without_report(paths, s.dataset_id, "Raw_File missing: " + ", ".join(ascii(p) for p in missing), EXIT_INVALID)
    if differing:
        text = "Raw_File differs from the pin: " + ", ".join(ascii(p) for p in differing)
        raise _stop_without_report(paths, s.dataset_id, text, EXIT_MISMATCH)


def _write_reports(paths: StudyPaths, s: Settings, results: Sequence[StudyCheckResult], processed: Path) -> None:
    json_path, md_path = working_report_paths(paths, s.dataset_id)
    write_working_report(results, json_path, md_path, suspicious_value_counts(processed))
    failed = [r.name for r in results if r.status == "fail"]
    print(f"{len(results)} checks: {len(results) - len(failed)} passed, {len(failed)} failed. Working reports in {json_path.parent}.")
    if failed:
        print("FAILED " + ", ".join(failed))


def _identity(
    s: Settings, docs: Documents, entries: Sequence[PinEntry], base: Path, git: GitRunner, now: Callable[[], datetime]
) -> tuple[StudyIdentity | None, list[str]]:
    try:
        identity = collect_study_identity(s.dataset_id, docs.pin.revision, entries, base, git, now)
    except (EvidenceError, subprocess.CalledProcessError, OSError) as exc:
        return None, [f"identity could not be collected: {exc}"]
    return identity, input_problems_study(identity, entries)


def _publish(
    s: Settings, docs: Documents, results: Sequence[StudyCheckResult], entries: Sequence[PinEntry], base: Path,
    git: GitRunner, now: Callable[[], datetime], fixture_run: bool,
) -> int:
    identity, issues = _identity(s, docs, entries, base, git, now)
    if identity is None:
        for reason in issues:
            print(f"NOT PUBLISHED {reason}")
        return EXIT_GATE
    try:
        publish_study_evidence(s.root, docs.record, results, identity, issues, git, fixture_run=fixture_run)
    except PublishRefused as refused:
        for reason in refused.reasons:
            print(f"NOT PUBLISHED {reason}")
        return EXIT_GATE
    except EvidenceError as exc:
        print(f"NOT PUBLISHED {exc}")
        return EXIT_GATE
    print(f"PUBLISHED evidence summary for {s.dataset_id} at revision {identity.project_revision}")
    return EXIT_OK


def _run(
    s: Settings, inspect: Inspector, git: GitRunner | None, now: Callable[[], datetime], fixture_run: bool
) -> int:
    docs = read_documents(s)
    check_paths(docs)
    check_gates(docs)
    check_anchor(s.root, inspect)
    paths = StudyPaths(s.root)
    base = raw_root(paths, s.dataset_id, docs.pin)
    processed = paths.data / "processed" / s.dataset_id
    entries = collected_entries(docs)
    _verify_inputs(paths, s, entries, base, processed)
    files = watched_files(base, entries, processed)
    initial = take_fingerprints(files)
    results = _run_checks(s, docs, base, processed)
    changed = changed_inputs(files, initial)
    if changed:
        raise _stop_without_report(paths, s.dataset_id, "input changed during validation: " + ", ".join(changed), EXIT_MISMATCH)
    _write_reports(paths, s, results, processed)
    if working_exit_code(results, []) == EXIT_CHECK_FAILED:
        return EXIT_CHECK_FAILED
    return _publish(s, docs, results, entries, base, git or make_git_runner(s.root), now, fixture_run)


def main(
    argv: Sequence[str] | None = None,
    git: GitRunner | None = None,
    now: Callable[[], datetime] = utc_now,
    inspect: Inspector = os_inspect,
) -> int:
    """Run the script and return the exit code."""
    try:
        namespace = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_INVALID
    code = EXIT_INVALID
    try:
        settings = build_settings(namespace.dataset_id, namespace.root, namespace.pin_file, namespace.mapping)
        return _run(settings, inspect, git, now, namespace.fixture_run)
    except Stop as stop:
        code, message = stop.code, stop.message
    except Exception as exc:  # unexpected: the type name only
        message = f"unexpected failure ({type(exc).__name__})"
    print(f"ERROR {message}", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
