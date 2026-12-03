"""Stage 11 task 7: held-out page (constructed records only; no held-out folder is ever read in a test)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.engine_dev import configuration_hash
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import demo_config

CONFIG = b'{"configurations": {}}'
COMMIT = "c" * 40


def build(tmp: Path, *, commit: str = COMMIT, complete: bool = True, small: bool = False, case_id: str = "synthheld0001") -> tuple[Path, Path]:
    root, records = tmp / "repo", tmp / "constructed-heldout-records"
    (root / "data" / "engine").mkdir(parents=True)
    (root / "results" / "engine").mkdir(parents=True)
    (root / "data" / "engine" / "configurations.json").write_bytes(CONFIG)
    metrics = {"split": "heldout", "configurations": {}}
    for i, name in enumerate(("external", "local")):
        run_id = f"heldout-{name}-20261205T000000000000Z-aaaaaaaaaaaa-0000000{i}"
        metrics["configurations"][name] = {
            "run_id": run_id, "cases": 40, "engine_failures": 1, "macro_f1": 0.61, "macro_f1_interval_95": [0.45, 0.75],
            "per_case_hint": case_id,  # a string: never shown
            "exercised_rule_split": {"at_least_one_rule_exercised": {"cases": 36, "macro_f1": 0.63, "used_for_claims": True},
                                     "no_rules_exercised": {"cases": 3 if small else 6, "macro_f1": 0.5, "used_for_claims": not small}}}
        (records / run_id).mkdir(parents=True)
        (records / run_id / "run_record.json").write_text(json.dumps({
            "run_id": run_id, "mode": "heldout", "configuration": name, "complete": complete, "commit": commit,
            "configuration_sha256": configuration_hash(CONFIG), "case_ids": [case_id]}))
    (root / "results" / "engine" / "heldout_metrics.json").write_text(json.dumps(metrics))
    return root, records


def html(tmp: Path, root: Path, records: Path | None, commit: str | None = COMMIT) -> str:
    config = replace(demo_config(decisions_dir=tmp / "decisions"),
                     results=ResultsConfig(repo_root=root, heldout_record_folder=records, engine_v1_commit=commit),
                     results_catalogue=DEV_RESULTS_CATALOGUE)
    response = create_app(config).test_client().get("/results/heldout")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_pending_until_metrics_exist(tmp_path: Path) -> None:
    (tmp_path / "repo").mkdir()
    page = html(tmp_path, tmp_path / "repo", None)
    assert "the held-out run is pending" in page and "0.61" not in page


def test_requires_engine_v1_commit_and_complete_records(tmp_path: Path) -> None:
    root, records = build(tmp_path, commit="d" * 40)
    assert "does not carry the engine-v1 commit" in html(tmp_path, root, records)
    root2, records2 = build(tmp_path / "b", complete=False)
    assert "the run is not complete" in html(tmp_path, root2, records2)
    assert "Incomplete: the external configuration" in html(tmp_path, root2, records2, commit=None)


def test_figures_shown_for_both_configurations(tmp_path: Path) -> None:
    page = html(tmp_path, *build(tmp_path))
    assert "Configuration: external" in page and "Configuration: local" in page and "0.61" in page


def test_groups_under_five_marked(tmp_path: Path) -> None:
    page = html(tmp_path, *build(tmp_path, small=True))
    assert "fewer than five, so not used for any claim" in page


@settings(max_examples=15, deadline=None)
@given(case_id=st.from_regex(r"synthheld[0-9a-z]{6}", fullmatch=True))
def test_no_case_id_in_output(tmp_path_factory, case_id: str) -> None:  # noqa: ANN001
    tmp = tmp_path_factory.mktemp("heldout")
    root, records = build(tmp, case_id=case_id)
    assert case_id not in html(tmp, root, records)
