"""``rows.source_count`` for a Parquet collected file (task 19.7).

The count comes from ``ingest/study/parquet.py``, the reader the loader uses, and is compared with the loader's
``source_rows`` count and the author figures exactly as for the other formats. The Parquet file is built here, in a
temporary folder, from invented values, with several rows in more than one row group. This module does not import
pyarrow: ``write_strings`` of ``test_parquet.py`` writes the file.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.checks import generic
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import raw_root
from tests.fixtures.study_synthetic import dataset_record, pin_entry_data, pin_file, scope_decision, scope_file_data
from tests.study.test_parquet import write_strings
from tests.support.study_loader_env import COMMIT, Env
from tests.support.study_mapping import make_column, make_mapping

DATASET_ID = "parquetcount"
PATH = "data/ratings.parquet"
ROWS = 7
ROW_GROUP_SIZE = 3  # 7 rows -> row groups of 3, 3 and 1


def _figure(value: int) -> dict[str, object]:
    return {"figure_id": "source_rows", "value": value, "unit": "rows", "version": "v1",
            "author_source": "paper", "definition_status": "checked"}


def _ctx(tmp_path: Path, figures: list[dict[str, object]] | None = None) -> StudyCheckContext:
    paths = StudyPaths(tmp_path / "repo")
    target = paths.raw_dir(DATASET_ID).joinpath(*PATH.split("/"))
    target.parent.mkdir(parents=True)
    body = write_strings(target, {
        "rater": [f"w{i}" for i in range(ROWS)],
        "item": [f"t{i}" for i in range(ROWS)],
        "answer": [f"a{i}" for i in range(ROWS)],
    }, row_group_size=ROW_GROUP_SIZE)
    entry = pin_entry_data(path=PATH, size=len(body), sha256=hashlib.sha256(body).hexdigest(), revision=COMMIT,
                           identifiers=[], unclassified=[])
    scope = scope_decision(files=[scope_file_data(path=PATH, group="main", format="parquet", delimiter=None)])
    pin = pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=[entry])
    mapping = make_mapping(
        [make_column("rater", target="shared.worker_id"), make_column("item", target="shared.task_id"),
         make_column("answer", target="shared.human_response", missing_codes=("NA",))],
        dataset_id=DATASET_ID,
    )
    record = dataset_record(dataset_id=DATASET_ID, author_figures=figures or [])
    env = Env(paths.root, paths, mapping, record, scope, pin, DATASET_ID)
    summary = env.load()
    return StudyCheckContext(DATASET_ID, record, scope, pin, mapping, raw_root(paths, DATASET_ID, pin), summary.output_dir)


def _one(results: list[StudyCheckResult]) -> StudyCheckResult:
    assert len(results) == 1
    return results[0]


def test_the_fixture_has_several_rows_in_more_than_one_row_group(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    raw = generic._raw_path(ctx, PATH)
    from annotation_autopsy.ingest.study import parquet as reader
    assert len(list(reader.read_parquet_records(raw, reader.read_parquet_header(raw), batch_size=2))) == ROWS
    assert raw.read_bytes().count(b"PAR1") >= 2
    with pytest.raises(UnicodeDecodeError):
        raw.read_bytes().decode("utf-8")


def test_a_correct_count_passes_against_the_author_figure(tmp_path: Path) -> None:
    result = _one(generic.check_source_row_count(_ctx(tmp_path, [_figure(ROWS)])))
    assert (result.status, result.expected, result.observed) == ("pass", ROWS, ROWS)
    assert result.details["per_file"] == {PATH: ROWS}  # type: ignore[index]
    assert result.details["loader_differs"] == []  # type: ignore[index]


def test_without_an_author_figure_the_count_is_observed_and_not_verifiable(tmp_path: Path) -> None:
    result = _one(generic.check_source_row_count(_ctx(tmp_path)))
    assert (result.status, result.expected, result.observed) == ("not_verifiable", None, ROWS)


def test_a_wrong_author_figure_fails_and_shows_both_numbers(tmp_path: Path) -> None:
    result = _one(generic.check_source_row_count(_ctx(tmp_path, [_figure(ROWS + 1)])))
    assert (result.status, result.expected, result.observed) == ("fail", ROWS + 1, ROWS)
    assert result.author_sources == ("paper",)
    assert result.details["published"][0]["value"] == ROWS + 1  # type: ignore[index]


def test_a_wrong_loader_count_fails_and_names_the_file(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, [_figure(ROWS)])
    path = ctx.processed_dir / generic.LOAD_CHECKS_NAME
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["counts"][f"source_rows.{PATH}"] == ROWS
    document["counts"][f"source_rows.{PATH}"] = ROWS - 1
    path.write_text(json.dumps(document), encoding="utf-8")
    ctx.cache.clear()
    result = _one(generic.check_source_row_count(ctx))
    assert result.status == "fail"
    assert result.details["loader_differs"] == [PATH]  # type: ignore[index]
    assert result.details["per_file"] == {PATH: ROWS}  # type: ignore[index]


def test_the_parquet_file_never_goes_through_text_decoding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path, [_figure(ROWS)])

    def refuse(name: str) -> Callable[..., object]:
        def called(*args: object, **kwargs: object) -> object:
            raise AssertionError(f"{name} is a text reader and was called for a Parquet file")
        return called

    for name in ("read_records", "read_headerless_records", "read_json_records", "read_header_line"):
        monkeypatch.setattr(generic, name, refuse(name))
    original = Path.read_text
    raw = generic._raw_path(ctx, PATH)

    def guarded(self: Path, *args: object, **kwargs: object) -> str:
        assert self != raw, "the Parquet file was read as text"
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", guarded)
    result = _one(generic.check_source_row_count(ctx))
    assert (result.status, result.observed) == ("pass", ROWS)


def test_generic_does_not_import_pyarrow() -> None:
    source = Path(generic.__file__).read_text(encoding="utf-8")
    assert "pyarrow" not in source
