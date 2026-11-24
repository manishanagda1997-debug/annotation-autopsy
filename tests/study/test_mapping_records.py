"""The ``### Records`` sub-section of the Field_Mapping: headerless layout, column positions and required links.

All text is invented. A mapping without the sub-section must parse to exactly the same groups as before; every
wrong row is refused with a message that names the group, never ignored.
"""
from __future__ import annotations

import pytest

from annotation_autopsy.ingest.study.field_mapping import (
    AllowedCase,
    GroupMapping,
    LinkedTableSpec,
    RecordRules,
    StudyMappingError,
    parse_study_mapping,
    records_problems,
)
from tests.support.study_mapping import make_column, make_judgement_list, make_mapping, render_mapping

SOURCE = "invented card: two columns without header"
LOCATION = "invented card, section 2"
TASK, WORKER, TEXT = "item", "rater", "answer"


def columns(worker: bool = True) -> list:  # type: ignore[type-arg]
    found = [make_column(TASK, target="shared.task_id"), make_column(TEXT, field_class="linked", target="linked.extra")]
    if worker:
        found.insert(1, make_column(WORKER, target="shared.worker_id"))
    return found


def base_text(worker: bool = True) -> str:
    return render_mapping(make_mapping(columns(worker), tables=[LinkedTableSpec("extra", "task")]))


def records_block(rows: list[tuple[str, str, str, str]], heading: str = "### Records") -> str:
    lines = [heading, "", "| key | value | author_source | location |", "| --- | --- | --- | --- |"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n\n"


def with_records(rows: list[tuple[str, str, str, str]], *, worker: bool = True, blocks: int = 1) -> str:
    text = base_text(worker)
    head, tables = text.split("## Tables", 1)
    return head + records_block(rows) * blocks + "## Tables" + tables


HEADERLESS: list[tuple[str, str, str, str]] = [
    ("header_row", "absent", SOURCE, LOCATION),
    ("position.1", TASK, "", ""),
    ("position.2", WORKER, "", ""),
    ("position.3", TEXT, "", ""),
]
LINKS = ("required_links", "task_id worker_id", "invented Requirement 8.4 note", LOCATION)


def problems_of(text: str) -> list[str]:
    with pytest.raises(StudyMappingError) as caught:
        parse_study_mapping(text)
    return list(caught.value.problems)


# ---------------------------------------------------------------- accepted


def test_a_mapping_without_the_sub_section_is_read_exactly_as_before() -> None:
    mapping = parse_study_mapping(base_text())
    expected = GroupMapping("main", tuple(columns()))
    assert mapping.groups["main"] == expected and mapping.groups["main"].records is None


def test_a_headerless_layout_with_required_links_is_read() -> None:
    rules = parse_study_mapping(with_records([*HEADERLESS, LINKS])).groups["main"].records
    assert rules == RecordRules(
        positions=(TASK, WORKER, TEXT),
        required_links=("task_id", "worker_id"),
        header_source=AllowedCase(SOURCE, LOCATION),
        links_source=AllowedCase("invented Requirement 8.4 note", LOCATION),
    )
    assert rules.header_absent


def test_required_links_alone_keep_the_header_row_default_and_any_token_order() -> None:
    rules = parse_study_mapping(with_records([("required_links", "worker_id task_id", SOURCE, LOCATION)])).groups["main"].records
    assert rules is not None and rules.positions == () and not rules.header_absent
    assert rules.required_links == ("task_id", "worker_id") and rules.header_source is None


def test_a_task_link_only_needs_no_worker_column() -> None:
    rules = parse_study_mapping(with_records([("required_links", "task_id", SOURCE, LOCATION)], worker=False)).groups["main"].records
    assert rules is not None and rules.required_links == ("task_id",)


def test_the_order_of_the_rows_does_not_matter() -> None:
    first = parse_study_mapping(with_records([*HEADERLESS, LINKS])).groups["main"].records
    second = parse_study_mapping(with_records([LINKS, *reversed(HEADERLESS)])).groups["main"].records
    assert first == second


# ---------------------------------------------------------------- refused


REFUSALS: list[tuple[str, list[tuple[str, str, str, str]], str]] = [
    ("no row", [], "Records has no row"),
    ("unknown key", [("detect_header", "true", SOURCE, LOCATION)], "unknown key 'detect_header'"),
    ("position zero", [HEADERLESS[0], ("position.0", TASK, "", "")], "unknown key 'position.0'"),
    ("leading zero", [HEADERLESS[0], ("position.01", TASK, "", "")], "unknown key 'position.01'"),
    ("repeated key", [*HEADERLESS, LINKS, LINKS], "key 'required_links' appears twice"),
    ("header present", [("header_row", "present", SOURCE, LOCATION), *HEADERLESS[1:]], "header_row must be exactly 'absent'"),
    ("header without source", [("header_row", "absent", "", ""), *HEADERLESS[1:]], "key 'header_row' needs both an author_source and a location"),
    ("header without positions", [HEADERLESS[0]], "header_row absent needs one position row per column"),
    ("positions without header", HEADERLESS[1:], "positions need header_row absent"),
    ("gap", [HEADERLESS[0], HEADERLESS[1], ("position.3", WORKER, "", ""), ("position.4", TEXT, "", "")], "without a gap"),
    ("unknown column", [*HEADERLESS[:3], ("position.3", "nothing", "", "")], "'nothing', which is not a column of the group"),
    ("column without position", HEADERLESS[:3], f"column {TEXT!r} has no Records position"),
    ("column twice", [*HEADERLESS[:3], ("position.3", TASK, "", "")], "more than one position"),
    ("position with source", [*HEADERLESS[:3], ("position.3", TEXT, SOURCE, LOCATION)], "'position.3' takes a value only"),
    ("empty position", [*HEADERLESS[:3], ("position.3", "", "", "")], "'position.3' needs a source column"),
    ("unknown link", [("required_links", "task_id reason", SOURCE, LOCATION)], "must be a space-separated set"),
    ("repeated link", [("required_links", "task_id task_id", SOURCE, LOCATION)], "must be a space-separated set"),
    ("empty link", [("required_links", "", SOURCE, LOCATION)], "must be a space-separated set"),
    ("link without source", [("required_links", "task_id", "", LOCATION)], "key 'required_links' needs both an author_source and a location"),
]


@pytest.mark.parametrize(("label", "rows", "expected"), REFUSALS, ids=[r[0] for r in REFUSALS])
def test_a_wrong_records_row_is_refused_naming_the_group(label: str, rows: list[tuple[str, str, str, str]], expected: str) -> None:
    problems = problems_of(with_records(rows))
    assert any(expected in p for p in problems), (label, problems)
    assert all(p.startswith(("Group main", "main Records")) for p in problems), problems


def test_a_worker_link_without_a_worker_column_is_refused() -> None:
    problems = problems_of(with_records([("required_links", "task_id worker_id", SOURCE, LOCATION)], worker=False))
    assert any("required link worker_id needs exactly one column with target shared.worker_id" in p for p in problems)


def test_a_repeated_sub_section_is_refused() -> None:
    problems = problems_of(with_records([LINKS], blocks=2))
    assert any("'### Records' appears twice" in p for p in problems)


def test_a_sub_section_outside_a_group_is_refused() -> None:
    text = base_text()
    title, rest = text.split("\n", 1)
    problems = problems_of(title + "\n\n" + records_block([LINKS]) + rest)
    assert any("'### Records' outside a group section" in p for p in problems)


# ---------------------------------------------------------------- records_problems on mappings built in code


def test_records_problems_refuses_a_model_group_a_judgement_list_and_an_empty_declaration() -> None:
    links = RecordRules(required_links=("task_id",), links_source=AllowedCase(SOURCE, LOCATION))
    model = [make_column("m", field_class="linked", target="model_eval.model_id"), make_column(TASK, target="shared.task_id")]
    assert any("model-evaluation group" in p for p in records_problems("model_evaluation", model, None, links))
    judged = records_problems("main", columns(), make_judgement_list(task_id_field=TASK), links)
    assert any("cannot be combined with a Judgement list" in p for p in judged)
    assert any("neither a headerless layout nor a required link" in p for p in records_problems("main", columns(), None, RecordRules()))


def test_records_problems_refuses_missing_sources_and_an_unordered_link_set() -> None:
    no_source = RecordRules(required_links=("task_id",))
    assert any("required_links needs an author_source" in p for p in records_problems("main", columns(), None, no_source))
    no_header = RecordRules(positions=(TASK, WORKER, TEXT))
    assert any("positions need header_row absent" in p for p in records_problems("main", columns(), None, no_header))
    unordered = RecordRules(required_links=("worker_id", "task_id"), links_source=AllowedCase(SOURCE, LOCATION))
    assert any("in that order" in p for p in records_problems("main", columns(), None, unordered))


def test_records_problems_refuses_a_derived_or_non_shared_link_column() -> None:
    rules = RecordRules(required_links=("task_id",), links_source=AllowedCase(SOURCE, LOCATION))
    derived = [make_column(TASK, field_class="linked", target="shared.task_id", derived=True)]
    assert any("must be class shared and not derived" in p for p in records_problems("main", derived, None, rules))


def test_records_problems_accepts_the_valid_declarations() -> None:
    rules = parse_study_mapping(with_records([*HEADERLESS, LINKS])).groups["main"].records
    assert rules is not None and records_problems("main", columns(), None, rules) == []
