"""Summarize from Feedback checks (design C7, task 15.1; R2.13, R10.1).

One check, reading only the Dataset_Record and the Scope_Decision. It reads no Raw_File and no loader table.

* ``summarize_from_feedback.two_licences_recorded``: the Dataset_Record holds a separate Licence_Entry for the code
  repository, which covers no in-scope source file, and every in-scope source file (a Scope_Decision file with role
  ``collect``; the dataset is recorded but not collected, so none is downloaded) is covered by a Licence_Entry
  that names both the repository licence and the Reddit TL;DR licence, with the source URL of each. The licence
  names are matched in ``licence_id`` and the URLs in ``source_url`` and ``attribution``, because one entry holds
  one ``source_url`` field (R2.13). The check never sets or reads a Licence_Status as a decision: an unconfirmed
  entry passes this check, and the Licence_Gate decides downloads separately.

The details hold entry IDs, file paths and counts only.
"""
from __future__ import annotations

import re

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, StudyStatus
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.docs import LicenceEntry

NAME_LICENCES = "summarize_from_feedback.two_licences_recorded"
REQUIREMENTS_LICENCES: tuple[str, ...] = ("2.13", "10.1")
REPOSITORY_LICENCE = re.compile(r"(?i)\bmit\b")
TLDR_LICENCE = re.compile(r"(?i)(reddit|tl;?dr)")
REPOSITORY_URL = "github.com/openai/summarize-from-feedback"
REPOSITORY_URL_RAW = "raw.githubusercontent.com/openai/summarize-from-feedback"
TLDR_URL = "zenodo.org/record/1168855"
MAX_LISTED = 20


def _result(problems: list[str], counts: dict[str, JsonValue]) -> list[StudyCheckResult]:
    status: StudyStatus = "fail" if problems else "pass"
    details: dict[str, JsonValue] = {"problems": list(problems[:MAX_LISTED]), "counts": counts}
    return [StudyCheckResult(NAME_LICENCES, REQUIREMENTS_LICENCES, status, 0, len(problems), details, ())]


def _entry_text(entry: LicenceEntry) -> str:
    """The URL-bearing text of one entry: its source URL and its attribution."""
    return " ".join(part for part in (entry.source_url, entry.attribution) if part)


def names_both_licences(entry: LicenceEntry) -> bool:
    """The entry names the repository licence and the Reddit TL;DR licence, each with a source URL."""
    text = _entry_text(entry)
    has_repository_url = REPOSITORY_URL in text or REPOSITORY_URL_RAW in text
    names = REPOSITORY_LICENCE.search(entry.licence_id) is not None and TLDR_LICENCE.search(entry.licence_id) is not None
    return names and entry.source_url is not None and has_repository_url and TLDR_URL in text


def _in_scope(ctx: StudyCheckContext) -> list[str]:
    """Paths of the in-scope source files: Scope_Decision files with role ``collect``."""
    return [f.path for f in ctx.scope.files if f.role == "collect"]


def _repository_entries(ctx: StudyCheckContext, in_scope: list[str]) -> list[LicenceEntry]:
    """Entries that cover no in-scope source file: the code repository entry and any other material entry."""
    return [e for e in ctx.record.licence_entries if not set(e.covers) & set(in_scope)]


def _uncovered_files(ctx: StudyCheckContext, in_scope: list[str]) -> list[str]:
    """In-scope source files that no entry naming both licences covers, in scope order."""
    covered = {path for e in ctx.record.licence_entries if names_both_licences(e) for path in e.covers}
    return [path for path in in_scope if path not in covered]


def _scope_entry_problems(ctx: StudyCheckContext, both: set[str]) -> list[str]:
    """An in-scope source file whose Scope_Decision licence list names no entry that names both licences."""
    return [
        f"{f.path}: the Scope_Decision names no Licence_Entry that names both licences"
        for f in ctx.scope.files
        if f.role == "collect" and not set(f.licence_entries) & both
    ]


def check_two_licences_recorded(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    in_scope = _in_scope(ctx)
    repository = _repository_entries(ctx, in_scope)
    both = {e.entry_id for e in ctx.record.licence_entries if names_both_licences(e)}
    problems: list[str] = []
    if len(ctx.record.licence_entries) < 2:
        problems.append("the Dataset_Record holds fewer than two Licence_Entries")
    if not repository:
        problems.append("no separate Licence_Entry for the code repository (one that covers no in-scope source file)")
    if not both:
        problems.append("no Licence_Entry names both the repository licence and the Reddit TL;DR licence with their source URLs")
    if not in_scope:
        problems.append("the Scope_Decision lists no in-scope source file")
    problems += [f"{path}: not covered by a Licence_Entry that names both licences" for path in _uncovered_files(ctx, in_scope)]
    problems += _scope_entry_problems(ctx, both)
    counts: dict[str, JsonValue] = {
        "licence_entries": len(ctx.record.licence_entries),
        "repository_entries": len(repository),
        "entries_naming_both_licences": len(both),
        "in_scope_files": len(in_scope),
    }
    return _result(problems, counts)


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """The Summarize from Feedback checks, in report order."""
    return (StudyCheckSpec((NAME_LICENCES,), REQUIREMENTS_LICENCES, check_two_licences_recorded),)
