"""Task 7.4: the Select route and template."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from annotation_autopsy.app.web import routes_select
from annotation_autopsy.app.web.forms import TOKEN_FIELD
from tests.support.web_tools import html, imported, make_app


def select_page(tmp_path: Path, name: str = "demo") -> tuple[object, str, str]:
    client = make_app(tmp_path, name).test_client()
    value = imported(client)
    return client, value, html(client.get("/select"))


def listed_keys(page: str) -> list[str]:
    return re.findall(r'name="case" value="([^"]+)"', page)


def test_select_page_lists_only_rejected_and_disputed(tmp_path: Path) -> None:
    _, _, page = select_page(tmp_path)
    keys = listed_keys(page)
    assert "DEMO-T-001/DEMO-A-001" in keys and "DEMO-T-003/DEMO-A-003" in keys  # rejected and disputed
    assert "DEMO-T-090/DEMO-A-090" not in keys  # accepted
    assert "DEMO-T-025/DEMO-A-025" not in keys and not any(k.startswith("DEMO-T-009") for k in keys)  # no review record
    assert len(keys) == 23


def test_select_page_shows_the_required_columns(tmp_path: Path) -> None:
    _, _, page = select_page(tmp_path)
    for column in ("Task ID", "Annotation ID", "Reviewer decision (source value)", "Decision class", "Reviewed at", "QC evidence"):
        assert f'<th scope="col">{column}</th>' in page


def test_select_page_marks_ambiguous_submissions_and_keeps_them_selectable(tmp_path: Path) -> None:
    client, value, page = select_page(tmp_path)
    assert '<tr class="ambiguous">' in page and "<strong>Ambiguous</strong>" in page
    assert "DEMO-T-016" in listed_keys(page)
    assert client.post("/select", data={TOKEN_FIELD: value, "case": "DEMO-T-016"}).status_code == 302


def test_select_page_keeps_needs_mapping_apart_and_not_selectable(tmp_path: Path) -> None:
    client, value, page = select_page(tmp_path)
    mapping = page.split('id="mapping-heading"', 1)[1]
    assert "<code>DEMO-T-091/DEMO-A-091</code>" in mapping and "DEMO-T-091/DEMO-A-091" not in listed_keys(page)
    assert client.post("/select", data={TOKEN_FIELD: value, "case": "DEMO-T-091/DEMO-A-091"}).status_code == 400
    assert client.post("/select", data={TOKEN_FIELD: value, "case": "DEMO-T-090/DEMO-A-090"}).status_code == 400


def test_select_page_shows_a_waiting_state_announced_to_assistive_technology(tmp_path: Path) -> None:
    _, _, page = select_page(tmp_path)
    assert '<p class="loading" role="status" aria-live="polite" data-loading-text="Loading"></p>' in page


def test_select_shows_a_plain_error_when_the_provider_fails(tmp_path: Path) -> None:
    client, value, _ = select_page(tmp_path)
    response = client.get("/dossier/DEMO-T-777/DEMO-A-777")
    page = html(response)
    assert response.status_code == 502 and "The dossier could not be loaded. No dossier is available for this submission." in page
    assert "Evidence cards" not in page


def test_select_without_an_import_goes_back_to_import(tmp_path: Path) -> None:
    client = make_app(tmp_path).test_client()
    assert client.get("/select").headers["Location"].endswith("/import")


def test_select_route_never_reads_a_dossier(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    calls: list[object] = []
    provider = app.extensions["autopsy_state"]["config"].provider
    original = provider.get_dossier
    provider.get_dossier = lambda *a: calls.append(a) or original(*a)  # type: ignore[method-assign]
    client = app.test_client()
    value = imported(client)
    client.get("/select")
    client.post("/select", data={TOKEN_FIELD: value, "case": "DEMO-T-001/DEMO-A-001"})
    assert calls == []
    tree = ast.parse(Path(routes_select.__file__).read_text(encoding="utf-8"))
    assert "open_case" not in {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
