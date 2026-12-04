"""Stage 11 task 3: engine dev results page (constructed engine outputs only)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.engine_dev import configuration_hash
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import demo_config

BOT = "Drink water and rest. See a doctor if it lasts."
CASE = {"case_id": "synthcase0001", "bot_response": BOT, "conversation_context": "USER: synthetic question",
        "qc_reason": "Synthetic QC reason about advice.", "rater_pseudonym": "synraterxyz", "annotation": {}, "disputed_field": "q",
        "recorded_answer": "No", "qc_decision": "reject", "guideline_version": "1.0"}
CONFIG = b'{"kind": "engine_configurations", "configurations": {}}'


def build(tmp: Path, *, complete: bool = True, local_hash_ok: bool = True, spans: list | None = None, failure: bool = False) -> tuple[Path, Path, Path]:
    root, records, outputs = tmp / "repo", tmp / "records", tmp / "outputs"
    (root / "benchmark" / "dev").mkdir(parents=True)
    (root / "data" / "engine").mkdir(parents=True)
    (root / "results" / "engine").mkdir(parents=True)
    case_input = json.dumps({"kind": "case_input", "schema_version": 1, "cases": [CASE]}).encode()
    (root / "benchmark" / "dev" / "case_input.json").write_bytes(case_input)
    (root / "data" / "engine" / "configurations.json").write_bytes(CONFIG)
    metrics = {"split": "dev", "configurations": {}}
    for name in ("external", "local"):
        run_id = f"dev-{name}-20261204T100000000000Z-aaaaaaaaaaaa-0000000{1 if name == 'external' else 2}"
        metrics["configurations"][name] = {"run_id": run_id, "macro_f1": 0.5, "engine_failures": int(failure), "cases": 1}
        run = records / run_id
        (run / "cases").mkdir(parents=True)
        (run / "calls").mkdir()
        (outputs / run_id).mkdir(parents=True)
        good_hash = name == "external" or local_hash_ok
        (run / "run_record.json").write_text(json.dumps({
            "run_id": run_id, "configuration": name, "complete": complete,
            "configuration_sha256": configuration_hash(CONFIG) if good_hash else "0" * 64,
            "input_sha256": hashlib.sha256(case_input).hexdigest(), "case_ids": ["synthcase0001"]}))
        (run / "cases" / "synthcase0001.json").write_text(json.dumps({
            "case_key": "synthcase0001", "path": "engine_failure" if failure else "judgement",
            "outcome": "insufficient_evidence" if failure else "supported", "outcome_basis": "no_rule_decides" if failure else "rule_applies",
            "deciding_clauses": [] if failure else ["2.1"], "failed_checks": [["schema"], ["quotes_and_spans"]] if failure else [],
            "engine_failure": failure, "quotes": [] if failure else [{"rule": "2.1", "text": "synthetic rule words"}]}))
        (outputs / run_id / "synthcase0001.dossier.json").write_text("{}")
        answer = {"response_spans": spans if spans is not None else [{"source": "bot_response", "start": 0, "end": 11, "text": "Drink water"}],
                  "conversation_spans": []}
        (run / "calls" / "synthcase0001-j1-t1.json").write_text(json.dumps({"judgement_attempt": 1, "transport_attempt": 1,
                                                                             "answer_text": json.dumps(answer)}))
    (root / "results" / "engine" / "dev_metrics.json").write_text(json.dumps(metrics))
    return root, records, outputs


def client(tmp: Path, root: Path, records: Path | None, outputs: Path | None):  # noqa: ANN201
    config = replace(demo_config(decisions_dir=tmp / "decisions"),
                     results=ResultsConfig(repo_root=root, engine_dev_record_folder=records, engine_dev_output_folder=outputs),
                     results_catalogue=DEV_RESULTS_CATALOGUE)
    return create_app(config).test_client()


def html(c, url: str = "/results/engine-dev") -> str:  # noqa: ANN001
    response = c.get(url)
    assert response.status_code == 200, response.status_code
    return response.get_data(as_text=True)


def test_figures_are_copied_with_denominators(tmp_path: Path) -> None:
    page = html(client(tmp_path, *build(tmp_path)))
    assert "Macro-F1" in page and "0.5" in page and "synthcase0001" in page and "Configuration: external" in page


def test_incomplete_run_record_is_error(tmp_path: Path) -> None:
    page = html(client(tmp_path, *build(tmp_path, complete=False)))
    assert "the run is not complete" in page and "macro_f1" not in page


def test_hash_mismatch_is_error(tmp_path: Path) -> None:
    page = html(client(tmp_path, *build(tmp_path, local_hash_ok=False)))
    assert "configuration hash differs" in page


def test_failed_configuration_hides_all_its_figures(tmp_path: Path) -> None:
    page = html(client(tmp_path, *build(tmp_path, local_hash_ok=False)))
    assert "Incomplete: the local configuration is not shown" in page
    assert "Configuration: external" in page and "Configuration: local" not in page and page.count(">synthcase0001<") == 1


def test_judgement_view_shows_rules_quotes_and_spans(tmp_path: Path) -> None:
    page = html(client(tmp_path, *build(tmp_path)), "/results/engine-dev/external/synthcase0001")
    assert "2.1" in page and "synthetic rule words" in page and "<mark>Drink water</mark>" in page
    assert "Synthetic QC reason" in page and "See a doctor" not in page  # spans only, never the whole response


def test_mismatched_span_is_listed_unmatched(tmp_path: Path) -> None:
    spans = [{"source": "bot_response", "start": 1, "end": 12, "text": "Drink water"}]
    page = html(client(tmp_path, *build(tmp_path, spans=spans)), "/results/engine-dev/external/synthcase0001")
    assert "<mark>" not in page and "not matched to the source text" in page


def test_hostile_dossier_text_is_escaped(tmp_path: Path) -> None:
    spans = [{"source": "bot_response", "start": 0, "end": 5, "text": "<b>x"}]
    page = html(client(tmp_path, *build(tmp_path, spans=spans)), "/results/engine-dev/external/synthcase0001")
    assert "<b>x" not in page and "&lt;b&gt;x" in page


def test_engine_failure_shows_failed_checks_not_an_outcome(tmp_path: Path) -> None:
    page = html(client(tmp_path, *build(tmp_path, failure=True)), "/results/engine-dev/external/synthcase0001")
    assert "Engine failure. Failed checks: schema, quotes_and_spans" in page and "Outcome:" not in page


def test_case_route_uses_the_index_and_refuses_traversal(tmp_path: Path) -> None:
    c = client(tmp_path, *build(tmp_path))
    for url in ("/results/engine-dev/external/..%2Frun_record", "/results/engine-dev/external/../../etc",
                "/results/engine-dev/nope/synthcase0001", "/results/engine-dev/external/%2e%2e"):
        assert c.get(url).status_code == 404, url


def test_unknown_case_is_not_found(tmp_path: Path) -> None:
    assert client(tmp_path, *build(tmp_path)).get("/results/engine-dev/external/synthcase9999").status_code == 404


def test_no_rater_or_worker_id_rendered(tmp_path: Path) -> None:
    root, records, outputs = build(tmp_path)
    c = client(tmp_path, root, records, outputs)
    assert "synraterxyz" not in html(c) + html(c, "/results/engine-dev/external/synthcase0001")


def test_pending_without_metrics(tmp_path: Path) -> None:
    (tmp_path / "repo").mkdir()
    page = html(client(tmp_path, tmp_path / "repo", None, None))
    assert "pending" in page and "macro_f1" not in page


def test_pending_configuration_without_folders(tmp_path: Path) -> None:
    root, _, _ = build(tmp_path)
    page = html(client(tmp_path, root, None, None))
    assert "Incomplete: the external configuration is not shown" in page and "macro_f1" not in page
