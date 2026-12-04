"""Stage 11 task 4: watch report page (a report generated from the synthetic Stage 5 fixture)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import demo_config
from annotation_autopsy.watch.formats import LIMITATION_STATEMENT
from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.report import generate, write_outputs
from tests.fixtures.watch_stage5 import review_for, write_stage5

REFS = References(Salt("made-up-test-salt-WWWWWWWWWWWWWWWWWWWWWWWWWWWW"), "v1")


def repo(tmp: Path) -> Path:
    root = write_stage5(tmp / "repo")
    write_outputs(root, generate(root, REFS, lambda: datetime(2026, 12, 4, tzinfo=timezone.utc), review_for(root)))
    return root


def html(tmp: Path, root: Path) -> str:
    config = replace(demo_config(decisions_dir=tmp / "decisions"), results=ResultsConfig(repo_root=root),
                     results_catalogue=DEV_RESULTS_CATALOGUE)
    response = create_app(config).test_client().get("/results/watch")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_only_manifest_listed_files_are_read(tmp_path: Path) -> None:
    root = repo(tmp_path)
    manifest = root / "results" / "watch_report" / "manifest.json"
    doc = json.loads(manifest.read_text())
    doc["files"] = [f for f in doc["files"] if f["name"] != "constructed_observations.json"]
    manifest.write_text(json.dumps(doc))
    assert "does not list constructed_observations.json" in html(tmp_path, root)


def test_manifest_hash_mismatch_is_error(tmp_path: Path) -> None:
    root = repo(tmp_path)
    (root / "results" / "watch_report" / "readable_summary.md").write_text("changed")
    page = html(tmp_path, root)
    assert "SHA-256 differs from the manifest" in page and LIMITATION_STATEMENT not in page


def test_constructed_provenance_required(tmp_path: Path) -> None:
    root = repo(tmp_path)
    manifest = root / "results" / "watch_report" / "manifest.json"
    doc = json.loads(manifest.read_text())
    for f in doc["files"]:
        if f["name"] == "constructed_observations.json":
            f["provenance"] = "constructed_demonstration"
    manifest.write_text(json.dumps(doc))
    assert "provenance differs" in html(tmp_path, root)


def test_constructed_ref_linked_to_simulated_annotator_is_error(tmp_path: Path) -> None:
    import hashlib
    root = repo(tmp_path)
    folder = root / "results" / "watch_report"
    report = json.loads((folder / "watch_report.json").read_text())
    observations = json.loads((folder / "constructed_observations.json").read_text())
    observations["observations"][0]["observation_ref"] = report["annotator_reports"][0]["annotator_ref"]
    data = (json.dumps(observations, sort_keys=True, indent=2) + "\n").encode()
    (folder / "constructed_observations.json").write_bytes(data)
    manifest = json.loads((folder / "manifest.json").read_text())
    for f in manifest["files"]:
        if f["name"] == "constructed_observations.json":
            f["sha256"] = hashlib.sha256(data).hexdigest()
    (folder / "manifest.json").write_text(json.dumps(manifest))
    assert "linked to a simulated annotator" in html(tmp_path, root)


def test_each_signal_has_a_text_label(tmp_path: Path) -> None:
    page = html(tmp_path, repo(tmp_path))
    for code in ("A1", "L2", "T1"):
        assert f"Signal {code}: 1 flag(s)" in page


def test_unavailable_and_expected_states_stay_visible(tmp_path: Path) -> None:
    page = html(tmp_path, repo(tmp_path))
    assert "Task expectation: Unavailable" in page  # the expected state of the constructed examples is on the timeline page


def test_missing_signal_is_never_a_conclusion(tmp_path: Path) -> None:
    page = html(tmp_path, repo(tmp_path))
    assert "clear" not in page.lower().replace("nuclear", "") and "honest" not in page.lower()
    assert "Signal W1" not in page  # a signal with no flag is not shown as a result about anyone


def test_real_cohorts_aggregate_only(tmp_path: Path) -> None:
    page = html(tmp_path, repo(tmp_path))
    assert "dices350 retained_10: individual-level coverage unavailable (aggregate_only)" in page
    assert "privacyalign" in page and "no_worker_ids" in page


def test_constructed_examples_kept_off_the_flag_page(tmp_path: Path) -> None:
    page = html(tmp_path, repo(tmp_path))  # Requirement 11.4: constructed events live only on the separate timeline page
    assert "constructed example" not in page.lower() and "timeline-event" not in page


def test_limitation_statement_exact(tmp_path: Path) -> None:
    assert LIMITATION_STATEMENT in html(tmp_path, repo(tmp_path))


def test_pending_without_report(tmp_path: Path) -> None:
    (tmp_path / "repo").mkdir()
    page = html(tmp_path, tmp_path / "repo")
    assert "the watch report has not been generated yet" in page and "Signal " not in page
