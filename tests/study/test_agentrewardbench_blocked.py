"""The committed AgentRewardBench record is blocked and every download is refused (task 20.1; R1.6, R1.7, R1.11, R2.1, R18.4).

The tests read the real committed ``dataset_record.json`` and ``scope_decision.json`` of
``data/study_datasets/agentrewardbench/``. Scripts run on a temporary repository root that holds copies of
those two files. The only synthetic input is a Pin_File written in the temporary root, because the script
reads a Pin_File before any other check. Every run passes a fetch that fails the test when it is called,
and the ``default_fetch`` spy of ``test_download_script`` is active, so no network function can run.

Two refusals are shown. With the committed Scope_Decision, which collects nothing, the script stops at
exit 2 because it has no file to collect. With the same record and a Scope_Decision that lists one file as
``collect``, the licence gate stops the script at exit 3 and names the blocked entry. No run creates
``data/raw/``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NoReturn

import pytest

import download_study
from annotation_autopsy.ingest.study.docs import (
    DatasetRecord,
    PinFile,
    ScopeDecision,
    read_document,
    write_document,
)
from annotation_autopsy.ingest.study.licence import LicenceRefused, gate_files, require_cleared
from tests.study.test_download_script import (  # noqa: F401  (default_calls is an autouse fixture)
    BODY_A,
    NOW,
    URL_A,
    Spec,
    default_calls,
    pin_data,
    tree,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ID = "agentrewardbench"
ENTRY_ID = "agentrewardbench-data"
DATA_FILE = "data/annotations.csv"
STUDY_DIR = REPO_ROOT / "data" / "study_datasets" / ID
RECORD_PATH = STUDY_DIR / "dataset_record.json"
SCOPE_PATH = STUDY_DIR / "scope_decision.json"
CARD_URL = "https://huggingface.co/datasets/McGill-NLP/agent-reward-bench"


def forbidden_fetch(url: str) -> NoReturn:
    """A fetch that fails the test when it is called."""
    pytest.fail("the fetch was called for a blocked dataset")


def committed_record() -> DatasetRecord:
    return read_document(RECORD_PATH, DatasetRecord)


def committed_scope() -> ScopeDecision:
    return read_document(SCOPE_PATH, ScopeDecision)


def make_repo(tmp_path: Path, *, collect_data_file: bool, with_pin: bool) -> Path:
    """Temporary repository root holding the committed record, the chosen scope and, if asked, a synthetic pin."""
    repo = tmp_path / "repo"
    folder = repo / "data" / "study_datasets" / ID
    folder.mkdir(parents=True)
    (folder / "dataset_record.json").write_bytes(RECORD_PATH.read_bytes())
    scope: dict[str, Any] = json.loads(SCOPE_PATH.read_text(encoding="utf-8"))
    if collect_data_file:
        scope["files"][0]["role"] = "collect"
        scope["files"][0]["reason"] = None
    (folder / "scope_decision.json").write_text(json.dumps(scope), encoding="utf-8", newline="\n")
    if with_pin:
        pin = pin_data([Spec(DATA_FILE, URL_A, BODY_A)])
        write_document(folder / "pin_file.json", PinFile.model_validate(pin))
    return repo


def run_script(repo: Path) -> int:
    argv = ["--dataset-id", ID, "--root", str(repo)]
    return download_study.main(argv, fetch=forbidden_fetch, now=lambda: NOW)


# ---------------------------------------------------------------- the committed documents


def test_the_record_has_one_blocked_licence_entry() -> None:
    record = committed_record()
    assert record.dataset_id == ID
    assert len(record.licence_entries) == 1
    entry = record.licence_entries[0]
    assert entry.entry_id == ENTRY_ID
    assert entry.status == "blocked"
    assert entry.source_url == CARD_URL
    assert entry.permits_redistribution is None


def test_the_record_quotes_the_terms_and_says_research_terms_are_not_permission() -> None:
    record = committed_record()
    texts = {u.id: u.text for u in record.uncertainties}
    assert CARD_URL in texts["licence-terms-as-read"]
    assert "fair use declaration" in texts["licence-terms-as-read"]
    assert "derivatives must include the same terms" in texts["licence-terms-as-read"]
    assert "not permission" in texts["research-only-terms-not-permission"]
    assert {u.item for u in record.uncertainties if u.id.startswith(("licence-", "research-"))} == {"licence_entries"}


def test_the_scope_collects_nothing() -> None:
    scope = committed_scope()
    assert [f.path for f in scope.files if f.role == "collect"] == []
    assert DATA_FILE in [f.path for f in scope.files]


def test_no_mapping_catalogue_pin_or_download_exists() -> None:
    assert not (STUDY_DIR / "field_mapping.md").exists()
    assert not (STUDY_DIR / "pin_file.json").exists()
    assert not (REPO_ROOT / "src" / "annotation_autopsy" / "ingest" / "study" / "checks" / f"{ID}.py").exists()
    assert not (REPO_ROOT / "data" / "raw" / ID).exists()


# ---------------------------------------------------------------- the licence gate


def test_gate_files_refuses_the_data_file_and_names_the_blocked_entry() -> None:
    refusals = gate_files(committed_record(), committed_scope(), [DATA_FILE])
    assert len(refusals) == 1
    assert refusals[0].dataset_id == ID
    assert refusals[0].file == DATA_FILE
    assert refusals[0].entries == ((ENTRY_ID, "blocked"),)


def test_require_cleared_raises_for_the_data_file() -> None:
    with pytest.raises(LicenceRefused) as caught:
        require_cleared(committed_record(), committed_scope(), [DATA_FILE])
    assert f"{ENTRY_ID}=blocked" in str(caught.value)


# ---------------------------------------------------------------- download_study.py


def test_the_download_is_refused_for_the_committed_scope(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    repo = make_repo(tmp_path, collect_data_file=False, with_pin=True)
    before = tree(repo)
    assert run_script(repo) == 2
    assert "collects no file" in capsys.readouterr().err
    assert default_calls == []
    assert tree(repo) == before
    assert not (repo / "data" / "raw").exists()


def test_the_download_is_refused_without_a_pin_file(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    repo = make_repo(tmp_path, collect_data_file=False, with_pin=False)
    before = tree(repo)
    assert run_script(repo) == 2
    assert "pin_file.json" in capsys.readouterr().err
    assert default_calls == []
    assert tree(repo) == before
    assert not (repo / "data" / "raw").exists()


def test_the_licence_gate_stops_the_script_when_a_file_is_collected(
    tmp_path: Path, default_calls: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    repo = make_repo(tmp_path, collect_data_file=True, with_pin=True)
    before = tree(repo)
    assert run_script(repo) == 3
    err = capsys.readouterr().err
    assert "licence gate refused" in err
    assert f"{ENTRY_ID}=blocked" in err
    assert default_calls == []
    assert tree(repo) == before
    assert not (repo / "data" / "raw").exists()
