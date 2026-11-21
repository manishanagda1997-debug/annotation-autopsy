"""Snapshot helpers of the study datasets.

This part holds the pure path rules (R3.28 to R3.33). They are text functions: they give
the same answer on every operating system and never touch the file system. Every message
and every stored path text is built with ``ascii()``, so a lone surrogate or any other
unprintable character cannot break printing or UTF-8 encoding.

The second part (``Inspection``, ``os_inspect``, ``safe_destination``,
``safe_snapshot_rename``) is the only part that touches the file system. It inspects
links (symlinks, junctions, reparse points) and checks containment inside the anchor.
It fails closed: any inspection or resolve error other than "not found" refuses.

Limitation R3.42: preservation outcomes hold only while no other process changes a
relevant filesystem path during the run. A path check and the following operation can be
separated by a race (design S9, check-then-use). Every check and refusal still runs and
fails closed. A shared or production setting would need platform-specific no-follow
handling (handle-based operations). ``safe_snapshot_rename`` is meant to be called
twice by the caller: once early and once immediately before the rename.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Protocol

RESERVED_CHARACTERS: frozenset[str] = frozenset('<>:"|?*')
_RESERVED_DEVICE_NAMES: frozenset[str] = frozenset(
    ["con", "prn", "aux", "nul", "conin$", "conout$"]
    + [f"com{n}" for n in range(1, 10)]
    + [f"lpt{n}" for n in range(1, 10)]
    + [f"{base}{sup}" for base in ("com", "lpt") for sup in ("\u00b9", "\u00b2", "\u00b3")]
)


class ManifestError(ValueError):
    """A path or manifest value breaks a rule; the message names the path and the rule."""


@dataclass(frozen=True)
class PathProblem:
    """One broken path rule. ``path``, ``segment`` and ``other_path`` are escaped (ascii)."""

    path: str
    rule: str
    segment: str | None = None
    detail: str | None = None
    other_path: str | None = None


def _esc(text: str) -> str:
    return ascii(text)


def _problem(
    path: str, rule: str, segment: str | None = None, detail: str | None = None
) -> PathProblem:
    return PathProblem(_esc(path), rule, None if segment is None else _esc(segment), detail)


def _is_control(ch: str) -> bool:
    cp = ord(ch)
    return cp <= 0x1F or 0x7F <= cp <= 0x9F


def _is_surrogate(ch: str) -> bool:
    return 0xD800 <= ord(ch) <= 0xDFFF


def _char_detail(ch: str) -> str:
    return f"U+{ord(ch):04X} {_esc(ch)}"


def _prefix_problems(path: str) -> tuple[list[PathProblem], str]:
    """Rules about the start of the path; returns the problems and the path without leading slashes."""
    found: list[PathProblem] = []
    if path.startswith("//") or path.startswith("\\\\"):
        found.append(_problem(path, "unc"))
    elif path.startswith("/"):
        found.append(_problem(path, "absolute"))
    if len(path) >= 2 and path[1] == ":" and path[0].isascii() and path[0].isalpha():
        found.append(_problem(path, "drive_qualified", path.split("/")[0]))
    return found, path.lstrip("/")


def _segment_problems(path: str, segment: str) -> list[PathProblem]:
    found: list[PathProblem] = []
    if segment == "":
        return [_problem(path, "empty_segment", segment)]
    if segment == ".":
        return [_problem(path, "dot_segment", segment)]
    if segment == "..":
        return [_problem(path, "dotdot_segment", segment)]
    for ch in segment:
        if ch in RESERVED_CHARACTERS:
            found.append(_problem(path, "reserved_character", segment, _char_detail(ch)))
        elif _is_control(ch):
            found.append(_problem(path, "control_character", segment, _char_detail(ch)))
    head = segment.split(".", 1)[0].rstrip(" ")
    if head.casefold() in _RESERVED_DEVICE_NAMES:
        found.append(_problem(path, "reserved_name", segment, _esc(head)))
    if segment.endswith(" "):
        found.append(_problem(path, "trailing_space", segment))
    if segment.endswith("."):
        found.append(_problem(path, "trailing_dot", segment))
    return found


def canonical_path_problems(path: str) -> list[PathProblem]:
    """Return every broken rule of ``path`` (empty list if it is a Canonical_Path)."""
    if path == "":
        return [_problem(path, "empty_path")]
    found: list[PathProblem] = []
    if "\\" in path:
        found.append(_problem(path, "backslash"))
    for ch in path:
        if _is_surrogate(ch):
            found.append(_problem(path, "lone_surrogate", None, _char_detail(ch)))
    prefix, rest = _prefix_problems(path)
    found.extend(prefix)
    if rest:
        for segment in rest.split("/"):
            found.extend(_segment_problems(path, segment))
    return found


def _format_problem(problem: PathProblem) -> str:
    parts = [f"path {problem.path}", f"rule {problem.rule}"]
    if problem.segment is not None:
        parts.append(f"segment {problem.segment}")
    if problem.detail is not None:
        parts.append(f"detail {problem.detail}")
    if problem.other_path is not None:
        parts.append(f"other path {problem.other_path}")
    return ", ".join(parts)


def canonical_path(path: str) -> str:
    """Return ``path`` unchanged, or raise ``ManifestError`` naming the path and the rules."""
    problems = canonical_path_problems(path)
    if problems:
        raise ManifestError("; ".join(_format_problem(p) for p in problems))
    return path


def _fold(path: str) -> str:
    return "/".join(segment.casefold() for segment in path.split("/"))


def _sort_key(p: PathProblem) -> tuple[str, str, str, str, str]:
    return (p.path, p.rule, p.other_path or "", p.segment or "", p.detail or "")


RESERVED_SUFFIXES: tuple[str, ...] = (".capture.json", ".provenance.json")


def _reserved_suffix_problems(path: str) -> list[PathProblem]:
    """A collected path may not end in a suffix owned by the Capture_Record or Provenance_Record (R4.20)."""
    folded = path.casefold()
    return [_problem(path, "reserved_suffix", None, suffix) for suffix in RESERVED_SUFFIXES if folded.endswith(suffix)]


def check_path_set(paths: Sequence[str]) -> list[PathProblem]:
    """Check a whole list of paths; the result does not depend on the input order.

    ``str.casefold()`` is stricter than Windows: ``ss`` and ``ß`` collide here.
    A path ending in ``.capture.json`` or ``.provenance.json`` (compared after ``str.casefold()``)
    is refused with the rule ``reserved_suffix`` (R4.20).
    """
    problems: list[PathProblem] = []
    unique = sorted(set(paths))
    for path in unique:
        problems.extend(canonical_path_problems(path))
        problems.extend(_reserved_suffix_problems(path))
    counts = Counter(paths)
    for path in unique:
        if counts[path] > 1:
            problems.append(PathProblem(_esc(path), "duplicate", None, None, _esc(path)))
    folded: dict[str, list[str]] = {}
    for path in unique:
        folded.setdefault(_fold(path), []).append(path)
    for group in folded.values():
        for i, first in enumerate(group):
            for second in group[i + 1 :]:
                problems.append(PathProblem(_esc(first), "case_collision", None, None, _esc(second)))
                problems.append(PathProblem(_esc(second), "case_collision", None, None, _esc(first)))
    directory_users: dict[str, list[str]] = {}
    for path in unique:
        parts = _fold(path).split("/")
        for n in range(1, len(parts)):
            directory_users.setdefault("/".join(parts[:n]), []).append(path)
    for key in sorted(folded):
        for file_path in folded[key]:
            for user in directory_users.get(key, []):
                problems.append(
                    PathProblem(_esc(file_path), "file_directory_conflict", None, None, _esc(user))
                )
                problems.append(
                    PathProblem(_esc(user), "file_directory_conflict", None, None, _esc(file_path))
                )
    return sorted(set(problems), key=_sort_key)


# ---------------------------------------------------------------------------
# File-system part: link inspection and containment (R3.36 to R3.39, R3.42)
# ---------------------------------------------------------------------------

_validate_path = canonical_path
_REPARSE_FLAG: int = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass(frozen=True)
class Inspection:
    """What ``os.lstat`` says about one path (it never follows a link)."""

    exists: bool
    is_link: bool = False
    is_reparse_point: bool = False
    is_dir: bool = False

    @property
    def is_any_link(self) -> bool:
        return self.is_link or self.is_reparse_point


class Inspector(Protocol):
    """Inspect one path. Raises ``FileNotFoundError`` when absent; any other ``OSError`` means
    the path cannot be inspected."""

    def __call__(self, path: Path) -> Inspection: ...


class UnsafeDestinationError(Exception):
    """A destination is refused. Carries the escaped path text and a ``reason`` code.

    The exit code (3) belongs to the scripts, not to this module.
    """

    def __init__(self, path: Path | str, reason: str) -> None:
        self.path: str = _esc(str(path))
        self.reason: str = reason
        super().__init__(f"unsafe destination: path {self.path}, reason {reason}")


class SnapshotExistsError(UnsafeDestinationError):
    """The final snapshot folder exists already (its content equals an existing snapshot)."""

    def __init__(self, path: Path | str) -> None:
        super().__init__(path, "existing_snapshot")


def _lstat_reparse(st: os.stat_result) -> bool:
    attributes = getattr(st, "st_file_attributes", 0)
    return bool(attributes & _REPARSE_FLAG)


def os_inspect(path: Path) -> Inspection:
    """Default inspector: ``os.lstat``, symlink bit, reparse attribute and junction test."""
    st = os.lstat(path)
    is_junction = getattr(os.path, "isjunction", None)
    junction = bool(is_junction(path)) if is_junction is not None else False
    return Inspection(
        exists=True,
        is_link=stat.S_ISLNK(st.st_mode),
        is_reparse_point=_lstat_reparse(st) or junction,
        is_dir=stat.S_ISDIR(st.st_mode),
    )


def _realpath(path: Path) -> Path:
    """Resolve ``path`` (a test patches this function to inject failures)."""
    return Path(os.path.realpath(path))


def _resolve(path: Path) -> Path:
    try:
        return _realpath(path)
    except (OSError, ValueError, RuntimeError) as exc:
        raise UnsafeDestinationError(path, "cannot_resolve") from exc


def _inspect_path(path: Path, inspect: Inspector) -> Inspection:
    """Inspect one path; a missing path gives ``exists=False``; other errors refuse."""
    try:
        return inspect(path)
    except FileNotFoundError:
        return Inspection(exists=False)
    except OSError as exc:
        raise UnsafeDestinationError(path, "cannot_inspect") from exc


def _refuse_link(path: Path, inspect: Inspector) -> Inspection:
    found = _inspect_path(path, inspect)
    if found.exists and found.is_any_link:
        raise UnsafeDestinationError(path, "link")
    return found


def _relative_parts(anchor: Path, path: Path) -> tuple[str, ...]:
    try:
        return path.relative_to(anchor).parts
    except ValueError as exc:
        raise UnsafeDestinationError(path, "outside_anchor") from exc


def _chain(anchor: Path, parts: Sequence[str]) -> list[Path]:
    """The anchor and every path below it, one component at a time."""
    chain = [anchor]
    for part in parts:
        chain.append(chain[-1] / part)
    return chain


def _check_chain(chain: Sequence[Path], inspect: Inspector) -> None:
    for path in chain:
        _refuse_link(path, inspect)


def _check_inside(anchor: Path, path: Path) -> None:
    """The resolved ``path`` must lie inside the resolved ``anchor``."""
    base = os.path.normcase(str(_resolve(anchor)))
    target = os.path.normcase(str(_resolve(path)))
    try:
        inside = os.path.commonpath([base, target]) == base
    except ValueError:
        inside = False
    if not inside:
        raise UnsafeDestinationError(path, "outside_anchor")


def safe_destination(
    anchor: Path, root: Path, canonical_path: str, inspect: Inspector = os_inspect
) -> Path:
    """Return the destination ``root / canonical_path`` or raise ``UnsafeDestinationError``.

    The chain is the anchor, every component down to the root, the root itself and every
    component below it up to the destination. A link, junction or reparse point refuses.
    A component that does not exist yet is accepted. Any other inspection or resolve error
    refuses (fail closed). The path rules of ``canonical_path`` apply first.
    Limitation R3.42: a race can still separate this check from the write (see module text).
    """
    validated = _validate_path(canonical_path)
    root_parts = _relative_parts(anchor, root)
    parts = (*root_parts, *validated.split("/"))
    _check_chain(_chain(anchor, parts), inspect)
    destination = root.joinpath(*validated.split("/"))
    _check_inside(anchor, destination)
    return destination


def _check_final(final: Path, inspect: Inspector) -> None:
    found = _refuse_link(final, inspect)  # a link is refused BEFORE the existence check
    if found.exists:
        raise SnapshotExistsError(final)


def safe_snapshot_rename(
    anchor: Path, pending: Path, final: Path, inspect: Inspector = os_inspect
) -> None:
    """Check that renaming ``pending`` to ``final`` is safe; raise ``UnsafeDestinationError``.

    The anchor and every existing component down to the final path are not links, the final
    path is refused as a link before the existence check, an existing final folder stops with
    reason ``existing_snapshot`` (its content equals an existing snapshot), the resolved final
    path is inside the resolved anchor and the pending folder is not a link.
    The caller calls this check twice: early, and again immediately before the rename.
    Limitation R3.42: a race can still separate the check from the rename.
    """
    chain = _chain(anchor, _relative_parts(anchor, final))
    _check_chain(chain[:-1], inspect)
    _check_final(final, inspect)
    _check_inside(anchor, final)
    _refuse_link(pending, inspect)

# ---------------------------------------------------------------------------
# Anchor: data/ and data/raw/ (R3.40, R3.41)
# ---------------------------------------------------------------------------
def _inside_real(base: Path, target: Path) -> bool:
    """True when the real location ``target`` lies inside the real location ``base``."""
    low_base = os.path.normcase(str(base))
    try:
        return os.path.commonpath([low_base, os.path.normcase(str(target))]) == low_base
    except ValueError:
        return False


def _check_anchor_folder(path: Path, inspect: Inspector) -> Inspection:
    """Inspect one anchor folder: a link or reparse point refuses; a non-folder refuses."""
    found = _refuse_link(path, inspect)
    if found.exists and not found.is_dir:
        raise UnsafeDestinationError(path, "not_directory")
    return found


def _check_raw_inside(real_root: Path, raw: Path) -> Path:
    """Return the real location of ``raw``; it must lie inside the real repository root."""
    real_raw = _resolve(raw)
    if not _inside_real(real_root, real_raw):
        raise UnsafeDestinationError(raw, "outside_anchor")
    return real_raw


def _create_raw(raw: Path, whole_list_ok: bool, make_dir: Callable[[Path], None]) -> None:
    """Create ``data/raw/`` with one non-recursive call, only after the whole-list check passed."""
    if not whole_list_ok:
        raise UnsafeDestinationError(raw, "whole_list_not_ok")
    try:
        make_dir(raw)
    except FileExistsError as exc:
        raise UnsafeDestinationError(raw, "created_concurrently") from exc
    except OSError as exc:
        raise UnsafeDestinationError(raw, "cannot_create") from exc


def ensure_anchor(
    repo_root: Path,
    whole_list_ok: bool,
    inspect: Inspector = os_inspect,
    make_dir: Callable[[Path], None] = os.mkdir,
) -> Path:
    """Return the resolved anchor ``data/raw/`` or raise ``UnsafeDestinationError``.

    The repository root is resolved once and is the base. ``data/`` and ``data/raw/`` must be
    ordinary folders (no symbolic link, junction or reparse point) and the real location of
    ``data/raw/`` must lie inside the real repository root. ``data/`` is never created
    (reason ``missing_data_dir``). A missing ``data/raw/`` is created with one non-recursive
    ``make_dir`` call, only when ``whole_list_ok`` is true (else reason ``whole_list_not_ok``,
    nothing is created), then inspected again under the same rules. Inspection or resolve
    errors other than "not found" fail closed (``cannot_inspect``, ``cannot_resolve``).
    Components above the repository root are not inspected. No option or environment variable
    moves ``data/raw/`` out of the repository: the root is an argument.
    """
    real_root = _resolve(repo_root)
    data = real_root / "data"
    raw = data / "raw"
    if not _check_anchor_folder(data, inspect).exists:
        raise UnsafeDestinationError(data, "missing_data_dir")
    if not _check_anchor_folder(raw, inspect).exists:
        _create_raw(raw, whole_list_ok, make_dir)
        if not _check_anchor_folder(raw, inspect).exists:
            raise UnsafeDestinationError(raw, "missing_after_create")
    return _check_raw_inside(real_root, raw)


# ---------------------------------------------------------------------------
# Snapshot_Manifest and Content_Pinned_Revision (R3.15 to R3.20, R3.27)
# ---------------------------------------------------------------------------

MANIFEST_FORMAT = "snapshot-manifest-v1"
_ENTRY_KEYS: frozenset[str] = frozenset({"path", "sha256", "size", "url"})
_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")


def _check_keys(entry: Mapping[str, object]) -> None:
    keys = set(entry)
    path_text = _esc(str(entry.get("path", "?")))
    for key in sorted(keys - _ENTRY_KEYS, key=str):
        raise ManifestError(f"path {path_text}: key {_esc(str(key))} is not allowed in a manifest entry")
    for key in sorted(_ENTRY_KEYS - keys):
        raise ManifestError(f"path {path_text}: key {key} is missing from the manifest entry")


def _check_size(path: str, size: object) -> None:
    if type(size) is not int or size < 0:
        raise ManifestError(f"path {_esc(path)}: size must be a non-negative integer, got {_esc(repr(size))}")


def _check_sha256(path: str, digest: object) -> None:
    if not isinstance(digest, str) or _SHA256_PATTERN.fullmatch(digest) is None:
        raise ManifestError(f"path {_esc(path)}: sha256 must be 64 lowercase hex characters")


def _check_url(path: str, url: object) -> None:
    if not isinstance(url, str) or url == "":
        raise ManifestError(f"path {_esc(path)}: url must be a non-empty string")
    if any(_is_surrogate(ch) for ch in url):
        raise ManifestError(f"path {_esc(path)}: rule lone_surrogate in url {_esc(url)}")


def _validated_entry(entry: Mapping[str, object]) -> dict[str, object]:
    _check_keys(entry)
    path = canonical_path(str(entry["path"]) if isinstance(entry["path"], str) else "")
    _check_size(path, entry["size"])
    _check_sha256(path, entry["sha256"])
    _check_url(path, entry["url"])
    return {"path": path, "sha256": entry["sha256"], "size": entry["size"], "url": entry["url"]}


def canonical_json_bytes(value: object) -> bytes:
    """The one canonical JSON encoder (R3.18, R3.47): sorted keys, no spaces, no ASCII escaping, UTF-8.

    The Snapshot_Manifest and the Pin_Digest both use it, so the two cannot drift apart.
    A lone surrogate in ``value`` raises ``UnicodeEncodeError``.
    """
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def manifest_bytes(entries: Iterable[Mapping[str, object]]) -> bytes:
    """Return the canonical bytes of a Snapshot_Manifest (design: exact encoding, no normalisation).

    Every entry has exactly the keys ``path``, ``sha256``, ``size``, ``url``. Any other key
    (capture date, retrieval time, Git revision, licence item, the Revision) is rejected and
    named. The paths pass ``canonical_path``; a duplicate path (exact string equality) is
    rejected and named. Case-fold collisions and file/directory conflicts belong to
    ``check_path_set`` and are not repeated here. ``size`` is a plain non-negative int,
    ``sha256`` is 64 lowercase hex, ``url`` is a non-empty string without a lone surrogate
    and is used byte for byte. An EMPTY entry list is rejected: a snapshot holds at least
    one file. Entries are sorted by the UTF-8 bytes of the path before dumping. The result
    has no BOM and no trailing newline.
    """
    checked = [_validated_entry(entry) for entry in entries]
    if not checked:
        raise ManifestError("a snapshot manifest needs at least one entry")
    seen: set[str] = set()
    for item in checked:
        path = str(item["path"])
        if path in seen:
            raise ManifestError(f"path {_esc(path)}: duplicate path in the manifest")
        seen.add(path)
    ordered = sorted(checked, key=lambda e: str(e["path"]).encode("utf-8"))
    return canonical_json_bytes({"entries": ordered, "format": MANIFEST_FORMAT})


def content_revision(manifest: bytes) -> str:
    """Return the Content_Pinned_Revision ``content-sha256:<hex>`` of the manifest bytes."""
    return "content-sha256:" + hashlib.sha256(manifest).hexdigest()


def check_revision(entries: Iterable[Mapping[str, object]], revision: str) -> None:
    """Raise ``ManifestError`` naming the expected and recomputed Revision when they differ."""
    recomputed = content_revision(manifest_bytes(entries))
    if recomputed != revision:
        raise ManifestError(
            f"revision mismatch: expected {_esc(revision)}, recomputed {_esc(recomputed)}"
        )
