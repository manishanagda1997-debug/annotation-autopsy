"""Demo mode: a separate temporary protected store lets the review journey run end to end (constructed data only)."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

import run_app
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT

OUTCOME_URL = re.compile(r"/results/watch/([0-9a-f]{64})/outcome")


def _client(tmp_path: Path):  # noqa: ANN202
    config = replace(run_app.build_config(True, temp_dir=tmp_path), results_catalogue=DEV_RESULTS_CATALOGUE)
    return create_app(config).test_client(), config


def _form(client, flag_ref: str) -> dict[str, str]:  # noqa: ANN001
    html = client.get(f"/results/watch/{flag_ref}/outcome").get_data(as_text=True)
    name, token = re.search(r'name="([^"]+)" value="([^"]+)">\n<input type="hidden" name="submission_key"', html).groups()
    return {name: token, "submission_key": re.search(r'name="submission_key" value="([0-9a-f]+)"', html).group(1)}


def test_demo_store_is_separate_empty_and_outside_the_repository(tmp_path: Path) -> None:
    config = run_app.build_config(True, temp_dir=tmp_path)
    store = config.results.protected_store
    assert store == tmp_path / "protected_store" and store.is_dir()
    assert REPO_ROOT.resolve() not in store.resolve().parents
    assert not list((store / "outcomes").iterdir()) and not list((store / "feedback").iterdir())


def test_without_demo_there_is_no_store(tmp_path: Path) -> None:
    assert run_app.build_config(False).results.protected_store is None


def test_store_that_cannot_be_created_or_validated_is_an_error_never_a_fallback(tmp_path: Path) -> None:
    (tmp_path / "protected_store").mkdir()
    with pytest.raises(run_app.DemoStoreError, match="cannot be created"):
        run_app.create_demo_store(REPO_ROOT, tmp_path)
    inside = tmp_path / "pretend_repo"
    with pytest.raises(run_app.DemoStoreError, match="inside the repository"):
        run_app.create_demo_store(inside.parent, inside)  # the store would lie inside the (pretend) repository


def test_main_reports_a_store_error_and_starts_nothing(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(*_a: object, **_k: object) -> None:
        raise run_app.DemoStoreError("the demo protected store cannot be created (OSError)")

    started: list[object] = []
    monkeypatch.setattr(run_app, "build_config", refuse)
    monkeypatch.setattr("flask.Flask.run", lambda self, **kw: started.append(kw))
    assert run_app.main(["--demo"]) == 1 and not started
    assert "Nothing was started" in capsys.readouterr().err


def test_full_review_journey_in_demo_mode(tmp_path: Path) -> None:
    client, config = _client(tmp_path)
    store = config.results.protected_store
    page = client.get("/results/watch").get_data(as_text=True)
    flag_ref = OUTCOME_URL.search(page).group(1)
    first = client.post(f"/results/watch/{flag_ref}/outcome", data=_form(client, flag_ref) | {"outcome": "under_investigation"})
    assert "Saved: 1 record" in first.get_data(as_text=True)
    final = _form(client, flag_ref) | {"outcome": "concern_not_supported", "written_reason": "Synthetic demo reason.",
                                      "case_type": "accurate_event_legitimate_explanation",
                                      "reason_category": "permitted_reference_material", "note": "Synthetic demo note."}
    assert "Saved: 2 record" in client.post(f"/results/watch/{flag_ref}/outcome", data=final).get_data(as_text=True)
    outcomes = sorted((store / "outcomes").glob("*.json"))
    assert len(outcomes) == 2  # the earlier outcome is kept, not overwritten
    assert {json.loads(p.read_text(encoding="utf-8"))["outcome"] for p in outcomes} == {"under_investigation", "concern_not_supported"}
    feedback = client.get("/results/feedback").get_data(as_text=True)
    assert "Recording is off" not in feedback and "Permitted reference material" in feedback
    rules = client.get("/results/rule-review").get_data(as_text=True)
    assert "Recording is off" not in rules and "Approved 0, not approved 0, still proposed 0" in rules
    assert re.search(r"<li>[A-Z]\d / <code>[0-9a-f]{12}</code> / simulated_cohort: 1</li>", rules)
    assert not list((store / "rule_changes").iterdir())  # feedback never creates or changes a rule


def test_demo_run_writes_nothing_into_the_repository(tmp_path: Path) -> None:
    def snapshot() -> set[tuple[str, int]]:
        return {(str(p), p.stat().st_mtime_ns) for folder in ("data", "results") for p in (REPO_ROOT / folder).rglob("*") if p.is_file()}

    before = snapshot()
    client, _ = _client(tmp_path)
    flag_ref = OUTCOME_URL.search(client.get("/results/watch").get_data(as_text=True)).group(1)
    client.post(f"/results/watch/{flag_ref}/outcome", data=_form(client, flag_ref) | {"outcome": "under_investigation"})
    assert snapshot() == before
