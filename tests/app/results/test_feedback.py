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
    assert "already has a final outcome" in client.post(f"/results/watch/{flag_ref}/outcome", data=again).get_data(as_text=True)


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
    assert "Fault in the platform or the collector" in page and "Synthetic Reviewer" not in page and "Reviewer reference" in page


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


# ---------------------------------------------------------------- corrections (Requirement 4.5) and append order


def _outcomes(store: Path) -> list[dict]:
    import json
    return [json.loads(p.read_text(encoding="utf-8")) for p in (store / "outcomes").glob("*.json")]


def _post(client, flag_ref: str, **fields) -> str:  # noqa: ANN001, ANN003
    return client.post(f"/results/watch/{flag_ref}/outcome", data=form(client, flag_ref) | fields).get_data(as_text=True)


def test_final_outcome_changed_only_by_a_correction_that_keeps_the_earlier_record(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    assert "Saved: 1 record" in _post(client, flag_ref, outcome="concern_supported", written_reason="Synthetic first reason.")
    [first] = _outcomes(store)
    page = _post(client, flag_ref, outcome="concern_not_supported", written_reason="Synthetic second reason.")
    assert "already has a final outcome" in page and len(_outcomes(store)) == 1
    page = _post(client, flag_ref, outcome="concern_not_supported", written_reason="Synthetic correction.", correction="yes")
    assert "Saved: 1 record" in page
    records = _outcomes(store)
    correction = next(r for r in records if r["outcome_ref"] != first["outcome_ref"])
    assert len(records) == 2 and correction["correction_of_ref"] == first["outcome_ref"] and first in records


def test_a_correction_needs_a_reason_and_an_earlier_outcome(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    assert "no earlier outcome to correct" in _post(client, flag_ref, outcome="inconclusive", written_reason="Synthetic.",
                                                    correction="yes")
    _post(client, flag_ref, outcome="under_investigation")
    page = _post(client, flag_ref, outcome="under_investigation", correction="yes")
    assert "Not everything was saved" in page and len(_outcomes(store)) == 1


def test_a_second_correction_refers_to_the_latest_outcome(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    _post(client, flag_ref, outcome="concern_supported", written_reason="Synthetic one.")
    _post(client, flag_ref, outcome="inconclusive", written_reason="Synthetic two.", correction="yes")
    by_ref = {r["outcome_ref"]: r for r in _outcomes(store)}
    second = next(r for r in by_ref.values() if r["outcome"] == "inconclusive")
    assert "Saved: 1 record" in _post(client, flag_ref, outcome="concern_supported", written_reason="Synthetic three.", correction="yes")
    third = next(r for r in _outcomes(store) if r["outcome_ref"] not in by_ref)
    assert third["correction_of_ref"] == second["outcome_ref"]


def _record(ref: str, outcome: str, at: str, corrects: str | None = None):  # noqa: ANN202
    from annotation_autopsy.watch.formats import OutcomeRecord
    return OutcomeRecord.model_validate({
        "format_id": "annotation-autopsy-watch-flag-outcome", "format_version": "1.0", "outcome_ref": ref * 64,
        "investigation_case_ref": "c" * 64, "flag_ref": "f" * 64, "outcome": outcome, "person_role": "reviewer",
        "person_ref": "e" * 64, "recorded_at": at, "written_reason": None if outcome == "under_investigation" else "Synthetic.",
        "correction_of_ref": corrects * 64 if corrects else None})


def _letters(records) -> str:  # noqa: ANN001
    return "".join(r.outcome_ref[0] for r in records)


def test_under_investigation_moves_to_a_final_outcome_without_the_correction_box(app_env) -> None:  # noqa: ANN001
    client, flag_ref, store = app_env
    assert "Saved: 1 record" in _post(client, flag_ref, outcome="under_investigation")
    page = _post(client, flag_ref, outcome="concern_supported", written_reason="Synthetic reason.")
    assert "Saved: 1 record" in page and "already has a final outcome" not in page
    assert sorted(r["correction_of_ref"] is None for r in _outcomes(store)) == [True, True]


def test_history_is_put_in_append_order_whatever_the_file_order() -> None:
    import itertools
    from annotation_autopsy.app.results.feedback import in_append_order
    from annotation_autopsy.watch.review import outcome_history_problems

    same = "2026-12-04T10:00:00Z"
    a = _record("a", "under_investigation", same)
    b = _record("b", "concern_supported", same)
    d = _record("d", "inconclusive", same, corrects="b")      # first correction, same second
    c = _record("c", "concern_not_supported", same, corrects="d")  # correction of the correction; sorts before d by reference
    e = _record("e", "concern_supported", "2026-12-04T10:00:05Z", corrects="c")  # third correction, later
    for shuffled in itertools.permutations([a, b, c, d, e]):
        ordered = in_append_order(list(shuffled))
        assert _letters(ordered) == "abdce"
        assert outcome_history_problems(ordered) == []


def test_earlier_time_first_and_ties_between_unrelated_records_are_deterministic() -> None:
    import itertools
    from annotation_autopsy.app.results.feedback import in_append_order

    late = _record("a", "under_investigation", "2026-12-04T10:00:09Z")
    early = _record("1", "under_investigation", "2026-12-04T10:00:01Z")
    twin_one = _record("e", "concern_supported", "2026-12-04T10:00:05Z")
    twin_two = _record("c", "inconclusive", "2026-12-04T10:00:05Z")
    results = {_letters(in_append_order(list(p))) for p in itertools.permutations([late, early, twin_one, twin_two])}
    assert results == {"1cea"}


@pytest.mark.parametrize("records, problem", [
    (lambda: [_record("b", "concern_supported", "2026-12-04T10:00:00Z", corrects="9")], "does not exist"),
    (lambda: [_record("b", "concern_supported", "2026-12-04T10:00:05Z"),
              _record("d", "inconclusive", "2026-12-04T10:00:01Z", corrects="b")], "dated before"),
    (lambda: [_record("b", "concern_supported", "2026-12-04T10:00:00Z", corrects="d"),
              _record("d", "inconclusive", "2026-12-04T10:00:00Z", corrects="b")], "loop"),
    (lambda: [_record("b", "concern_supported", "2026-12-04T10:00:00Z"),
              _record("b", "inconclusive", "2026-12-04T10:00:00Z")], "share one reference"),
])
def test_broken_histories_are_refused_not_reordered(records, problem: str) -> None:  # noqa: ANN001
    from annotation_autopsy.app.results.feedback import HistoryError, in_append_order
    with pytest.raises(HistoryError, match=problem):
        in_append_order(records())


def test_a_broken_stored_history_blocks_saving(app_env) -> None:  # noqa: ANN001
    import json
    client, flag_ref, store = app_env
    _post(client, flag_ref, outcome="concern_supported", written_reason="Synthetic reason.")
    [path] = list((store / "outcomes").glob("*.json"))
    broken = json.loads(path.read_text(encoding="utf-8")) | {"correction_of_ref": "9" * 64}
    path.write_text(json.dumps(broken), encoding="utf-8")
    page = _post(client, flag_ref, outcome="inconclusive", written_reason="Synthetic.", correction="yes")
    assert "outcome history: a correction refers to an outcome record that does not exist" in page
    assert len(list((store / "outcomes").glob("*.json"))) == 1
