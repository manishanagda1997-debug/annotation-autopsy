"""Loader: a native null cell (Parquet path) and an undocumented null (Parquet and JSON paths), task 19.6.

Every value is invented. The loader keeps four things apart: a native null (``None``), the text ``null``, the text
``NA`` and the empty text. Only a column that documents ``SourceNull`` turns a native null into a Missing_Value;
a documented text code turns only that text into a Missing_Value. An undocumented native null raises ``LoadError``
that names the file, the record and the column and holds no cell value.

The JSON reader gives a JSON ``null`` as the text ``null`` (``cell_text``), so on the JSON path a native null cell can
only come from a reader that yields one. The JSON null tests therefore replace the reader's record stream with one
that yields a ``None`` cell, and also check what the real reader gives today (unchanged behaviour).
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study import loader as loader_module
from annotation_autopsy.ingest.study.field_mapping import SOURCE_NULL, StudyMapping
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.tables import read_table
from tests.fixtures.study_synthetic import dataset_record, pin_entry_data, pin_file, scope_decision, scope_file_data
from tests.support.study_loader_env import COMMIT, Env
from tests.study.test_parquet import write_strings
from tests.support.study_mapping import make_column, make_mapping

DATASET_ID = "nullcells"
ATTRIBUTES = "attrs_research_only.csv"
#: One value of each kind the loader must keep apart, in record order: a native null, then three texts, then a plain value.
KINDS: tuple[str | None, ...] = (None, "null", "NA", "", "plain")
WORKERS = ("w1", "w2", "w3", "w4", "w5")


def _mapping(answer_codes: tuple[object, ...], gender_codes: tuple[object, ...] = (SOURCE_NULL,)) -> StudyMapping:
    return make_mapping(
        [
            make_column("rater", target="shared.worker_id"),
            make_column("item", target="shared.task_id"),
            make_column("answer", target="shared.human_response", missing_codes=answer_codes),
            make_column("gender", field_class="research_only", missing_codes=gender_codes),
        ],
        dataset_id=DATASET_ID,
    )


def _env(root: Path, mapping: StudyMapping, path: str, fmt: str, body: bytes) -> Env:
    paths = StudyPaths(root)
    target = paths.raw_dir(DATASET_ID).joinpath(*path.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    entry = pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(), revision=COMMIT,
                           identifiers=[], unclassified=[])
    delimiter = "," if fmt == "csv" else None
    scope = scope_decision(files=[scope_file_data(path=path, group="main", format=fmt, delimiter=delimiter)])
    pin = pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=[entry])
    return Env(root, paths, mapping, dataset_record(dataset_id=DATASET_ID), scope, pin, DATASET_ID)


def _parquet_bytes(tmp_path: Path, answers: Sequence[str | None], genders: Sequence[str | None]) -> bytes:
    return write_strings(tmp_path / "source.parquet", {
        "rater": list(WORKERS[: len(answers)]),
        "item": [f"t{i}" for i in range(len(answers))],
        "answer": list(answers),
        "gender": list(genders),
    })


def _column(path: Path, name: str) -> list[str | None]:
    columns, rows = read_table(path)
    index = columns.index(name)
    return [row[index] for row in rows]


# ---------------------------------------------------------------- Parquet path


def test_parquet_native_null_is_the_missing_value_and_the_texts_stay_apart(tmp_path: Path) -> None:
    body = _parquet_bytes(tmp_path, KINDS, KINDS)
    env = _env(tmp_path / "repo", _mapping((SOURCE_NULL,)), "data/ratings.parquet", "parquet", body)
    out, attrs = tmp_path / "out", tmp_path / "attrs" / ATTRIBUTES
    env.load(output_dir=out, attributes_path=attrs)
    assert _column(out / "shared_table.csv", "human_response") == [None, "null", "NA", "", "plain"]
    assert _column(attrs, "gender") == [None, "null", "NA", "", "plain"]


def test_parquet_text_code_converts_only_that_text_and_not_the_native_null(tmp_path: Path) -> None:
    body = _parquet_bytes(tmp_path, ("x", "null", "NA", "", "plain"), (None, "a", "b", "c", "d"))
    for code, expected in (("null", ["x", None, "NA", "", "plain"]), ("NA", ["x", "null", None, "", "plain"]),
                           ("", ["x", "null", "NA", None, "plain"])):
        env = _env(tmp_path / f"repo{len(code)}{code}", _mapping((code,)), "data/ratings.parquet", "parquet", body)
        out = tmp_path / f"out{len(code)}{code}"
        env.load(output_dir=out, attributes_path=tmp_path / f"a{len(code)}{code}" / ATTRIBUTES)
        assert _column(out / "shared_table.csv", "human_response") == expected


def test_parquet_undocumented_null_raises_load_error_naming_file_record_and_column(tmp_path: Path) -> None:
    body = _parquet_bytes(tmp_path, ("plain", None, "plain"), ("g1", "g2", "g3"))
    for codes in ((), ("null",), ("NA",), ("",)):
        env = _env(tmp_path / f"repo{len(codes)}{''.join(codes)}", _mapping(codes), "data/ratings.parquet", "parquet", body)
        out = tmp_path / f"out{len(codes)}{''.join(codes)}"
        with pytest.raises(LoadError) as caught:
            env.load(output_dir=out)
        message = str(caught.value)
        assert "data/ratings.parquet: record 2" in message
        assert "column 'answer'" in message
        assert "not a documented missing code" in message
        assert not isinstance(caught.value, ValueError)
        assert not out.exists() or not list(out.iterdir())  # nothing is written


def test_parquet_undocumented_null_in_a_research_column_raises_load_error(tmp_path: Path) -> None:
    body = _parquet_bytes(tmp_path, ("p", "p", "p"), ("g1", None, "g3"))
    env = _env(tmp_path / "repo", _mapping((), gender_codes=()), "data/ratings.parquet", "parquet", body)
    with pytest.raises(LoadError) as caught:
        env.load(output_dir=tmp_path / "out", attributes_path=tmp_path / "attrs" / ATTRIBUTES)
    assert "record 2" in str(caught.value) and "column 'gender'" in str(caught.value)
    assert "g1" not in str(caught.value) and "g3" not in str(caught.value)


def test_parquet_load_without_nulls_equals_the_csv_load_of_the_same_values(tmp_path: Path) -> None:
    answers = ("a1", "NA", "", "null", "a5")
    genders = ("g1", "g2", "g3", "g4", "g5")
    parquet = _env(tmp_path / "pq", _mapping(()), "data/ratings.parquet", "parquet", _parquet_bytes(tmp_path, answers, genders))
    csv_text = "rater,item,answer,gender\n" + "".join(
        f'{w},t{i},"{a}",{g}\n' for i, (w, a, g) in enumerate(zip(WORKERS, answers, genders))
    )
    csv_env = _env(tmp_path / "csv", _mapping(()), "data/ratings.csv", "csv", csv_text.encode())
    for name, env in (("pq", parquet), ("csv", csv_env)):
        env.load(output_dir=tmp_path / f"out_{name}", attributes_path=tmp_path / f"attrs_{name}" / ATTRIBUTES)
    for table in ("shared_table.csv",):
        a_cols, a_rows = read_table(tmp_path / "out_pq" / table)
        b_cols, b_rows = read_table(tmp_path / "out_csv" / table)
        assert a_cols == b_cols
        skip = a_cols.index("original_record_id")
        strip = lambda rows: [tuple(c for i, c in enumerate(r) if i != skip) for r in rows]  # noqa: E731
        assert strip(a_rows) == strip(b_rows)
    assert read_table(tmp_path / "attrs_pq" / ATTRIBUTES) == read_table(tmp_path / "attrs_csv" / ATTRIBUTES)


# ---------------------------------------------------------------- JSON path


def _json_body(answers: Sequence[object]) -> bytes:
    records = [{"rater": w, "item": f"t{i}", "answer": a, "gender": f"g{i}"} for i, (w, a) in enumerate(zip(WORKERS, answers))]
    return json.dumps(records).encode()


def _with_native_null(monkeypatch: pytest.MonkeyPatch, record_number: int, column: str) -> None:
    """Make the JSON record stream yield a native null cell in one record, as a reader that keeps nulls would."""
    real = loader_module.read_json_records

    def reader(*args: object, **kwargs: object) -> Iterator[dict[str, str | None]]:
        for number, record in enumerate(real(*args, **kwargs), start=1):  # type: ignore[arg-type]
            yield {**record, column: None} if number == record_number else record

    monkeypatch.setattr(loader_module, "read_json_records", reader)


def test_json_documented_text_null_is_accepted_and_other_texts_stay_apart(tmp_path: Path) -> None:
    body = _json_body([None, "NA", "", "plain", "null"])
    env = _env(tmp_path / "repo", _mapping(("null",), gender_codes=()), "data/ratings.json", "json", body)
    env.load(output_dir=tmp_path / "out")
    # The JSON reader gives a JSON null as the text "null" (a JSON string "null" gives the same text).
    assert _column(tmp_path / "out" / "shared_table.csv", "human_response") == [None, "NA", "", "plain", None]


def test_json_null_without_a_code_stays_the_text_null_as_before(tmp_path: Path) -> None:
    env = _env(tmp_path / "repo", _mapping(()), "data/ratings.json", "json", _json_body([None, "NA", "", "plain", "x"]))
    env.load(output_dir=tmp_path / "out", attributes_path=tmp_path / "attrs" / ATTRIBUTES)
    assert _column(tmp_path / "out" / "shared_table.csv", "human_response") == ["null", "NA", "", "plain", "x"]


def test_json_native_null_cell_with_source_null_is_the_missing_value(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_native_null(monkeypatch, 3, "answer")
    env = _env(tmp_path / "repo", _mapping((SOURCE_NULL,)), "data/ratings.json", "json", _json_body(["a", "NA", "", "null", "x"]))
    env.load(output_dir=tmp_path / "out")
    assert _column(tmp_path / "out" / "shared_table.csv", "human_response") == ["a", "NA", None, "null", "x"]


def test_json_undocumented_null_raises_load_error_naming_file_record_and_column(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_native_null(monkeypatch, 2, "answer")
    env = _env(tmp_path / "repo", _mapping(("null", "NA")), "data/ratings.json", "json", _json_body(["a", "b", "c", "d", "e"]))
    out = tmp_path / "out"
    with pytest.raises(LoadError) as caught:
        env.load(output_dir=out)
    message = str(caught.value)
    assert "data/ratings.json: record 2" in message and "column 'answer'" in message
    assert not isinstance(caught.value, ValueError)
    assert not out.exists() or not list(out.iterdir())


def test_json_judgement_list_helper_raises_load_error_naming_the_place_and_the_column() -> None:
    columns = [make_column("answer", target="shared.human_response")]
    with pytest.raises(LoadError) as caught:
        loader_module._column_values(columns, {"answer": None}, "data/x.json: record 7")
    assert str(caught.value).startswith("data/x.json: record 7: column 'answer'")
    approved = [make_column("answer", target="shared.human_response", missing_codes=(SOURCE_NULL,))]
    assert loader_module._column_values(approved, {"answer": None}, "data/x.json: record 7") == {"answer": None}
