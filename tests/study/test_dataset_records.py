"""Dataset_Record test harness (R2.10 to R2.18, R6.8, R14.13, R14.14, R14.19, R18.9, R21.3).

``check_record_file`` is the one check. It runs over every committed
``data/study_datasets/*/dataset_record.json`` (``test_parses_every_dataset_record``) and over
synthetic records built from ``tests/fixtures/study_synthetic.py``. Rules that the pydantic
models of ``docs.py`` already enforce are reached through ``read_document``; the rules below are
test-side because the models cannot state them (cross-field and dataset-specific rules, and the
R2.10 / R2.11 text pattern checks).

The route is decided by ``licence.decide_route`` (with ``licence.committed_route_gaps``). This file
holds an independent oracle, ``expected_route``, written from the rules and reading only the raw JSON
dict, and compares it with ``decide_route`` over an exhaustive table of conditions.

Known limits (the models or the JSON cannot carry these, so nothing here checks them):
- A ``summarize_from_feedback`` entry holds one ``source_url``, so "each with its source URL" for
  two licences (R2.13) cannot be checked beyond the entry having a URL and naming both licences.
- The R2.10 pattern checks find worker-ID-like key/value text, MTurk-like IDs, e-mail addresses,
  demographic key/value text and very long strings. They cannot prove that no dataset row text or
  annotator ID is present; short copied sentences and bare IDs without a key pass.
- ``definition_unchecked`` (R2.14) cannot be tied to an owner record, so "checked" is accepted.
"""

from __future__ import annotations

import itertools
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.ingest.study.docs import (
    GROUP_LEVEL_STATEMENT,
    DatasetRecord,
    DocumentError,
    GroupLevelDataset,
    WorkerIdBasis,
    dumps_document,
    read_document,
)
from annotation_autopsy.ingest.study.licence import committed_route_gaps, decide_route
from tests.fixtures.study_synthetic import (
    dataset_record_data,
    group_level_basis_data,
    licence_entry_data,
    worker_id_basis_data,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RECORD_FILES = sorted((REPO_ROOT / "data" / "study_datasets").glob("*/dataset_record.json"))

LONG_TEXT_LIMIT = 1000
_WORKER_ID_TEXT = re.compile(r"(?i)\b(?:worker|rater|annotator|turker|labeler)[_ ]?id[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9_-]*\d")
_MTURK_LIKE = re.compile(r"\bA(?=[0-9A-Z]*\d)(?=[0-9A-Z]*[A-Z])[0-9A-Z]{11,13}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_DEMOGRAPHIC = re.compile(
    r"(?i)\b(?:gender|race|ethnicity|age|education|income|ideology|religion|occupation)[\"']?\s*[:=]\s*[\"']?"
    r"(?:male|female|man|woman|non-binary|white|black|asian|hispanic|latino|\d{1,3}\b)"
)
_BOT = re.compile(r"(?i)\bbots?\b")


def _all_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _all_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _all_strings(v)]
    return []


def content_problems(data: Any) -> list[str]:
    """R2.10 and R2.11 pattern checks on the JSON content (limits in the module docstring)."""
    strings = _all_strings(data)
    text = "\n".join(strings)
    found: list[str] = []
    if _WORKER_ID_TEXT.search(text) or any(_MTURK_LIKE.search(s) for s in strings):
        found.append("content: worker-ID-like value (R2.10)")
    if _EMAIL.search(text):
        found.append("content: e-mail-like text (R2.10)")
    if _DEMOGRAPHIC.search(text):
        found.append("content: Demographic_Field-like value (R2.10)")
    if any(len(s) > LONG_TEXT_LIMIT for s in strings):
        found.append("content: very long text, possible copied row text (R2.10)")
    if re.search(r"(?i)dices", text) and re.search(r"(?i)flagged", text) and _BOT.search(text):
        found.append("content: DICES flagged raters described with the word bot (R2.11)")
    return found


def _specific_problems(record: DatasetRecord) -> list[str]:
    found: list[str] = []
    dataset = record.dataset_id
    if dataset == "helpsteer3" and record.released_subset is None:
        found.append("helpsteer3: released-subset statement missing (R22)")
    if dataset == "privacyalign":
        if record.gold_definition is None:
            found.append("privacyalign: gold definition statement missing (R25)")
        if record.author_split is None:
            found.append("privacyalign: author-split statement missing (R25)")
    if dataset == "mobilejudgebench":
        shots = record.screenshots
        if shots is None or not re.search(r"(?i)stored", shots.statement) or not re.search(r"(?i)never\s+opened", shots.statement):
            found.append("mobilejudgebench: stored-but-never-opened screenshot statement missing (R23)")
    if dataset == "summarize_from_feedback":
        found.extend(_summarize_problems(record))
    if dataset == "measuring_hate_speech" and not record.counts:
        found.append("measuring_hate_speech: published counts with unit and version missing (R2.14)")
    return found


def _summarize_problems(record: DatasetRecord) -> list[str]:
    entries = record.licence_entries
    if len(entries) < 2:
        return ["summarize_from_feedback: needs separate Licence_Entries for repository and comparison files (R2.13)"]
    both = [
        e
        for e in entries
        if re.search(r"(?i)reddit|tl;?dr", e.licence_id)
        and re.search(r"(?i)\band\b|\+|,|/", e.licence_id)
        and e.source_url is not None
    ]
    if not both:
        return ["summarize_from_feedback: no entry names both the repository and the Reddit TL;DR licence with a source URL (R2.13)"]
    return []


def check_record_file(path: Path) -> list[str]:
    """Return every problem of one dataset_record.json; an empty list means it passes."""
    try:
        record = read_document(path, DatasetRecord)
    except DocumentError as exc:
        return [f"model: {exc}"]
    found = content_problems(json.loads(path.read_text(encoding="utf-8")))
    found.extend(_specific_problems(record))
    basis = record.worker_id_basis
    if isinstance(basis, WorkerIdBasis) and basis.route == "committed":
        found.extend(committed_route_gaps(record))
    return found


# ---------------------------------------------------------------- real committed records


def test_parses_every_dataset_record() -> None:
    """Passes when no record is committed yet."""
    failures = {str(p): check_record_file(p) for p in RECORD_FILES}
    failures = {name: problems for name, problems in failures.items() if problems}
    assert not failures, "; ".join(f"{name}: {'; '.join(problems)}" for name, problems in failures.items())


def test_other_seven_records_round_trip_without_excluded_items() -> None:
    dataset_ids = (
        "crowdspeech",
        "privacyalign",
        "goemotions",
        "summarize_from_feedback",
        "judgmentbench",
        "helpsteer3",
        "measuring_hate_speech",
    )
    for dataset_id in dataset_ids:
        path = REPO_ROOT / "data" / "study_datasets" / dataset_id / "dataset_record.json"
        before = path.read_bytes()
        record = read_document(path, DatasetRecord)
        assert record.excluded_items is None
        assert dumps_document(record).encode("utf-8") == before


def test_dataset_record_refuses_unknown_exclusion_reason_code() -> None:
    data = build_record(
        "mobilejudgebench",
        excluded_items=[{"item_id": "synthetic-benchmark/synthetic-agent/synthetic-task", "reason_codes": ["unknown"]}],
    )
    with pytest.raises(ValidationError):
        DatasetRecord.model_validate(data)


# ---------------------------------------------------------------- synthetic records

KINDS = ("generic", "helpsteer3", "privacyalign", "mobilejudgebench", "summarize_from_feedback", "measuring_hate_speech")
_STATEMENT = {"text": "synthetic-statement", "author_source": "synthetic-source"}


def build_record(kind: str = "generic", **overrides: Any) -> dict[str, Any]:
    extra: dict[str, Any] = {}
    if kind == "helpsteer3":
        extra["released_subset"] = dict(_STATEMENT)
    elif kind == "privacyalign":
        extra["gold_definition"] = dict(_STATEMENT)
        extra["author_split"] = dict(_STATEMENT)
    elif kind == "mobilejudgebench":
        extra["screenshots"] = {
            "statement": "synthetic-archives hold screenshots that are stored and never opened",
            "text_accessibility_condition": "synthetic-condition",
            "author_source": "synthetic-source",
        }
    elif kind == "summarize_from_feedback":
        extra["licence_entries"] = [
            licence_entry_data(entry_id="synthetic-code", covers=["synthetic-code-repo"]),
            licence_entry_data(
                entry_id="synthetic-comparisons",
                covers=["synthetic-comparison-files"],
                licence_id="synthetic-repository-licence and synthetic-reddit-tldr-licence",
            ),
        ]
    elif kind == "measuring_hate_speech":
        extra["counts"] = [
            {
                "figure_id": "synthetic-c1",
                "value": 5,
                "unit": "synthetic-unit",
                "version": "synthetic-version",
                "author_source": "synthetic-source",
                "definition_status": "definition_unchecked",
            }
        ]
    dataset_id = "synthetic-dataset" if kind == "generic" else kind
    return dataset_record_data(**{"dataset_id": dataset_id, **extra, **overrides})


ABSENT: Any = object()
"""Marks a key that the variant builder leaves out of the JSON (an old file without the field)."""


def _put(target: dict[str, Any], key: str, value: Any) -> None:
    if value is ABSENT:
        target.pop(key, None)
    else:
        target[key] = value


def committed_variant(
    *,
    route: str = "committed",
    classification: Any = "pseudonymous",
    status: str = "confirmed",
    complete: bool = True,
    found: bool = True,
    permits: Any = True,
    approval: bool = True,
    ack_ids: Any = True,
    ack_link: Any = True,
    justification: Any = "synthetic-justification",
) -> dict[str, Any]:
    """A record whose every committed-route condition can be varied; the defaults meet all of them."""
    entry = licence_entry_data(entry_id="synthetic-entry-1", status=status, covers=["synthetic-group-1"])
    if not complete:
        entry["attribution"] = None
    _put(entry, "permits_redistribution", permits)
    owner: dict[str, Any] | None = None
    if approval:
        owner = {"by": "synthetic-owner", "date": "synthetic-date"}
        _put(owner, "acknowledges_ids_not_anonymous", ack_ids)
        _put(owner, "acknowledges_stable_ids_link_records", ack_link)
    basis = worker_id_basis_data(
        route=route, licence_entry="synthetic-entry-1" if found else "synthetic-other", owner_approval=owner
    )
    _put(basis, "id_classification", classification)
    _put(basis, "committed_route_justification", justification)
    return build_record(licence_entries=[entry], worker_id_basis=basis)


def committed_record(**basis_overrides: Any) -> dict[str, Any]:
    data = committed_variant()
    data["worker_id_basis"] = {**data["worker_id_basis"], **basis_overrides}
    return data


def check_data(tmp_path: Path, data: dict[str, Any]) -> list[str]:
    path = tmp_path / "dataset_record.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return check_record_file(path)


@pytest.mark.parametrize("kind", KINDS)
def test_valid_synthetic_record_passes(tmp_path: Path, kind: str) -> None:
    assert check_data(tmp_path, build_record(kind)) == []


def test_valid_group_level_and_committed_records_pass(tmp_path: Path) -> None:
    assert check_data(tmp_path, build_record(worker_id_basis=group_level_basis_data())) == []
    assert check_data(tmp_path, committed_record()) == []


def _drop(key: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    return lambda d: {k: v for k, v in d.items() if k != key}


def _nested(*path: Any, value: Any = ..., drop: bool = False) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def mutate(data: dict[str, Any]) -> dict[str, Any]:
        node: Any = data
        for step in path[:-1]:
            node = node[step]
        if drop:
            del node[path[-1]]
        else:
            node[path[-1]] = value
        return data

    return mutate


Case = tuple[str, str, Callable[[dict[str, Any]], dict[str, Any]], str]

DEFECTS: list[Case] = [
    ("missing_required_section", "generic", _drop("uncertainties"), "missing section or field 'uncertainties'"),
    ("reconstructed_without_sources", "generic", _nested("instructions", "sources", value=[]), "non-empty source list"),
    ("author_figure_without_source", "generic", _nested("author_figures", 0, "author_source", drop=True), "author_figures.0.author_source"),
    ("licence_entry_without_covers", "generic", _nested("licence_entries", 0, "covers", value=[]), "licence_entries.0.covers"),
    ("human_reasons_missing", "generic", _drop("human_reasons"), "'human_reasons'"),
    ("human_reasons_bad_value", "generic", _nested("human_reasons", "state", value="maybe"), "human_reasons.state"),
    ("human_reasons_without_source", "generic", _nested("human_reasons", "author_source", drop=True), "human_reasons.author_source"),
    ("worker_id_basis_missing", "generic", _drop("worker_id_basis"), "'worker_id_basis'"),
    ("missing_reason_without_source", "generic", _nested("missing_reasons", 0, "author_source", drop=True), "missing_reasons.0.author_source"),
    ("committed_route_without_source", "generic", lambda d: committed_record(author_source=""), "author_source"),
    ("committed_route_without_location", "generic", lambda d: committed_record(location=""), "location"),
    (
        "committed_route_entry_not_confirmed",
        "generic",
        lambda d: {**committed_record(), "licence_entries": [licence_entry_data(status="unconfirmed")]},
        "Licence_Entry is not a complete confirmed entry",
    ),
    ("committed_route_without_owner_approval", "generic", lambda d: committed_record(owner_approval=None), "no recorded owner approval"),
    ("committed_route_not_pseudonymous", "generic", lambda d: committed_record(id_classification="other"), "not documented as pseudonymous"),
    ("committed_route_unknown_classification", "generic", lambda d: committed_variant(classification="unknown"), "classification: unknown"),
    (
        "committed_route_redistribution_not_permitted",
        "generic",
        lambda d: committed_variant(permits=False),
        "redistribution not explicitly permitted",
    ),
    (
        "committed_route_approval_without_acknowledgement",
        "generic",
        lambda d: committed_variant(ack_ids=False),
        "R18.9 acknowledgement that pseudonymous IDs are not anonymous",
    ),
    ("committed_route_without_justification", "generic", lambda d: committed_variant(justification=None), "no specific justification"),
    ("committed_route_unknown_entry", "generic", lambda d: committed_record(licence_entry="synthetic-other"), "Licence_Entry not found"),
    ("helpsteer3_without_released_subset", "helpsteer3", _drop("released_subset"), "helpsteer3: released-subset"),
    ("privacyalign_without_gold_definition", "privacyalign", _drop("gold_definition"), "privacyalign: gold definition"),
    ("privacyalign_without_author_split", "privacyalign", _drop("author_split"), "privacyalign: author-split"),
    ("mobilejudgebench_without_screenshots", "mobilejudgebench", _drop("screenshots"), "never-opened screenshot"),
    (
        "mobilejudgebench_screenshots_may_be_opened",
        "mobilejudgebench",
        _nested("screenshots", "statement", value="synthetic-screenshots are used"),
        "never-opened screenshot",
    ),
    (
        "summarize_single_licence_entry",
        "summarize_from_feedback",
        lambda d: {**d, "licence_entries": d["licence_entries"][:1]},
        "separate Licence_Entries",
    ),
    (
        "summarize_entry_names_one_licence",
        "summarize_from_feedback",
        _nested("licence_entries", 1, "licence_id", value="synthetic-repository-licence"),
        "names both",
    ),
    ("mhs_without_counts", "measuring_hate_speech", _drop("counts"), "published counts"),
    ("mhs_count_without_unit", "measuring_hate_speech", _nested("counts", 0, "unit", drop=True), "counts.0.unit"),
    ("mhs_count_bad_status", "measuring_hate_speech", _nested("counts", 0, "definition_status", value="unknown"), "counts.0.definition_status"),
    (
        "worker_id_text_in_record",
        "generic",
        _nested("annotators", "description", value="synthetic worker_id: w12345"),
        "worker-ID-like",
    ),
    ("mturk_like_id_in_record", "generic", _nested("annotators", "description", value="A1B2C3D4E5F6G"), "worker-ID-like"),
    ("email_in_record", "generic", _nested("annotators", "description", value="synthetic mail a.b@example.org"), "e-mail-like"),
    ("demographic_value_in_record", "generic", _nested("annotators", "description", value="synthetic gender: female"), "Demographic_Field-like"),
    ("long_text_in_record", "generic", _nested("instructions", "summary", value="x" * (LONG_TEXT_LIMIT + 1)), "very long text"),
    (
        "dices_flagged_raters_called_bots",
        "generic",
        _nested("annotators", "description", value="synthetic DICES flagged raters are bots"),
        "described with the word bot",
    ),
]


@pytest.mark.parametrize(("name", "kind", "mutate", "expected"), DEFECTS, ids=[c[0] for c in DEFECTS])
def test_planted_defect_fails_with_named_error(tmp_path: Path, name: str, kind: str, mutate: Callable[..., Any], expected: str) -> None:
    problems = check_data(tmp_path, mutate(build_record(kind)))
    assert problems, f"{name}: defect was not detected"
    assert any(expected in p for p in problems), f"{name}: expected {expected!r} in {problems}"


def test_dices_flagged_raters_described_as_human_participants_pass(tmp_path: Path) -> None:
    data = _nested("annotators", "description", value="synthetic DICES flagged raters are human participants")(build_record())
    assert check_data(tmp_path, data) == []


# ---------------------------------------------------------------- route decision


def _record(data: dict[str, Any]) -> DatasetRecord:
    return DatasetRecord.model_validate(data)


def test_only_a_fully_documented_confirmed_approved_basis_gives_committed_route() -> None:
    record = _record(committed_record())
    assert decide_route(record) == "committed"
    assert committed_route_gaps(record) == []


ROUTE_CASES: list[tuple[str, Callable[[], dict[str, Any]]]] = [
    ("missing_basis_group_level", lambda: build_record(worker_id_basis=group_level_basis_data())),
    ("recorded_route_hash_only", lambda: committed_record(route="hash_only")),
    ("not_pseudonymous", lambda: committed_record(id_classification="other")),
    ("classification_unknown", lambda: committed_record(id_classification="unknown")),
    ("entry_unconfirmed", lambda: {**committed_record(), "licence_entries": [licence_entry_data(status="unconfirmed")]}),
    ("entry_blocked", lambda: {**committed_record(), "licence_entries": [licence_entry_data(status="blocked")]}),
    (
        "entry_confirmed_but_incomplete",
        lambda: {**committed_record(), "licence_entries": [licence_entry_data(status="confirmed", attribution=None)]},
    ),
    ("entry_not_found", lambda: committed_record(licence_entry="synthetic-other")),
    ("redistribution_not_permitted", lambda: committed_variant(permits=False)),
    ("no_owner_approval", lambda: committed_record(owner_approval=None)),
    ("approval_without_acknowledgement", lambda: committed_variant(ack_ids=False)),
]


@pytest.mark.parametrize(("name", "build"), ROUTE_CASES, ids=[c[0] for c in ROUTE_CASES])
def test_every_missing_or_unapproved_condition_gives_hash_only_route(name: str, build: Callable[[], dict[str, Any]]) -> None:
    assert decide_route(_record(build())) == "hash_only"


def test_default_synthetic_record_follows_hash_only_route() -> None:
    assert decide_route(_record(build_record())) == "hash_only"


def test_group_level_and_missing_basis_stay_hash_only() -> None:
    group = _record(build_record(worker_id_basis=group_level_basis_data()))
    assert decide_route(group) == "hash_only"
    assert committed_route_gaps(group) == ["committed route: no Worker_ID_Basis"]
    missing = _record(committed_record()).model_copy(update={"worker_id_basis": None})
    assert decide_route(missing) == "hash_only"
    assert committed_route_gaps(missing) == ["committed route: no Worker_ID_Basis"]


@pytest.mark.parametrize("classification", ["pseudonymous", "non_identifying"])
def test_accepted_classifications_give_committed_route(classification: str) -> None:
    assert decide_route(_record(committed_variant(classification=classification))) == "committed"


@pytest.mark.parametrize(
    ("classification", "named"), [("other", "other"), ("unknown", "unknown"), (ABSENT, "unknown")], ids=["other", "unknown", "absent"]
)
def test_rejected_classifications_give_hash_only_and_name_the_classification(classification: Any, named: str) -> None:
    record = _record(committed_variant(classification=classification))
    assert decide_route(record) == "hash_only"
    assert f"committed route: IDs not documented as pseudonymous or non-identifying (classification: {named})" in committed_route_gaps(record)


CONDITION_FIELDS: list[tuple[str, str]] = [
    ("permits", "redistribution not explicitly permitted (permits_redistribution is not True)"),
    ("ack_ids", "owner approval lacks the R18.9 acknowledgement that pseudonymous IDs are not anonymous"),
    ("ack_link", "owner approval lacks the R18.9 acknowledgement that stable IDs can link the records of one person"),
]


@pytest.mark.parametrize(("field", "message"), CONDITION_FIELDS, ids=[c[0] for c in CONDITION_FIELDS])
@pytest.mark.parametrize("value", [ABSENT, None, False], ids=["absent", "none", "false"])
def test_unproven_condition_gives_hash_only_with_matching_gap(field: str, message: str, value: Any) -> None:
    record = _record(committed_variant(**{field: value}))
    assert decide_route(record) == "hash_only"
    assert committed_route_gaps(record) == [f"committed route: {message}"]


@pytest.mark.parametrize(("field", "message"), CONDITION_FIELDS, ids=[c[0] for c in CONDITION_FIELDS])
def test_explicit_true_condition_gives_committed(field: str, message: str) -> None:
    record = _record(committed_variant(**{field: True}))
    assert decide_route(record) == "committed"
    assert committed_route_gaps(record) == []


@pytest.mark.parametrize("justification", [ABSENT, None], ids=["absent", "none"])
def test_missing_justification_gives_hash_only(justification: Any) -> None:
    record = _record(committed_variant(justification=justification))
    assert decide_route(record) == "hash_only"
    assert committed_route_gaps(record) == ["committed route: no specific justification recorded (R18.9)"]


@pytest.mark.parametrize("justification", ["", "   "])
def test_empty_justification_is_rejected_by_the_model_and_fails_closed_without_validation(justification: str) -> None:
    with pytest.raises(ValidationError):
        DatasetRecord.model_validate(committed_variant(justification=justification))
    valid = _record(committed_variant())
    assert isinstance(valid.worker_id_basis, WorkerIdBasis)
    fields = {name: getattr(valid.worker_id_basis, name) for name in WorkerIdBasis.model_fields}
    unvalidated = WorkerIdBasis.model_construct(**{**fields, "committed_route_justification": justification})
    record = valid.model_copy(update={"worker_id_basis": unvalidated})
    assert committed_route_gaps(record) == ["committed route: no specific justification recorded (R18.9)"]
    assert decide_route(record) == "hash_only"


def test_unvalidated_unexpected_values_fail_closed() -> None:
    valid = _record(committed_variant())
    assert isinstance(valid.worker_id_basis, WorkerIdBasis)
    fields = {name: getattr(valid.worker_id_basis, name) for name in WorkerIdBasis.model_fields}
    for change in ({"committed_route_justification": 5}, {"id_classification": "synthetic-unexpected"}):
        basis = WorkerIdBasis.model_construct(**{**fields, **change})
        record = valid.model_copy(update={"worker_id_basis": basis})
        assert committed_route_gaps(record)
        assert decide_route(record) == "hash_only"


def test_valid_justification_gives_committed_and_hash_only_may_carry_or_omit_it(tmp_path: Path) -> None:
    assert decide_route(_record(committed_variant(justification="synthetic-justification"))) == "committed"
    for justification in ("synthetic-justification", ABSENT, None):
        assert check_data(tmp_path, committed_variant(route="hash_only", justification=justification)) == []


@pytest.mark.parametrize("bad", ["yes", 1])
def test_non_bool_values_of_the_new_bool_fields_are_rejected(bad: Any) -> None:
    for field in ("permits", "ack_ids", "ack_link"):
        with pytest.raises(ValidationError):
            DatasetRecord.model_validate(committed_variant(**{field: bad}))


# ---------------------------------------------------------------- independent oracle


def expected_route(data: dict[str, Any]) -> str:
    """The route from the rules, reading only the raw JSON dict (no models, no licence.py)."""
    basis = data.get("worker_id_basis")
    if not isinstance(basis, dict) or basis.get("route") != "committed":
        return "hash_only"
    if basis.get("id_classification", "unknown") not in ("pseudonymous", "non_identifying"):
        return "hash_only"
    entries = [e for e in data.get("licence_entries", []) if e.get("entry_id") == basis.get("licence_entry")]
    if not entries:
        return "hash_only"
    entry = entries[0]
    needed = ("source_url", "checked_on", "recorded_by", "recorded_on", "attribution")
    if entry.get("status") != "confirmed" or any(entry.get(name) is None for name in needed):
        return "hash_only"
    if entry.get("permits_redistribution") is not True:
        return "hash_only"
    approval = basis.get("owner_approval")
    if not isinstance(approval, dict):
        return "hash_only"
    if approval.get("acknowledges_ids_not_anonymous") is not True or approval.get("acknowledges_stable_ids_link_records") is not True:
        return "hash_only"
    justification = basis.get("committed_route_justification")
    if not isinstance(justification, str) or not justification.strip():
        return "hash_only"
    return "committed"


def test_oracle_agrees_with_decide_route_over_the_full_product_of_conditions() -> None:
    """Full product (46080 combinations): every value of every dimension in every combination."""
    dimensions = (
        ("hash_only", "committed"),
        ("pseudonymous", "non_identifying", "other", "unknown", ABSENT),
        ("confirmed", "unconfirmed", "blocked"),
        (True, False),
        (True, False),
        (ABSENT, None, False, True),
        (True, False),
        (ABSENT, None, False, True),
        (ABSENT, None, False, True),
        (ABSENT, None, "synthetic-justification"),
    )
    mismatches: list[tuple[Any, ...]] = []
    committed = 0
    for route, cls, status, complete, found, permits, approval, ack_ids, ack_link, justification in itertools.product(*dimensions):
        data = committed_variant(
            route=route,
            classification=cls,
            status=status,
            complete=complete,
            found=found,
            permits=permits,
            approval=approval,
            ack_ids=ack_ids,
            ack_link=ack_link,
            justification=justification,
        )
        expected = expected_route(data)
        committed += expected == "committed"
        if decide_route(DatasetRecord.model_validate(data)) != expected:
            mismatches.append((route, cls, status, complete, found, permits, approval, ack_ids, ack_link, justification))
    assert not mismatches, f"{len(mismatches)} mismatches, first: {mismatches[0]}"
    assert committed == 2  # the two accepted classifications with every other condition met


def test_group_level_statement_constant_is_accepted() -> None:
    assert GroupLevelDataset(statement=GROUP_LEVEL_STATEMENT).statement == GROUP_LEVEL_STATEMENT
