"""Licence gate for study datasets (design C1, D3, D4; requirements 1.3 to 1.12).

The gate is pure: it reads a ``DatasetRecord`` and a ``ScopeDecision`` that the caller has
already loaded and it never writes a document, so no Collection_Tool can set a Licence_Status
to ``confirmed`` (R1.9). The same rule serves every dataset (R1.7).

Order of use in a script:

1. ``require_cleared`` runs FIRST, before any fetch object, session or socket is built
   (R1.3, R1.4). It is also called before existing raw files are verified (R1.8), so a
   dataset whose files are already on disk is still refused when a covering entry is not
   complete and confirmed.
2. ``make_gated_fetch`` then wraps the injected fetch so that it can reach only the URLs of
   cleared files (defence in depth, D4).

Pin capture uses the same two calls (R1.12). To read a file listing or a checksum file that
describes some data files, pass those data files to ``require_cleared``: the read is allowed
only when every one of them is cleared.

Redistribution permission is a condition for COMMITTING worker IDs, not for DOWNLOADING data for local
research. The download gate above therefore never reads ``permits_redistribution``, the ID classification,
the justification or the owner acknowledgements. Only the Committed_ID_Route decision at the end of this
module reads them.

This module imports nothing network-related. The network sits in the script that supplies
the ``Fetch`` callable (D3).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from annotation_autopsy.ingest.study.docs import DatasetRecord, LicenceEntry, ScopeDecision, WorkerIdBasis
from annotation_autopsy.ingest.study.urltext import safe_host

Fetch = Callable[[str], Iterable[bytes]]

UNKNOWN_DATASET: str = "<unknown dataset>"

_REQUIRED_FIELDS: tuple[str, ...] = (
    "licence_id",
    "covers",
    "source_url",
    "checked_on",
    "recorded_by",
    "recorded_on",
    "attribution",
)


@dataclass(frozen=True)
class GateRefusal:
    """One refused file: ``entries`` holds (entry_id, Licence_Status text) of each covering entry that is not confirmed."""

    dataset_id: str
    file: str
    entries: tuple[tuple[str, str], ...]
    reason: str


class LicenceRefused(Exception):
    """The gate refused at least one file. The message names Dataset_ID, file and each status, and no URL (R1.13)."""

    def __init__(self, refusals: Sequence[GateRefusal]) -> None:
        self.refusals: list[GateRefusal] = list(refusals)
        super().__init__("; ".join(_describe(r) for r in self.refusals) or "licence gate refused")


class UnclearedUrlError(Exception):
    """A gated fetch was asked for a URL that is not the URL of a cleared file.

    The text names the HOST only (``safe_message``), never the path, query, fragment or user
    information of the URL (R1.13). The URL itself is not stored on the exception.
    """

    def __init__(self, host: str) -> None:
        self.safe_message: str = f"URL is not the URL of a cleared file (host {host})"
        super().__init__(self.safe_message)


def _describe(refusal: GateRefusal) -> str:
    statuses = ", ".join(f"{entry_id}={status}" for entry_id, status in refusal.entries)
    suffix = f" (licence entries: {statuses})" if statuses else ""
    return f"dataset {refusal.dataset_id!r}, file {refusal.file!r}: {refusal.reason}{suffix}"


def _missing_fields(entry: LicenceEntry) -> list[str]:
    missing: list[str] = []
    for name in _REQUIRED_FIELDS:
        value = getattr(entry, name)
        if value is None or (isinstance(value, (list, str)) and not value):
            missing.append(name)
    return missing


def is_complete_confirmed(entry: LicenceEntry) -> bool:
    """True only for status ``confirmed`` with every field of R1.2 present."""
    return entry.status == "confirmed" and not _missing_fields(entry)


def _status_text(entry: LicenceEntry) -> str:
    missing = _missing_fields(entry)
    if entry.status == "confirmed" and missing:
        return f"confirmed-but-incomplete (missing: {', '.join(missing)})"
    return entry.status


def _scope_file_info(scope: ScopeDecision, file: str) -> tuple[str | None, tuple[str, ...]]:
    for item in scope.files:
        if item.path == file:
            return item.group, tuple(item.licence_entries)
    return None, ()


def _covering_entries(record: DatasetRecord, scope: ScopeDecision, file: str) -> list[LicenceEntry]:
    group, listed_ids = _scope_file_info(scope, file)
    return [
        entry
        for entry in record.licence_entries
        if file in entry.covers or (group is not None and group in entry.covers) or entry.entry_id in listed_ids
    ]


def _refuse_all(dataset_id: str, files: Sequence[str], reason: str) -> list[GateRefusal]:
    return [GateRefusal(dataset_id, file, (), reason) for file in files]


def _gate_one(record: DatasetRecord, scope: ScopeDecision, file: str) -> GateRefusal | None:
    covering = _covering_entries(record, scope, file)
    if not covering:
        return GateRefusal(record.dataset_id, file, (), "missing item: no licence entry covers this file")
    bad = tuple((e.entry_id, _status_text(e)) for e in covering if not is_complete_confirmed(e))
    if bad:
        return GateRefusal(record.dataset_id, file, bad, "licence status is not confirmed")
    if all(item.path != file for item in scope.files):
        return GateRefusal(record.dataset_id, file, (), "missing item: file is not in the Scope_Decision")
    return None


def gate_files(
    record: DatasetRecord | None,
    scope: ScopeDecision | None,
    files: Sequence[str],
    *,
    dataset_id: str | None = None,
) -> list[GateRefusal]:
    """Return one refusal per file that may not be downloaded; an empty list means all are cleared.

    A file is refused when the record is missing or unparseable (``None``), the Scope_Decision
    is missing, no entry covers the file, or ANY covering entry is not a complete confirmed entry.
    ``dataset_id`` names the dataset in the error only when ``record`` is ``None``.
    """
    name = record.dataset_id if record is not None else (dataset_id or UNKNOWN_DATASET)
    if record is None:
        return _refuse_all(name, files, "missing item: Dataset_Record is missing or cannot be parsed")
    if scope is None:
        return _refuse_all(name, files, "missing item: Scope_Decision is missing")
    refusals = (_gate_one(record, scope, file) for file in files)
    return [r for r in refusals if r is not None]


def require_cleared(
    record: DatasetRecord | None,
    scope: ScopeDecision | None,
    files: Sequence[str],
    *,
    dataset_id: str | None = None,
) -> frozenset[str]:
    """Return the cleared files or raise ``LicenceRefused``. Opens no connection and writes nothing.

    Call it before building any fetch object (R1.3) and before verifying existing raw files (R1.8).
    An empty ``files`` sequence is refused, because nothing would be cleared.
    """
    if not files:
        name = record.dataset_id if record is not None else (dataset_id or UNKNOWN_DATASET)
        raise LicenceRefused([GateRefusal(name, "<no files>", (), "missing item: no files were requested")])
    refusals = gate_files(record, scope, files, dataset_id=dataset_id)
    if refusals:
        raise LicenceRefused(refusals)
    return frozenset(files)


def make_gated_fetch(fetch: Fetch, cleared_urls: Mapping[str, str]) -> Fetch:
    """Wrap ``fetch`` so it reaches only the URLs in ``cleared_urls`` (file path -> URL).

    Any other URL raises ``UnclearedUrlError`` before ``fetch`` is called; its text names the host
    only. The inner stream object is returned itself, so its ``final_host``, ``redirect_count``
    and ``close`` reach the caller.

    The gate approves LICENCE STATUS only. It does not check the URL against the https rule or the
    Redirect_Host_List; those checks run in the script and in the fetch module.
    """
    allowed = frozenset(cleared_urls.values())

    def gated(url: str) -> Iterable[bytes]:
        if url not in allowed:
            raise UnclearedUrlError(safe_host(url))
        return fetch(url)

    return gated


# ---------------------------------------------------------------- Committed_ID_Route decision (R2.17, R14.13, R18.9)
#
# Hash_Only_Route is the default. The committed route needs every condition below, each stated
# explicitly. A missing, null, unknown or unexpected value counts as not met (fail closed). The
# checks do not assume the model was validated.


def _entry_gaps(record: DatasetRecord, basis: WorkerIdBasis) -> list[str]:
    entry = next((e for e in record.licence_entries if e.entry_id == basis.licence_entry), None)
    if entry is None:
        return ["committed route: governing Licence_Entry not found"]
    gaps: list[str] = []
    if not is_complete_confirmed(entry):
        gaps.append("committed route: Licence_Entry is not a complete confirmed entry")
    if entry.permits_redistribution is not True:
        gaps.append("committed route: redistribution not explicitly permitted (permits_redistribution is not True)")
    return gaps


def _approval_gaps(basis: WorkerIdBasis) -> list[str]:
    approval = basis.owner_approval
    if approval is None:
        return ["committed route: no recorded owner approval"]
    gaps: list[str] = []
    if approval.acknowledges_ids_not_anonymous is not True:
        gaps.append("committed route: owner approval lacks the R18.9 acknowledgement that pseudonymous IDs are not anonymous")
    if approval.acknowledges_stable_ids_link_records is not True:
        gaps.append("committed route: owner approval lacks the R18.9 acknowledgement that stable IDs can link the records of one person")
    return gaps


def committed_route_gaps(record: DatasetRecord) -> list[str]:
    """One message per condition of the Committed_ID_Route that is missing or unproven; empty means all hold."""
    basis = record.worker_id_basis
    if not isinstance(basis, WorkerIdBasis):
        return ["committed route: no Worker_ID_Basis"]
    gaps: list[str] = []
    if basis.id_classification not in ("pseudonymous", "non_identifying"):
        gaps.append(
            "committed route: IDs not documented as pseudonymous or non-identifying "
            f"(classification: {basis.id_classification})"
        )
    gaps.extend(_entry_gaps(record, basis))
    gaps.extend(_approval_gaps(basis))
    justification = basis.committed_route_justification
    if not isinstance(justification, str) or not justification.strip():
        gaps.append("committed route: no specific justification recorded (R18.9)")
    return gaps


def decide_route(record: DatasetRecord) -> Literal["hash_only", "committed"]:
    """Hash_Only_Route unless the record states committed and every condition holds."""
    basis = record.worker_id_basis
    if isinstance(basis, WorkerIdBasis) and basis.route == "committed" and not committed_route_gaps(record):
        return "committed"
    return "hash_only"
