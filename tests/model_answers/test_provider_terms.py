"""Provider terms, dataset use and the refusal checks (Requirement 3, criteria 1 to 3 and 8; P24).

Every test works in a temporary tree. The committed files are templates with every decision empty, so the
only test on them checks their shape and that they refuse while gate M2 has not been recorded.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.model_answers import provider_terms as pt
from annotation_autopsy.model_answers.allowlist import REPO_ROOT

DAY = "2026-11-27"
URL = "https://example.invalid/terms"


def _finding(value: str = "yes") -> dict[str, str]:
    return {"value": value, "evidence": "text of the terms", "source": URL, "checked_on": DAY}


def _terms_record(
    provider: str, *, tier: str = "paid", training: str = "no", improvement: str = "no", decision: str = "approved"
) -> dict[str, Any]:
    return {
        "provider": provider,
        "decision": decision,
        "decided_on": DAY if decision else "",
        "access_tier": _finding(tier),
        "tier_terms": _finding("terms of the tier"),
        "model_training_use": _finding(training),
        "product_improvement_use": _finding(improvement),
        "retention": _finding("30 days"),
        "abuse_monitoring": _finding("yes"),
        "human_review": _finding("limited"),
        "deletion": _finding("on request"),
    }


def _use_record(dataset_id: str, provider: str, *, decision: str = "approved") -> dict[str, Any]:
    return {
        "dataset_id": dataset_id,
        "provider": provider,
        "licence_applies": _finding(),
        "text_publicly_released": _finding(),
        "terms_exclude_data_use": _finding(),
        "provider_terms_reviewed": _finding(),
        "unresolved_rights": {"issues": [], "material": "no", "evidence": "none found", "source": URL, "checked_on": DAY},
        "legal_basis": {"value": "", "evidence": "", "source": "", "checked_on": ""},
        "decision": decision,
        "decided_on": DAY if decision else "",
    }


def _write_json(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")


def _approve(root: Path) -> None:
    """Record gate M2 for the two files as they are now."""
    hashes = {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in (pt.TERMS_PATH, pt.DATASET_USE_PATH)}
    _write_json(root / pt.APPROVAL_PATH, {"gate": "M2", "approved_on": DAY, "artefact_sha256": hashes})


def _tree(tmp_path: Path, *, terms: list[dict[str, Any]] | None = None, use: list[dict[str, Any]] | None = None, approve: bool = True) -> Path:
    terms = terms if terms is not None else [_terms_record(p) for p in pt.PROVIDERS]
    use = use if use is not None else [_use_record(d, p) for d, p in pt.COMBINATIONS]
    _write_json(tmp_path / pt.TERMS_PATH, {"version": "1", "providers": terms})
    _write_json(tmp_path / pt.DATASET_USE_PATH, {"version": "1", "records": use})
    if approve:
        _approve(tmp_path)
    return tmp_path


# ---------------------------------------------------------------- the templates


def test_there_are_sixteen_combinations_in_a_fixed_order() -> None:
    assert len(pt.COMBINATIONS) == 16 == len(set(pt.COMBINATIONS))
    assert {d for d, _ in pt.COMBINATIONS} == {"dices350", "goemotions", "measuring_hate_speech", "privacyalign"}
    assert {p for _, p in pt.COMBINATIONS} == {"anthropic", "google", "groq", "openai"}


def test_the_empty_templates_hold_one_record_per_combination_and_no_decision() -> None:
    use = pt.empty_dataset_use()
    assert [(r.dataset_id, r.provider) for r in use.records] == list(pt.COMBINATIONS)
    assert {r.decision for r in use.records} == {""}
    assert {r.decided_on for r in use.records} == {""}
    terms = pt.empty_provider_terms()
    assert [r.provider for r in terms.providers] == list(pt.PROVIDERS)
    for record in terms.providers:
        assert record.decision == ""
        assert all(not getattr(record, name).value for name in pt.TERMS_ITEMS)
        assert all(not getattr(record, name).source for name in pt.TERMS_ITEMS)


def test_the_committed_files_are_the_templates_with_a_valid_shape() -> None:
    root = REPO_ROOT / "data" / "model_answers"
    for name in ("provider_terms.json", "dataset_use.json"):
        raw = (root / name).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf") and raw.endswith(b"\n") and b"\r" not in raw
    terms = pt.load_terms(root / "provider_terms.json")
    use = pt.load_dataset_use(root / "dataset_use.json")
    assert [r.provider for r in terms.providers] == list(pt.PROVIDERS)
    assert [(r.dataset_id, r.provider) for r in use.records] == [*pt.COMBINATIONS, *pt.LOCAL_COMBINATIONS]


EXTERNAL_APPROVED = {
    (dataset_id, provider) for dataset_id in ("dices350", "privacyalign") for provider in ("anthropic", "google", "groq", "openai")
}


def test_the_recorded_gate_m2_allows_exactly_the_approved_external_combinations() -> None:
    assert pt.approval_reasons(REPO_ROOT) == []
    for dataset_id, provider in pt.COMBINATIONS:
        reasons = pt.refusal_reasons(dataset_id, provider, REPO_ROOT)
        if (dataset_id, provider) in EXTERNAL_APPROVED:
            assert reasons == [], (dataset_id, provider)
        else:
            assert reasons, (dataset_id, provider)
            with pytest.raises(pt.CombinationRefused):
                pt.require_combination_approved(dataset_id, provider, REPO_ROOT, licence_check=lambda *_: None)


def test_a_changed_terms_file_after_gate_m2_refuses_every_combination(tmp_path: Path) -> None:
    root = tmp_path
    for rel in (pt.TERMS_PATH, pt.DATASET_USE_PATH, pt.APPROVAL_PATH):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes((REPO_ROOT / rel).read_bytes())
    assert pt.approval_reasons(root) == []
    (root / pt.DATASET_USE_PATH).write_bytes((REPO_ROOT / pt.DATASET_USE_PATH).read_bytes() + b"\n")
    assert any("fingerprint" in r for r in pt.refusal_reasons("dices350", "openai", root))
    assert any("fingerprint" in r for r in pt.local_refusal_reasons("goemotions", root))


def test_template_text_is_stable_and_has_no_byte_order_mark() -> None:
    text = pt.template_text(pt.empty_dataset_use())
    assert text == pt.template_text(pt.empty_dataset_use())
    assert text.startswith("{") and text.endswith("}\n")


# ---------------------------------------------------------------- an approved tree passes


def test_a_fully_approved_tree_has_no_refusal_for_any_combination(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    for dataset_id, provider in pt.COMBINATIONS:
        assert pt.refusal_reasons(dataset_id, provider, root) == []
        pt.require_combination_approved(dataset_id, provider, root, licence_check=lambda *_: None)


# ---------------------------------------------------------------- each cause refuses alone


def test_a_missing_approval_file_refuses(tmp_path: Path) -> None:
    root = _tree(tmp_path, approve=False)
    assert any("approvals/M2.json is missing" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_a_wrong_fingerprint_refuses_every_combination(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    path = root / pt.DATASET_USE_PATH
    path.write_text(path.read_text(encoding="utf-8") + " \n", encoding="utf-8", newline="\n")
    for dataset_id, provider in pt.COMBINATIONS:
        reasons = pt.refusal_reasons(dataset_id, provider, root)
        assert any("fingerprint" in r and "dataset_use.json" in r for r in reasons)


def test_a_changed_terms_file_refuses(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    path = root / pt.TERMS_PATH
    path.write_text(path.read_text(encoding="utf-8").replace("30 days", "31 days"), encoding="utf-8", newline="\n")
    assert any("fingerprint" in r and "provider_terms.json" in r for r in pt.refusal_reasons("goemotions", "google", root))


def test_an_approval_that_does_not_list_a_file_refuses(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write_json(root / pt.APPROVAL_PATH, {"gate": "M2", "approved_on": DAY, "artefact_sha256": {pt.TERMS_PATH: "0" * 64}})
    reasons = pt.refusal_reasons("dices350", "openai", root)
    assert any("is not listed" in r for r in reasons) and any("fingerprint" in r for r in reasons)


def test_an_approval_of_another_gate_refuses(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    other = json.loads((root / pt.APPROVAL_PATH).read_text(encoding="utf-8"))
    other["gate"] = "M5"
    _write_json(root / pt.APPROVAL_PATH, other)
    assert any("another gate" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_a_corrupt_approval_file_refuses(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    (root / pt.APPROVAL_PATH).write_text("{not json", encoding="utf-8")
    assert any("cannot be read" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_a_missing_combination_record_refuses_only_that_combination(tmp_path: Path) -> None:
    records = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("goemotions", "anthropic")]
    root = _tree(tmp_path, use=records)
    assert any("0 records" in r for r in pt.refusal_reasons("goemotions", "anthropic", root))
    assert pt.refusal_reasons("goemotions", "openai", root) == []


def test_a_duplicate_combination_record_refuses(tmp_path: Path) -> None:
    records = [_use_record(d, p) for d, p in pt.COMBINATIONS] + [_use_record("dices350", "openai")]
    root = _tree(tmp_path, use=records)
    assert any("2 records" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_a_missing_provider_record_refuses(tmp_path: Path) -> None:
    root = _tree(tmp_path, terms=[_terms_record(p) for p in ("anthropic", "google", "groq")])
    assert any("0 records for openai" in r for r in pt.refusal_reasons("dices350", "openai", root))
    assert pt.refusal_reasons("dices350", "google", root) == []


def test_an_empty_decision_refuses(tmp_path: Path) -> None:
    records = [_use_record(d, p, decision="" if (d, p) == ("privacyalign", "google") else "approved") for d, p in pt.COMBINATIONS]
    root = _tree(tmp_path, use=records)
    assert any("decision is empty" in r for r in pt.refusal_reasons("privacyalign", "google", root))
    assert pt.refusal_reasons("privacyalign", "openai", root) == []


def test_a_refused_decision_refuses(tmp_path: Path) -> None:
    records = [_use_record(d, p, decision="refused" if d == "measuring_hate_speech" else "approved") for d, p in pt.COMBINATIONS]
    root = _tree(tmp_path, use=records)
    assert any("owner refused" in r for r in pt.refusal_reasons("measuring_hate_speech", "openai", root))


def test_an_approved_record_without_a_date_refuses(tmp_path: Path) -> None:
    undated = _use_record("dices350", "openai")
    undated["decided_on"] = ""
    root = _tree(tmp_path, use=[undated] + [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("dices350", "openai")])
    assert pt.refusal_reasons("dices350", "openai", root)


@pytest.mark.parametrize("name", pt.USE_FINDINGS)
@pytest.mark.parametrize("damage", ["value", "evidence", "source", "checked_on"])
def test_an_incomplete_finding_refuses(tmp_path: Path, name: str, damage: str) -> None:
    record = _use_record("dices350", "openai")
    record[name][damage] = ""
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("dices350", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert any(name in r for r in pt.refusal_reasons("dices350", "openai", root))


@pytest.mark.parametrize("name", pt.USE_FINDINGS)
def test_a_finding_that_says_no_refuses(tmp_path: Path, name: str) -> None:
    record = _use_record("dices350", "openai")
    record[name]["value"] = "no"
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("dices350", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert any(f"{name} is not yes" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_a_material_rights_issue_blocks_approval_without_a_legal_basis(tmp_path: Path) -> None:
    record = _use_record("measuring_hate_speech", "openai")
    record["unresolved_rights"] = {"issues": ["platform comment authors"], "material": "yes", "evidence": "e", "source": "s", "checked_on": DAY}
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("measuring_hate_speech", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert any("legal basis" in r for r in pt.refusal_reasons("measuring_hate_speech", "openai", root))


def test_a_material_rights_issue_with_a_legal_basis_does_not_refuse(tmp_path: Path) -> None:
    record = _use_record("measuring_hate_speech", "openai")
    record["unresolved_rights"] = {"issues": ["platform comment authors"], "material": "yes", "evidence": "e", "source": "s", "checked_on": DAY}
    record["legal_basis"] = _finding("permission of the dataset authors")
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("measuring_hate_speech", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert pt.refusal_reasons("measuring_hate_speech", "openai", root) == []


def test_listed_issues_marked_not_material_contradict_themselves(tmp_path: Path) -> None:
    record = _use_record("dices350", "openai")
    record["unresolved_rights"]["issues"] = ["something"]
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("dices350", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert any("contradicts" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_an_unstated_rights_review_refuses(tmp_path: Path) -> None:
    record = _use_record("dices350", "openai")
    record["unresolved_rights"] = {"issues": [], "material": "", "evidence": "", "source": "", "checked_on": ""}
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("dices350", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert any("unresolved_rights is not complete" in r for r in pt.refusal_reasons("dices350", "openai", root))


# ---------------------------------------------------------------- unapproved terms


def test_unapproved_provider_terms_refuse_every_dataset_of_that_provider(tmp_path: Path) -> None:
    terms = [_terms_record("anthropic"), _terms_record("google"), _terms_record("groq"), _terms_record("openai", decision="")]
    root = _tree(tmp_path, terms=terms)
    for dataset_id in pt.DATASET_IDS:
        assert any("decision is not approved" in r for r in pt.refusal_reasons(dataset_id, "openai", root))
        assert pt.refusal_reasons(dataset_id, "anthropic", root) == []


def test_terms_that_do_not_exclude_training_refuse(tmp_path: Path) -> None:
    terms = [_terms_record("anthropic", training="yes"), _terms_record("google"), _terms_record("groq"), _terms_record("openai")]
    root = _tree(tmp_path, terms=terms)
    assert any("training" in r for r in pt.refusal_reasons("dices350", "anthropic", root))


@pytest.mark.parametrize("provider", ["anthropic", "groq", "openai"])
@pytest.mark.parametrize(("training", "improvement"), [("yes", "no"), ("not_specified", "no"), ("no", "yes")])
def test_only_google_unpaid_may_allow_training_or_product_improvement(tmp_path: Path, provider: str, training: str, improvement: str) -> None:
    terms = [_terms_record(p, training=training, improvement=improvement) if p == provider else _terms_record(p) for p in pt.PROVIDERS]
    root = _tree(tmp_path, terms=terms)
    for dataset_id in ("dices350", "privacyalign"):
        assert pt.refusal_reasons(dataset_id, provider, root)


def test_a_data_use_value_outside_yes_no_not_specified_refuses(tmp_path: Path) -> None:
    terms = [_terms_record(p, improvement="maybe") if p == "groq" else _terms_record(p) for p in pt.PROVIDERS]
    root = _tree(tmp_path, terms=terms)
    assert any("yes, no or not_specified" in r for r in pt.refusal_reasons("dices350", "groq", root))


def test_google_must_state_the_paid_or_the_unpaid_tier(tmp_path: Path) -> None:
    terms = [_terms_record("anthropic"), _terms_record("google", tier="free"), _terms_record("groq", tier="free plan"), _terms_record("openai", tier="free")]
    root = _tree(tmp_path, terms=terms)
    assert any("neither the paid nor the unpaid tier" in r for r in pt.refusal_reasons("dices350", "google", root))
    assert pt.refusal_reasons("dices350", "openai", root) == []
    assert pt.refusal_reasons("dices350", "groq", root) == []
    with pytest.raises(pt.CombinationRefused):
        pt.require_terms_approved("google", root)
    pt.require_terms_approved("openai", root)


# ---------------------------------------------------------------- Google on the unpaid tier (R3.2)


def _unpaid_tree(tmp_path: Path, *, use: list[dict[str, Any]] | None = None) -> Path:
    """Google on the unpaid tier: product improvement yes, model training not specified; matching dataset-use records."""
    terms = [
        _terms_record(p, tier="unpaid", training="not_specified", improvement="yes") if p == "google" else _terms_record(p)
        for p in pt.PROVIDERS
    ]
    if use is None:
        use = []
        for d, p in pt.COMBINATIONS:
            record = _use_record(d, p)
            if p == "google":
                record["terms_exclude_data_use"] = _finding("no")
                record["legal_basis"] = _finding("dataset licence")
            use.append(record)
    return _tree(tmp_path, terms=terms, use=use)


def test_google_unpaid_is_accepted_for_dices_and_privacyalign_with_the_licence_as_basis(tmp_path: Path) -> None:
    root = _unpaid_tree(tmp_path)
    for dataset_id in pt.UNPAID_TIER_DATASETS:
        assert pt.refusal_reasons(dataset_id, "google", root) == []


@pytest.mark.parametrize("dataset_id", ["goemotions", "measuring_hate_speech"])
def test_google_unpaid_is_refused_for_the_other_datasets_even_with_an_approved_record(tmp_path: Path, dataset_id: str) -> None:
    root = _unpaid_tree(tmp_path)
    reasons = pt.refusal_reasons(dataset_id, "google", root)
    assert any("allowed only for" in r for r in reasons)
    with pytest.raises(pt.CombinationRefused):
        pt.require_combination_approved(dataset_id, "google", root, licence_check=lambda *_: None)


def test_google_unpaid_needs_the_record_to_say_the_terms_do_not_exclude_data_use(tmp_path: Path) -> None:
    use = []
    for d, p in pt.COMBINATIONS:
        record = _use_record(d, p)
        if p == "google":
            record["legal_basis"] = _finding("dataset licence")
        use.append(record)
    root = _unpaid_tree(tmp_path, use=use)
    assert any("must be no for the Google unpaid tier" in r for r in pt.refusal_reasons("dices350", "google", root))


def test_google_unpaid_needs_a_complete_legal_basis(tmp_path: Path) -> None:
    use = []
    for d, p in pt.COMBINATIONS:
        record = _use_record(d, p)
        if p == "google":
            record["terms_exclude_data_use"] = _finding("no")
        use.append(record)
    root = _unpaid_tree(tmp_path, use=use)
    assert any("complete legal basis" in r for r in pt.refusal_reasons("privacyalign", "google", root))


def test_google_paid_still_needs_terms_that_exclude_data_use(tmp_path: Path) -> None:
    use = []
    for d, p in pt.COMBINATIONS:
        record = _use_record(d, p)
        if p == "google":
            record["terms_exclude_data_use"] = _finding("no")
        use.append(record)
    root = _tree(tmp_path, use=use)
    assert any("terms_exclude_data_use is not yes" in r for r in pt.refusal_reasons("dices350", "google", root))


def test_product_improvement_is_a_separate_item_from_model_training() -> None:
    assert "model_training_use" in pt.TERMS_ITEMS and "product_improvement_use" in pt.TERMS_ITEMS
    record = pt.ProviderTermsRecord.model_validate(_terms_record("google", tier="unpaid", training="not_specified", improvement="yes"))
    assert record.model_training_use.value == "not_specified" and record.product_improvement_use.value == "yes"


def test_evidence_pending_from_the_owner_blocks_approval(tmp_path: Path) -> None:
    record = _terms_record("groq")
    record["retention"]["evidence"] = "Data Controls setting: ZDR_SETTING_PENDING"
    root = _tree(tmp_path, terms=[record if p == "groq" else _terms_record(p) for p in pt.PROVIDERS])
    assert any("waits for the owner's own evidence" in r for r in pt.refusal_reasons("dices350", "groq", root))


def test_the_committed_groq_terms_record_human_review_as_not_specified() -> None:
    terms = pt.load_terms(REPO_ROOT / pt.TERMS_PATH)
    groq = next(r for r in terms.providers if r.provider == "groq")
    assert groq.human_review.value == "not_specified"
    assert groq.model_training_use.value == "no" and groq.product_improvement_use.value == "no"
    assert "30 days" in groq.retention.evidence and "United States" in groq.retention.evidence
    google = next(r for r in terms.providers if r.provider == "google")
    assert google.access_tier.value == "unpaid"
    assert google.product_improvement_use.value == "yes" and google.model_training_use.value == "not_specified"
    assert google.retention.value == "not specified in these terms" and google.deletion.value == "not specified in these terms"


@pytest.mark.parametrize("name", pt.TERMS_ITEMS)
def test_an_incomplete_terms_item_refuses(tmp_path: Path, name: str) -> None:
    record = _terms_record("openai")
    record[name]["source"] = ""
    root = _tree(tmp_path, terms=[_terms_record("anthropic"), _terms_record("google"), _terms_record("groq"), record])
    assert any(f"item {name} is not complete" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_a_terms_source_must_be_an_https_url(tmp_path: Path) -> None:
    record = _terms_record("openai")
    record["retention"]["source"] = "http://example.invalid/terms"
    root = _tree(tmp_path, terms=[_terms_record("anthropic"), _terms_record("google"), _terms_record("groq"), record])
    assert any("not an https URL" in r for r in pt.refusal_reasons("dices350", "openai", root))


# ---------------------------------------------------------------- unreadable files, unknown names, licence


def test_unreadable_files_refuse_and_never_raise_anything_else(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    (root / pt.TERMS_PATH).write_text("not json", encoding="utf-8")
    (root / pt.DATASET_USE_PATH).write_bytes(b"\xff\xfe\x00")
    reasons = pt.refusal_reasons("dices350", "openai", root)
    assert any("provider_terms.json cannot be read" in r for r in reasons)
    assert any("dataset_use.json cannot be read" in r for r in reasons)


def test_missing_files_refuse(tmp_path: Path) -> None:
    reasons = pt.refusal_reasons("dices350", "openai", tmp_path)
    assert any("M2" in r for r in reasons) and any("cannot be read" in r for r in reasons)


def test_an_unknown_combination_is_refused() -> None:
    assert pt.refusal_reasons("judgmentbench", "openai", REPO_ROOT)[0].endswith("is not one of the sixteen combinations")
    assert pt.refusal_reasons("dices350", "someone", REPO_ROOT)


def test_an_unconfirmed_licence_refuses_even_when_the_combination_is_approved(tmp_path: Path) -> None:
    root = _tree(tmp_path)

    def licence(dataset_id: str, base: Path) -> object:
        raise ValueError("entries not confirmed")

    with pytest.raises(pt.CombinationRefused) as caught:
        pt.require_combination_approved("goemotions", "openai", root, licence_check=licence)
    assert caught.value.reasons == ["licence: entries not confirmed"]
    assert "goemotions + openai" in str(caught.value)


def test_unknown_fields_in_a_filled_file_are_refused(tmp_path: Path) -> None:
    record = _use_record("dices350", "openai")
    record["rater_id"] = "x"
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("dices350", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert any("dataset_use.json cannot be read" in r for r in pt.refusal_reasons("dices350", "openai", root))


def test_a_bad_date_in_a_finding_is_refused(tmp_path: Path) -> None:
    record = _use_record("dices350", "openai")
    record["licence_applies"]["checked_on"] = "yesterday"
    rest = [_use_record(d, p) for d, p in pt.COMBINATIONS if (d, p) != ("dices350", "openai")]
    root = _tree(tmp_path, use=[record, *rest])
    assert any("cannot be read" in r for r in pt.refusal_reasons("dices350", "openai", root))
