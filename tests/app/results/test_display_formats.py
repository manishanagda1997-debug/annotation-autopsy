"""Display formatting of times and durations, the readable timeline and the coverage line (display only)."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.app.display import format_duration, format_time
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config


def blocked(*keys: str):  # noqa: ANN201
    """The results catalogue with the named entries put back to proposed, to check the fallback for unapproved wording."""
    from annotation_autopsy.app.messages import Catalogue
    from annotation_autopsy.app.results.messages import ENTRIES
    return Catalogue(tuple(replace(e, status="blocked") if any(e.key == k or (k.endswith(".") and e.key.startswith(k)) for k in keys) else e
                           for e in ENTRIES))


@pytest.mark.parametrize("stored,shown", [
    ("2026-12-03T16:55:25Z", "3 Dec 2026, 16:55 UTC"),
    ("2026-01-15T11:00:00", "15 Jan 2026, 11:00"),  # no zone stored, so no zone is shown or guessed
    ("2026-01-15 11:00", "15 Jan 2026, 11:00"),
    ("not a time", "not a time"),
    ("2026-13-45T11:00:00Z", "2026-13-45T11:00:00Z"),
])
def test_format_time(stored: str, shown: str) -> None:
    assert format_time(stored) == shown


@pytest.mark.parametrize("ms,shown", [
    (95000, "1 min 35 s"), (42000, "42 s"), (0, "0 ms"), (850, "850 ms"), (1500, "1.5 s"), (60000, "1 min"),
    (3723000, "1 h 2 min 3 s"), ("95000", "1 min 35 s"), (None, "None"), (-5, "-5"),
])
def test_format_duration(ms: object, shown: str) -> None:
    assert format_duration(ms) == shown


def _client():  # noqa: ANN202
    config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=DEV_RESULTS_CATALOGUE)
    return create_app(config).test_client()


def test_timeline_shows_readable_utc_times_and_keeps_the_stored_value() -> None:
    html = _client().get("/watch/timeline").get_data(as_text=True)
    stored = json.loads((REPO_ROOT / "results/watch_report/constructed_observations.json").read_text(encoding="utf-8"))
    times = {o.get("start") or o["observed_at"] for o in stored["observations"]}
    assert times == {"2026-12-03T16:55:25Z"}
    assert '<time datetime="2026-12-03T16:55:25Z">3 Dec 2026, 16:55 UTC</time>' in html
    assert ">2026-12-03T16:55:25Z<" not in html


def test_coverage_line_has_no_extra_space_when_the_cohort_is_empty() -> None:
    html = _client().get("/results/watch").get_data(as_text=True)
    assert "privacyalign: individual" in html and "privacyalign :" not in html and "privacyalign  " not in html
    assert re.search(r"dices350 retained_104: ", html)  # with a cohort the wording is unchanged


def _imported_select(catalogue) -> str:  # noqa: ANN001
    config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=catalogue)
    client = create_app(config).test_client()
    html = client.get("/import").get_data(as_text=True)
    name, value = re.search(r'name="(form_token)" value="([^"]+)"', html).groups()
    client.post("/import", data={name: value})
    return client.get("/select").get_data(as_text=True)


def test_select_table_shows_qc_decision_header_once_approved_and_readable_dates() -> None:
    from annotation_autopsy.app.results.messages import RESULTS_CATALOGUE
    dev = _imported_select(DEV_RESULTS_CATALOGUE)
    assert '<th scope="col">QC decision</th>' in dev and "Reviewer decision (source value)" not in dev
    assert "15 Jan 2026, 11:00 UTC" in dev and "2026-01-15T11:00:00Z" not in dev
    released = _imported_select(RESULTS_CATALOGUE)  # the approved header
    assert '<th scope="col">QC decision</th>' in released and "Reviewer decision (source value)" not in released
    pending = _imported_select(blocked("results.select.column.qc_decision"))  # an unapproved header falls back to the older approved one
    assert "Reviewer decision (source value)" in pending


def test_dossier_timing_values_are_readable_and_the_bundle_is_unchanged() -> None:
    dossier = (REPO_ROOT / "data/demo_samples/dossiers/S01.dossier.json").read_text(encoding="utf-8")
    assert '"measured_value": 95000' in dossier
    config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=DEV_RESULTS_CATALOGUE)
    client = create_app(config).test_client()
    html = client.get("/import").get_data(as_text=True)
    name, value = re.search(r'name="(form_token)" value="([^"]+)"', html).groups()
    client.post("/import", data={name: value})
    page = client.get("/dossier/DEMO-T-001/DEMO-A-001").get_data(as_text=True)
    assert "1 min 35 s" in page and "95000 ms" not in page


def test_rubric_table_one_figure_per_cell_with_its_interval_underneath() -> None:
    from annotation_autopsy.app.results.messages import RESULTS_CATALOGUE
    comparison = json.loads((REPO_ROOT / "results/rubric_eval/comparison.json").read_text(encoding="utf-8"))
    config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=DEV_RESULTS_CATALOGUE)
    html = create_app(config).test_client().get("/results/rubric").get_data(as_text=True)
    table = html.split('<table class="rubric-table">', 1)[1].split("</table>", 1)[0]
    rows = re.findall(r"<tr[^>]*><th scope=\"row\">([^<]+)</th>(.*?)</tr>", table, flags=re.S)
    assert [r[0] for r in rows] == ["Annotator A", *sorted(comparison["model_vs_design_key"])]
    first = comparison["human_vs_design_key"]["prefers_stronger_response"]
    low, high = first["interval_95"]
    cell = re.findall(r"<td>(.*?)</td>", rows[0][1], flags=re.S)[0]
    assert f'{first["count"]} of {first["denominator"]} {first["unit"]}s' in cell
    assert f'<small class="interval">{low} to {high}</small>' in cell  # copied as recorded, no rounding
    assert table.count("95 percent") == 0  # said once above the table (and in the approved intro), never in each cell
    released = create_app(replace(config, results_catalogue=RESULTS_CATALOGUE)).test_client().get("/results/rubric").get_data(as_text=True)
    assert f'<small class="interval">{low} to {high}</small>' in released and "lower and upper bounds" in released
    pending = create_app(replace(config, results_catalogue=blocked("results.rubric.interval_short", "results.rubric.interval_note")))
    assert "95 percent interval" in pending.test_client().get("/results/rubric").get_data(as_text=True)  # fallback while unapproved


def test_dossier_reviewer_record_uses_the_qc_decision_label_for_the_source_value() -> None:
    from annotation_autopsy.app.results.messages import RESULTS_CATALOGUE
    for catalogue, label in ((RESULTS_CATALOGUE, "QC decision"), (blocked("results.select.column.qc_decision"), "Reviewer decision (source value)")):
        config = replace(demo_config(REPO_ROOT, decisions_dir=Path("unused")), results_catalogue=catalogue)
        client = create_app(config).test_client()
        html = client.get("/import").get_data(as_text=True)
        name, value = re.search(r'name="(form_token)" value="([^"]+)"', html).groups()
        client.post("/import", data={name: value})
        page = client.get("/dossier/DEMO-T-001/DEMO-A-001").get_data(as_text=True)
        record = page.split('<section id="reviewer-record"', 1)[1].split("</section>", 1)[0]
        assert f"<dt>{label}</dt><dd>rejected</dd>" in record, label


def test_select_and_dossier_show_the_source_qc_value_never_the_mapped_class() -> None:
    from annotation_autopsy.app.import_result import import_result_from_dict
    from annotation_autopsy.app.messages import CATALOGUE
    from annotation_autopsy.app.vm_screens import build_select_view
    from annotation_autopsy.report.constructed_samples import minimal_valid_dossier
    from tests.support.vm_tools import view_of

    obj = minimal_valid_dossier()
    obj["reviewer_record"]["reviewer_decision"] = "QC-REJ-07"  # a company's own label, mapped to a class elsewhere
    items = {i.label.value: i.value.value for i in view_of(obj).reviewer_record.items}
    assert items["Reviewer decision (source value)"] == "QC-REJ-07"
    raw = json.loads((REPO_ROOT / "data/demo_samples/import/demo.import.json").read_text(encoding="utf-8"))
    raw["submissions"][0]["reviewer_decision"] = "QC-REJ-07"
    row = next(r for r in build_select_view(import_result_from_dict(raw), CATALOGUE).rows if r.key == "DEMO-T-001/DEMO-A-001")
    assert row.reviewer_decision.value == "QC-REJ-07" and row.decision_class.value == "Rejected"
