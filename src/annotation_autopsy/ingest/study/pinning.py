"""Pin decisions and Pin_File checks of the study datasets (design C2, R3.4 to R3.14, R3.21, R3.26).

Everything here is a pure function. There is no network code and no file-system access:
``urllib.parse`` only splits text, and ``raw_root`` only builds a path. Pin-capture
(fetching) belongs to later tasks.

Rules kept in this module:

* The route of a file is decided from that file's own identifiers (never by host).
* A SHA-256 comes only from an ``lfs_sha256`` or ``author_sha256_file`` identifier or from a
  value computed by a download. A ``git_blob_id``, an ``xet_hash`` or an unclassified host
  value never becomes the SHA-256 (R3.13).
* ``check_url_has_no_token`` never changes a URL, and its text names host, path and parameter
  NAMES only, never a parameter value.
* ``check_pin_file`` returns every problem it finds; an empty list is the only accepted result.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Literal
from urllib.parse import parse_qsl, urlsplit

from annotation_autopsy.ingest.study.docs import (
    PinApproval,
    PinCapture,
    PinEntry,
    PinFile,
    PinIdentifier,
    ScopeDecision,
    ScopeFile,
    Unclassified,
    duplicate_hosts,
)
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.snapshot import (
    MANIFEST_FORMAT,
    ManifestError,
    PathProblem,
    canonical_json_bytes,
    check_path_set,
    content_revision,
    manifest_bytes,
)
from annotation_autopsy.ingest.study.urltext import https_url_problem, safe_host, validate_host_pattern

PinIdentifierType = Literal["lfs_sha256", "git_blob_id", "xet_hash", "author_sha256_file"]
PinRoute = Literal["published_sha256", "needs_pin_capture"]
UrlCheck = Literal["no_query", "query_confirmed_by_owner", "token_suspected"]
RevisionKind = Literal["commit", "doi", "content_pinned"]

SHA_IDENTIFIER_TYPES: frozenset[str] = frozenset({"lfs_sha256", "author_sha256_file"})
ALL_IDENTIFIER_TYPES: frozenset[str] = SHA_IDENTIFIER_TYPES | {"git_blob_id", "xet_hash"}
SHA_LABELS: frozenset[str] = frozenset({"lfs_sha256", "author_sha256_file", "computed_by_download"})
COMPUTED_LABEL = "computed_by_download"

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_CHECKSUM_LINE_RE = re.compile(r"([0-9a-f]{64})(?: {2}| \*)([^ ].*)")
_UPPER_HEX_LINE_RE = re.compile(r"[0-9A-Fa-f]{64}(?: {2}| \*)[^ ].*")
_CONTENT_REVISION_RE = re.compile(r"content-sha256:([0-9a-f]{64})")
_REVISION_PATTERNS: dict[str, re.Pattern[str]] = {
    "commit": re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}"),
    "doi": re.compile(r"10\.5281/zenodo\.[0-9]+"),
    "content_pinned": _CONTENT_REVISION_RE,
}

CREDENTIAL_NAMES: frozenset[str] = frozenset(
    {"sig", "se", "sp", "sv", "st", "token", "key", "signature", "access_token"}
)
CREDENTIAL_PREFIXES: tuple[str, ...] = ("x-goog-", "x-amz-")


class PinError(ValueError):
    """A pin value or input breaks a rule; the message names the file or line."""


def _esc(value: object) -> str:
    return ascii(value)


# ---------------------------------------------------------------- route decision


@dataclass(frozen=True)
class FileListing:
    """What the source publishes about ONE file (listing and checksum files only)."""

    path: str
    url: str
    size: int | None
    identifiers: tuple[tuple[PinIdentifierType, str], ...] = ()
    unclassified: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PinDecision:
    route: PinRoute
    sha256: str | None
    label: str | None
    problems: tuple[str, ...]


def _accepted_sha_identifiers(listing: FileListing) -> tuple[list[tuple[str, str]], list[str]]:
    accepted: list[tuple[str, str]] = []
    problems: list[str] = []
    for kind, value in listing.identifiers:
        if kind not in ALL_IDENTIFIER_TYPES:
            problems.append(f"unknown identifier type {_esc(kind)}")
        elif kind in SHA_IDENTIFIER_TYPES and _SHA256_RE.fullmatch(value) is None:
            problems.append(f"{kind} value is not 64 lowercase hex characters")
        elif kind in SHA_IDENTIFIER_TYPES:
            accepted.append((kind, value))
    return accepted, problems


def _size_known(size: object) -> bool:
    return type(size) is int and size >= 0


def decide_pin_route(listing: FileListing) -> PinDecision:
    """Decide the route of one file from its own identifiers (R3.7, R3.12, R3.13)."""
    accepted, problems = _accepted_sha_identifiers(listing)
    if len({value for _, value in accepted}) > 1:
        problems.append("the published SHA-256 values of this file differ; the owner decides")
        return PinDecision("needs_pin_capture", None, None, tuple(problems))
    if accepted and _size_known(listing.size):
        label, value = accepted[0]
        return PinDecision("published_sha256", value, label, tuple(problems))
    return PinDecision("needs_pin_capture", None, None, tuple(problems))


# ---------------------------------------------------------------- checksum file


def _checksum_line(number: int, line: str) -> tuple[str, str]:
    match = _CHECKSUM_LINE_RE.fullmatch(line)
    if match is None:
        hint = " (hex must be lowercase)" if _UPPER_HEX_LINE_RE.fullmatch(line) else ""
        raise PinError(
            f"checksum file line {number}: not '<64 lowercase hex>  <path>' or '<64 lowercase hex> *<path>'{hint}"
        )
    return match.group(2), match.group(1)


def parse_checksum_file(text: str) -> dict[str, str]:
    """Parse checksum lines into ``{path: sha256}`` (R3.52).

    Exactly two line shapes are accepted: ``<64 lowercase hex>`` plus two spaces plus the path
    (text mode), and ``<64 lowercase hex>`` plus a space, ``*`` and the path (binary mode). Any
    other line (one space, a tab, three spaces, a wrong hash length, an uppercase hash, a missing
    path) raises ``PinError`` naming the line number. Paths are kept as given. Empty lines are
    skipped. A repeated path raises ``PinError`` naming both line numbers. The values are meant
    to be recorded as ``author_sha256_file`` identifiers.
    """
    result: dict[str, str] = {}
    first_line: dict[str, int] = {}
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw[:-1] if raw.endswith("\r") else raw
        if line == "":
            continue
        path, digest = _checksum_line(number, line)
        if path in result:
            raise PinError(
                f"checksum file line {number}: path {_esc(path)} repeats line {first_line[path]}"
            )
        result[path] = digest
        first_line[path] = number
    return result


# ---------------------------------------------------------------- revision rules


def revision_problem(kind: str, revision: object) -> str | None:
    """Return a problem text when ``revision`` is not an immutable Revision of ``kind``.

    ``commit``: a full lowercase hex commit hash (40 or 64 characters). ``doi``: a Zenodo
    version DOI of the form ``10.5281/zenodo.<digits>``. ``content_pinned``:
    ``content-sha256:<64 lowercase hex>``.
    """
    pattern = _REVISION_PATTERNS.get(kind)
    if pattern is None:
        return f"unknown revision kind {_esc(kind)}"
    if not isinstance(revision, str) or pattern.fullmatch(revision) is None:
        return f"revision {_esc(revision)} is not an immutable {kind} revision"
    return None


# ---------------------------------------------------------------- URL check


@dataclass(frozen=True)
class _UrlParts:
    host: str
    path: str
    has_userinfo: bool
    names: tuple[str, ...]
    has_query_or_fragment: bool


def _reject_surrogates(url: str) -> None:
    for index, ch in enumerate(url):
        if 0xD800 <= ord(ch) <= 0xDFFF:
            raise ManifestError(f"url rule lone_surrogate at index {index}: U+{ord(ch):04X}")


def _parse_url(url: str) -> _UrlParts:
    _reject_surrogates(url)
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise ManifestError("url cannot be parsed") from exc
    names = tuple(n for n, _ in parse_qsl(parts.query, keep_blank_values=True))
    names += tuple(n for n, _ in parse_qsl(parts.fragment, keep_blank_values=True))
    return _UrlParts(
        host=parts.hostname or "",
        path=parts.path,
        has_userinfo="@" in parts.netloc,
        names=names,
        has_query_or_fragment="?" in url or "#" in url,
    )


def _is_credential_name(name: str) -> bool:
    folded = name.casefold()
    return folded in CREDENTIAL_NAMES or folded.startswith(CREDENTIAL_PREFIXES)


def check_url_has_no_token(url: str) -> UrlCheck:
    """Classify a URL without changing it (design C2 table).

    ``token_suspected``: userinfo, or a query or fragment parameter NAME that looks like a
    credential or signature. ``query_confirmed_by_owner``: any other query or fragment; it
    is the value stored in a Pin_File entry, and ``check_pin_file`` requires the exact URL
    in ``approval.confirmed_query_urls``. ``no_query``: neither. A lone surrogate or an
    unparsable URL raises ``ManifestError`` (the text never contains the URL).
    """
    parts = _parse_url(url)
    if parts.has_userinfo or any(_is_credential_name(n) for n in parts.names):
        return "token_suspected"
    return "query_confirmed_by_owner" if parts.has_query_or_fragment else "no_query"


def url_check_message(url: str) -> str:
    """Describe a URL by host, path and parameter NAMES only (never values, never userinfo)."""
    parts = _parse_url(url)
    names = ", ".join(_esc(n) for n in parts.names) or "none"
    text = f"host {_esc(parts.host)}, path {_esc(parts.path)}, parameter names {names}"
    return text + (", userinfo present" if parts.has_userinfo else "")


def url_host_message(url: str) -> str:
    """Describe a URL by its host only (no path, no parameter names, no query, no userinfo).

    Used in every message that can reach a script's stderr (R4.18).
    """
    return f"host {_esc(safe_host(url))}"


# ---------------------------------------------------------------- raw root


def raw_root(paths: StudyPaths, dataset_id: str, pin: PinFile) -> Path:
    """Folder of the Raw_Files of this pin (no file access).

    ``data/raw/<id>/`` for ``commit`` and ``doi``; ``data/raw/<id>/snapshots/<64 hex>/`` for
    ``content_pinned``, with the hex taken from the ``content-sha256:`` Revision.
    """
    base = paths.raw_dir(dataset_id)
    if pin.revision_kind != "content_pinned":
        return base
    match = _CONTENT_REVISION_RE.fullmatch(pin.revision)
    if match is None:
        raise PinError(f"revision {_esc(pin.revision)} is not a content-sha256 Revision")
    return base / "snapshots" / match.group(1)


# ---------------------------------------------------------------- building a proposed pin


@dataclass(frozen=True)
class CapturedFile:
    """Size and SHA-256 computed by a download (label ``computed_by_download``)."""

    size: int
    sha256: str


@dataclass(frozen=True)
class PinSettings:
    """Inputs of a proposed pin that come from the Dataset_Record decision and the run.

    ``revision`` is the commit hash or DOI; it must be ``None`` for ``content_pinned``
    because that Revision is computed from the entries.
    """

    pin_version: str
    revision_kind: RevisionKind
    revision: str | None
    capture: PinCapture
    revision_note: str | None = None


@dataclass(frozen=True)
class _Core:
    path: str
    url: str
    size: int
    sha256: str
    label: str
    identifiers: tuple[PinIdentifier, ...]
    unclassified: tuple[Unclassified, ...]
    url_check: str


def _scope_input_problems(collect: Sequence[ScopeFile]) -> list[str]:
    problems = [_format_path_problem(p) for p in check_path_set([f.path for f in collect])]
    for f in collect:
        if f.approval_required_for_download and f.approval is None:
            problems.append(_approval_problem(f))
    return problems


def _approval_problem(f: ScopeFile) -> str:
    return (
        f"group {_esc(f.group)}: file {_esc(f.path)} is approval_required_for_download "
        "and the Scope_Decision records no approval (R3.11)"
    )


def _index_listings(listings: Sequence[FileListing]) -> dict[str, FileListing]:
    counts = Counter(item.path for item in listings)
    for path, count in sorted(counts.items()):
        if count > 1:
            raise PinError(f"path {_esc(path)}: listed {count} times")
    return {item.path: item for item in listings}


def _valid_captured(path: str, cap: CapturedFile) -> None:
    if not _size_known(cap.size) or _SHA256_RE.fullmatch(str(cap.sha256)) is None:
        raise PinError(f"path {_esc(path)}: captured size or SHA-256 is invalid")


def _published_values(
    path: str, decision: PinDecision, listing: FileListing, cap: CapturedFile | None
) -> tuple[int, str, str]:
    assert decision.sha256 is not None and decision.label is not None and listing.size is not None
    if cap is not None and (cap.sha256 != decision.sha256 or cap.size != listing.size):
        raise PinError(f"path {_esc(path)}: captured size or SHA-256 differs from the published values")
    return listing.size, decision.sha256, decision.label


def _captured_values(
    path: str, decision: PinDecision, listing: FileListing, cap: CapturedFile | None
) -> tuple[int, str, str]:
    if cap is None:
        raise PinError(f"path {_esc(path)}: the file needs a capture and none was given")
    if decision.sha256 is not None and cap.sha256 != decision.sha256:
        raise PinError(f"path {_esc(path)}: captured SHA-256 differs from the published SHA-256")
    if listing.size is not None and listing.size != cap.size:
        raise PinError(f"path {_esc(path)}: captured size differs from the listed size")
    return cap.size, cap.sha256, COMPUTED_LABEL


def _values_for(
    path: str, kind: str, decision: PinDecision, listing: FileListing, cap: CapturedFile | None
) -> tuple[int, str, str]:
    if cap is not None:
        _valid_captured(path, cap)
    if kind != "content_pinned" and decision.route == "published_sha256":
        return _published_values(path, decision, listing, cap)
    return _captured_values(path, decision, listing, cap)


def _core_for(
    path: str, kind: str, listing: FileListing | None, cap: CapturedFile | None
) -> _Core:
    if listing is None:
        raise PinError(f"path {_esc(path)}: no listing for a file the Scope_Decision collects")
    if listing.url != listing.url.strip():
        raise PinError(f"path {_esc(path)}: url has leading or trailing whitespace")
    decision = decide_pin_route(listing)
    if decision.problems:
        raise PinError(f"path {_esc(path)}: " + "; ".join(decision.problems))
    try:
        url_check = check_url_has_no_token(listing.url)
    except ManifestError as exc:
        raise PinError(f"path {_esc(path)}: {exc}") from exc
    if url_check == "token_suspected":
        raise PinError(f"path {_esc(path)}: url looks like it carries a credential: {url_host_message(listing.url)}")
    size, sha, label = _values_for(path, kind, decision, listing, cap)
    return _Core(
        path=path,
        url=listing.url,
        size=size,
        sha256=sha,
        label=label,
        identifiers=tuple(PinIdentifier(type=t, value=v) for t, v in listing.identifiers),
        unclassified=tuple(Unclassified(kind=k, value=v) for k, v in listing.unclassified),
        url_check=url_check,
    )


def _manifest_rows(items: Sequence[_Core] | Sequence[PinEntry]) -> list[dict[str, object]]:
    return [{"path": i.path, "sha256": i.sha256, "size": i.size, "url": i.url} for i in items]


def _final_revision(settings: PinSettings, cores: Sequence[_Core]) -> str:
    if settings.revision_kind == "content_pinned":
        if settings.revision is not None:
            raise PinError("a content_pinned revision is computed from the entries; none may be given")
        try:
            return content_revision(manifest_bytes(_manifest_rows(cores)))
        except ManifestError as exc:
            raise PinError(f"manifest cannot be built: {exc}") from exc
    problem = revision_problem(settings.revision_kind, settings.revision)
    if problem is not None or settings.revision is None:
        raise PinError(problem or "revision is missing")
    return settings.revision


def _collect_cores(
    collect: Sequence[ScopeFile],
    kind: str,
    listings: Mapping[str, FileListing],
    captured: Mapping[str, CapturedFile],
) -> tuple[list[_Core], list[str]]:
    cores: list[_Core] = []
    problems: list[str] = []
    for f in collect:
        try:
            cores.append(_core_for(f.path, kind, listings.get(f.path), captured.get(f.path)))
        except PinError as exc:
            problems.append(str(exc))
    return cores, problems


def _entry_from(core: _Core, revision: str) -> PinEntry:
    return PinEntry(
        path=core.path,
        url=core.url,
        size=core.size,
        sha256=core.sha256,
        sha256_label=core.label,  # type: ignore[arg-type]
        identifiers=list(core.identifiers),
        unclassified=list(core.unclassified),
        url_check=core.url_check,  # type: ignore[arg-type]
        revision=revision,
    )


def build_proposed_pin_file(
    scope: ScopeDecision,
    listings: Sequence[FileListing],
    captured: Mapping[str, CapturedFile],
    settings: PinSettings,
) -> PinFile:
    """Build a PROPOSED Pin_File for the files the Scope_Decision marks ``collect``.

    ``status`` is always ``proposed`` and the approval block is empty. A file that needs a
    capture and has none, a published value that a capture contradicts, a token-like URL,
    a path-set problem or an unapproved ``approval_required_for_download`` group raises
    ``PinError`` naming every problem. Entries follow the order of the Scope_Decision.
    """
    collect = [f for f in scope.files if f.role == "collect"]
    problems = _scope_input_problems(collect)
    cores, core_problems = _collect_cores(collect, settings.revision_kind, _index_listings(listings), captured)
    problems += core_problems
    if problems:
        raise PinError("; ".join(problems))
    revision = _final_revision(settings, cores)
    pinned = settings.revision_kind == "content_pinned"
    return PinFile(
        pin_version=settings.pin_version,
        scope_version=scope.scope_version,
        status="proposed",
        revision_kind=settings.revision_kind,
        revision=revision,
        manifest_format=MANIFEST_FORMAT if pinned else None,  # type: ignore[arg-type]
        revision_note=settings.revision_note,
        allowed_redirect_hosts=list(scope.allowed_redirect_hosts),
        capture=settings.capture,
        approval=PinApproval(
            by=None, date=None, approved_revision=None, confirmed_query_urls=[], approved_pin_sha256=None
        ),
        entries=[_entry_from(core, revision) for core in cores],
    )


# ---------------------------------------------------------------- checking a Pin_File


def _format_path_problem(problem: PathProblem) -> str:
    text = f"path {problem.path}: rule {problem.rule}"
    return text + (f", other path {problem.other_path}" if problem.other_path else "")


def _status_problems(pin: PinFile) -> list[str]:
    approval = pin.approval
    if pin.status != "approved":
        return [f"status is {_esc(pin.status)}: an unapproved Pin_File is refused"]
    problems: list[str] = []
    if approval.by is None or approval.date is None or approval.approved_revision is None:
        problems.append("approval block is incomplete (by, date and approved_revision are required)")
    elif approval.approved_revision != pin.revision:
        problems.append(
            f"approved_revision {_esc(approval.approved_revision)} differs from revision {_esc(pin.revision)}"
        )
    return problems


def _header_problems(pin: PinFile, scope: ScopeDecision) -> list[str]:
    problems: list[str] = []
    if pin.scope_version != scope.scope_version:
        problems.append(
            f"scope_version {_esc(pin.scope_version)} differs from the Scope_Decision {_esc(scope.scope_version)}"
        )
    revision = revision_problem(pin.revision_kind, pin.revision)
    if revision is not None:
        problems.append(revision)
    pinned = pin.revision_kind == "content_pinned"
    if pinned and (pin.manifest_format != MANIFEST_FORMAT or not pin.revision_note):
        problems.append("a content_pinned Pin_File needs manifest_format snapshot-manifest-v1 and a revision_note")
    if not pinned and pin.manifest_format is not None:
        problems.append("manifest_format appears only for content_pinned")
    if not pin.entries:
        problems.append("the Pin_File has no entries")
    return problems


def _identifier_problems(entry: PinEntry) -> list[str]:
    problems: list[str] = []
    for ident in entry.identifiers:
        if ident.type in SHA_IDENTIFIER_TYPES and ident.value != entry.sha256:
            problems.append(f"identifier {ident.type} differs from the SHA-256 field")
        if ident.type not in SHA_IDENTIFIER_TYPES and ident.value == entry.sha256:
            problems.append(f"{ident.type} value is used as the SHA-256 (R3.13)")
    label = entry.sha256_label
    if label in SHA_IDENTIFIER_TYPES and not any(i.type == label for i in entry.identifiers):
        problems.append(
            f"SHA-256 label {label} has no {label} identifier; a git_blob_id or xet_hash cannot supply it"
        )
    return problems


def _url_problems(entry: PinEntry, approval: PinApproval) -> list[str]:
    try:
        result = check_url_has_no_token(entry.url)
        text = url_host_message(entry.url)
    except ManifestError as exc:
        return [f"url cannot be checked: {exc}"]
    if result == "token_suspected":
        return [f"url looks like it carries a credential or signature: {text}"]
    if entry.url_check != result:
        return [f"url_check is {_esc(entry.url_check)} but the URL check gives {result}: {text}"]
    if result == "query_confirmed_by_owner" and entry.url not in approval.confirmed_query_urls:
        return [f"url has a query or fragment and is not in approval.confirmed_query_urls: {text}"]
    return []


def _field_problems(entry: PinEntry, pin: PinFile) -> list[str]:
    problems: list[str] = []
    if not isinstance(entry.url, str) or entry.url.strip() == "":
        problems.append("missing URL")
    if not _size_known(entry.size):
        problems.append("missing or invalid byte size")
    if not isinstance(entry.sha256, str) or _SHA256_RE.fullmatch(entry.sha256) is None:
        problems.append("missing or invalid SHA-256")
    if entry.sha256_label not in SHA_LABELS:
        problems.append(f"SHA-256 label {_esc(entry.sha256_label)} is not lfs_sha256, author_sha256_file or computed_by_download")
    if entry.revision != pin.revision:
        problems.append(f"revision {_esc(entry.revision)} differs from the top-level revision (R3.4)")
    return problems


def _entry_problems(entry: PinEntry, pin: PinFile) -> list[str]:
    found = _field_problems(entry, pin) + _identifier_problems(entry)
    if isinstance(entry.url, str) and entry.url.strip() != "":
        found += _url_problems(entry, pin.approval)
    return [f"entry {_esc(entry.path)}: {text}" for text in found]


def _scope_problems(pin: PinFile, scope: ScopeDecision) -> list[str]:
    problems: list[str] = []
    roles = {f.path: f.role for f in scope.files}
    entry_paths = {e.path for e in pin.entries}
    for entry in pin.entries:
        if roles.get(entry.path) != "collect":
            known = "marked exclude" if entry.path in roles else "not in the Scope_Decision"
            problems.append(f"entry {_esc(entry.path)}: file is {known}, not collect (R3.8)")
    for f in scope.files:
        if f.role == "collect" and f.path not in entry_paths:
            problems.append(f"scope file {_esc(f.path)} is marked collect and has no Pin_File entry")
        if f.role == "collect" and f.approval_required_for_download and f.approval is None:
            problems.append(_approval_problem(f))
    problems += [_format_path_problem(p) for p in check_path_set([e.path for e in pin.entries])]
    return problems


def _manifest_problems(pin: PinFile) -> list[str]:
    if pin.revision_kind != "content_pinned":
        return []
    try:
        recomputed = content_revision(manifest_bytes(_manifest_rows(pin.entries)))
    except ManifestError as exc:
        return [f"manifest cannot be rebuilt from the entries: {exc}"]
    problems: list[str] = []
    for name, value in (("revision", pin.revision), ("approved_revision", pin.approval.approved_revision)):
        if value != recomputed:
            problems.append(f"{name} {_esc(value)} differs from the recomputed manifest revision {_esc(recomputed)}")
    return problems


def pin_url_problems(pin: PinFile) -> list[str]:
    """Entries whose URL breaks the https rule of R4.15; each text names the entry path and the host only."""
    problems: list[str] = []
    for entry in pin.entries:
        reason = https_url_problem(entry.url)
        if reason is not None:
            problems.append(f"entry {_esc(entry.path)}: {reason}")
    return problems


def _pattern_problems(label: str, patterns: Sequence[str]) -> list[str]:
    problems: list[str] = []
    for pattern in patterns:
        try:
            validate_host_pattern(pattern)
        except ValueError as exc:
            problems.append(f"{label} allowed_redirect_hosts: {exc}")
    for repeated in duplicate_hosts(patterns):
        problems.append(f"{label} allowed_redirect_hosts repeats {_esc(repeated)} after lower-casing")
    return problems


def _host_list_problems(pin: PinFile, scope: ScopeDecision) -> list[str]:
    """Patterns are valid and unique in both lists and the lists are equal as sets after lower-casing (R3.45)."""
    problems = _pattern_problems("Pin_File", pin.allowed_redirect_hosts)
    problems += _pattern_problems("Scope_Decision", scope.allowed_redirect_hosts)
    pinned = sorted({p.lower() for p in pin.allowed_redirect_hosts})
    scoped = sorted({p.lower() for p in scope.allowed_redirect_hosts})
    if pinned != scoped:
        problems.append(
            f"allowed_redirect_hosts of the Pin_File {_esc(pinned)} differ from the Scope_Decision {_esc(scoped)}"
        )
    return problems


def pin_digest(pin: PinFile) -> str:
    """Pin_Digest: SHA-256 (64 lowercase hex) over every field of the Pin_File except its own (R3.47).

    The input is ``pin.model_dump(mode="json")`` with ONLY ``approval.approved_pin_sha256``
    removed, so it covers ``status``, the revision kind and Revision, ``pin_version``,
    ``scope_version``, the whole ``capture`` block, ``allowed_redirect_hosts``, every entry in its
    stored order and every other approval field. It is encoded by ``canonical_json_bytes``, the same
    canonical encoder as the Snapshot_Manifest. Key order of the source file does not matter; the
    order of ``entries`` and of ``allowed_redirect_hosts`` does.

    Guarantee (R3.49): this is an INTEGRITY CHECK. It detects a change to a protected field made
    after approval that does not also recompute and store the digest. It is NOT a cryptographic
    signature and NOT an independent authentication of the owner: anyone who can edit the file can
    recompute the digest, so the real approval is the owner's review and commit.

    Raises ``PinError`` when the Pin_File holds text that cannot be encoded (a lone surrogate).
    """
    document = pin.model_dump(mode="json")
    document["approval"].pop("approved_pin_sha256", None)
    try:
        return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
    except UnicodeEncodeError as exc:
        raise PinError("the Pin_File holds text that cannot be encoded (a lone surrogate)") from exc


def _digest_problems(pin: PinFile) -> list[str]:
    """For an approved Pin_File of any revision kind, the stored Pin_Digest must equal the recomputed one (R3.48)."""
    if pin.status != "approved":
        return []
    try:
        recomputed = pin_digest(pin)
    except PinError as exc:
        return [f"Pin_Digest cannot be computed: {exc}"]
    stored = pin.approval.approved_pin_sha256
    if stored is None:
        return [f"approval.approved_pin_sha256 is missing; the recomputed Pin_Digest is {recomputed}"]
    if stored != recomputed:
        return [f"approval.approved_pin_sha256 {_esc(stored)} differs from the recomputed Pin_Digest {recomputed}"]
    return []


def check_pin_file(pin: PinFile, scope: ScopeDecision) -> list[str]:
    """Return every problem that makes the Pin_File unusable for a download (R3.5, R3.26, R3.45, R3.48).

    An empty list means: approved, immutable Revision, every entry complete and repeating the
    top-level Revision (R3.4), the entries equal the Scope_Decision ``collect`` files
    (R3.8), no unapproved ``approval_required_for_download`` group (R3.11), URL checks
    consistent and confirmed (R3.21), for ``content_pinned`` a manifest rebuilt from
    the entries that reproduces both ``revision`` and ``approval.approved_revision``, every entry
    URL https (R4.15), the redirect host lists equal as sets after lower-casing (R3.45), and a stored
    ``approval.approved_pin_sha256`` that equals ``pin_digest(pin)`` for ``commit``, ``doi`` and
    ``content_pinned`` alike (R3.48; an integrity check, see ``pin_digest``).
    """
    problems = _status_problems(pin) + _header_problems(pin, scope)
    for entry in pin.entries:
        problems += _entry_problems(entry, pin)
    problems += _scope_problems(pin, scope) + _manifest_problems(pin)
    return problems + pin_url_problems(pin) + _host_list_problems(pin, scope) + _digest_problems(pin)
