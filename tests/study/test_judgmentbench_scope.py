"""JudgmentBench PDF exclusion (task 16.13, R3.1, R3.8).
The committed Scope_Decision excludes every PDF with the reason "use in Stage 4 not decided". Adding the
PDFs later is a data change: a new Scope_Decision with ``role`` set to ``collect`` and a new Pin_File, with
a new ``scope_version`` and ``pin_version`` committed together. These tests show with a synthetic
Scope_Decision (the committed one with the PDFs set to ``collect``) that the pin, download-plan and
loader code needs no change for that, and that no code under ``src/`` or ``scripts/`` names a
JudgmentBench path. No real data and no network. The synthetic PDF files hold bytes that are not valid
text, so a loader that opened one would fail.
"""
from __future__ import annotations
import hashlib
from pathlib import Path
from typing import Any
import pytest
from annotation_autopsy.ingest.study.docs import (
    DatasetRecord,
    PinApproval,
    PinCapture,
    PinFile,
    ScopeDecision,
    read_document,
)
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import FileListing, PinSettings, build_proposed_pin_file, check_pin_file
from tests.fixtures import study_judgmentbench as jb
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import COMMIT, Env
from tests.support.study_pin_digest import with_digest
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "judgmentbench"
PDF_REASON = "use in Stage 4 not decided"
PDF_COUNT = 27
COLLECTED_COUNT = 12
NEXT_SCOPE_VERSION = "scope-synthetic-next"
NEXT_PIN_VERSION = "pin-synthetic-next"
PDF_LICENCE = "synthetic-pdf-licence"
PDF_BYTES = b"\xff\xfe synthetic placeholder, not valid UTF-8 and not a PDF \x00\x80"
ATTRIBUTES_NAME = "judgmentbench_attributes_research_only.csv"
CAPTURE = PinCapture(captured_at_utc="synthetic-time", tool_revision="synthetic-rev", captured_by="synthetic-person")
@pytest.fixture(scope="module")
def scope() -> ScopeDecision:
    return read_document(FOLDER / "scope_decision.json", ScopeDecision)
@pytest.fixture(scope="module")
def pin() -> PinFile:
    return read_document(FOLDER / "pin_file.json", PinFile)
@pytest.fixture(scope="module")
def record() -> DatasetRecord:
    return read_document(FOLDER / "dataset_record.json", DatasetRecord)
@pytest.fixture(scope="module")
def mapping() -> StudyMapping:
    return read_study_mapping(FOLDER / "field_mapping.md")
def is_pdf(path: str) -> bool:
    return path.lower().endswith(".pdf")
def pdf_paths(scope: ScopeDecision) -> list[str]:
    return [f.path for f in scope.files if is_pdf(f.path)]
def with_pdfs_collected(scope: ScopeDecision, scope_version: str = NEXT_SCOPE_VERSION) -> ScopeDecision:
    """The committed Scope_Decision with every PDF set to ``collect``: a data change only."""
    files = [
        f.model_copy(update={"role": "collect", "reason": None, "licence_entries": [PDF_LICENCE]}) if is_pdf(f.path) else f
        for f in scope.files
    ]
    return ScopeDecision.model_validate(scope.model_copy(update={"scope_version": scope_version, "files": files}).model_dump())
def approve(pin: PinFile) -> PinFile:
    approval = PinApproval(by="synthetic-owner", date="synthetic-date", approved_revision=pin.revision, confirmed_query_urls=[])
    return with_digest(pin.model_copy(update={"status": "approved", "approval": approval}))
def next_pin(scope: ScopeDecision) -> PinFile:
    """A synthetic approved Pin_File for every collected file of ``scope``, built by the real pin code."""
    paths = [f.path for f in scope.files if f.role == "collect"]
    sha = lambda p: hashlib.sha256(p.encode("utf-8")).hexdigest()  # noqa: E731
    listings = [
        FileListing(p, "https://example.invalid/" + p.replace(" ", "%20"), len(p), (("lfs_sha256", sha(p)), ("git_blob_id", "e" * 40)), ())
        for p in paths
    ]
    settings = PinSettings(NEXT_PIN_VERSION, "commit", COMMIT, CAPTURE)
    return approve(build_proposed_pin_file(scope, listings, {}, settings))
def has(problems: list[str], *needles: str) -> bool:
    return any(all(n in p for n in needles) for p in problems)
# ---------------------------------------------------------------- committed documents
def test_committed_scope_excludes_every_pdf_with_the_decision_reason(scope: ScopeDecision) -> None:
    pdfs = [f for f in scope.files if is_pdf(f.path) or f.format.lower() == "pdf"]
    assert len(pdfs) == PDF_COUNT
    assert len({f.path for f in pdfs}) == PDF_COUNT
    assert {f.role for f in pdfs} == {"exclude"}
    assert {f.reason for f in pdfs} == {PDF_REASON}
    assert {f.format for f in pdfs} == {"pdf"}
    assert not [f for f in scope.files if f.role == "collect" and (is_pdf(f.path) or f.format.lower() == "pdf")]
    assert len([f for f in scope.files if f.role == "collect"]) == COLLECTED_COUNT
def test_committed_pin_holds_no_pdf_and_matches_the_scope(scope: ScopeDecision, pin: PinFile) -> None:
    assert not [e.path for e in pin.entries if is_pdf(e.path)]
    assert len(pin.entries) == COLLECTED_COUNT
    assert pin.scope_version == scope.scope_version
    assert check_pin_file(pin, scope) == []
def test_dataset_record_states_the_exclusion_and_the_new_version_rule(record: DatasetRecord) -> None:
    notes = [u for u in record.uncertainties if u.id == "pdf-documents"]
    assert len(notes) == 1
    text = notes[0].text
    assert f'"{PDF_REASON}"' in text
    assert "new scope_version and pin_version committed together" in text
    assert text.endswith(".") and text.count(". ") == 0, "the note is one sentence"
# ---------------------------------------------------------------- a Scope_Decision with the PDFs set to collect
def test_scope_with_pdfs_collected_is_valid_and_changes_only_the_pdf_files(scope: ScopeDecision) -> None:
    changed = with_pdfs_collected(scope)
    assert changed.scope_version == NEXT_SCOPE_VERSION != scope.scope_version
    assert [f.path for f in changed.files] == [f.path for f in scope.files]
    assert len([f for f in changed.files if f.role == "collect"]) == COLLECTED_COUNT + PDF_COUNT
    unchanged = [(a, b) for a, b in zip(scope.files, changed.files, strict=True) if not is_pdf(a.path)]
    assert all(a == b for a, b in unchanged)
    assert all(f.role == "collect" and f.reason is None for f in changed.files if is_pdf(f.path))
def test_committed_pin_is_refused_for_the_changed_scope_until_a_new_pin_is_committed(
    scope: ScopeDecision, pin: PinFile
) -> None:
    same_version = check_pin_file(pin, with_pdfs_collected(scope, scope.scope_version))
    for path in pdf_paths(scope):
        assert has(same_version, "marked collect and has no Pin_File entry", ascii(path)[1:-1])
    assert len([p for p in same_version if "marked collect and has no Pin_File entry" in p]) == PDF_COUNT
    new_version = check_pin_file(pin, with_pdfs_collected(scope))
    assert has(new_version, "scope_version", "differs from the Scope_Decision")
def test_pin_code_builds_and_accepts_a_new_pin_for_the_changed_scope_without_code_changes(scope: ScopeDecision) -> None:
    changed = with_pdfs_collected(scope)
    new_pin = next_pin(changed)
    assert new_pin.pin_version == NEXT_PIN_VERSION
    assert new_pin.scope_version == changed.scope_version
    assert [e.path for e in new_pin.entries] == [f.path for f in changed.files if f.role == "collect"]
    assert check_pin_file(new_pin, changed) == []
    assert check_pin_file(new_pin, scope) != [], "the new Pin_File does not fit the committed Scope_Decision"
def test_loader_output_is_the_same_when_the_pdfs_are_collected(
    tmp_path: Path, scope: ScopeDecision, record: DatasetRecord, mapping: StudyMapping
) -> None:
    """The loader reads tabular files only: a collected PDF is neither opened nor decoded."""
    outputs: dict[str, dict[str, bytes]] = {}
    for label, with_pdfs in (("plain", False), ("pdfs", True)):
        root = tmp_path / label
        paths = StudyPaths(root)
        files = [f for f in scope.files if f.role == "collect"]
        entries: list[dict[str, Any]] = []
        for path, text in jb.FILES.items():
            body = text.encode("utf-8")
            target = paths.raw_dir(jb.DATASET_ID).joinpath(*path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
            entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                             revision=COMMIT, identifiers=[], unclassified=[]))
        scope_files = [
            fx.scope_file_data(path=f.path, group=f.group, format=f.format, delimiter=f.delimiter, model_id=f.model_id)
            for f in files
        ]
        if with_pdfs:
            for index, path in enumerate(pdf_paths(scope), start=1):
                body = PDF_BYTES + str(index).encode()
                target = paths.raw_dir(jb.DATASET_ID).joinpath(*path.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                                 revision=COMMIT, identifiers=[], unclassified=[]))
                scope_files.append(fx.scope_file_data(path=path, group="documents_pdf", format="pdf", delimiter=None))
        timing = [t.model_dump(mode="json") for t in record.timing]
        env = Env(root, paths, mapping, fx.dataset_record(dataset_id=jb.DATASET_ID, timing=timing),
                  fx.scope_decision(files=scope_files),
                  fx.pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries),
                  jb.DATASET_ID)
        out = root / "data" / "processed" / jb.DATASET_ID
        env.load(output_dir=out, attributes_path=out / ATTRIBUTES_NAME)
        outputs[label] = {p.name: p.read_bytes() for p in sorted(out.glob("*")) if p.is_file()}
    assert outputs["plain"], "the load wrote no table"
    assert outputs["pdfs"] == outputs["plain"]
# ---------------------------------------------------------------- no code names a JudgmentBench path
def code_files() -> list[Path]:
    return sorted([*(ROOT / "src").rglob("*.py"), *(ROOT / "scripts").rglob("*.py")])
def test_no_code_file_names_a_judgmentbench_path(scope: ScopeDecision) -> None:
    files = code_files()
    assert len(files) > 20, "the scan found too few code files"
    names = [f.path for f in scope.files] + ["excluded_pdf"]
    found = sorted(
        f"{file.relative_to(ROOT).as_posix()}: {name}"
        for file in files
        for text in [file.read_text(encoding="utf-8")]
        for name in names
        if name in text
    )
    assert found == []
def test_the_path_scan_would_flag_a_code_file_that_names_a_path(tmp_path: Path, scope: ScopeDecision) -> None:
    planted = tmp_path / "planted.py"
    planted.write_text(f'PATH = "{pdf_paths(scope)[0]}"\n', encoding="utf-8")
    text = planted.read_text(encoding="utf-8")
    assert [f.path for f in scope.files if f.path in text] == [pdf_paths(scope)[0]]
