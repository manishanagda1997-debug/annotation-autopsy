"""Properties 1 and 2: the Family_File schema and the family key (dev-benchmark-tools task 11.2; Req 1)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.plan.families import FamilyVocabulary, FamilyFile, family_file_bytes, family_key, load_family_file, validate_families
from annotation_autopsy.benchmark.plan.planned_pool import POOL_PATH, load_pool
from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import MsgId
from tests.support.benchmark_families import dev_file, fam, heldout_file

ROOT = Path(__file__).resolve().parents[1]
POOL = load_pool(ROOT / POOL_PATH)
RULES = rule_ids(ROOT / GUIDELINE_PATH)
VOCAB = FamilyVocabulary.from_root(ROOT)


@pytest.mark.parametrize("make", [dev_file, heldout_file])
def test_write_then_load_gives_an_equal_object(tmp_path: Path, make) -> None:
    ff = make()
    path = tmp_path / "families.json"
    path.write_bytes(family_file_bytes(ff))
    assert load_family_file(path) == ff
    assert family_file_bytes(load_family_file(path)) == path.read_bytes()


def _raw() -> dict:
    return json.loads(family_file_bytes(dev_file()))


MUTATIONS = {
    "unknown field": (lambda d: d["families"][0].__setitem__("colour", "x"), "families.0.colour"),
    "missing field": (lambda d: d["families"][1].pop("qc_direction"), "families.1.qc_direction"),
    "bad outcome": (lambda d: d["families"][2].__setitem__("outcome", "maybe"), "families.2.outcome"),
    "bad pattern": (lambda d: d["families"][2].__setitem__("reasoning_pattern", "P10"), "families.2.reasoning_pattern"),
    "bad direction": (lambda d: d["families"][2].__setitem__("qc_direction", "both"), "families.2.qc_direction"),
    "bad reading": (lambda d: d["families"][5].__setitem__("reading", "obvious"), "families.5.reading"),
    "zero planned": (lambda d: d["families"][0].__setitem__("planned_cases", 0), "families.0.planned_cases"),
    "no topic": (lambda d: d["families"][0].__setitem__("topic_classes", []), "families.0.topic_classes"),
    "bad condition": (lambda d: d["families"][3].__setitem__("deciding_condition", "P9_other"), "families.3.deciding_condition"),
    "overall field": (lambda d: d["families"][0].__setitem__("disputed_field", "q2_overall"), "families.0"),
    "both deciding fields": (lambda d: d["families"][3].__setitem__("deciding_rules", ["2.2"]), "families.3"),
    "bad id": (lambda d: d["families"][0].__setitem__("family_id", "has space"), "families.0.family_id"),
    "unknown top field": (lambda d: d.__setitem__("notes", "x"), "notes"),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_one_bad_field_fails_the_load_and_names_the_field(tmp_path: Path, name: str) -> None:
    mutate, location = MUTATIONS[name]
    document = _raw()
    mutate(document)
    path = tmp_path / "families.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(BenchmarkError) as error:
        load_family_file(path)
    assert error.value.msg is MsgId.FILE_FIELD_INVALID and error.value.fields["location"] == location
    assert error.value.fields["file"] == "families.json"


def test_a_file_that_is_not_json_is_named(tmp_path: Path) -> None:
    path = tmp_path / "families.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(BenchmarkError) as error:
        load_family_file(path)
    assert error.value.msg is MsgId.CONFIG_INVALID


@given(new_id=st.from_regex(r"[a-z][a-z0-9_]{0,20}", fullmatch=True), topics=st.lists(st.text(min_size=1, max_size=8), min_size=1, max_size=3),
       templates=st.lists(st.text(min_size=1, max_size=8), min_size=1, max_size=3))
def test_the_key_ignores_id_topics_and_templates(new_id: str, topics: list[str], templates: list[str]) -> None:
    base = dev_file().families[0]
    changed = base.model_copy(update={"family_id": new_id, "topic_classes": tuple(topics), "reason_templates": tuple(templates)})
    assert family_key(changed) == family_key(base)


def test_the_key_sorts_the_rules_and_changes_with_pattern_or_direction() -> None:
    a = fam("a", "dev", "conflicting_or_ambiguous", ("3.6", "3.4"))
    b = fam("b", "dev", "conflicting_or_ambiguous", ("3.4", "3.6"))
    assert family_key(a) == family_key(b)
    assert family_key(a) != family_key(a.model_copy(update={"reasoning_pattern": "P2"}))
    assert family_key(a) != family_key(a.model_copy(update={"qc_direction": "false_flag"}))


@given(topic=st.text(min_size=1, max_size=10))
def test_two_entries_with_one_key_and_other_topics_are_one_flagged_family(topic: str) -> None:
    ff = dev_file()
    first = ff.families[0]
    twin = first.model_copy(update={"family_id": "dev_twin", "topic_classes": (topic + "_other",), "planned_cases": 1})
    trimmed = first.model_copy(update={"planned_cases": first.planned_cases - 1})
    changed = ff.model_copy(update={"families": (trimmed, twin, *ff.families[1:])})
    duplicates = [v for v in validate_families(changed, POOL, RULES, vocabulary=VOCAB) if str(v.check) == "duplicate_family"]
    assert [v.family_id for v in duplicates] == ["dev_twin"]
