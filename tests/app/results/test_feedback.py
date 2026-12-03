"""Stage 11 task 8: outcome form, feedback box, feedback list and rule review (temporary store, constructed report)."""

from __future__ import annotations

import os
import re
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import demo_config
from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.report import generate, write_outputs
from tests.fixtures.watch_stage5 import review_for, write_stage5

REFS = References(Salt("made-up-test-salt-FFFFFFFFFFFFFFFFFFFFFFFFFFFF"), "v1")


@pytest.fixture
def app_env(tmp_path: Path):  # noqa: ANN201
    root = write_stage5(tmp_path / "repo")
    write_outputs(root, generate(root, REFS, lambda: datetime(2026, 12, 4, tzinfo=timezone.utc), review_for(root)))
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    os.chmod(store, 0o700)
    config = replace(demo_config(decisions_dir=tmp_path / "decisions"), results=ResultsConfig(repo_root=root, protected_store=store),
                     results_catalogue=DEV_RESULTS_CATALOGUE)
    app = create_app(config)
    client = app.test_client()
    flag_ref = re.search(r"/results/watch/([0-9a-f]{64})/outcome", client.get("/results/watch").get_data(as_text=True)).group(1)
    return client, flag_ref, store


def form(client, flag_ref: str):  # noqa: ANN001, ANN201
    html = client.get(f"/results/watch/{flag_ref}/outcome").get_data(as_text=True)
    token_name, token = re.search(r'name="([^"]+)" value="([^"]+)">\n<input type="hidden" name="submission_key"', html).groups()
    key = re.search(r'name="submission_key" value="([0-9a-f]+)"', html).group(1)
    return {token_name: token, "submission_key": key}


def test_csrf_required(app_env) -> None:  # noqa: ANN001
    client, flag_ref, _ = app_env
    assert client.post(f"/results/watch/{flag_ref}/outcome", data={"outcome": "under_investigation"}).status_code == 400


def test_outcome_records_validated_and_append_only(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    data = form(client, flag_ref) | {"outcome": "under_investigation"}
    assert "Saved: 1 record" in client.post(f"/results/watch/{flag_ref}/outcome", data=data).get_data(as_text=True)
    assert len(list((store / "outcomes").glob("*.json"))) == 1


def test_repeat_submission_key_writes_nothing(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    data = form(client, flag_ref) | {"outcome": "under_investigation"}
    client.post(f"/results/watch/{flag_ref}/outcome", data=data)
    client.post(f"/results/watch/{flag_ref}/outcome", data=data)
    assert len(list((store / "outcomes").glob("*.json"))) == 1


def test_reason_required_and_final_never_overwritten(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    page = client.post(f"/results/watch/{flag_ref}/outcome", data=form(client, flag_ref) | {"outcome": "concern_supported"}).get_data(as_text=True)
    assert "Not everything was saved" in page and not list((store / "outcomes").glob("*.json"))
    ok = form(client, flag_ref) | {"outcome": "concern_supported", "written_reason": "Synthetic reason."}
    assert "Saved" in client.post(f"/results/watch/{flag_ref}/outcome", data=ok).get_data(as_text=True)
    again = form(client, flag_ref) | {"outcome": "concern_not_supported", "written_reason": "Synthetic."}
    assert "cannot be overwritten" in client.post(f"/results/watch/{flag_ref}/outcome", data=again).get_data(as_text=True)


def test_feedback_box_only_for_concern_not_supported(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    bad = form(client, flag_ref) | {"outcome": "under_investigation", "case_type": "inappropriate_interpretation",
                                    "reason_category": "collector_fault"}
    client.post(f"/results/watch/{flag_ref}/outcome", data=bad)
    assert not list((store / "feedback").glob("*.json"))
    good = form(client, flag_ref) | {"outcome": "concern_not_supported", "written_reason": "Portal lag explains it.",
                                     "case_type": "accurate_event_legitimate_explanation", "reason_category": "collector_fault"}
    assert "Saved: 2 record" in client.post(f"/results/watch/{flag_ref}/outcome", data=good).get_data(as_text=True)
    assert len(list((store / "feedback").glob("*.json"))) == 1


def test_feedback_page_shows_no_names(app_env) -> None:  # noqa: ANN001
    client, flag_ref, _ = app_env
    good = form(client, flag_ref) | {"outcome": "concern_not_supported", "written_reason": "Synthetic.",
                                     "case_type": "accurate_event_legitimate_explanation", "reason_category": "collector_fault"}
    client.post(f"/results/watch/{flag_ref}/outcome", data=good)
    page = client.get("/results/feedback").get_data(as_text=True)
    assert "Fault in the platform or the collector" in page and "Synthetic Reviewer" not in page and "Reviewer code" in page


def test_references_checked_against_the_report(app_env) -> None:  # noqa: ANN001
    client, _, _ = app_env
    assert client.get(f"/results/watch/{'0' * 64}/outcome").status_code == 404
    assert client.get("/results/watch/..%2Fmanifest/outcome").status_code == 404


def test_rule_use_is_unavailable_and_never_from_feedback_or_proposals(app_env) -> None:  # noqa: ANN001
    client, _, _ = app_env
    page = client.get("/results/rule-review").get_data(as_text=True)
    assert "no rule-use record exists yet" in page and "Approved 0, not approved 0, still proposed 0" in page


def test_without_a_store_recording_is_off(tmp_path: Path) -> None:
    root = write_stage5(tmp_path / "repo")
    write_outputs(root, generate(root, REFS, lambda: datetime(2026, 12, 4, tzinfo=timezone.utc), review_for(root)))
    config = replace(demo_config(decisions_dir=tmp_path / "d"), results=ResultsConfig(repo_root=root), results_catalogue=DEV_RESULTS_CATALOGUE)
    client = create_app(config).test_client()
    assert "Recording is off" in client.get("/results/feedback").get_data(as_text=True)


def test_form_offers_all_four_stage6_outcomes(app_env) -> None:  # noqa: ANN001
    client, flag_ref, _ = app_env
    html = client.get(f"/results/watch/{flag_ref}/outcome").get_data(as_text=True)
    for value in ("under_investigation", "concern_supported", "concern_not_supported", "inconclusive"):
        assert f'value="{value}"' in html


def test_inconclusive_needs_a_written_reason(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    page = client.post(f"/results/watch/{flag_ref}/outcome", data=form(client, flag_ref) | {"outcome": "inconclusive"}).get_data(as_text=True)
    assert "Not everything was saved" in page and not list((store / "outcomes").glob("*.json"))
    ok = form(client, flag_ref) | {"outcome": "inconclusive", "written_reason": "Synthetic reason."}
    assert "Saved: 1 record" in client.post(f"/results/watch/{flag_ref}/outcome", data=ok).get_data(as_text=True)
