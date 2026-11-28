"""The Measuring Hate Speech mapping record, checked without the raw file (Requirement 4, criterion 6)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.ingest.study.docs import DocumentError
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.mhs_mapping import (
    ITEM_NAMES,
    MAPPING_RECORD_PATH,
    MappingRecord,
    item_guide,
    load_mapping_record,
)
from annotation_autopsy.model_answers.schemas import HATESPEECH_MAX, MHS_ORDINAL_FIELDS, ORDINAL_MAX

RECORD_FILE = REPO_ROOT / MAPPING_RECORD_PATH
PERSON_NAMES = ("sachdeva", "kennedy", "aroyo", "nagda", "manisha", "barreto", "bacon", "sahn", "atari", "davani", "vacano")
DRAFT_WORDS = re.compile(r"\b(draft|drafts|earlier|previously|formerly|revised|superseded|no longer|used to)\b", re.I)


def _document() -> dict[str, Any]:
    return json.loads(RECORD_FILE.read_text(encoding="utf-8"))


def _write(root: Path, document: dict[str, Any]) -> Path:
    target = root / MAPPING_RECORD_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document), encoding="utf-8")
    return root


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def test_the_record_lists_the_ten_items_in_schema_order() -> None:
    record = load_mapping_record()
    assert tuple(i.name for i in record.author_evidence.items) == ITEM_NAMES == (*MHS_ORDINAL_FIELDS, "hatespeech")


def test_the_nine_ordinal_items_have_five_options_coded_0_to_4() -> None:
    for item in load_mapping_record().author_evidence.items[:-1]:
        assert [c.code for c in item.codes] == list(range(ORDINAL_MAX + 1))
        assert len(item.options_in_instrument_order) == 5


def test_hatespeech_codes_no_unclear_yes() -> None:
    item = load_mapping_record().author_evidence.items[-1]
    assert [(c.code, c.label) for c in item.codes] == [(0, "no"), (1, "unclear"), (2, "yes")]
    assert item.options_in_instrument_order == ["yes", "no", "unclear"]
    assert HATESPEECH_MAX == 2


def test_the_direction_runs_from_least_to_most_hateful() -> None:
    by_name = {i.name: [c.label for c in i.codes] for i in load_mapping_record().author_evidence.items}
    assert by_name["respect"][-1] == "strongly disrespectful" and by_name["respect"][0] == "strongly respectful"
    assert by_name["sentiment"][-1] == "strongly negative"
    assert by_name["status"][-1] == "strongly inferior"
    assert by_name["attack_defend"][-1] == "strongly attacking"
    for name in ("insult", "humiliate", "dehumanize", "violence", "genocide"):
        assert by_name[name][0] == "strongly disagree" and by_name[name][-1] == "strongly agree"


def test_every_code_is_marked_as_a_project_mapping() -> None:
    record = load_mapping_record()
    assert {i.code_basis for i in record.author_evidence.items} == {"project_mapping"}
    assert "project mapping" in record.project_mapping.integer_codes
    assert "project mapping" in record.project_mapping.unclear_position
    assert "no table of integer codes" in record.author_evidence.integer_coding_statement
    assert "does not state where unclear sits" in record.author_evidence.integer_coding_statement


def test_author_evidence_gives_the_page_and_section_of_each_statement() -> None:
    evidence = load_mapping_record().author_evidence
    assert "Appendix A, Table 1, page 93" in evidence.wording_location
    assert [(s.section, s.page) for s in evidence.direction_statements] == [("Section 3.4", 86), ("Section 3.5", 86)]
    assert evidence.year == 2022 and "NLPerspectives" in evidence.venue


def test_the_secondary_evidence_list_is_empty() -> None:
    assert load_mapping_record().secondary_evidence == []


def test_the_three_kinds_of_evidence_are_separate_sections() -> None:
    document = _document()
    assert {"author_evidence", "dataset_evidence", "secondary_evidence", "project_mapping"} <= set(document)
    assert "mean_hate_speech_score" not in json.dumps(document["author_evidence"])
    assert "mean_hate_speech_score" in json.dumps(document["dataset_evidence"])
    assert "page" not in json.dumps(document["dataset_evidence"])


def test_the_status_reversal_between_levels_0_and_1_is_recorded() -> None:
    reversals = _document()["dataset_evidence"]["observed_reversals"]
    assert any(r["item"] == "status" and r["from_level"] == 0 and r["to_level"] == 1 for r in reversals)
    assert all(r["note"] for r in reversals)


def test_the_item_guide_uses_author_wording_and_project_codes_only() -> None:
    guide = item_guide(load_mapping_record())
    assert len(guide.splitlines()) == 10
    assert "hate_speech_score" not in guide and "rows" not in guide
    assert "- hatespeech:" in guide and "0 = no; 1 = unclear; 2 = yes" in guide


def test_the_record_text_has_no_person_names_and_no_draft_words() -> None:
    texts = _strings(_document())
    joined = " ".join(texts).lower()
    assert [n for n in PERSON_NAMES if n in joined] == []
    assert DRAFT_WORDS.search(" ".join(texts)) is None


def test_no_source_module_reads_the_dataset_score() -> None:
    holders = sorted(
        p.name for p in (REPO_ROOT / "src" / "annotation_autopsy" / "model_answers").rglob("*.py") if "hate_speech_score" in p.read_text(encoding="utf-8")
    )
    assert holders == ["allowlist.py"]  # the Forbidden_Field name list of the allowlist check


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["author_evidence"]["items"].pop(),
        lambda d: d["author_evidence"]["items"].reverse(),
        lambda d: d["author_evidence"]["items"][0]["codes"].pop(),
        lambda d: d["author_evidence"]["items"][0]["codes"][0].update(label="not an option"),
        lambda d: d["author_evidence"]["items"][-1]["codes"].append({"code": 3, "label": "extra"}),
        lambda d: d["author_evidence"]["items"][0].update(code_basis="author"),
        lambda d: d["secondary_evidence"].append({"title": "t", "url": "u", "kind": "author"}),
        lambda d: d.update(unexpected=1),
    ],
)
def test_an_invalid_record_is_refused(tmp_path: Path, change: Any) -> None:
    document = _document()
    change(document)
    with pytest.raises(DocumentError):
        load_mapping_record(_write(tmp_path, document))


def test_a_valid_copy_loads(tmp_path: Path) -> None:
    assert isinstance(load_mapping_record(_write(tmp_path, _document())), MappingRecord)


def test_the_no_target_values_are_recorded_as_project_defined_and_not_as_author_or_human_values() -> None:
    text = load_mapping_record().project_mapping.no_target_defaults
    for part in ("project-defined defaults", "skipped", "neither an author instruction nor a human annotation", "stays missing", "respect 2", "status 2", "attack_defend 2"):
        assert part in text
