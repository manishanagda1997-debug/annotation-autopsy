"""Task 6.4: the case service."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from annotation_autopsy.app import service
from annotation_autopsy.app.decision_file import Recorded, sha256_of_bytes
from annotation_autopsy.app.provider import SampleProvider
from annotation_autopsy.app.service import CaseView, ProviderFailure, file_guideline_lookup, import_view, open_case, select_view, submit_decision
from annotation_autopsy.app.vm_screens import ErrorView
from annotation_autopsy.report.constructed_samples import DEMO_GUIDELINE
from annotation_autopsy.report.sample_dossiers import SAMPLES, sample
from annotation_autopsy.report.sample_fixtures import INVALID_FIXTURES, dossier_bytes
from tests.support.decision_tools import BytesProvider, place
from tests.support.expected_matrix import MATRIX
from tests.support.vm_tools import CAT, sample_import

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "data" / "demo_samples"
LOOKUP = file_guideline_lookup({"1.0": DEMO_GUIDELINE})


def key(sample_id: str) -> tuple[str, str | None]:
    case = sample(sample_id)["case"]
    return case["task_id"], case["annotation_id"]


@pytest.mark.parametrize("sample_id", sorted(SAMPLES))
def test_service_returns_a_case_view_for_every_valid_sample(sample_id: str, tmp_path: Path) -> None:
    outcome = open_case(SampleProvider(BUNDLE), sample_import(), *key(sample_id), tmp_path, CAT, LOOKUP)
    assert isinstance(outcome, CaseView), outcome
    assert outcome.view.outcome.internal_label.value == MATRIX[sample_id].outcome
    assert outcome.dossier_sha256 == sha256_of_bytes((BUNDLE / "dossiers" / f"{sample_id}.dossier.json").read_bytes())


@pytest.mark.parametrize("fixture", [f for f in INVALID_FIXTURES], ids=lambda f: f.fixture_id)
def test_service_returns_error_views_E1_to_E5_for_invalid_fixtures(fixture, tmp_path: Path) -> None:
    provider = BytesProvider({("T", None): fixture.build()})
    outcome = open_case(provider, sample_import(), "T", None, tmp_path, CAT)
    assert isinstance(outcome, ErrorView) and outcome.error_view == fixture.error_view


def test_service_hashes_the_bytes_before_parsing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    order: list[str] = []
    real_hash, real_validate = service.sha256_of_bytes, service.validate_dossier_bytes
    monkeypatch.setattr(service, "sha256_of_bytes", lambda data: order.append("hash") or real_hash(data))
    monkeypatch.setattr(service, "validate_dossier_bytes", lambda data, **kw: order.append("validate") or real_validate(data, **kw))
    open_case(BytesProvider({key("S01"): dossier_bytes("S01")}), sample_import(), *key("S01"), tmp_path, CAT)
    assert order == ["hash", "validate"]


def test_service_shows_decision_files_for_the_matching_hash_only(tmp_path: Path) -> None:
    place(tmp_path, "D02", "D11", "D05")
    outcome = open_case(BytesProvider({key("S01"): dossier_bytes("S01")}), sample_import(), *key("S01"), tmp_path, CAT)
    panel = outcome.view.human_decision
    assert panel.current.decision_id == "DEMO-DECISION-002" and [h.decision_id for h in panel.history] == ["DEMO-DECISION-011"]
    assert panel.not_applying == ()  # D05 belongs to S05


def test_service_never_calls_the_provider_on_import_or_select() -> None:
    provider = BytesProvider({})
    import_view(sample_import(), CAT)
    select_view(sample_import(), CAT)
    assert provider.calls == 0
    for fn in (import_view, select_view):
        assert "provider" not in fn.__code__.co_varnames


def test_service_has_no_flask_import() -> None:
    tree = ast.parse(Path(service.__file__).read_text(encoding="utf-8"))
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not {m for m in modules if m.split(".")[0] in {"flask", "jinja2", "werkzeug"}}


def test_service_reports_provider_failure_as_a_plain_error(tmp_path: Path) -> None:
    outcome = open_case(BytesProvider({}), sample_import(), "DEMO-T-999", None, tmp_path, CAT)
    assert isinstance(outcome, ProviderFailure)
    assert outcome.message.value == "The dossier could not be loaded. No dossier is available for this submission."


def test_submit_records_then_open_shows_it_as_current(tmp_path: Path) -> None:
    provider = BytesProvider({key("S01"): dossier_bytes("S01")})
    shown = open_case(provider, sample_import(), *key("S01"), tmp_path, CAT)
    outcome = submit_decision(provider, sample_import(), *key("S01"), shown.dossier_sha256, "uphold_reviewer_decision", "reviewer", "Fictional rationale.", tmp_path, CAT)
    assert isinstance(outcome, Recorded)
    after = open_case(provider, sample_import(), *key("S01"), tmp_path, CAT)
    assert after.view.human_decision.current.decision_id == outcome.decision_id


def test_submit_after_the_dossier_changed_returns_E7_and_writes_nothing(tmp_path: Path) -> None:
    provider = BytesProvider({key("S01"): dossier_bytes("S01")})
    shown = open_case(provider, sample_import(), *key("S01"), tmp_path, CAT)
    provider.by_key[key("S01")] = dossier_bytes("S01").replace(b"Fictional", b"Changed", 1)
    outcome = submit_decision(provider, sample_import(), *key("S01"), shown.dossier_sha256, "uphold_reviewer_decision", "reviewer", None, tmp_path, CAT)
    assert isinstance(outcome, ErrorView) and outcome.error_view == "E7" and list(tmp_path.iterdir()) == []


def test_file_guideline_lookup_reads_known_versions_only() -> None:
    assert LOOKUP("1.0")[35].startswith("2.1 ") and LOOKUP("9.9") is None
    assert json.loads(dossier_bytes("S01"))["guideline_ref"]["resolved_version"] == "1.0"
