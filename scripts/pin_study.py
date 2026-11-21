"""Pin a study dataset: read listings and checksum files, or capture files once, and write a PROPOSED Pin_File.

Modes
-----
``list``     Reads ONLY the checksum files named in the sources file (through the licence-gated
             fetch), decides the route of every collected file and prints a report. A proposed
             Pin_File is written only when EVERY collected file already has an accepted published
             SHA-256 and a size AND the revision kind is not ``content_pinned``. Otherwise nothing
             is written and the report names the files that need ``capture``. List mode never
             calls ``ensure_anchor`` and never creates ``data/`` or ``data/raw/``.
``capture``  Retrieves each file that needs it once (ALL files for ``content_pinned``) into a
             quarantine folder, computes size and SHA-256 while streaming, writes a Capture_Record
             beside each captured file (``final_host``, ``redirect_count``, ``size``, ``sha256``)
             and writes a proposed Pin_File. ``commit`` and ``doi`` datasets:
             ``data/raw/<id>/.captured/<path>``. ``content_pinned``:
             ``data/raw/<id>/snapshots/.pending-<pin_version>/.captured/<path>``, then ONE guarded
             rename to ``data/raw/<id>/snapshots/<64 hex of the Revision>/`` (the ``.captured/``
             folder stays inside).
``digest``   ``--mode digest --pin-file FILE`` (R3.51). Prints the Pin_Digest (``pin_digest``) of a
             Pin_File whose approval metadata the owner has filled in. Read-only: it reads that one
             file, writes nothing, makes no fetch, runs no git command, creates no anchor and does
             not read the Scope_Decision. ``--dataset-id`` is still required (and checked); the
             other pin options are not required and are ignored. An unreadable or invalid file
             is exit 2. It never approves anything and never writes the digest into the file.

The Pin_File status is always ``proposed`` with an empty approval block. Its
``allowed_redirect_hosts`` list is copied exactly from the committed Scope_Decision (R3.45). The
owner approves the Pin_File in a commit; this script never approves anything.

Order (modes ``list`` and ``capture``; a refused run creates nothing under ``data/``)
-------------------------------------------------------------------------------------
1. read the Dataset_Record, the Scope_Decision (host patterns validated) and the sources file
   (invalid: exit 2, nothing written);
2. committed-Scope_Decision check (``gitstate.scope_is_committed``; not committed, untracked,
   git unavailable: exit 3 naming the file); it runs before any fetch and any write;
3. the ``--out`` check (an existing file: exit 2);
4. ``check_path_set`` on the COMPLETE ``collect`` list (any problem: exit 2);
5. the URL checks on EVERY URL of the sources file: ``https_url_problem`` first (non-https or
   otherwise invalid: exit 2), then ``check_url_has_no_token`` (``token_suspected``: exit 3);
6. the licence gate (``require_cleared``: exit 3), then, in capture mode, the check of the
   ``approval_required_for_download`` groups (exit 3);
7. ONLY THEN, in capture mode only, ``ensure_anchor`` (the only step that may create
   ``data/raw/``; a link or a missing ``data/``: exit 3);
8. the fetch is built (the injected one, else ``fetch_study.default_fetch`` with
   ``RedirectPolicy(allowed_hosts=<Scope_Decision allowed_redirect_hosts>)``) and wrapped by
   ``make_gated_fetch`` so it can reach only the URLs of cleared files.

Command line
------------
``--dataset-id ID``                 required
``--mode list|capture|digest``      required
``--pin-file FILE``                 required for ``digest``, refused in the other modes
``--root DIR``                      repository root (default: the real one); ``data/raw/`` is always
                                    ``<root>/data/raw/``. There is NO ``--raw-dir`` option.
``--sources FILE``                  required for list and capture; input only, never written
``--revision-kind commit|doi|content_pinned``   required for list and capture
``--revision TEXT``                 required for commit and doi, forbidden for content_pinned
``--pin-version TEXT``              required for list and capture (letters, digits, ``.``, ``_``, ``-``)
``--revision-note TEXT``            required for content_pinned
``--captured-by TEXT``              required for list and capture (recorded in the ``capture`` block)
``--out FILE``                      default ``<root>/data/study_datasets/<id>/pin_file.json``; an
                                    existing file is NEVER overwritten (exit 2): a new capture needs a
                                    new ``--pin-version`` and a new ``--out``

Exit codes: 0 ok; 2 input missing or invalid, non-https or invalid URL, unsafe or colliding path
list, existing ``--out``, unreadable Pin_File in digest mode; 3 refused by a gate (Scope_Decision
not committed, licence, approval-required group, ``token_suspected`` URL, link or missing
``data/``, duplicate snapshot); 4 identifier conflict, bytes that contradict a published value,
a retrieval failure or a refused redirect (the host is named, never the path or query).

Error text: a message names the Canonical_Path and the HOST of a URL only. No URL path, query,
fragment or user information is printed. A ``FetchError`` is shown by its ``safe_message``; any
other exception only by its type name.

Sources file (JSON, strict: every key is required, unknown keys are refused)
-----------------------------------------------------------------------------
{"files": [{"path": "<Canonical_Path>", "url": "<exact URL>", "size": <int|null>,
            "identifiers": [{"type": "lfs_sha256|git_blob_id|xet_hash|author_sha256_file",
                             "value": "<hex>"}],
            "unclassified": [{"kind": "...", "value": "..."}]}],
 "checksum_files": [{"url": "<URL>", "covers": ["<path>", ...]}]}

Every ``collect`` path of the Scope_Decision has exactly one entry in ``files`` and no other entry
exists. URLs are used byte for byte and never rewritten. A checksum file lists ``<64 hex>  <path>``
or ``<64 hex> *<path>`` lines; its values become ``author_sha256_file`` identifiers of the paths
in ``covers``. There is NO redirect-host key: the redirect host list comes only from the committed
Scope_Decision, and a key with such a name is an unknown key and is refused (R3.53).

The sources file is a pin-time input and never an approval. Its sizes and identifiers are claims
made at pin time. It is uncommitted by default (``.gitignore`` is edited in task 5.15). It may be
committed only when ALL of these hold: every URL in it has no query and no fragment; it holds no
credential; it holds no signed URL and no other sensitive query value; the owner has reviewed it.
Credentials, signed URLs and sensitive query values are never committed anywhere.

Limitations
-----------
* The committed-Scope_Decision check proves that the file equals committed content only. It does
  not show who committed it or that the owner approved it, and a file marked ``assume-unchanged``
  or ``skip-worktree`` can hide a change from it.
* The licence gate approves the Licence_Status of the collected files and nothing else. It does
  not approve any redirect host; redirects are governed only by the Scope_Decision list.
* An injected fetch (tests) bypasses the redirect policy; the real ``default_fetch`` applies it.
* ``tool_revision`` in the capture block is the fixed text ``scripts/pin_study.py`` (this script
  makes no git call of its own; the commit check is the one in ``gitstate``).
* Checksum files are read with the gated fetch (bytes, strict UTF-8, at most 4 MiB), not with
  ``fetch_study.fetch_text``, because ``fetch_text`` takes an opener and cannot be gated. The
  stream is closed on every stop.
* A retrieval failure uses exit code 4 (the Scripts table has no separate code for it).
* If writing the Pin_File fails AFTER the content-pinned rename, the new snapshot folder is not
  removed; nothing else changes. For ``commit`` and ``doi`` the captured files and their
  Capture_Records are removed.
* Requirement R3.42: every path check is followed by an operation that a concurrent process could
  race; the checks reduce the window and fail closed, they do not close it.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sys
from typing import Annotated, Literal

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator  # noqa: E402

from annotation_autopsy.ingest.study.docs import (  # noqa: E402
    DatasetRecord,
    DocumentError,
    PinCapture,
    PinFile,
    ScopeDecision,
    ScopeFile,
    read_document,
    write_document,
)
from annotation_autopsy.ingest.study.download import (  # noqa: E402
    CaptureMismatchError,
    CaptureResult,
    DownloadError,
    Fetch,
    capture_one,
    close_quietly,
    format_utc,
    rollback_captures,
)
from annotation_autopsy.ingest.study.gitstate import Runner, scope_is_committed  # noqa: E402
from annotation_autopsy.ingest.study.licence import (  # noqa: E402
    LicenceRefused,
    make_gated_fetch,
    require_cleared,
)
from annotation_autopsy.ingest.study.paths import StudyPaths, check_dataset_id  # noqa: E402
from annotation_autopsy.ingest.study.pinning import (  # noqa: E402
    SHA_IDENTIFIER_TYPES,
    CapturedFile,
    FileListing,
    PinDecision,
    PinError,
    PinSettings,
    build_proposed_pin_file,
    check_url_has_no_token,
    decide_pin_route,
    parse_checksum_file,
    pin_digest,
    revision_problem,
)
from annotation_autopsy.ingest.study.snapshot import (  # noqa: E402
    Inspector,
    ManifestError,
    PathProblem,
    SnapshotExistsError,
    UnsafeDestinationError,
    check_path_set,
    ensure_anchor,
    os_inspect,
    safe_snapshot_rename,
)
from annotation_autopsy.ingest.study.urltext import (  # noqa: E402
    https_url_problem,
    retrieval_error_text,
    safe_host,
    scrub,
)
from fetch_study import RedirectPolicy, default_fetch  # noqa: E402

EXIT_OK = 0
EXIT_INVALID = 2
EXIT_GATE = 3
EXIT_MISMATCH = 4

TOOL_REVISION = "scripts/pin_study.py"
MAX_CHECKSUM_BYTES = 4 * 1024 * 1024
CONTENT_PREFIX = "content-sha256:"
_PIN_VERSION_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9_-])?$")

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Stop(Exception):
    """Stop the run with an exit code and a message (never contains a URL path, query or user information)."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class ChecksumReadError(Exception):
    """A checksum file could not be read; ``safe_message`` is the host-only text."""

    def __init__(self, safe_message: str) -> None:
        self.safe_message = safe_message
        super().__init__(safe_message)


class _TooLarge(Exception):
    safe_message = "the checksum file is larger than the 4 MiB limit"


# ---------------------------------------------------------------- sources file


class _Src(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


Name = Annotated[str, StringConstraints(min_length=1)]


class SourceIdentifier(_Src):
    type: Literal["lfs_sha256", "git_blob_id", "xet_hash", "author_sha256_file"]
    value: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]+$")]

    @model_validator(mode="after")
    def _sha_length(self) -> SourceIdentifier:
        if self.type in SHA_IDENTIFIER_TYPES and len(self.value) != 64:
            raise ValueError(f"{self.type} value must be 64 lowercase hex characters")
        return self


class SourceUnclassified(_Src):
    kind: Name
    value: Name


class SourceFile(_Src):
    path: Name
    url: Name
    size: Annotated[int, Field(strict=True, ge=0)] | None
    identifiers: list[SourceIdentifier]
    unclassified: list[SourceUnclassified]


class ChecksumFile(_Src):
    url: Name
    covers: Annotated[list[Name], Field(min_length=1)]


class SourcesFile(_Src):
    """Pin-time input of ``pin_study.py``; never an approval (R3.53).

    Uncommitted by default. The conventional name is ``pin_sources.json``; the ``.gitignore``
    line ``data/study_datasets/*/pin_sources.json`` covers that name only, and a differently
    named file is not covered. The file may be committed only when ALL of these hold: every URL
    has no query and no fragment (``url_check`` ``no_query``); it holds no credential, no signed
    URL and no other sensitive query value; and the owner has reviewed every URL.
    Credentials, signed URLs and sensitive query values are never committed anywhere.

    Caveat: passing the token-name check does not make a URL safe to publish. ``no_query`` is
    necessary, not sufficient: a URL path can carry a key, a private bucket or project name, an
    internal host or an unlisted share link. The owner's review decides.

    There is no redirect-host key: the list comes from the Scope_Decision.
    """

    files: Annotated[list[SourceFile], Field(min_length=1)]
    checksum_files: list[ChecksumFile]


# ---------------------------------------------------------------- settings


@dataclass(frozen=True)
class Settings:
    dataset_id: str
    mode: str
    root: Path
    sources: Path | None
    revision_kind: str | None
    revision: str | None
    pin_version: str | None
    revision_note: str | None
    captured_by: str | None
    out: Path | None
    pin_file: Path | None = None


SOURCES_HELP = (
    "Sources_File (JSON), required for list and capture. A pin-time input, never an approval; "
    "input only, never written. Uncommitted by default. The conventional name is "
    "pin_sources.json; the .gitignore line data/study_datasets/*/pin_sources.json covers only "
    "that name, so a differently named file is not covered. It may be committed only if every "
    "URL has no query and no fragment (url_check no_query), it holds no credential, no signed "
    "URL and no other sensitive query value, AND the owner has reviewed every URL. "
    "Credentials, signed URLs and sensitive query values are never committed anywhere. "
    "Caveat: passing the token-name check does not make a URL safe to publish. no_query is "
    "necessary, not sufficient: a URL path can carry a key, a private bucket or project name, "
    "an internal host or an unlisted share link. The owner's review decides."
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pin_study.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--mode", required=True, choices=("list", "capture", "digest"))
    parser.add_argument("--pin-file", type=Path)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--sources", type=Path, help=SOURCES_HELP)
    parser.add_argument("--revision-kind", choices=("commit", "doi", "content_pinned"))
    parser.add_argument("--revision")
    parser.add_argument("--pin-version")
    parser.add_argument("--revision-note")
    parser.add_argument("--captured-by")
    parser.add_argument("--out", type=Path)
    return parser


def _require_options(ns: argparse.Namespace) -> None:
    names = {"sources": "--sources", "revision_kind": "--revision-kind", "pin_version": "--pin-version",
             "captured_by": "--captured-by"}
    missing = [flag for key, flag in names.items() if getattr(ns, key) is None]
    if missing:
        raise Stop(EXIT_INVALID, f"mode {ns.mode} requires: {', '.join(missing)}")
    if ns.pin_file is not None:
        raise Stop(EXIT_INVALID, "--pin-file is only for --mode digest")


def _check_settings(ns: argparse.Namespace) -> Settings:
    try:
        check_dataset_id(ns.dataset_id)
    except ValueError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    if ns.mode == "digest":
        if ns.pin_file is None:
            raise Stop(EXIT_INVALID, "--mode digest requires --pin-file FILE")
        return Settings(ns.dataset_id, "digest", ns.root, None, None, None, None, None, None, None, ns.pin_file)
    _require_options(ns)
    if not _PIN_VERSION_RE.fullmatch(ns.pin_version) or ".." in ns.pin_version:
        raise Stop(EXIT_INVALID, f"pin version {ascii(ns.pin_version)} is not a safe folder name")
    if not ns.captured_by.strip():
        raise Stop(EXIT_INVALID, "--captured-by must not be empty")
    pinned = ns.revision_kind == "content_pinned"
    if pinned and ns.revision is not None:
        raise Stop(EXIT_INVALID, "--revision is forbidden for content_pinned: the Revision is computed")
    if pinned and not (ns.revision_note or "").strip():
        raise Stop(EXIT_INVALID, "--revision-note is required for content_pinned")
    if not pinned:
        problem = revision_problem(ns.revision_kind, ns.revision)
        if problem is not None:
            raise Stop(EXIT_INVALID, problem)
    root: Path = ns.root
    out = ns.out if ns.out is not None else StudyPaths(root).study_dir(ns.dataset_id) / "pin_file.json"
    return Settings(
        dataset_id=ns.dataset_id,
        mode=ns.mode,
        root=root,
        sources=ns.sources,
        revision_kind=ns.revision_kind,
        revision=ns.revision,
        pin_version=ns.pin_version,
        revision_note=ns.revision_note,
        captured_by=ns.captured_by,
        out=out,
    )


# ---------------------------------------------------------------- step 1: documents


@dataclass(frozen=True)
class Documents:
    record: DatasetRecord
    scope: ScopeDecision
    sources: SourcesFile
    collect: tuple[ScopeFile, ...]


def _read_documents(s: Settings) -> Documents:
    assert s.sources is not None
    folder = StudyPaths(s.root).study_dir(s.dataset_id)
    try:
        record = read_document(folder / "dataset_record.json", DatasetRecord)
        scope = read_document(folder / "scope_decision.json", ScopeDecision)
        sources = read_document(s.sources, SourcesFile)
    except DocumentError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    if record.dataset_id != s.dataset_id:
        raise Stop(EXIT_INVALID, f"Dataset_Record names dataset {ascii(record.dataset_id)}, not {ascii(s.dataset_id)}")
    collect = tuple(f for f in scope.files if f.role == "collect")
    if not collect:
        raise Stop(EXIT_INVALID, "the Scope_Decision collects no file")
    _check_sources(collect, sources)
    return Documents(record, scope, sources, collect)


def _check_sources(collect: Sequence[ScopeFile], sources: SourcesFile) -> None:
    wanted = [f.path for f in collect]
    listed = [f.path for f in sources.files]
    problems = [f"sources file lists {ascii(p)} more than once" for p in sorted({p for p in listed if listed.count(p) > 1})]
    problems += [f"collect path {ascii(p)} has no entry in the sources file" for p in wanted if p not in listed]
    problems += [f"sources file entry {ascii(p)} is not a collect path of the Scope_Decision" for p in listed if p not in wanted]
    for index, checksum in enumerate(sources.checksum_files, start=1):
        problems += [f"checksum file {index} covers {ascii(p)}, which is not a collect path" for p in checksum.covers if p not in wanted]
    if problems:
        raise Stop(EXIT_INVALID, "; ".join(problems))


def _check_committed(s: Settings, runner: Runner | None) -> None:
    """Step 2 (R3.44): the Scope_Decision equals committed content. Runs before any fetch or write."""
    path = StudyPaths(s.root).study_dir(s.dataset_id) / "scope_decision.json"
    result = scope_is_committed(path, s.root, runner)
    if not result.ok:
        raise Stop(EXIT_GATE, result.reason)


def _refuse_existing_out(out: Path) -> None:
    if os.path.lexists(out):
        raise Stop(EXIT_INVALID, f"{ascii(str(out))} exists already and is never overwritten; use a new --pin-version and a new --out")


# ---------------------------------------------------------------- steps 4 to 7: checks


def _describe_problem(problem: PathProblem) -> str:
    text = f"path {problem.path}: rule {problem.rule}"
    if problem.segment is not None:
        text += f", segment {problem.segment}"
    if problem.other_path is not None:
        text += f", other path {problem.other_path}"
    return text


def _check_paths(collect: Sequence[ScopeFile]) -> None:
    problems = check_path_set([f.path for f in collect])
    if problems:
        raise Stop(EXIT_INVALID, "unsafe or colliding paths in the collect list: " + "; ".join(_describe_problem(p) for p in problems))


def _ensure_anchor(root: Path, inspect: Inspector) -> Path:
    try:
        return ensure_anchor(root, True, inspect)
    except UnsafeDestinationError as exc:
        raise Stop(EXIT_GATE, str(exc)) from exc


def _all_urls(sources: SourcesFile) -> list[tuple[str, str]]:
    labelled = [(f"file {ascii(f.path)}", f.url) for f in sources.files]
    return labelled + [(f"checksum file {i}", c.url) for i, c in enumerate(sources.checksum_files, start=1)]


def _check_https(urls: Sequence[tuple[str, str]]) -> None:
    for label, url in urls:
        if url != url.strip():
            raise Stop(EXIT_INVALID, f"{label}: the URL has leading or trailing whitespace")
        problem = https_url_problem(url)
        if problem is not None:
            raise Stop(EXIT_INVALID, f"{label}: {problem}")


def _suspected(urls: Sequence[tuple[str, str]]) -> list[str]:
    suspected: list[str] = []
    for label, url in urls:
        try:
            token = check_url_has_no_token(url) == "token_suspected"
        except ManifestError:
            raise Stop(EXIT_INVALID, f"{label}: the URL cannot be checked (host {safe_host(url)})") from None
        if token:
            suspected.append(f"{label} (host {safe_host(url)})")
    return suspected


def _check_urls(sources: SourcesFile) -> None:
    """Step 5: the https rule on every URL (exit 2), then the token check (exit 3). Host only."""
    urls = _all_urls(sources)
    _check_https(urls)
    suspected = _suspected(urls)
    if suspected:
        raise Stop(EXIT_GATE, "token_suspected URL, nothing fetched or written: " + "; ".join(suspected))


def _unapproved(collect: Sequence[ScopeFile]) -> list[ScopeFile]:
    return [f for f in collect if f.approval_required_for_download and f.approval is None]


def _describe_unapproved(files: Sequence[ScopeFile]) -> str:
    return "; ".join(f"group {ascii(f.group)}: file {ascii(f.path)} needs a recorded approval before any byte is retrieved (R3.11)" for f in files)


def _gate(docs: Documents, mode: str) -> None:
    try:
        require_cleared(docs.record, docs.scope, [f.path for f in docs.collect])
    except LicenceRefused as exc:
        raise Stop(EXIT_GATE, f"licence gate refused: {exc}") from exc
    pending = _unapproved(docs.collect)
    if mode == "capture" and pending:
        raise Stop(EXIT_GATE, _describe_unapproved(pending))


# ---------------------------------------------------------------- step 8: fetch and listings


def _gated_fetch(injected: Fetch | None, docs: Documents, mode: str) -> Fetch:
    """Build the fetch. Called only after every check (and, in capture mode, the anchor) has passed."""
    if injected is not None:
        base: Fetch = injected
    else:
        policy = RedirectPolicy(allowed_hosts=tuple(docs.scope.allowed_redirect_hosts))

        def base(url: str) -> object:  # type: ignore[misc]
            return default_fetch(url, policy=policy)

    cleared = {f"checksum {i}": c.url for i, c in enumerate(docs.sources.checksum_files, start=1)}
    if mode == "capture":
        cleared.update({f.path: f.url for f in docs.sources.files})
    return make_gated_fetch(base, cleared)  # type: ignore[arg-type]


def _read_text(fetch: Fetch, url: str, label: str = "checksum file") -> str:
    """Read a small text file: at most 4 MiB, strict UTF-8, the stream closed on every stop (R4.19)."""
    result: object = None
    stream: object = None
    failure: str | None = None
    text = ""
    try:
        result = fetch(url)
        stream = iter(result)  # type: ignore[call-overload]
        data = bytearray()
        for chunk in stream:  # type: ignore[attr-defined]
            data += chunk
            if len(data) > MAX_CHECKSUM_BYTES:
                raise _TooLarge()
        text = bytes(data).decode("utf-8", errors="strict")
    except Exception as exc:  # any retrieval or decoding failure stops the run
        failure = retrieval_error_text(label, url, exc)
    finally:
        close_quietly(stream, result)
    if failure is not None:
        raise ChecksumReadError(failure)  # raised after the except block: no __cause__, no __context__
    return text


def _read_checksums(fetch: Fetch, sources: SourcesFile) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for index, checksum in enumerate(sources.checksum_files, start=1):
        try:
            text = _read_text(fetch, checksum.url, f"checksum file {index}")
        except ChecksumReadError as exc:
            raise Stop(EXIT_MISMATCH, str(exc.safe_message)) from None
        try:
            values = parse_checksum_file(text)
        except PinError as exc:
            raise Stop(EXIT_INVALID, f"checksum file {index}: {exc}") from exc
        missing = [ascii(p) for p in checksum.covers if p not in values]
        if missing:
            raise Stop(EXIT_INVALID, f"checksum file {index} has no line for: {', '.join(missing)}")
        for path in checksum.covers:
            found.setdefault(path, []).append(values[path])
    return found


def _listings(docs: Documents, checksums: dict[str, list[str]]) -> list[FileListing]:
    by_path = {f.path: f for f in docs.sources.files}
    listings: list[FileListing] = []
    for scope_file in docs.collect:
        source = by_path[scope_file.path]
        identifiers = tuple((i.type, i.value) for i in source.identifiers)
        identifiers += tuple(("author_sha256_file", v) for v in checksums.get(scope_file.path, []))
        listings.append(
            FileListing(
                path=source.path,
                url=source.url,
                size=source.size,
                identifiers=identifiers,  # type: ignore[arg-type]
                unclassified=tuple((u.kind, u.value) for u in source.unclassified),
            )
        )
    return listings


def _report(listings: Sequence[FileListing], decisions: dict[str, PinDecision], kind: str) -> list[str]:
    """Print the per-file report; return the files that need a capture."""
    needing: list[str] = []
    for listing in listings:
        decision = decisions[listing.path]
        pinned = kind == "content_pinned"
        needs = pinned or decision.route == "needs_pin_capture"
        if needs:
            needing.append(listing.path)
        route = "content_pinned (capture)" if pinned else decision.route
        print(f"OK file {ascii(listing.path)}: route {route}, sha256 label {decision.label or 'none'}")
        for problem in decision.problems:
            print(f"ERROR file {ascii(listing.path)}: {problem}", file=sys.stderr)
    return needing


def _conflicts(listings: Sequence[FileListing], decisions: dict[str, PinDecision]) -> None:
    bad = [f"{ascii(l.path)}: {'; '.join(decisions[l.path].problems)}" for l in listings if decisions[l.path].problems]
    if bad:
        raise Stop(EXIT_MISMATCH, "identifier conflict: " + " | ".join(bad))


# ---------------------------------------------------------------- Pin_File writing


def _settings_for(s: Settings, now: Clock) -> PinSettings:
    assert s.pin_version is not None and s.revision_kind is not None and s.captured_by is not None
    return PinSettings(
        pin_version=s.pin_version,
        revision_kind=s.revision_kind,  # type: ignore[arg-type]
        revision=s.revision,
        capture=PinCapture(captured_at_utc=format_utc(now()), tool_revision=TOOL_REVISION, captured_by=s.captured_by),
        revision_note=s.revision_note,
    )


def _build_pin(docs: Documents, listings: Sequence[FileListing], captured: dict[str, CapturedFile], s: Settings, now: Clock) -> PinFile:
    try:
        return build_proposed_pin_file(docs.scope, listings, captured, _settings_for(s, now))
    except PinError as exc:
        raise Stop(EXIT_INVALID, f"Pin_File cannot be built: {exc}") from exc


def _write_pin(out: Path, pin: PinFile) -> None:
    _refuse_existing_out(out)
    try:
        write_document(out, pin)
    except OSError as exc:
        raise Stop(EXIT_INVALID, f"cannot write {ascii(str(out))}: {type(exc).__name__}") from exc
    print(f"OK wrote proposed Pin_File {ascii(str(out))} (status {pin.status}, revision {pin.revision})")


# ---------------------------------------------------------------- list mode


def _finish_list(docs: Documents, listings: Sequence[FileListing], needing: Sequence[str], s: Settings, now: Clock) -> int:
    assert s.out is not None
    pending = _unapproved(docs.collect)
    if needing:
        names = ", ".join(ascii(p) for p in needing)
        print(f"OK no Pin_File written: these files need capture: {names}")
        return EXIT_OK
    if pending:
        print(f"OK no Pin_File written: {_describe_unapproved(pending)}")
        return EXIT_OK
    _write_pin(s.out, _build_pin(docs, listings, {}, s, now))
    return EXIT_OK


# ---------------------------------------------------------------- capture mode


def _published_sha(listing: FileListing) -> str | None:
    values = [v for t, v in listing.identifiers if t in SHA_IDENTIFIER_TYPES]
    return values[0] if values else None


def _capture_root(anchor: Path, s: Settings) -> Path:
    base = anchor / s.dataset_id
    return base / "snapshots" / f".pending-{s.pin_version}" if s.revision_kind == "content_pinned" else base


def _capture_failure(path: str, url: str, exc: Exception) -> tuple[int, str]:
    """Exit code and host-only text of a failed capture. Built from the type name, a
    ``safe_message`` or one of this project's own error texts (scrubbed again); never ``repr``."""
    if isinstance(exc, CaptureMismatchError):
        return EXIT_MISMATCH, f"capture refused: {scrub(str(exc), url)}"
    if isinstance(exc, UnsafeDestinationError):
        return EXIT_GATE, f"capture refused: {scrub(str(exc), url)}"
    if isinstance(exc, DownloadError):
        return EXIT_MISMATCH, f"capture failed for {ascii(path)}: {scrub(str(exc), url)}"
    return EXIT_MISMATCH, f"capture failed for {retrieval_error_text(path, url, exc)}"


def _capture_files(
    needing: Sequence[str], listings: Sequence[FileListing], anchor: Path, root: Path, fetch: Fetch, inspect: Inspector
) -> tuple[dict[str, CapturedFile], list[CaptureResult]]:
    by_path = {l.path: l for l in listings}
    results: list[CaptureResult] = []
    for path in needing:
        listing = by_path[path]
        failure: tuple[int, str] | None = None
        try:
            results.append(capture_one(path, listing.url, anchor, root, fetch, listing.size, _published_sha(listing), inspect))
        except Exception as exc:
            failure = _capture_failure(path, listing.url, exc)
        if failure is not None:
            rollback_captures(results)  # removes every captured file and its Capture_Record
            raise Stop(*failure)  # raised after the except block: no chained exception
        print(f"OK captured {ascii(path)}: size {results[-1].size}, sha256 {results[-1].sha256}")
    return {r.path: CapturedFile(r.size, r.sha256) for r in results}, results


def _publish_snapshot(anchor: Path, pending: Path, revision: str, inspect: Inspector) -> Path:
    """Rename the pending folder to ``snapshots/<hex>/`` with ONE guarded ``os.replace``."""
    final = pending.parent / revision[len(CONTENT_PREFIX):]
    try:
        safe_snapshot_rename(anchor, pending, final, inspect)
        safe_snapshot_rename(anchor, pending, final, inspect)  # again, immediately before the rename
        os.replace(pending, final)
    except SnapshotExistsError as exc:
        raise Stop(EXIT_GATE, f"content equals an existing snapshot ({exc}); the pending folder {ascii(str(pending))} is left as it is") from exc
    except UnsafeDestinationError as exc:
        raise Stop(EXIT_GATE, f"snapshot rename refused ({exc}); the pending folder {ascii(str(pending))} is left as it is") from exc
    except OSError as exc:
        raise Stop(EXIT_GATE, f"snapshot rename failed ({type(exc).__name__}); the pending folder is left as it is") from exc
    return final


def _check_pending_free(root: Path, s: Settings) -> None:
    if s.revision_kind == "content_pinned" and os.path.lexists(root):
        raise Stop(EXIT_INVALID, f"pending folder {ascii(str(root))} exists already; use a new --pin-version")


def _finish_capture(
    docs: Documents, listings: Sequence[FileListing], needing: Sequence[str], s: Settings,
    anchor: Path, fetch: Fetch, now: Clock, inspect: Inspector,
) -> int:
    assert s.out is not None
    root = _capture_root(anchor, s)
    _check_pending_free(root, s)
    captured, results = _capture_files(needing, listings, anchor, root, fetch, inspect)
    try:
        pin = _build_pin(docs, listings, captured, s, now)
        _refuse_existing_out(s.out)
    except Stop:
        rollback_captures(results)
        raise
    if s.revision_kind == "content_pinned":
        final = _publish_snapshot(anchor, root, pin.revision, inspect)
        print(f"OK snapshot folder {ascii(str(final))} (the .captured folder is kept inside)")
    try:
        _write_pin(s.out, pin)
    except Stop:
        if s.revision_kind != "content_pinned":
            rollback_captures(results)
        raise
    return EXIT_OK


# ---------------------------------------------------------------- digest mode


def _run_digest(s: Settings) -> int:
    """R3.51: print the Pin_Digest of one Pin_File. Reads that file only; writes and fetches nothing."""
    assert s.pin_file is not None
    try:
        pin = read_document(s.pin_file, PinFile)
    except DocumentError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    print(pin_digest(pin))
    return EXIT_OK


# ---------------------------------------------------------------- main


def _run(s: Settings, injected: Fetch | None, now: Clock, inspect: Inspector, runner: Runner | None = None) -> int:
    if s.mode == "digest":
        return _run_digest(s)
    assert s.out is not None and s.revision_kind is not None
    docs = _read_documents(s)  # 1
    _check_committed(s, runner)  # 2
    _refuse_existing_out(s.out)  # 3
    _check_paths(docs.collect)  # 4
    _check_urls(docs.sources)  # 5
    _gate(docs, s.mode)  # 6
    anchor = _ensure_anchor(s.root, inspect) if s.mode == "capture" else None  # 7: capture only, last check
    fetch = _gated_fetch(injected, docs, s.mode)  # 8
    listings = _listings(docs, _read_checksums(fetch, docs.sources))
    decisions = {l.path: decide_pin_route(l) for l in listings}
    needing = _report(listings, decisions, s.revision_kind)
    _conflicts(listings, decisions)
    if anchor is None:
        return _finish_list(docs, listings, needing, s, now)
    return _finish_capture(docs, listings, needing, s, anchor, fetch, now, inspect)


def main(
    argv: Sequence[str] | None = None,
    fetch: Fetch | None = None,
    now: Clock = utc_now,
    inspect: Inspector = os_inspect,
    git_runner: Runner | None = None,
) -> int:
    """Run the script and return the exit code.

    ``fetch`` is an injected retrieval function and ``git_runner`` an injected git runner (tests).
    """
    try:
        namespace = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_INVALID
    try:
        return _run(_check_settings(namespace), fetch, now, inspect, git_runner)
    except Stop as stop:
        print(f"ERROR {stop.message}", file=sys.stderr)
        return stop.code


if __name__ == "__main__":
    raise SystemExit(main())
