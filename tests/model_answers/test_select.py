"""Case selection (P5, P7): deterministic, a subset, not the first rows, blind to human values."""
from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from annotation_autopsy.ingest.study.sampling import order_key
from annotation_autopsy.model_answers.select import (
    METHOD,
    SelectionError,
    build_manifest,
    manifest_bytes,
    read_task_sample,
    select_cases,
    selection_label,
)

ids = st.lists(st.text(alphabet="abcdef0123456789", min_size=1, max_size=6), unique=True, max_size=60)
seeds = st.integers(min_value=0, max_value=2**31)


def pick(keys: list[str], seed: int = 7, maximum: int = 100, **kw):
    return select_cases(keys, dataset_id="goemotions", task_type="emotion_labels", seed=seed, maximum=maximum, **kw)


@given(keys=ids, seed=seeds, maximum=st.integers(min_value=1, max_value=30), shuffle=st.randoms())
def test_property_deterministic_ordered_independent_subset_and_bounded(keys: list[str], seed: int, maximum: int, shuffle) -> None:
    first = pick(keys, seed, maximum)
    shuffled = list(keys)
    shuffle.shuffle(shuffled)
    assert pick(shuffled, seed, maximum) == first
    assert pick(keys, seed, maximum) == first
    assert set(first.case_keys) <= set(keys)
    assert len(first.case_keys) == min(maximum, len(keys))
    assert first.shortfall == maximum - len(first.case_keys)


def test_order_follows_the_sha256_key_with_ties_by_text() -> None:
    keys = [str(n) for n in range(200)]
    label = "model-answers|goemotions|emotion_labels"
    expected = sorted(keys, key=lambda k: (order_key(5, label, k), k))[:100]
    result = pick(keys, 5)
    assert result.label == label == selection_label("goemotions", "emotion_labels")
    assert list(result.case_keys) == expected


def test_the_selection_is_not_the_first_hundred_rows() -> None:
    keys = [f"{n:04d}" for n in range(300)]
    chosen = pick(keys).case_keys
    assert len(chosen) == 100
    assert set(chosen) != set(keys[:100]) and list(chosen) != keys[:100]


def test_different_seeds_give_different_selections() -> None:
    keys = [str(n) for n in range(300)]
    assert pick(keys, 1).case_keys != pick(keys, 2).case_keys


def test_shortfall_of_ninety_candidates_records_ten_and_a_reason() -> None:
    result = select_cases([str(n) for n in range(90)], dataset_id="privacyalign", task_type="pair_judgement", seed=3)
    assert len(result.case_keys) == 90 and result.shortfall == 10
    assert result.shortfall_reason and "90" in result.shortfall_reason


def test_no_shortfall_has_no_reason() -> None:
    result = pick([str(n) for n in range(150)])
    assert result.shortfall == 0 and result.shortfall_reason is None


def test_excluded_cases_are_removed_and_recorded() -> None:
    keys = [str(n) for n in range(120)]
    base = pick(keys).case_keys
    out = pick(keys, excluded=[base[0], "not-a-candidate"])
    assert base[0] not in out.case_keys and out.excluded == (base[0],)
    assert len(out.case_keys) == 100


@pytest.mark.parametrize("bad", [["a", "a"], ["a", ""]])
def test_duplicate_or_empty_keys_are_refused(bad: list[str]) -> None:
    with pytest.raises(SelectionError):
        pick(bad)


def test_the_selector_has_no_parameter_for_a_human_value() -> None:
    names = set(inspect.signature(select_cases).parameters)
    assert names == {"case_keys", "dataset_id", "task_type", "seed", "maximum", "excluded"}
    assert not any(word in n for n in names for word in ("label", "rating", "count", "gold", "reason", "stratum"))


def write_sample(path: Path, human: bool, count: int = 6) -> None:
    tasks = [{"task_id": str(n), "stratum": "s", "has_human_reason": human, "rating_count": 1 if human else 9,
              "label_value": "x" if human else "y"} for n in range(count)]
    path.write_text(json.dumps({"tasks": tasks}), encoding="utf-8")


def test_selection_is_unchanged_when_human_columns_change(tmp_path: Path) -> None:
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    write_sample(a, True, 150)
    write_sample(b, False, 150)
    one, two = read_task_sample(a), read_task_sample(b)
    assert one.task_ids == two.task_ids and one.strata == two.strata
    assert pick(list(one.task_ids)) == pick(list(two.task_ids))


def test_a_case_with_a_single_rating_stays_selectable(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    write_sample(path, True, 3)
    sample = read_task_sample(path)
    assert set(pick(list(sample.task_ids)).case_keys) == set(sample.task_ids)


def test_the_manifest_holds_ids_and_counts_only() -> None:
    result = select_cases([str(n) for n in range(90)], dataset_id="privacyalign", task_type="pair_judgement", seed=3, excluded=["4"])
    manifest = build_manifest(result, source_kind="task_sample", source_sha256="a" * 64, strata_used=["pair_family", "pair_family"])
    assert manifest["selection_method"] == METHOD and manifest["seed"] == 3
    assert manifest["selected_count"] == 89 == len(manifest["case_keys"])
    assert manifest["shortfall"]["count"] == 11 and manifest["shortfall"]["reason"]
    assert manifest["exclusions"]["count"] == 1 and manifest["exclusions"]["case_keys"] == ["4"]
    assert manifest["strata_used"] == ["pair_family"]
    assert "provisional" not in manifest and "presented_order" not in manifest
    assert json.loads(manifest_bytes(manifest)) == manifest


def test_the_three_providers_share_one_manifest() -> None:
    keys = [str(n) for n in range(120)]
    lists = [pick(keys).case_keys for _provider in ("openai", "google", "anthropic")]
    assert lists[0] == lists[1] == lists[2]


@settings(max_examples=25)
@given(keys=ids)
def test_property_manifest_keys_equal_the_selection(keys: list[str]) -> None:
    result = pick(keys)
    manifest = build_manifest(result, source_kind="id_list", source_sha256="b" * 64)
    assert manifest["case_keys"] == list(result.case_keys)
