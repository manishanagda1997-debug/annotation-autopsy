"""Download the files of an approved Pin_File into ``data/raw/`` and verify them (design C3).

Every file is checked against its pinned size and SHA-256 before it reaches its final place. An
existing Raw_File is verified and never fetched again or replaced. A captured quarantine file
(``<root>/.captured/<path>``, written by ``pin_study.py capture``) that matches the approved entry
is moved into place without any network use. Bytes are stored unchanged.

Order (fail closed; a refused run creates nothing under ``data/``, so ``data/raw/`` stays absent)
------------------------------------------------------------------------------------------------
1. read the Dataset_Record, the Scope_Decision and the Pin_File with ``read_document``
   (missing or invalid: exit 2, nothing written);
2. ``check_path_set`` on the COMPLETE list of ``collect`` paths and on the Pin_File entry paths
   (any problem: exit 2, every path and rule named, nothing fetched, created or written);
3. the URL part of ``check_pin_file`` (``pin_url_problems``): every Pin_File entry URL must be https
   and pass the URL rule of R4.15 (refusal: exit 3, the entry path and the host only);
4. the licence gate ``require_cleared`` (refusal: exit 3), BEFORE any fetch object is built and
   BEFORE any existing raw file is opened (R1.3, R1.4, R1.8);
5. ``check_pin_file`` in full: the Pin_File must be ``approved``, its ``scope_version`` must equal the
   Scope_Decision's, every entry must be complete and repeat the Revision, every query URL must be
   confirmed, its ``allowed_redirect_hosts`` must equal the Scope_Decision's list (as a set after
   lower-casing), the Pin_Digest must equal the recomputed one for ``commit``, ``doi`` and
   ``content_pinned`` alike, and for ``content_pinned`` the Revision recomputed from the entries must
   equal BOTH ``revision`` and ``approval.approved_revision`` (exit 3, expected and recomputed
   values named);
6. restriction to the files that are ``collect`` in the Scope_Decision AND listed in the Pin_File
   (a pin entry outside the scope or a collect file missing from the pin: exit 3);
7. refusal of every file of an ``approval_required_for_download`` group without a recorded approval,
   naming the group (exit 3);
8. ONLY NOW ``ensure_anchor`` (the only step that may create ``data/raw/``; a link, a missing ``data/``
   or an inspection error: exit 3), then ``raw_root`` computed from ``<root>/data/raw`` (never from
   ``anchor.parent.parent``): ``data/raw/<id>/`` or, for ``content_pinned``,
   ``data/raw/<id>/snapshots/<64 hex>/``;
8b. destination preflight (inspection only; no fetch, no write, no directory): for ALL restricted entries
   ``safe_destination`` is applied to the Raw_File, its captured path (``.captured/<path>``), its
   Capture_Record path (``.captured/<path>.capture.json``) and its provenance path
   (``<path>.provenance.json``). Missing parts of a chain are accepted. If ANY is unsafe the WHOLE run is
   refused with exit 3 before the fetch is built, and every unsafe destination is listed with the dataset
   file path, the unsafe component and the reason (no URL part). Because ``ensure_anchor`` runs first, a
   preflight refusal can leave an empty ``data/raw/``; a refusal in steps 1 to 7 never creates it;
9. the fetch is built (the injected one, else ``fetch_study.default_fetch`` with
   ``RedirectPolicy(allowed_hosts=<Pin_File allowed_redirect_hosts>)``) and wrapped by
   ``make_gated_fetch``; then, per file in the Pin_File order: adopt a matching captured file,
   else ``download_one`` (which verifies an existing file and fetches only a missing one).

Command line
------------
``--dataset-id ID``   required
``--root DIR``        repository root (default: the real one); ``data/raw/`` is always ``<root>/data/raw/``.
                      There is NO ``--raw-dir`` option.
``--pin-file FILE``   default ``<root>/data/study_datasets/<id>/pin_file.json``

Output: ``OK <path>: <bytes> bytes, sha256 <hex>`` per good file, ``ERROR <path>: ...`` per failed file
(standard error). A failed file does not stop the others; all files are reported.

Exit codes (the Scripts table of the design): 0 ok; 2 a document is missing or invalid, or the path list
is unsafe or collides; 3 refused by a gate (non-https Pin_File URL, licence, unapproved or tampered
Pin_File, redirect host list that differs from the Scope_Decision's, wrong or missing Pin_Digest,
Revision that does not reproduce, approval-required group, link, missing ``data/``, escaping
destination); 4 a file differs from the pin (size or SHA-256 mismatch, existing file that differs) or
could not be retrieved, including a refused redirect (the host is named, never the path or query).

Error text: a message names the Canonical_Path and the HOST of a URL only. No URL path, query,
fragment or user information is printed. A ``FetchError`` is shown by its ``safe_message``, a
``DownloadError`` by its own text (scrubbed of the URL parts again), any other exception only by its
type name. Error texts are built outside the ``except`` block.

Provenance: ``final_host`` and ``redirect_count`` of a Provenance_Record come from the stream of an
ordinary download, or from the matching Capture_Record when a captured file is adopted
(``download.py``). No URL after redirects, signed query value or secret is recorded.

Choices where the table is silent
---------------------------------
* A retrieval failure (missing remote file, network error, a fetch that raises) uses exit 4, as in
  ``pin_study.py``.
* A destination that is unsafe at the preflight refuses the whole run (exit 3, step 8b). A destination that
  becomes unsafe AFTER the preflight is caught by the per-file checks, which stay: that file fails with
  exit 3 and does not stop the other files. When files fail
  with different codes the run ends with 3 if any file gave 3, else 4.
* An existing destination that is a folder is reported as a mismatch (exit 4).

Limitations
-----------
* No function of this script deletes or replaces an existing Raw_File. A failed download removes only
  its own temporary file and the folders that download created (``download.py``).
* No git check (limitation S14): unlike ``pin_study.py`` this script does not test that the
  Scope_Decision equals committed content. It relies on the approved Pin_File: its ``scope_version``
  must equal the Scope_Decision's and its ``allowed_redirect_hosts`` must equal the Scope_Decision's
  list. A Scope_Decision edited after approval and not committed is therefore not detected here.
* The Pin_Digest is an integrity check. It is not a signature and not an authentication of the owner:
  anyone who can edit the Pin_File can recompute the digest; the real approval is the owner's review
  and commit.
* The licence gate approves licence status only. It approves no URL and no redirect host. The redirect
  hosts come from the approved Pin_File, whose list must equal the committed Scope_Decision's list.
* The preflight narrows the R3.42 window but does not close it: the per-file checks remain and a path can
  still change between any check and the following operation.
* Requirement R3.42: every path check is followed by an operation that a concurrent process could race;
  the checks reduce the window and fail closed, they do not close it.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sys

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.study.docs import (  # noqa: E402
    DatasetRecord,
    DocumentError,
    PinFile,
    ScopeDecision,
    ScopeFile,
    read_document,
)
from annotation_autopsy.ingest.study.docs import PinEntry as PinFileEntry  # noqa: E402
from annotation_autopsy.ingest.study.download import (  # noqa: E402
    CAPTURE_SUFFIX,
    CAPTURED_DIR,
    PROVENANCE_SUFFIX,
    DownloadError,
    Fetch,
    PinEntry,
    Provenance,
    adopt_captured,
    download_one,
)
from annotation_autopsy.ingest.study.licence import (  # noqa: E402
    LicenceRefused,
    make_gated_fetch,
    require_cleared,
)
from annotation_autopsy.ingest.study.paths import StudyPaths, check_dataset_id  # noqa: E402
from annotation_autopsy.ingest.study.pinning import (  # noqa: E402
    PinError,
    check_pin_file,
    pin_url_problems,
    raw_root,
)
from annotation_autopsy.ingest.study.snapshot import (  # noqa: E402
    Inspector,
    PathProblem,
    UnsafeDestinationError,
    check_path_set,
    ensure_anchor,
    os_inspect,
    safe_destination,
)
from annotation_autopsy.ingest.study.urltext import retrieval_error_text, scrub  # noqa: E402
from fetch_study import FetchError, RedirectPolicy, default_fetch  # noqa: E402

EXIT_OK = 0
EXIT_INVALID = 2
EXIT_GATE = 3
EXIT_MISMATCH = 4

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Stop(Exception):
    """Stop the run with an exit code and a message (never contains a URL query value)."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class Settings:
    dataset_id: str
    root: Path
    pin_file: Path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="download_study.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--pin-file", type=Path)
    return parser


def _settings(ns: argparse.Namespace) -> Settings:
    try:
        check_dataset_id(ns.dataset_id)
    except ValueError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    root: Path = ns.root
    pin_file = ns.pin_file if ns.pin_file is not None else StudyPaths(root).study_dir(ns.dataset_id) / "pin_file.json"
    return Settings(ns.dataset_id, root, pin_file)


def _show(path: str) -> str:
    """Printable text of a path: plain when it is printable ASCII, else escaped."""
    return path if path.isascii() and path.isprintable() else ascii(path)


# ---------------------------------------------------------------- step 1: documents


@dataclass(frozen=True)
class Documents:
    record: DatasetRecord
    scope: ScopeDecision
    pin: PinFile
    collect: tuple[ScopeFile, ...]


def _read_documents(s: Settings) -> Documents:
    folder = StudyPaths(s.root).study_dir(s.dataset_id)
    try:
        record = read_document(folder / "dataset_record.json", DatasetRecord)
        scope = read_document(folder / "scope_decision.json", ScopeDecision)
        pin = read_document(s.pin_file, PinFile)
    except DocumentError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    if record.dataset_id != s.dataset_id:
        raise Stop(EXIT_INVALID, f"Dataset_Record names dataset {ascii(record.dataset_id)}, not {ascii(s.dataset_id)}")
    collect = tuple(f for f in scope.files if f.role == "collect")
    if not collect:
        raise Stop(EXIT_INVALID, "the Scope_Decision collects no file")
    return Documents(record, scope, pin, collect)


# ---------------------------------------------------------------- steps 2 and 3: paths and anchor


def _describe_problem(problem: PathProblem) -> str:
    text = f"path {problem.path}: rule {problem.rule}"
    if problem.segment is not None:
        text += f", segment {problem.segment}"
    if problem.other_path is not None:
        text += f", other path {problem.other_path}"
    return text


def _check_paths(docs: Documents) -> None:
    problems = [("collect list", p) for p in check_path_set([f.path for f in docs.collect])]
    problems += [("Pin_File entries", p) for p in check_path_set([e.path for e in docs.pin.entries])]
    if problems:
        text = "; ".join(f"{where}: {_describe_problem(p)}" for where, p in problems)
        raise Stop(EXIT_INVALID, f"unsafe or colliding paths, nothing fetched or written: {text}")


def _ensure_anchor(root: Path, inspect: Inspector) -> Path:
    try:
        return ensure_anchor(root, True, inspect)
    except UnsafeDestinationError as exc:
        raise Stop(EXIT_GATE, str(exc)) from exc


# ---------------------------------------------------------------- steps 3 to 7: gates


def _check_urls(pin: PinFile) -> None:
    """Step 3: every Pin_File URL is https and passes the URL rule (R4.15). Names the entry and the host only."""
    problems = pin_url_problems(pin)
    if problems:
        raise Stop(EXIT_GATE, "Pin_File URL refused, nothing fetched or written: " + "; ".join(problems))


def _gate(docs: Documents) -> None:
    try:
        require_cleared(docs.record, docs.scope, [f.path for f in docs.collect])
    except LicenceRefused as exc:
        raise Stop(EXIT_GATE, f"licence gate refused: {exc}") from exc


def _check_pin(docs: Documents) -> None:
    problems = check_pin_file(docs.pin, docs.scope)
    if problems:
        raise Stop(EXIT_GATE, "Pin_File refused, nothing fetched: " + "; ".join(problems))


def _restrict(collect: Sequence[ScopeFile], pin: PinFile) -> list[PinFileEntry]:
    """Pin entries of the files that are ``collect`` in the scope AND listed in the pin, in the pin order (R3.8).

    A pin entry outside the collect list or a collect file without an entry is a refusal, never skipped.
    """
    wanted = {f.path for f in collect}
    listed = [e.path for e in pin.entries]
    problems = [f"Pin_File entry {ascii(p)} is not a collect file of the Scope_Decision" for p in listed if p not in wanted]
    problems += [f"collect file {ascii(p)} has no Pin_File entry" for p in sorted(wanted) if p not in listed]
    if problems:
        raise Stop(EXIT_GATE, "; ".join(problems))
    return list(pin.entries)


def _refuse_unapproved_groups(collect: Sequence[ScopeFile]) -> None:
    """Refuse every file of an ``approval_required_for_download`` group without a recorded approval (R3.11, R23.10)."""
    pending = [f for f in collect if f.approval_required_for_download and f.approval is None]
    if pending:
        text = "; ".join(
            f"group {ascii(f.group)}: file {ascii(f.path)} needs a recorded approval before any byte is retrieved"
            for f in pending
        )
        raise Stop(EXIT_GATE, text)


# ---------------------------------------------------------------- steps 8 and 9: raw root and files


def _download_entries(pin: PinFile, restricted: Sequence[PinFileEntry]) -> list[PinEntry]:
    return [
        PinEntry(e.path, e.url, e.size, e.sha256, e.sha256_label, e.revision, pin.pin_version) for e in restricted
    ]


def _raw_root(root: Path, dataset_id: str, pin: PinFile) -> Path:
    """``raw_root`` computed from the repository root (``<root>/data/raw/...``), never from the anchor path."""
    try:
        return raw_root(StudyPaths(root), dataset_id, pin)
    except PinError as exc:
        raise Stop(EXIT_GATE, str(exc)) from exc


def _destinations(path: str) -> tuple[tuple[str, str], ...]:
    """The four destinations of one entry: (kind, canonical path below the root)."""
    captured = f"{CAPTURED_DIR}/{path}"
    return (
        ("raw file", path),
        ("captured file", captured),
        ("capture record", captured + CAPTURE_SUFFIX),
        ("provenance record", path + PROVENANCE_SUFFIX),
    )


def _preflight(entries: Sequence[PinEntry], anchor: Path, root: Path, inspect: Inspector) -> None:
    """Step 8b: check ALL destinations of ALL restricted entries before anything is fetched or written.

    Inspection only: nothing is created, written or fetched. Every unsafe destination is listed with
    the dataset file path, the unsafe component and the reason; no URL part is printed.
    """
    unsafe: list[str] = []
    for entry in entries:
        for kind, relative in _destinations(entry.path):
            problem: UnsafeDestinationError | None = None
            try:
                safe_destination(anchor, root, relative, inspect)
            except UnsafeDestinationError as exc:
                problem = exc
            if problem is not None:
                unsafe.append(f"file {_show(entry.path)} ({kind}): component {problem.path}, reason {problem.reason}")
    if unsafe:
        raise Stop(EXIT_GATE, "destination preflight refused the whole run, nothing fetched or written: " + "; ".join(unsafe))


def _policy(hosts: Sequence[str]) -> RedirectPolicy:
    """The redirect policy of the approved Pin_File list (already equal to the Scope_Decision's)."""
    problem: str | None = None
    policy: RedirectPolicy | None = None
    try:
        policy = RedirectPolicy(allowed_hosts=tuple(hosts))
    except ValueError as exc:
        problem = f"invalid redirect host pattern: {exc}"
    if policy is None:
        raise Stop(EXIT_GATE, str(problem))
    return policy


def _real_fetch(policy: RedirectPolicy) -> Fetch:
    """The real retrieval of ``fetch_study`` with ``policy``; ``default_fetch`` is looked up when a file is fetched."""

    def fetch(url: str) -> Iterable[bytes]:
        return default_fetch(url, policy=policy)

    return fetch


def _gated_fetch(injected: Fetch | None, entries: Sequence[PinEntry], hosts: Sequence[str] = ()) -> Fetch:
    """Build the fetch. Called only after every check has passed; it reaches the URLs of the pinned files only.

    The real retrieval applies ``RedirectPolicy(allowed_hosts=hosts)``. An injected fetch (tests) bypasses it.
    """
    base: Fetch = injected if injected is not None else _real_fetch(_policy(hosts))
    return make_gated_fetch(base, {e.path: e.url for e in entries})


def _one_file(
    entry: PinEntry, anchor: Path, root: Path, fetch: Fetch, now: Clock, inspect: Inspector
) -> Provenance:
    captured = safe_destination(anchor, root, f"{CAPTURED_DIR}/{entry.path}", inspect)
    record = adopt_captured(entry, anchor, root, captured, now, inspect)
    if record is not None:
        return record
    return download_one(entry, anchor, root, fetch, now, inspect)


def _failure(entry: PinEntry, exc: Exception) -> tuple[int, str]:
    """Exit code and printable text of a failed file. Host and Canonical_Path only; never ``repr`` or a foreign ``str``."""
    name = _show(entry.path)
    if isinstance(exc, UnsafeDestinationError):
        return EXIT_GATE, f"ERROR {name}: destination refused ({exc.reason}): {exc.path}"
    if isinstance(exc, DownloadError):
        return EXIT_MISMATCH, f"ERROR {name}: {scrub(str(exc), entry.url)}"
    if isinstance(exc, FetchError):
        return EXIT_MISMATCH, f"ERROR {retrieval_error_text(entry.path, entry.url, exc)}"
    return EXIT_MISMATCH, f"ERROR {name}: failed ({type(exc).__name__})"


def _download_all(
    entries: Sequence[PinEntry], anchor: Path, root: Path, fetch: Fetch, now: Clock, inspect: Inspector
) -> int:
    codes: set[int] = set()
    for entry in entries:
        record: Provenance | None = None
        failure: tuple[int, str] | None = None
        try:
            record = _one_file(entry, anchor, root, fetch, now, inspect)
        except Exception as exc:  # the text is built here, printed after the block
            failure = _failure(entry, exc)
        if failure is not None:
            codes.add(failure[0])
            print(failure[1], file=sys.stderr)
        elif record is not None:
            print(f"OK {_show(entry.path)}: {record.observed_size} bytes, sha256 {record.observed_sha256}")
    if EXIT_GATE in codes:
        return EXIT_GATE
    return EXIT_MISMATCH if codes else EXIT_OK


# ---------------------------------------------------------------- main


def _run(s: Settings, injected: Fetch | None, now: Clock, inspect: Inspector) -> int:
    docs = _read_documents(s)
    _check_paths(docs)
    _check_urls(docs.pin)
    _gate(docs)
    _check_pin(docs)
    restricted = _restrict(docs.collect, docs.pin)
    _refuse_unapproved_groups(docs.collect)
    anchor = _ensure_anchor(s.root, inspect)  # the only step that may create data/raw/
    root = _raw_root(s.root, s.dataset_id, docs.pin)
    entries = _download_entries(docs.pin, restricted)
    _preflight(entries, anchor, root, inspect)  # step 8b: before the fetch is built, nothing is written
    fetch = _gated_fetch(injected, entries, docs.pin.allowed_redirect_hosts)
    return _download_all(entries, anchor, root, fetch, now, inspect)


def main(
    argv: Sequence[str] | None = None,
    fetch: Fetch | None = None,
    now: Clock = utc_now,
    inspect: Inspector = os_inspect,
) -> int:
    """Run the script and return the exit code. ``fetch`` is an injected retrieval function (tests)."""
    try:
        namespace = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_INVALID
    code = EXIT_MISMATCH
    message: str
    try:
        return _run(_settings(namespace), fetch, now, inspect)
    except Stop as stop:
        code, message = stop.code, stop.message
    except Exception as exc:  # unexpected: the type name only, never the exception text
        message = f"unexpected failure ({type(exc).__name__})"
    print(f"ERROR {message}", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
