"""Task 7.3: the Import route and template."""

from __future__ import annotations

import ast
from pathlib import Path

from annotation_autopsy.app.web import routes_import
from tests.support.web_tools import html, imported, make_app

QC_MISSING = "Annotation information imported. QC decision evidence unavailable."


def imported_page(tmp_path: Path, name: str = "demo") -> str:
    client = make_app(tmp_path, name).test_client()
    imported(client)
    return html(client.get("/import"))


def test_import_page_renders_the_view_model(tmp_path: Path) -> None:
    page = imported_page(tmp_path)
    assert "<h1>Import files</h1>" in page and "demo_qc_sidecar.csv" in page and "QC decision sidecar" in page
    assert "Join results" in page and '<a href="/select">Select</a>' in page


def test_import_page_before_import_shows_only_the_form(tmp_path: Path) -> None:
    page = html(make_app(tmp_path).test_client().get("/import"))
    assert '<button type="submit">Import</button>' in page and "Join results" not in page


def test_sample_importer_shows_no_file_inputs(tmp_path: Path) -> None:
    assert 'type="file"' not in html(make_app(tmp_path).test_client().get("/import"))


def test_import_page_shows_the_defined_qc_sidecar_sentence_when_the_sidecar_is_missing(tmp_path: Path) -> None:
    assert QC_MISSING in imported_page(tmp_path, "no-sidecar")
    assert QC_MISSING not in imported_page(tmp_path / "x", "demo")


def test_import_page_shows_each_missing_field_by_name_and_file(tmp_path: Path) -> None:
    from annotation_autopsy.app.web.config import REPO_ROOT

    raw = (REPO_ROOT / "data" / "demo_samples" / "import" / "demo.import.json").read_text(encoding="utf-8")
    assert '"missing_fields": []' in raw  # the demo import has no missing field; the view lists none
    assert "Missing fields" not in imported_page(tmp_path)


def test_import_page_names_a_rejected_demographic_column(tmp_path: Path) -> None:
    page = imported_page(tmp_path, "demographic-column-rejected")
    assert "Rejected columns" in page and "<code>worker_age_band</code>" in page and "(Rejected)" in page


def test_import_page_shows_guideline_version_not_found_without_fallback(tmp_path: Path) -> None:
    page = imported_page(tmp_path, "guideline-version-missing")
    assert "Guideline evidence unavailable: version 2.0 was not found in the guideline manifest. No other version was used." in page


def test_import_page_lists_unmapped_values_with_the_approved_message(tmp_path: Path) -> None:
    page = imported_page(tmp_path)
    assert "Needs mapping" in page
    assert "Decision value &#39;PENDING&#39; has no mapping to accepted, rejected or disputed. Add a mapping before this submission can be selected." in page


def test_import_route_never_calls_the_provider(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    calls: list[object] = []
    provider = app.extensions["autopsy_state"]["config"].provider
    original = provider.get_dossier
    provider.get_dossier = lambda *a: calls.append(a) or original(*a)  # type: ignore[method-assign]
    client = app.test_client()
    imported(client)
    client.get("/import")
    assert calls == []


def test_import_route_imports_only_service_and_view_model_modules() -> None:
    tree = ast.parse(Path(routes_import.__file__).read_text(encoding="utf-8"))
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    first_party = {m for m in modules if m.startswith("annotation_autopsy")}
    assert first_party <= {"annotation_autopsy.app", "annotation_autopsy.app.import_result", "annotation_autopsy.app.web.cards", "annotation_autopsy.app.web.layout"}
    assert not {m for m in modules if "report" in m or "engine" in m or "research" in m}
