"""Synthetic raw-file environment for loader tests (no real data, no network)."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision
from annotation_autopsy.ingest.study.field_mapping import LinkedTableSpec, MappedColumn, StudyMapping
from annotation_autopsy.ingest.study.paths import StudyPaths
from tests.fixtures.study_synthetic import (
    dataset_record,
    pin_entry_data,
    pin_file,
    scope_decision,
    scope_file_data,
)
from tests.support.study_mapping import make_column

COMMIT = "c" * 40
DATASET_ID = "toy"

RATINGS = (
    "rater,item,kind,answer,label,why,secs,gender,severity,author,meta\n"
    'w01,t1,qa,"ans, 1",yes,because,12,F,D-991,alice,m1\n'
    "w01,t2,qa,ans2,no,NA,NA,F,D-992,alice,m2\n"
    " 007 ,t1,qa,ans3,yes,reason three,30,M,D-993,bob,m3\n"
)

MODELS = (
    "model,item,score,annotator,c_task,c_resp\n"
    "gpt-x,t1,4,w01,task note,resp note\n"
    "gpt-x,t2,2,007,task note 2,\n"
)


@dataclass(frozen=True)
class FileSpec:
    path: str
    group: str
    text: str
    format: str = "csv"
    delimiter: str | None = ","


@dataclass(frozen=True)
class Env:
    root: Path
    paths: StudyPaths
    mapping: StudyMapping
    record: DatasetRecord
    scope: ScopeDecision
    pin: PinFile
    dataset_id: str

    def load(self, **kwargs: object):  # type: ignore[no-untyped-def]
        from annotation_autopsy.ingest.study.loader import load_dataset

        return load_dataset(self.paths, self.dataset_id, self.mapping, self.record, self.scope, self.pin, **kwargs)  # type: ignore[arg-type]


def toy_columns() -> list[MappedColumn]:
    return [
        make_column("rater", target="shared.worker_id"),
        make_column("item", target="shared.task_id"),
        make_column("kind", target="shared.task_type"),
        make_column("answer", target="shared.human_response"),
        make_column("label", target="shared.label_value"),
        make_column("why", target="shared.reason", missing_codes=("NA",), note="human-written per paper section 4"),
        make_column("secs", target="shared.timing_value", missing_codes=("NA",)),
        make_column("gender", field_class="research_only"),
        make_column("severity", field_class="linked", target="linked.extra", derived=True, internal_name="severity"),
        make_column("author", field_class="dropped"),
        make_column("meta", field_class="linked", target="linked.extra", internal_name="meta"),
    ]


def model_columns() -> list[MappedColumn]:
    return [
        make_column("model", field_class="linked", target="model_eval.model_id"),
        make_column("item", field_class="linked", target="model_eval.task_id"),
        make_column("score", field_class="linked", target="model_eval.score"),
        make_column("annotator", field_class="linked", target="model_eval.corresponding_annotator_ref"),
        make_column("c_task", field_class="linked", target="model_expl.task_comment"),
        make_column("c_resp", field_class="linked", target="model_expl.response_a"),
    ]


def toy_mapping(dataset_id: str = DATASET_ID, with_models: bool = True) -> StudyMapping:
    from annotation_autopsy.ingest.study.field_mapping import GroupMapping

    groups = {"main": GroupMapping("main", tuple(toy_columns()))}
    if with_models:
        groups["model_evaluation"] = GroupMapping("model_evaluation", tuple(model_columns()))
    return StudyMapping(dataset_id, groups, {"extra": LinkedTableSpec("extra", "record")})


def toy_files(with_models: bool = True) -> list[FileSpec]:
    files = [FileSpec("data/ratings.csv", "main", RATINGS)]
    if with_models:
        files.append(FileSpec("data/models.csv", "model_evaluation", MODELS))
    return files


def build_env(
    root: Path,
    *,
    dataset_id: str = DATASET_ID,
    mapping: StudyMapping | None = None,
    files: Sequence[FileSpec] | None = None,
    timing: Sequence[Mapping[str, str]] | None = None,
) -> Env:
    """Write raw files under ``root/data/raw/<id>/`` and build matching documents."""
    mapping = mapping or toy_mapping(dataset_id)
    specs = list(files) if files is not None else toy_files()
    paths = StudyPaths(root)
    entries = []
    for spec in specs:
        body = spec.text.encode("utf-8")
        target = paths.raw_dir(dataset_id).joinpath(*spec.path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(
            pin_entry_data(path=spec.path, size=len(body), sha256=hashlib.sha256(body).hexdigest(), revision=COMMIT,
                           identifiers=[], unclassified=[])
        )
    scope = scope_decision(
        files=[scope_file_data(path=s.path, group=s.group, format=s.format, delimiter=s.delimiter) for s in specs]
    )
    pin = pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries)
    timing_list = list(timing) if timing is not None else [
        {"field": "secs", "meaning": "elapsed seconds", "unit": "s", "author_source": "paper table 1"}
    ]
    record = dataset_record(dataset_id=dataset_id, timing=timing_list)
    return Env(root, paths, mapping, record, scope, pin, dataset_id)
