"""Encoding check of every file created or changed by tasks 5.8 to 5.15 (task 5.16).

Each file is read as bytes. It fails on a missing file, a UTF-8 byte order mark, a CRLF
sequence, or invalid UTF-8. ``scripts/download_dices.py``, ``tests/support/network_scan.py``
and ``tasks.meta.json`` are deliberately not listed: this work does not change them.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BOM = b"\xef\xbb\xbf"

GROUP5_FILES: tuple[str, ...] = (
    ".gitignore",
    # source modules
    "src/annotation_autopsy/ingest/study/docs.py",
    "src/annotation_autopsy/ingest/study/download.py",
    "src/annotation_autopsy/ingest/study/gitstate.py",
    "src/annotation_autopsy/ingest/study/licence.py",
    "src/annotation_autopsy/ingest/study/pinning.py",
    "src/annotation_autopsy/ingest/study/snapshot.py",
    "src/annotation_autopsy/ingest/study/urltext.py",
    # scripts
    "scripts/download_study.py",
    "scripts/fetch_study.py",
    "scripts/pin_study.py",
    # fixtures and helpers
    "tests/fixtures/study_synthetic.py",
    "tests/study/conftest.py",
    "tests/support/gitignore_text.py",
    "tests/support/stream_doubles.py",
    "tests/support/study_pin_digest.py",
    # extended tests
    "tests/study/test_docs.py",
    "tests/study/test_licence_gate.py",
    "tests/study/test_path_set.py",
    "tests/study/test_r342_limitation.py",
    "tests/study/test_snapshot_manifest.py",
    # new tests
    "tests/study/test_capture_record.py",
    "tests/study/test_checksum_formats.py",
    "tests/study/test_content_pinned_download.py",
    "tests/study/test_download_preflight.py",
    "tests/study/test_download_preflight_fs.py",
    "tests/study/test_download_script.py",
    "tests/study/test_download_script_order.py",
    "tests/study/test_download_study.py",
    "tests/study/test_error_text.py",
    "tests/study/test_fetch_study.py",
    "tests/study/test_gitignore_sources.py",
    "tests/study/test_gitstate.py",
    "tests/study/test_host_patterns.py",
    "tests/study/test_iterator_closure.py",
    "tests/study/test_pin_digest.py",
    "tests/study/test_pin_host_list.py",
    "tests/study/test_pin_script.py",
    "tests/study/test_pin_script_order.py",
    "tests/study/test_pin_url_check.py",
    "tests/study/test_pinning.py",
    "tests/study/test_scope_pin_files.py",
    "tests/study/test_urltext.py",
)

NOT_CHANGED = (
    "scripts/download_dices.py",
    "tests/support/network_scan.py",
    ".kiro/specs/study-datasets-collection/tasks.meta.json",
)


def test_list_has_no_duplicates_and_excludes_untouched_files() -> None:
    assert len(set(GROUP5_FILES)) == len(GROUP5_FILES)
    assert not set(NOT_CHANGED) & set(GROUP5_FILES)


@pytest.mark.parametrize("rel", GROUP5_FILES)
def test_group5_file_is_utf8_without_bom_and_lf(rel: str) -> None:
    path = REPO_ROOT / rel
    assert path.is_file(), f"missing file: {rel}"
    data = path.read_bytes()
    assert not data.startswith(BOM), f"UTF-8 byte order mark: {rel}"
    assert b"\r\n" not in data, f"CRLF sequence: {rel}"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:  # pragma: no cover - failure path
        pytest.fail(f"invalid UTF-8 in {rel}: {exc.reason} at byte {exc.start}")
