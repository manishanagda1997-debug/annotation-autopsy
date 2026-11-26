"""Presented-order assignment for PrivacyAlign (P8): balance per stratum, deterministic, blind to human values."""
from __future__ import annotations

import inspect
from collections import Counter

from hypothesis import given, strategies as st

from annotation_autopsy.ingest.study.sampling import order_key
from annotation_autopsy.model_answers.select import (
    ORIGINAL,
    PRESENTED_ORDER_LABEL,
    SWAPPED,
    assign_presented_order,
    build_manifest,
    select_cases,
)

strata_maps = st.dictionaries(
    st.text(alphabet="abcdef0123456789", min_size=1, max_size=5),
    st.sampled_from(["s1", "s2", "s3"]),
    max_size=40,
)


def counts(result: dict[str, str], strata: dict[str, str]) -> dict[str, Counter]:
    out: dict[str, Counter] = {}
    for key, order in result.items():
        out.setdefault(strata[key], Counter())[order] += 1
    return out


@given(strata=strata_maps, seed=st.integers(min_value=0, max_value=2**31))
def test_property_floor_half_swapped_in_every_stratum(strata: dict[str, str], seed: int) -> None:
    result = assign_presented_order(strata, seed=seed)
    assert set(result) == set(strata) and set(result.values()) <= {SWAPPED, ORIGINAL}
    for stratum, tally in counts(result, strata).items():
        n = sum(tally.values())
        assert tally[SWAPPED] == n // 2 and tally[ORIGINAL] == n - n // 2


def test_odd_and_even_strata_of_the_development_sample() -> None:
    strata = {str(n): "even" for n in range(30)} | {f"o{n}": "odd" for n in range(31)}
    tally = counts(assign_presented_order(strata, seed=11), strata)
    assert (tally["even"][SWAPPED], tally["even"][ORIGINAL]) == (15, 15)
    assert (tally["odd"][SWAPPED], tally["odd"][ORIGINAL]) == (15, 16)


def test_swapped_cases_are_the_first_in_sha256_order_of_the_label() -> None:
    keys = [str(n) for n in range(30)]
    result = assign_presented_order({k: "s" for k in keys}, seed=4)
    ordered = sorted(keys, key=lambda k: (order_key(4, PRESENTED_ORDER_LABEL, k), k))
    assert PRESENTED_ORDER_LABEL == "model-answers|privacyalign|presented-order"
    assert [k for k in ordered if result[k] == SWAPPED] == ordered[:15]


@given(strata=strata_maps, shuffle=st.randoms())
def test_property_deterministic_and_independent_of_input_order(strata: dict[str, str], shuffle) -> None:
    items = list(strata.items())
    shuffle.shuffle(items)
    assert assign_presented_order(dict(items), seed=9) == assign_presented_order(strata, seed=9)


def test_the_only_inputs_are_the_strata_and_the_seed() -> None:
    assert set(inspect.signature(assign_presented_order).parameters) == {"strata", "seed"}


def test_the_manifest_records_one_order_per_case_and_is_the_same_for_every_provider() -> None:
    strata = {str(n): f"s{n % 3}" for n in range(90)}
    selection = select_cases(strata, dataset_id="privacyalign", task_type="pair_judgement", seed=1)
    order = assign_presented_order(strata, seed=1)
    manifests = [
        build_manifest(selection, source_kind="task_sample", source_sha256="c" * 64, strata_used=["pair_family"], presented_order=order)
        for _provider in range(3)
    ]
    assert manifests[0] == manifests[1] == manifests[2]
    assert set(manifests[0]["presented_order"]) == set(manifests[0]["case_keys"])
    assert Counter(manifests[0]["presented_order"].values()) == {SWAPPED: 45, ORIGINAL: 45}
