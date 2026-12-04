"""Published_Summary_Page (app-results Requirement 12): recorded figures only, no run records, demo-only."""
from __future__ import annotations

import html as htmllib
import json
import re
import socket
from dataclasses import replace
from pathlib import Path

import pytest
import run_app
from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.app.web.routes_results import CITATION_MEASURES, PER_OUTCOME_COLUMNS

URL = "/results/engine-dev/published"
METRICS = REPO_ROOT / "results/engine/dev_metrics.json"
RECORDED = json.loads(METRICS.read_text(encoding="utf-8"))
SUMMARY_KEYS = ("title", "label", "not_included", "not_verified", "link", "pending", "configuration")


def client(tmp: Path, root: Path, *, enabled: bool = True, catalogue=DEV_RESULTS_CATALOGUE, **folders: Path):  # noqa: ANN001, ANN201
    config = replace(demo_config(decisions_dir=tmp / "decisions"),
                     results=ResultsConfig(repo_root=root, engine_dev_published_summary=enabled, **folders),
                     results_catalogue=catalogue)
    return create_app(config).test_client()


def metrics_root(tmp: Path, content: str | dict | None) -> Path:
    root = tmp / "repo"
    (root / "results" / "engine").mkdir(parents=True)
    if content is not None:
        text = content if isinstance(content, str) else json.dumps(content)
        (root / "results" / "engine" / "dev_metrics.json").write_text(text, encoding="utf-8")
    return root


def page(c, url: str = URL) -> str:  # noqa: ANN001
    response = c.get(url)
    assert response.status_code == 200, response.status_code
    return response.get_data(as_text=True)


def main_text(source: str) -> str:
    return htmllib.unescape(source.split('<main id="main" tabindex="-1">', 1)[1].split("</main>", 1)[0])


def rows(table: str) -> list[tuple[str, list[str]]]:
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, re.S):
        header = re.findall(r"<th scope=\"row\">(.*?)</th>", row, re.S)
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if header:
            out.append((re.sub(r"<[^>]+>", "", header[0]).strip(), [c.strip() for c in cells]))
    return out


# ---------------------------------------------------------------- every figure equals the recorded value
def test_every_figure_shown_equals_the_recorded_value(tmp_path: Path) -> None:
    section = main_text(page(client(tmp_path, REPO_ROOT)))
    sections = section.split('<section class="panel-stitched">')[1:]
    assert len(sections) == len(RECORDED["configurations"]) == 1
    block = RECORDED["configurations"]["external"]
    body = sections[0]
    headline = [re.sub(r"<[^>]+>", "", d).strip() for d in re.findall(r"<dd[^>]*>(.*?)</dd>", body.split("</dl>")[0], re.S)]
    assert headline[0] == str(block["macro_f1"])
    assert str(block["macro_f1_interval_95"][0]) in headline[1] and str(block["macro_f1_interval_95"][1]) in headline[1]
    assert headline[2] == str(block["cases"]) and headline[3] == str(block["engine_failures"])
    tables = re.findall(r"<table.*?</table>", body, re.S)
    assert len(tables) == 3
    citation_rows, outcome_rows, confusion_rows = (rows(t) for t in tables)
    assert [cells[0] for _, cells in citation_rows] == [str(block["citations"][m]) for m in CITATION_MEASURES]
    assert [(name, cells) for name, cells in outcome_rows] == [
        (name, [str(row[c]) for c in PER_OUTCOME_COLUMNS]) for name, row in block["per_outcome"].items()]
    returned = list(next(iter(block["confusion_matrix"].values())))
    assert [(name, cells) for name, cells in confusion_rows] == [
        (name, [str(row[r]) for r in returned] + [str(block["failures_by_expected"][name])])
        for name, row in block["confusion_matrix"].items()]
    counts, bootstrap = block["citations"]["counts"], block["bootstrap"]
    for number in (counts["cited_rules"], counts["quotes"], counts["expected_rules"], bootstrap["resamples"], bootstrap["seed"]):
        assert str(number) in body
    assert RECORDED["scoring_amendment"]["date"] in section


# ---------------------------------------------------------------- not shown: cases, run id, hash
def test_page_has_no_case_run_id_or_hash_and_carries_the_notices(tmp_path: Path) -> None:
    source = page(client(tmp_path, REPO_ROOT))
    text = main_text(source)
    block = RECORDED["configurations"]["external"]
    assert block["run_id"] not in source and RECORDED["configuration_sha256"] not in source
    assert "dev-external-" not in source and "/results/engine-dev/external/" not in source
    assert "<table" in text and text.count("<table") == 3  # the three aggregate tables only
    for header in ("Returned outcome", "Path"):
        assert header not in text
    for key in SUMMARY_KEYS[:4]:
        assert DEV_RESULTS_CATALOGUE.render(f"results.engine.summary.{key}") in text
    assert "published development results" in text.lower()
    assert "does not include the original records" in text and "does not independently verify" in text


def test_page_needs_only_the_metrics_file_and_no_record_folders(tmp_path: Path) -> None:
    root = metrics_root(tmp_path, RECORDED)  # no case input, configurations file, records or dossiers
    for folders in ({}, {"engine_dev_record_folder": tmp_path / "nope", "engine_dev_output_folder": tmp_path / "nope2"}):
        assert "Macro-F1" in page(client(tmp_path, root, **folders))


def test_opening_the_page_writes_nothing_and_opens_no_socket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = metrics_root(tmp_path, RECORDED)
    c = client(tmp_path, root)
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))

    def refuse(*_a: object, **_k: object) -> None:
        raise AssertionError("network use")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    assert page(c)
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == before


# ---------------------------------------------------------------- states
def test_missing_file_is_pending_with_no_figure(tmp_path: Path) -> None:
    text = main_text(page(client(tmp_path, metrics_root(tmp_path, None))))
    assert DEV_RESULTS_CATALOGUE.render("results.engine.summary.pending") in text and "Macro-F1" not in text


def _broken() -> list[tuple[str, object]]:
    good = json.loads(METRICS.read_text(encoding="utf-8"))
    wrong_split = dict(good, split="test")
    no_configs = dict(good, configurations={})
    empty_matrix = json.loads(json.dumps(good))
    empty_matrix["configurations"]["external"]["confusion_matrix"] = {}
    short_interval = json.loads(json.dumps(good))
    short_interval["configurations"]["external"]["macro_f1_interval_95"] = [0.1]
    return [("not json", "{ nope"), ("a list", "[]"), ("wrong split", wrong_split), ("no configurations", no_configs),
            ("empty matrix", empty_matrix), ("short interval", short_interval)]


@pytest.mark.parametrize("name,content", _broken(), ids=[n for n, _ in _broken()])
def test_unreadable_or_malformed_file_is_an_error_with_no_figure(tmp_path: Path, name: str, content: object) -> None:
    text = main_text(page(client(tmp_path, metrics_root(tmp_path, content))))  # type: ignore[arg-type]
    assert "results/engine/dev_metrics.json" in text and "Macro-F1" not in text and "0.5747" not in text


def test_source_text_is_escaped(tmp_path: Path) -> None:
    hostile = json.loads(METRICS.read_text(encoding="utf-8"))
    block = hostile["configurations"]["external"]
    block["per_outcome"]["<script>alert(1)</script>"] = block["per_outcome"].pop("supported")
    block["confusion_matrix"]["<script>alert(1)</script>"] = block["confusion_matrix"].pop("supported")
    block["failures_by_expected"]["<script>alert(1)</script>"] = block["failures_by_expected"].pop("supported")
    source = page(client(tmp_path, metrics_root(tmp_path, hostile)))
    assert "<script>alert(1)" not in source and "&lt;script&gt;" in source


# ---------------------------------------------------------------- off by default, and while wording is proposed
def test_route_is_not_found_without_the_setting(tmp_path: Path) -> None:
    assert client(tmp_path, REPO_ROOT, enabled=False).get(URL).status_code == 404
    default = create_app(replace(demo_config(decisions_dir=tmp_path / "d"), results_catalogue=DEV_RESULTS_CATALOGUE))
    assert default.test_client().get(URL).status_code == 404


def test_unapproved_wording_hides_the_page_and_the_link(tmp_path: Path) -> None:
    from annotation_autopsy.app.results.messages import ENTRIES, Catalogue
    blocked = Catalogue(tuple(replace(e, status="blocked") if e.key.startswith("results.engine.summary.") else e for e in ENTRIES))
    c = client(tmp_path, REPO_ROOT, catalogue=blocked)
    assert c.get(URL).status_code == 404
    assert URL not in c.get("/results/engine-dev").get_data(as_text=True)


def test_link_on_the_full_page_only_with_the_setting_and_leaves_it_otherwise_unchanged(tmp_path: Path) -> None:
    on = page(client(tmp_path, REPO_ROOT), "/results/engine-dev")
    off = page(client(tmp_path, REPO_ROOT, enabled=False), "/results/engine-dev")
    label = DEV_RESULTS_CATALOGUE.render("results.engine.summary.link")
    link = f'<p><a href="{URL}">{label}</a></p>'
    assert link in on and URL not in off
    assert on.replace(link, "") == off


# ---------------------------------------------------------------- run_app
def test_demo_turns_the_setting_on_and_a_plain_start_leaves_it_off(tmp_path: Path) -> None:
    assert run_app.build_config(True, temp_dir=tmp_path / "demo", environ={}).results.engine_dev_published_summary is True
    assert run_app.build_config(False, environ={}).results.engine_dev_published_summary is False
