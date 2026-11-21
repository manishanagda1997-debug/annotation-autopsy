"""Pure tests of the study document models (task 3.1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from annotation_autopsy.ingest.study.docs import (
    GROUP_LEVEL_STATEMENT,
    DatasetRecord,
    DocumentError,
    HashRecord,
    PinFile,
    SampleGenerationRecord,
    SamplingPlan,
    ScopeDecision,
    SplitGenerationRecord,
    SplitPlan,
    dumps_document,
    read_document,
    write_document,
)
from tests.fixtures import study_synthetic as fx

ALL_BUILDERS: list[tuple[type[BaseModel], Any]] = [
    (DatasetRecord, fx.dataset_record),
    (ScopeDecision, fx.scope_decision),
    (PinFile, fx.pin_file),
    (SamplingPlan, fx.sampling_plan),
    (SplitPlan, fx.split_plan),
    (HashRecord, fx.hash_record),
    (SplitGenerationRecord, fx.split_generation_record),
    (SampleGenerationRecord, fx.sample_generation_record),
]


@pytest.mark.parametrize(("model_type", "build"), ALL_BUILDERS)
def test_valid_documents_round_trip_exactly(tmp_path: Path, model_type: type[BaseModel], build: Any) -> None:
    first = tmp_path / "a" / "doc.json"
    write_document(first, build())
    data = first.read_bytes()
    assert data.endswith(b"\n") and b"\r" not in data and not data.startswith(b"\xef\xbb\xbf")
    loaded = read_document(first, model_type)
    second = tmp_path / "doc2.json"
    write_document(second, loaded)
    assert second.read_bytes() == data
    assert dumps_document(loaded).encode("utf-8") == data


@pytest.mark.parametrize(("model_type", "build"), ALL_BUILDERS)
def test_extra_field_is_rejected_and_named(tmp_path: Path, model_type: type[BaseModel], build: Any) -> None:
    path = tmp_path / "doc.json"
    write_document(path, build())
    text = path.read_text(encoding="utf-8").replace("{\n", '{\n  "unexpected_field": 1,\n', 1)
    path.write_text(text, encoding="utf-8", newline="\n")
    with pytest.raises(DocumentError, match=r"doc\.json.*unknown field 'unexpected_field'"):
        read_document(path, model_type)


def test_reader_names_file_for_invalid_json_and_missing_section(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(DocumentError, match=r"bad\.json.*invalid JSON"):
        read_document(bad, SplitPlan)
    data = fx.dataset_record_data()
    del data["instructions"]
    with pytest.raises(ValidationError, match="instructions"):
        DatasetRecord.model_validate(data)
    missing = tmp_path / "missing.json"
    write_document(missing, fx.sampling_plan())
    text = missing.read_text(encoding="utf-8").replace('"worker_sample"', '"other_sample"')
    missing.write_text(text, encoding="utf-8", newline="\n")
    with pytest.raises(DocumentError, match=r"missing\.json.*missing section or field 'worker_sample'"):
        read_document(missing, SamplingPlan)


def test_every_dataset_record_section_is_required() -> None:
    for key in fx.dataset_record_data():
        if key in {"strata_forbidden", "revision_note"}:
            continue
        data = fx.dataset_record_data()
        del data[key]
        with pytest.raises(ValidationError):
            DatasetRecord.model_validate(data)


def test_reconstructed_instructions_need_sources_and_original_needs_location() -> None:
    bad = {**fx.dataset_record_data()["instructions"], "sources": []}
    with pytest.raises(ValidationError, match="source list"):
        fx.dataset_record(instructions=bad)
    original = {**bad, "kind": "original"}
    with pytest.raises(ValidationError, match="location"):
        fx.dataset_record(instructions=original)
    assert fx.dataset_record(instructions={**original, "location": "synthetic-location"})


def test_missing_reason_needs_source() -> None:
    reason = {"field": "synthetic-field", "reason": "synthetic-reason"}
    with pytest.raises(ValidationError, match="author_source"):
        fx.dataset_record(missing_reasons=[reason])
    with pytest.raises(ValidationError):
        fx.dataset_record(missing_reasons=[{**reason, "author_source": ""}])
    with pytest.raises(ValidationError):
        fx.dataset_record(missing_reasons=[{**reason, "author_source": None}])


@pytest.mark.parametrize("state", ["exist", "do_not_exist", "unconfirmed"])
def test_human_reasons_values(state: str) -> None:
    assert fx.dataset_record(human_reasons={"state": state, "author_source": "synthetic-source"}).human_reasons.state == state


@pytest.mark.parametrize("state", ["Exist", "yes", "", "unknown", None, True])
def test_human_reasons_rejects_other_values(state: object) -> None:
    with pytest.raises(ValidationError):
        fx.dataset_record(human_reasons={"state": state, "author_source": "synthetic-source"})
    with pytest.raises(ValidationError):
        fx.dataset_record(human_reasons={"state": "exist"})


def test_route_and_basis_required() -> None:
    data = fx.dataset_record_data()
    del data["worker_id_basis"]
    with pytest.raises(ValidationError):
        DatasetRecord.model_validate(data)
    no_route = fx.worker_id_basis_data()
    del no_route["route"]
    with pytest.raises(ValidationError):
        fx.dataset_record(worker_id_basis=no_route)
    for route in ("other", "", None):
        with pytest.raises(ValidationError):
            fx.dataset_record(worker_id_basis=fx.worker_id_basis_data(route=route))
    assert fx.dataset_record(worker_id_basis=fx.worker_id_basis_data(route="committed")).worker_id_basis.route == "committed"  # type: ignore[union-attr]


def test_group_level_statement_exact_text_only() -> None:
    assert fx.dataset_record(worker_id_basis=fx.group_level_basis_data())
    for text in (GROUP_LEVEL_STATEMENT.rstrip("."), GROUP_LEVEL_STATEMENT.lower(), GROUP_LEVEL_STATEMENT + " ", "synthetic-statement", ""):
        with pytest.raises(ValidationError):
            fx.dataset_record(worker_id_basis=fx.group_level_basis_data(statement=text))


def test_optional_dataset_sections_are_typed() -> None:
    section = {"text": "synthetic-text", "author_source": "synthetic-source"}
    assert fx.dataset_record(released_subset=section, gold_definition=section, author_split=section).gold_definition
    with pytest.raises(ValidationError):
        fx.dataset_record(released_subset={"text": "synthetic-text"})
    shots = {"statement": "synthetic-s", "text_accessibility_condition": "synthetic-c", "author_source": "synthetic-source"}
    assert fx.dataset_record(screenshots=shots).screenshots


def test_licence_entry_needs_covered_files_and_known_status() -> None:
    with pytest.raises(ValidationError):
        fx.dataset_record(licence_entries=[fx.licence_entry_data(covers=[])])
    with pytest.raises(ValidationError):
        fx.dataset_record(licence_entries=[fx.licence_entry_data(status="maybe")])


def test_scope_decision_rules() -> None:
    with pytest.raises(ValidationError, match="reason"):
        fx.scope_decision(files=[fx.scope_file_data(role="exclude", licence_entries=[])])
    with pytest.raises(ValidationError, match="licence entry"):
        fx.scope_decision(files=[fx.scope_file_data(licence_entries=[])])
    with pytest.raises(ValidationError):
        fx.scope_decision(files=[fx.scope_file_data(role="skip")])
    gated = fx.scope_file_data(approval_required_for_download=True)
    assert fx.scope_decision(files=[gated]).files[0].approval_required_for_download


def test_pin_file_rules() -> None:
    with pytest.raises(ValidationError, match="content_pinned"):
        fx.pin_file(manifest_format=None)
    with pytest.raises(ValidationError, match="only for content_pinned"):
        fx.pin_file(revision_kind="commit")
    assert fx.pin_file(revision_kind="commit", manifest_format=None, revision_note=None)
    approval = {"by": "synthetic-owner", "date": "synthetic-date", "approved_revision": fx.REVISION, "confirmed_query_urls": []}
    with pytest.raises(ValidationError, match="proposed"):
        fx.pin_file(approval=approval)
    assert fx.pin_file(status="approved", approval=approval)
    with pytest.raises(ValidationError, match="approved"):
        fx.pin_file(status="approved")
    with pytest.raises(ValidationError):
        fx.pin_file(entries=[fx.pin_entry_data(sha256="A" * 64)])
    with pytest.raises(ValidationError):
        fx.pin_file(entries=[fx.pin_entry_data(url_check="token_suspected")])
    with pytest.raises(ValidationError):
        fx.pin_file(entries=[fx.pin_entry_data(size=True)])


def test_pin_file_entry_revision_equality_is_not_checked_here() -> None:
    """Equality with the top-level revision is check_pin_file's job (task 5.x)."""
    assert fx.pin_file(entries=[fx.pin_entry_data(revision="synthetic-other-revision")])


# Simulation_Plan and Video_Test_Plan seed cases are added in tasks 24.2 and 26.2.
@pytest.mark.parametrize("bad", [True, 1.0, "1", None])
def test_plan_requires_integer_seed(bad: object) -> None:
    task = {**fx.sampling_plan_data()["task_sample"], "seed": bad}
    worker = {**fx.sampling_plan_data()["worker_sample"], "seed": bad}
    with pytest.raises(ValidationError):
        fx.sampling_plan(task_sample=task)
    with pytest.raises(ValidationError):
        fx.sampling_plan(worker_sample=worker)
    with pytest.raises(ValidationError):
        fx.split_plan(seed=bad)


def test_plan_requires_integer_seed_when_missing() -> None:
    task = dict(fx.sampling_plan_data()["task_sample"])
    del task["seed"]
    worker = dict(fx.sampling_plan_data()["worker_sample"])
    del worker["seed"]
    split = fx.split_plan_data()
    del split["seed"]
    with pytest.raises(ValidationError):
        fx.sampling_plan(task_sample=task)
    with pytest.raises(ValidationError):
        fx.sampling_plan(worker_sample=worker)
    with pytest.raises(ValidationError):
        SplitPlan.model_validate(split)


def test_plan_integer_seed_zero_and_negative_accepted() -> None:
    assert fx.split_plan(seed=0).seed == 0
    assert fx.split_plan(seed=-5).seed == -5


@pytest.mark.parametrize("method", ["", "   ", None, 3])
def test_plan_requires_non_empty_method(method: object) -> None:
    with pytest.raises(ValidationError):
        fx.sampling_plan(method=method)
    with pytest.raises(ValidationError):
        fx.split_plan(method=method)


def test_plan_version_prefix_rules() -> None:
    for version in ("v1", "split-v1", "samplings-v1", "sampling-", "sampling-../x", "sampling v1"):
        with pytest.raises(ValidationError):
            fx.sampling_plan(plan_version=version)
    for version in ("v1", "sampling-v1", "split-"):
        with pytest.raises(ValidationError):
            fx.split_plan(plan_version=version)
    with pytest.raises(ValidationError):
        fx.split_plan(sampling_plan_version="split-v1")
    with pytest.raises(ValidationError):
        fx.sample_generation_record(plan_version="v1")


def test_generation_records_hold_no_worker_id_field() -> None:
    for model_type in (HashRecord, SplitGenerationRecord, SampleGenerationRecord):
        names = set(model_type.model_fields) | set(type(fx.hash_record().entries[0]).model_fields)
        assert not any("worker" in name for name in names)
        assert "generation_base_revision" in model_type.model_fields
        assert "generated_at_utc" in model_type.model_fields
    with pytest.raises(ValidationError):
        fx.hash_record(worker_id="synthetic-worker")
    with pytest.raises(ValidationError):
        fx.hash_record(entries=[{**fx.generation_record_data()["entries"][0], "worker_id": "synthetic-worker"}])


def test_generation_record_field_checks() -> None:
    entry = fx.generation_record_data()["entries"][0]
    for bad in (
        {"seed": True},
        {"seed": 1.5},
        {"sha256": "xyz"},
        {"file": "folder/file.json"},
    ):
        with pytest.raises(ValidationError):
            fx.hash_record(entries=[{**entry, **bad}])
    with pytest.raises(ValidationError):
        fx.hash_record(generated_at_utc="yesterday")
    with pytest.raises(ValidationError):
        fx.hash_record(plan_sha256="short")
    with pytest.raises(ValidationError):
        fx.hash_record(entries=[])


def test_fixture_free_text_is_synthetic_and_has_no_email_like_values() -> None:
    text = dumps_document(fx.dataset_record())
    assert "@" not in text
    assert "synthetic-" in text


# ---------------------------------------------------------------- route fields of the Worker_ID_Basis (R18.9)


def _basis(**overrides: Any) -> Any:
    return fx.dataset_record(worker_id_basis=fx.worker_id_basis_data(**overrides)).worker_id_basis


@pytest.mark.parametrize("value", ["pseudonymous", "non_identifying", "other", "unknown"])
def test_id_classification_values_load(value: str) -> None:
    assert _basis(id_classification=value).id_classification == value


def test_missing_id_classification_loads_as_unknown() -> None:
    data = fx.worker_id_basis_data()
    del data["id_classification"]
    assert fx.dataset_record(worker_id_basis=data).worker_id_basis.id_classification == "unknown"  # type: ignore[union-attr]


@pytest.mark.parametrize("value", ["anonymous", "Pseudonymous", True, None])
def test_id_classification_rejects_other_values(value: object) -> None:
    with pytest.raises(ValidationError):
        _basis(id_classification=value)


def test_old_pseudonymous_key_is_an_unknown_field() -> None:
    with pytest.raises(ValidationError, match="pseudonymous"):
        _basis(pseudonymous=True)


def _bool_field_cases() -> list[tuple[str, str]]:
    return [
        ("licence", "permits_redistribution"),
        ("approval", "acknowledges_ids_not_anonymous"),
        ("approval", "acknowledges_stable_ids_link_records"),
    ]


def _with_field(where: str, name: str, value: Any) -> Any:
    if where == "licence":
        return fx.dataset_record(licence_entries=[fx.licence_entry_data(**{name: value})])
    approval = {"by": "synthetic-owner", "date": "synthetic-date", name: value}
    return fx.dataset_record(worker_id_basis=fx.worker_id_basis_data(owner_approval=approval))


@pytest.mark.parametrize(("where", "name"), _bool_field_cases())
def test_new_bool_fields_default_to_none_and_are_strict(where: str, name: str) -> None:
    default = fx.licence_entry_data() if where == "licence" else {"by": "synthetic-owner", "date": "synthetic-date"}
    assert name not in default
    for value in (True, False, None):
        record = _with_field(where, name, value)
        holder = record.licence_entries[0] if where == "licence" else record.worker_id_basis.owner_approval
        assert getattr(holder, name) is value
    for bad in ("yes", 1):
        with pytest.raises(ValidationError):
            _with_field(where, name, bad)


def test_new_bool_fields_default_to_none_when_absent() -> None:
    record = fx.dataset_record(
        worker_id_basis=fx.worker_id_basis_data(owner_approval={"by": "synthetic-owner", "date": "synthetic-date"})
    )
    assert record.licence_entries[0].permits_redistribution is None
    assert record.worker_id_basis.owner_approval.acknowledges_ids_not_anonymous is None  # type: ignore[union-attr]
    assert record.worker_id_basis.owner_approval.acknowledges_stable_ids_link_records is None  # type: ignore[union-attr]


def test_committed_route_justification_rules() -> None:
    assert _basis().committed_route_justification is None
    assert _basis(committed_route_justification="synthetic-justification").committed_route_justification == "synthetic-justification"
    for bad in ("", "  ", 5, True, ["synthetic-justification"]):
        with pytest.raises(ValidationError):
            _basis(committed_route_justification=bad)


def test_hash_only_basis_without_justification_is_valid() -> None:
    assert _basis(route="hash_only").route == "hash_only"


def test_dataset_record_with_route_fields_round_trips_byte_for_byte(tmp_path: Path) -> None:
    approval = {
        "by": "synthetic-owner",
        "date": "synthetic-date",
        "acknowledges_ids_not_anonymous": True,
        "acknowledges_stable_ids_link_records": False,
    }
    basis = fx.worker_id_basis_data(
        route="committed", owner_approval=approval, committed_route_justification="synthetic-justification"
    )
    entry = fx.licence_entry_data(permits_redistribution=True)
    first = tmp_path / "first.json"
    write_document(first, fx.dataset_record(worker_id_basis=basis, licence_entries=[entry]))
    loaded = read_document(first, DatasetRecord)
    second = tmp_path / "second.json"
    write_document(second, loaded)
    assert second.read_bytes() == first.read_bytes()


# ---------------------------------------------------------------- redirect hosts and the Pin_Digest field (task 5.9)


def _pin_approval(**changes: Any) -> dict[str, Any]:
    base = {"by": "synthetic-owner", "date": "synthetic-date", "approved_revision": fx.REVISION,
            "confirmed_query_urls": [], "approved_pin_sha256": None}
    return {**base, **changes}


def test_scope_decision_redirect_hosts_default_to_empty() -> None:
    data = fx.scope_decision_data()
    data.pop("allowed_redirect_hosts")
    assert ScopeDecision.model_validate(data).allowed_redirect_hosts == []


def test_scope_decision_keeps_valid_redirect_patterns_as_written() -> None:
    scope = fx.scope_decision(allowed_redirect_hosts=["*.Example.invalid", "cdn.example.invalid"])
    assert scope.allowed_redirect_hosts == ["*.Example.invalid", "cdn.example.invalid"]


@pytest.mark.parametrize("hosts", [["*"], ["*.com"], ["a.*.co"], ["https://x.example.invalid"], ["localhost"], ["10.0.0.1"]])
def test_scope_decision_refuses_an_invalid_redirect_pattern_naming_it(hosts: list[str]) -> None:
    with pytest.raises(ValidationError, match="invalid host pattern"):
        fx.scope_decision(allowed_redirect_hosts=hosts)


def test_scope_decision_refuses_a_duplicate_after_lower_casing() -> None:
    with pytest.raises(ValidationError, match="repeats"):
        fx.scope_decision(allowed_redirect_hosts=["hf.co", "HF.Co"])


def test_pin_digest_field_format() -> None:
    assert fx.pin_file(status="approved", approval=_pin_approval(approved_pin_sha256="a" * 64))
    for bad in ("A" * 64, "a" * 63, "a" * 65, "xyz", ""):
        with pytest.raises(ValidationError):
            fx.pin_file(status="approved", approval=_pin_approval(approved_pin_sha256=bad))


def test_a_proposed_pin_file_with_a_digest_is_refused() -> None:
    approval = {"by": None, "date": None, "approved_revision": None, "confirmed_query_urls": [], "approved_pin_sha256": "a" * 64}
    with pytest.raises(ValidationError, match="proposed"):
        fx.pin_file(approval=approval)


def test_an_approved_pin_file_without_a_digest_loads() -> None:
    """The model does not require the digest, so ``--mode digest`` can load a file that has none yet."""
    assert fx.pin_file(status="approved", approval=_pin_approval()).approval.approved_pin_sha256 is None


def test_pin_file_redirect_hosts_default_empty_and_patterns_are_not_validated_by_the_model() -> None:
    data = fx.pin_file_data()
    data.pop("allowed_redirect_hosts")
    assert PinFile.model_validate(data).allowed_redirect_hosts == []
    # check_pin_file reports a bad pattern by name, so the model must let it through
    assert fx.pin_file(allowed_redirect_hosts=["*.com"]).allowed_redirect_hosts == ["*.com"]


def test_pin_file_round_trips_with_the_new_fields(tmp_path: Path) -> None:
    pin = fx.pin_file(allowed_redirect_hosts=["*.example.invalid"], status="approved",
                      approval=_pin_approval(approved_pin_sha256="c" * 64))
    path = tmp_path / "pin_file.json"
    write_document(path, pin)
    assert read_document(path, PinFile) == pin
    assert '"allowed_redirect_hosts"' in path.read_text(encoding="utf-8")
