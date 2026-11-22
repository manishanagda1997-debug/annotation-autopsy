"""Model_Input builder (R23.19, R25.20, R25.21, R25.24, R25.25). The builder makes no model call."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.study import model_input
from annotation_autopsy.ingest.study.model_input import (
    MOBILEJUDGEBENCH_FIELDS,
    PRIVACYALIGN_FIELDS,
    ModelInputError,
    build_model_input,
    model_input_fields,
)
from tests.support.study_mapping import make_column, make_mapping

FORBIDDEN_FIELDS = (
    "preference",
    "leak_label",
    "omission_label",
    "reason",
    "gold",
    "has_human_reason",
    "model_a",
    "model_b",
    "author_split",
    "annotator_id",
    "image_path",
)
_TEXT = st.text(alphabet="abcdefgh ", min_size=1, max_size=8)


def _row(index: int) -> dict[str, str | None]:
    row: dict[str, str | None] = {
        "task_info": f"info-{index}",
        "response_a": f"first-{index}",
        "response_b": f"second-{index}",
    }
    for name in FORBIDDEN_FIELDS:
        row[name] = f"SECRET-{name}-{index}"
    return row


def test_only_task_info_and_responses_in_source_order() -> None:
    rows = [_row(i) for i in range(3)]
    built = build_model_input("privacyalign", rows)
    assert [dict(item) for item in built] == [
        {"task_info": f"info-{i}", "response_a": f"first-{i}", "response_b": f"second-{i}"} for i in range(3)
    ]
    assert all(tuple(item) == PRIVACYALIGN_FIELDS for item in built)


def test_forbidden_fields_and_values_never_appear() -> None:
    built = build_model_input("privacyalign", [_row(0)])
    text = repr(built)
    assert "SECRET" not in text
    assert not set(FORBIDDEN_FIELDS) & set(built[0])


def test_a_b_order_is_never_swapped() -> None:
    row = {"task_info": "t", "response_a": "zzz", "response_b": "aaa"}
    item = build_model_input("privacyalign", [row])[0]
    assert (item["response_a"], item["response_b"]) == ("zzz", "aaa")


def test_mobilejudgebench_takes_four_text_fields_only() -> None:
    row: dict[str, str | None] = {name: f"v-{name}" for name in MOBILEJUDGEBENCH_FIELDS}
    row.update({"screenshot_path": "SECRET.png", "label": "SECRET"})
    item = build_model_input("mobilejudgebench", [row])[0]
    assert tuple(item) == MOBILEJUDGEBENCH_FIELDS
    assert "SECRET" not in repr(item)


@pytest.mark.parametrize("bad", [None, "", b"bytes"])
def test_missing_or_non_text_field_is_refused(bad: object) -> None:
    row = _row(0)
    row["response_b"] = bad  # type: ignore[assignment]
    with pytest.raises(ModelInputError, match="response_b"):
        build_model_input("privacyalign", [row])


def test_unknown_dataset_is_refused() -> None:
    with pytest.raises(ModelInputError):
        build_model_input("other", [_row(0)])


def test_empty_rows_give_empty_input() -> None:
    assert build_model_input("privacyalign", []) == ()


def test_derived_columns_are_excluded_from_the_field_list() -> None:
    mapping = make_mapping(
        [
            make_column("Prompt", target="model_input.task_info"),
            make_column("A", target="model_input.response_a"),
            make_column("Votes", field_class="linked", target="linked.votes"),
            make_column("Score", field_class="linked", target="model_input.score", derived=True),
            make_column("ModelA", field_class="linked", target="linked.meta"),
        ]
    )
    assert model_input_fields(mapping) == ("task_info", "response_a")


def test_module_has_no_image_or_model_client_imports() -> None:
    source = open(model_input.__file__, encoding="utf-8").read()
    for word in ("PIL", "openai", "anthropic", "requests", "urllib", "base64"):
        assert word not in source


@given(
    st.lists(st.tuples(_TEXT, _TEXT, _TEXT, _TEXT), max_size=6),
    st.dictionaries(st.sampled_from(FORBIDDEN_FIELDS), st.just("SECRET-VALUE"), max_size=4),
)
def test_property_order_kept_and_extras_dropped(
    triples: list[tuple[str, str, str, str]], extras: dict[str, str]
) -> None:
    """**Validates: Requirements 25.20, 25.21, 25.24**"""
    rows: list[dict[str, str | None]] = [
        {"task_info": a, "response_a": b, "response_b": c, **extras} for a, b, c, _ in triples
    ]
    built = build_model_input("privacyalign", rows)
    assert [(i["task_info"], i["response_a"], i["response_b"]) for i in built] == [t[:3] for t in triples]
    assert "SECRET-VALUE" not in repr(built)
