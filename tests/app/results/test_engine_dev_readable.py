"""Engine dev page: folders from the environment, and figures shown readably exactly as recorded (constructed outputs)."""

from __future__ import annotations

import html as htmllib
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

import run_app
from annotation_autopsy.app.results.messages import RESULTS_CATALOGUE
from annotation_autopsy.app.web.config import REPO_ROOT
from tests.app.results.test_engine_dev_page import build, client, html

RECORDED = json.loads((REPO_ROOT / "results/engine/dev_metrics.json").read_text(encoding="utf-8"))
EXTERNAL = RECORDED["configurations"]["external"]


def _with_recorded_figures(root: Path) -> None:
    """The constructed metrics file with the recorded external figures and amendment (run IDs stay constructed)."""
    path = root / "results/engine/dev_metrics.json"
    metrics = json.loads(path.read_text(encoding="utf-8"))
    for block in metrics["configurations"].values():
        block.update({k: v for k, v in EXTERNAL.items() if k != "run_id"})
    metrics["scoring_amendment"] = RECORDED["scoring_amendment"]
    path.write_text(json.dumps(metrics), encoding="utf-8")


def _main(page: str) -> str:
    return htmllib.unescape(page.split('<main id="main" tabindex="-1">', 1)[1].split("</main>", 1)[0])


# ---------------------------------------------------------------- 1. folders from the environment


def test_engine_folders_come_from_the_environment_and_the_demo_store_is_kept(tmp_path: Path) -> None:
    env = {"AA_ENGINE_DEV_RECORD_FOLDER": str(tmp_path / "records"), "AA_ENGINE_DEV_OUTPUT_FOLDER": str(tmp_path / "outputs")}
    config = run_app.build_config(True, temp_dir=tmp_path / "demo", environ=env)
    assert config.results.engine_dev_record_folder == tmp_path / "records"
    assert config.results.engine_dev_output_folder == tmp_path / "outputs"
    assert config.results.protected_store == tmp_path / "demo" / "protected_store"  # the demo store is unchanged
    plain = run_app.build_config(False, environ=env)
    assert plain.results.engine_dev_record_folder == tmp_path / "records" and plain.results.protected_store is None


@pytest.mark.parametrize("env", [{}, {"AA_ENGINE_DEV_RECORD_FOLDER": ""}, {"AA_ENGINE_DEV_RECORD_FOLDER": "x"}])
def test_an_unset_variable_leaves_its_folder_unset(tmp_path: Path, env: dict[str, str]) -> None:
    results = run_app.build_config(False, environ=env).results
    assert results.engine_dev_output_folder is None
    assert results.engine_dev_record_folder == (Path("x") if env.get("AA_ENGINE_DEV_RECORD_FOLDER") else None)


def test_with_one_folder_set_the_page_stays_incomplete(tmp_path: Path) -> None:
    root, records, _ = build(tmp_path)
    page = html(client(tmp_path, root, records, None))
    assert "Incomplete: the external configuration is not shown" in page and "Macro-F1" not in page


def test_environment_folders_still_pass_every_check_before_figures_show(tmp_path: Path) -> None:
    root, records, outputs = build(tmp_path, local_hash_ok=False)
    _with_recorded_figures(root)
    page = _main(html(client(tmp_path, root, records, outputs)))
    assert "Configuration: external" in page and "configuration hash differs from the configurations file" in page
    assert page.count("Macro-F1") == 1  # only the configuration that passed every check shows figures


# ---------------------------------------------------------------- 2. readable figures, copied as recorded


def test_headline_tables_and_note_copy_every_value_as_recorded(tmp_path: Path) -> None:
    root, records, outputs = build(tmp_path)
    _with_recorded_figures(root)
    page = _main(html(client(tmp_path, root, records, outputs)))
    low, high = EXTERNAL["macro_f1_interval_95"]
    assert f'<dd class="evidence-figure">{EXTERNAL["macro_f1"]}</dd>' in page and f"<dd>{low} to {high}</dd>" in page
    assert f'<dd>{EXTERNAL["cases"]}</dd>' in page and f'<dd>{EXTERNAL["engine_failures"]}</dd>' in page
    labels = {"rule_reference_validity": "Rule-reference validity", "fabricated_citations": "Fabricated citations",
              "quote_fidelity": "Quote fidelity", "expected_rule_recall": "Expected-rule recall", "citation_relevance": "Citation relevance"}
    for key, label in labels.items():
        assert f'<th scope="row">{label}</th><td>{EXTERNAL["citations"][key]}</td>' in page, key
    for outcome, row in EXTERNAL["per_outcome"].items():
        cells = "".join(f"<td>{row[c]}</td>" for c in ("precision", "recall", "f1", "support"))
        assert f'<th scope="row"><code>{outcome}</code></th>{cells}' in page, outcome
    for expected, row in EXTERNAL["confusion_matrix"].items():
        found = re.search(rf'<tr><th scope="row"><code>{expected}</code></th>(.*?)</tr>', page.split("confusion-table", 1)[1]).group(1)
        assert re.findall(r"<td[^>]*>(\d+)</td>", found) == [str(v) for v in row.values()] + [str(EXTERNAL["failures_by_expected"][expected])]
    assert "Scoring follows the protocol amendment of 2026-12-04: local configuration not feasible" in page
    assert "external configuration only" in page


def test_no_raw_dictionary_and_bootstrap_internals_only_as_one_plain_line(tmp_path: Path) -> None:
    root, records, outputs = build(tmp_path)
    _with_recorded_figures(root)
    page = _main(html(client(tmp_path, root, records, outputs)))
    assert "{'" not in page and "'citation_relevance'" not in page and "macro_f1_interval_95" not in page
    boot = EXTERNAL["bootstrap"]
    line = f'Interval method: {boot["method"]} bootstrap, {boot["resamples"]} resamples, seed {boot["seed"]}.'
    assert line in page and page.count("resamples") == page.count(line)  # the internals appear only in that one line


def test_partial_figures_show_only_what_is_recorded(tmp_path: Path) -> None:
    root, records, outputs = build(tmp_path)  # the constructed block holds macro_f1, cases and failures only
    page = _main(html(client(tmp_path, root, records, outputs)))
    assert '<dd class="evidence-figure">0.5</dd>' in page and "Citation checks" not in page and "Results per outcome" not in page


def engine_entry_proposed():  # noqa: ANN201
    """Test-only: the released catalogue with one Engine_Dev_Page entry put back to proposed, to check the fallback."""
    from annotation_autopsy.app.messages import Catalogue
    from annotation_autopsy.app.results.messages import ENTRIES
    return Catalogue(tuple(replace(e, status="blocked") if e.key == "results.engine.label.macro_f1" else e for e in ENTRIES))


def test_approved_wording_shows_the_readable_layout_and_unapproved_wording_keeps_the_plain_list(tmp_path: Path) -> None:
    from annotation_autopsy.app.web import create_app
    from annotation_autopsy.app.results.config import ResultsConfig
    from annotation_autopsy.app.web.config import demo_config

    root, records, outputs = build(tmp_path)
    results = ResultsConfig(repo_root=root, engine_dev_record_folder=records, engine_dev_output_folder=outputs)
    config = replace(demo_config(decisions_dir=tmp_path / "decisions"), results_catalogue=RESULTS_CATALOGUE, results=results)
    page = create_app(config).test_client().get("/results/engine-dev").get_data(as_text=True)
    assert "engine-headline" in page and "<dt>macro_f1</dt>" not in page  # the released catalogue: approved layout
    pending = create_app(replace(config, results_catalogue=engine_entry_proposed())).test_client().get("/results/engine-dev")
    page = pending.get_data(as_text=True)
    assert "waiting for approval" not in page and "<dt>macro_f1</dt>" in page and "engine-headline" not in page


# ---------------------------------------------------------------- held-out folder and engine-v1 commit from the environment


def test_heldout_folder_and_commit_come_from_the_environment_and_the_demo_store_is_kept(tmp_path: Path) -> None:
    env = {"AA_HELDOUT_RECORD_FOLDER": str(tmp_path / "heldout"), "AA_ENGINE_V1_COMMIT": "c" * 40,
           "AA_PROTECTED_STORE": str(tmp_path / "elsewhere")}
    demo = run_app.build_config(True, temp_dir=tmp_path / "demo", environ=env).results
    assert demo.heldout_record_folder == tmp_path / "heldout" and demo.engine_v1_commit == "c" * 40
    assert demo.protected_store == tmp_path / "demo" / "protected_store"  # AA_PROTECTED_STORE is not read
    plain = run_app.build_config(False, environ=env).results
    assert plain.heldout_record_folder == tmp_path / "heldout" and plain.engine_v1_commit == "c" * 40 and plain.protected_store is None


@pytest.mark.parametrize("env", [{}, {"AA_HELDOUT_RECORD_FOLDER": "", "AA_ENGINE_V1_COMMIT": ""}, {"AA_ENGINE_V1_COMMIT": "c" * 40}])
def test_unset_heldout_variables_keep_the_page_pending(tmp_path: Path, env: dict[str, str]) -> None:
    from annotation_autopsy.app.web import create_app
    from tests.app.results import test_heldout_page as heldout_page

    root, _ = heldout_page.build(tmp_path, commit=heldout_page.COMMIT)
    config = run_app.build_config(False, environ=env)
    assert config.results.heldout_record_folder is None
    config = replace(config, results=replace(config.results, repo_root=root))
    page = create_app(config).test_client().get("/results/heldout").get_data(as_text=True)
    assert "is not shown because its result is pending or failed a check" in page and "macro" not in page.lower().split("<main", 1)[1]


def test_heldout_from_the_environment_still_needs_the_matching_commit(tmp_path: Path) -> None:
    from annotation_autopsy.app.web import create_app
    from tests.app.results import test_heldout_page as heldout_page

    root, records = heldout_page.build(tmp_path, commit=heldout_page.COMMIT)
    for commit, shown in ((heldout_page.COMMIT, True), ("d" * 40, False)):
        config = run_app.build_config(False, environ={"AA_HELDOUT_RECORD_FOLDER": str(records), "AA_ENGINE_V1_COMMIT": commit})
        config = replace(config, results=replace(config.results, repo_root=root))
        page = create_app(config).test_client().get("/results/heldout").get_data(as_text=True)
        assert ("the run does not carry the engine-v1 commit" in page) is (not shown), commit


# ---------------------------------------------------------------- held-out page reuses the engine dev layout


def _heldout_with_recorded_shape(tmp_path: Path) -> tuple[Path, Path]:
    """Constructed held-out metrics carrying the recorded dev figures' shape and values, and the amendment."""
    from tests.app.results import test_heldout_page as heldout_page

    root, records = heldout_page.build(tmp_path)
    path = root / "results/engine/heldout_metrics.json"
    metrics = json.loads(path.read_text(encoding="utf-8"))
    for block in metrics["configurations"].values():
        block.update({k: EXTERNAL[k] for k in ("cases", "engine_failures", "macro_f1", "macro_f1_interval_95", "per_outcome",
                                               "citations", "confusion_matrix", "failures_by_expected", "bootstrap")})
    metrics["scoring_amendment"] = RECORDED["scoring_amendment"]
    path.write_text(json.dumps(metrics), encoding="utf-8")
    return root, records


def _heldout_page(tmp_path: Path, root: Path, records: Path, catalogue, commit: str) -> str:  # noqa: ANN001
    from annotation_autopsy.app.results.config import ResultsConfig
    from annotation_autopsy.app.web import create_app
    from annotation_autopsy.app.web.config import demo_config

    config = replace(demo_config(decisions_dir=tmp_path / "decisions"), results_catalogue=catalogue,
                     results=ResultsConfig(repo_root=root, heldout_record_folder=records, engine_v1_commit=commit))
    response = create_app(config).test_client().get("/results/heldout")
    assert response.status_code == 200
    return _main(response.get_data(as_text=True))


def test_heldout_page_uses_the_engine_layout_and_copies_every_value(tmp_path: Path) -> None:
    from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
    from tests.app.results import test_heldout_page as heldout_page

    root, records = _heldout_with_recorded_shape(tmp_path)
    page = _heldout_page(tmp_path, root, records, DEV_RESULTS_CATALOGUE, heldout_page.COMMIT)
    low, high = EXTERNAL["macro_f1_interval_95"]
    assert page.count(f'<dd class="evidence-figure">{EXTERNAL["macro_f1"]}</dd>') == 2 and f"<dd>{low} to {high}</dd>" in page
    assert f'<th scope="row">Citation relevance</th><td>{EXTERNAL["citations"]["citation_relevance"]}</td>' in page
    for outcome, row in EXTERNAL["per_outcome"].items():
        assert f'<th scope="row"><code>{outcome}</code></th>' + "".join(f"<td>{row[c]}</td>" for c in ("precision", "recall", "f1", "support")) in page
    expected, row = next(iter(EXTERNAL["confusion_matrix"].items()))
    found = re.search(rf'<tr><th scope="row"><code>{expected}</code></th>(.*?)</tr>', page.split("confusion-table", 1)[1]).group(1)
    assert re.findall(r"<td[^>]*>(\d+)</td>", found) == [str(v) for v in row.values()] + [str(EXTERNAL["failures_by_expected"][expected])]
    assert "Scoring follows the protocol amendment of 2026-12-04" in page
    assert "at_least_one_rule_exercised: 36 cases, macro-F1 0.63" in page  # the subgroup lines are kept as they were
    assert "{'" not in page and "resamples" not in page  # no raw dictionary; the held-out view never held the bootstrap block


def test_heldout_checks_still_decide_before_any_figure_shows(tmp_path: Path) -> None:
    from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE

    root, records = _heldout_with_recorded_shape(tmp_path)
    page = _heldout_page(tmp_path, root, records, DEV_RESULTS_CATALOGUE, "d" * 40)
    assert "the run does not carry the engine-v1 commit" in page and "engine-headline" not in page and "Macro-F1" not in page


def test_heldout_shows_the_readable_layout_once_approved_and_its_plain_list_otherwise(tmp_path: Path) -> None:
    from tests.app.results import test_heldout_page as heldout_page

    root, records = _heldout_with_recorded_shape(tmp_path)
    page = _heldout_page(tmp_path, root, records, RESULTS_CATALOGUE, heldout_page.COMMIT)
    assert "engine-headline" in page and "<dt>macro_f1</dt>" not in page  # the released catalogue: approved layout
    assert "at_least_one_rule_exercised: 36 cases, macro-F1 0.63" in page
    page = _heldout_page(tmp_path, root, records, engine_entry_proposed(), heldout_page.COMMIT)
    assert "waiting for approval" not in page and "<dt>macro_f1</dt>" in page and "engine-headline" not in page
