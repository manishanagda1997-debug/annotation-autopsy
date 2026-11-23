"""Synthetic Judgement_List fixture (task 9.7, R5.17, R9.13 to R9.16; all text invented, R14.6).

A parent record is a JSON object ``{"item", "topic", "confidence", "annotations": [...]}``. Each
element of ``annotations`` is a judgement with a rater, a label, a numeric score, a nested detail
object, a research-only age and (in the source-ID variant) an element ID ``aid``. Builders take RAW
JSON text for each value, so a test can write number literals such as ``3.50`` and ``1e2`` exactly.
No random input, no clock, no network, no real data.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.ingest.study.field_mapping import (
    AllowedCase,
    GroupMapping,
    JudgementList,
    LinkedTableSpec,
    MappedColumn,
    StudyMapping,
)
from tests.support.study_loader_env import Env, FileSpec, build_env
from tests.support.study_mapping import make_column, make_judgement_list

DATASET_ID = "jlist"
ATTRIBUTES_NAME = "jlist_attributes_research_only.csv"
ITEMS_PATH = "data/items.jsonl"
ALLOWED = AllowedCase("invented note 4", "section 2")

DEFAULT_ELEMENT: dict[str, str] = {
    "aid": '"A-1"',
    "rater": '"w1"',
    "label": '"keep"',
    "score": "3.50",
    "detail": '{"x":1e2,"y":3.50,"s":"txt"}',
    "age": '"30"',
}


def q(text: str) -> str:
    """JSON text of a string value."""
    return json.dumps(text, ensure_ascii=False)


def element_json(omit: Sequence[str] = (), **raw: str) -> str:
    """One judgement element; each keyword is the RAW JSON text of that field, ``omit`` drops fields."""
    fields = {**DEFAULT_ELEMENT, **raw}
    return "{" + ",".join(f'"{k}":{v}' for k, v in fields.items() if k not in omit) + "}"


def list_json(elements: Sequence[str]) -> str:
    return "[" + ",".join(elements) + "]"


def parent_json(item: str, annotations: str | None, omit: Sequence[str] = (), **raw: str) -> str:
    """One parent record. ``item`` and ``annotations`` are RAW JSON text; ``annotations=None`` omits the field."""
    fields = {"item": item, "topic": '"lamps"', "confidence": "0.50", **raw}
    body = [f'"{k}":{v}' for k, v in fields.items() if k not in omit]
    if annotations is not None:
        body.append(f'"annotations":{annotations}')
    return "{" + ",".join(body) + "}"


def jsonl(records: Sequence[str]) -> str:
    return "\n".join(records) + "\n"


def derived_element(rater: str = "w1", **raw: str) -> str:
    """An element for a mapping without an element ID field."""
    return element_json(omit=("aid",), rater=q(rater), **raw)


def source_element(aid: str, rater: str = "w1", **raw: str) -> str:
    return element_json(aid=q(aid), rater=q(rater), **raw)


def jl_columns(*, element_ids: bool = True, item_codes: tuple[str, ...] = ()) -> list[MappedColumn]:
    columns = [
        make_column("item", target="shared.task_id", missing_codes=item_codes),
        make_column("topic", field_class="linked", target="linked.task_info", internal_name="topic"),
        make_column("confidence", field_class="linked", target="linked.task_info", internal_name="confidence"),
        make_column("annotations[].rater", target="shared.worker_id", internal_name="rater"),
        make_column("annotations[].label", target="shared.label_value", internal_name="label"),
        make_column("annotations[].score", field_class="linked", target="linked.extra", internal_name="score"),
        make_column("annotations[].detail", field_class="linked", target="linked.extra", internal_name="detail"),
        make_column("annotations[].age", field_class="research_only", internal_name="age"),
    ]
    if element_ids:
        columns.insert(3, make_column("annotations[].aid", target="shared.original_record_id", internal_name="aid"))
    return columns


def jl_tables() -> dict[str, LinkedTableSpec]:
    return {"extra": LinkedTableSpec("extra", "record"), "task_info": LinkedTableSpec("task_info", "task")}


def jl_declaration(
    *,
    element_ids: bool = True,
    allow_missing: AllowedCase | None = None,
    allow_null: AllowedCase | None = None,
    allow_non_list: AllowedCase | None = None,
) -> JudgementList:
    return make_judgement_list(
        element_id_field="aid" if element_ids else None,
        allow_missing=allow_missing,
        allow_null=allow_null,
        allow_non_list=allow_non_list,
    )


def jl_group(group_id: str = "main", *, element_ids: bool = True, item_codes: tuple[str, ...] = (), **allowed: AllowedCase | None) -> GroupMapping:
    return GroupMapping(
        group_id,
        tuple(jl_columns(element_ids=element_ids, item_codes=item_codes)),
        jl_declaration(element_ids=element_ids, **allowed),
    )


def jl_mapping(*groups: GroupMapping, dataset_id: str = DATASET_ID) -> StudyMapping:
    chosen = groups or (jl_group(),)
    return StudyMapping(dataset_id, {g.group_id: g for g in chosen}, jl_tables())


def jsonl_file(text: str, group: str = "main", path: str = ITEMS_PATH) -> FileSpec:
    return FileSpec(path, group, text, "jsonl", None)


def build_jl_env(
    root: Path,
    records: Sequence[str] | None = None,
    *,
    mapping: StudyMapping | None = None,
    files: Sequence[FileSpec] | None = None,
) -> Env:
    """Write the raw files under ``root`` and return the loader environment (no output yet)."""
    chosen = list(files) if files is not None else [jsonl_file(jsonl(records if records is not None else standard_records()))]
    return build_env(root, dataset_id=DATASET_ID, mapping=mapping or jl_mapping(), files=chosen, timing=[])


def standard_records() -> list[str]:
    """Three parents: a task ID with ``#`` and two judgements, an explicit empty list, one judgement."""
    return [
        parent_json(q("doc#1 a"), list_json([
            source_element("A-1", "w1", label=q("keep")),
            source_element("A-2", "w2", label=q("drop"), age='"41"'),
        ])),
        parent_json(q("doc2"), "[]", topic='"kites"'),
        parent_json(q("7"), list_json([source_element("A-9", "w1", label=q("keep"))]), topic='"boats"'),
    ]
