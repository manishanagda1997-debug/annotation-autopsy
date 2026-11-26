"""Key_Join tests (P4): only permitted columns are read, canaries stay out."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.case_inputs import (
    CASE_INPUTS_FILE,
    EXCLUDED_DIFFERING,
    EXCLUDED_MISSING,
    EXCLUSIONS_FILE,
    CaseInputError,
    Row,
    build_case_inputs,
    read_columns,
    write_case_inputs,
)
from annotation_autopsy.model_answers.config import Allowlist, AllowlistField

CANARY = "CANARY-9f3a"
SHARED_HEADER = ["dataset_id", "worker_id", "task_id", "label_value", "reason", "timing_value", "original_record_id"]


def _write(path: Path, header: Sequence[str], rows: Sequence[Sequence[str | None]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_NOTNULL, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _record_allowlist() -> Allowlist:
    return Allowlist(
        dataset_id="goemotions", task_type="emotion_labels", version="v1", description="d", source_kind="study_mapping",
        mapping_path="m.md", table_path="linked_model_input.csv", grain="record", key_column="task_id",
        key_source_column="id", key_target="shared.task_id", table_key_column="original_record_id",
        shared_table_path="shared_table.csv",
        fields=[AllowlistField(column="text", source_column="text", target="model_input.text")],
    )


def _task_allowlist() -> Allowlist:
    return Allowlist(
        dataset_id="privacyalign", task_type="pair_judgement", version="v1", description="d", source_kind="study_mapping",
        mapping_path="m.md", table_path="linked_model_input.csv", grain="task", key_column="task_id",
        key_source_column="id", key_target="shared.task_id", table_key_column="task_id",
        fields=[
            AllowlistField(column="user_instruction", source_column="user_instruction", target="model_input.user_instruction"),
            AllowlistField(column="domains", source_column="domains", target="model_input.domains"),
        ],
    )


class Recorder:
    """An instrumented reader that records the requested columns of each file."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def __call__(self, path: Path, columns: Sequence[str]) -> Iterator[Row]:
        self.calls.append((path.name, tuple(columns)))
        return read_columns(path, columns)


def _record_fixture(root: Path, texts: dict[str, str | None], tasks: dict[str, str | None]) -> None:
    _write(
        root / "shared_table.csv",
        SHARED_HEADER,
        [["goemotions", CANARY, tasks[r], CANARY, CANARY, CANARY, r] for r in texts if r in tasks],
    )
    _write(
        root / "linked_model_input.csv",
        ["dataset_id", "original_record_id", "text", "canary_label"],
        [["goemotions", r, t, CANARY] for r, t in texts.items()],
    )


def test_record_grain_reads_only_the_key_columns_and_the_allowlist_column(tmp_path: Path) -> None:
    _record_fixture(tmp_path, {"r1": "same", "r2": "same", "r3": "other"}, {"r1": "t1", "r2": "t1", "r3": "t2"})
    recorder = Recorder()
    result = build_case_inputs(_record_allowlist(), tmp_path, read=recorder)
    assert recorder.calls == [("shared_table.csv", ("original_record_id", "task_id")), ("linked_model_input.csv", ("original_record_id", "text"))]
    assert [(c.case_key, dict(c.fields)) for c in result.cases] == [("t1", {"text": "same"}), ("t2", {"text": "other"})]
    assert CANARY not in json.dumps([dict(c.fields) for c in result.cases])


def test_adding_a_column_to_the_request_is_detected(tmp_path: Path) -> None:
    """The recorder test fails if the Key_Join asked for another column."""
    _record_fixture(tmp_path, {"r1": "x"}, {"r1": "t1"})
    wider = _record_allowlist().model_copy(
        update={"fields": [AllowlistField(column="canary_label", source_column="c", target="model_input.c")]}
    )
    recorder = Recorder()
    result = build_case_inputs(wider, tmp_path, read=recorder)
    assert recorder.calls[1][1] != ("original_record_id", "text")
    assert result.cases[0].fields == {"canary_label": CANARY}


def test_task_with_differing_texts_is_excluded_and_counted(tmp_path: Path) -> None:
    _record_fixture(tmp_path, {"r1": "a", "r2": "b", "r3": "c"}, {"r1": "t1", "r2": "t1", "r3": "t2"})
    result = build_case_inputs(_record_allowlist(), tmp_path)
    assert [c.case_key for c in result.cases] == ["t2"]
    assert dict(result.excluded) == {"t1": EXCLUDED_DIFFERING}


def test_record_without_a_task_is_counted_and_never_guessed(tmp_path: Path) -> None:
    _record_fixture(tmp_path, {"r1": "a", "r2": "b"}, {"r1": "t1"})
    result = build_case_inputs(_record_allowlist(), tmp_path)
    assert [c.case_key for c in result.cases] == ["t1"]
    assert result.rows_without_case == 1


def test_missing_text_excludes_the_task(tmp_path: Path) -> None:
    _record_fixture(tmp_path, {"r1": None, "r2": "b"}, {"r1": "t1", "r2": "t2"})
    result = build_case_inputs(_record_allowlist(), tmp_path)
    assert [c.case_key for c in result.cases] == ["t2"]
    assert dict(result.excluded) == {"t1": EXCLUDED_MISSING}


def test_a_record_joined_to_two_tasks_is_an_error(tmp_path: Path) -> None:
    _write(tmp_path / "shared_table.csv", SHARED_HEADER, [["g", "w", "t1", "l", "r", "m", "r1"], ["g", "w", "t2", "l", "r", "m", "r1"]])
    _write(tmp_path / "linked_model_input.csv", ["dataset_id", "original_record_id", "text"], [["g", "r1", "x"]])
    with pytest.raises(CaseInputError, match="two tasks"):
        build_case_inputs(_record_allowlist(), tmp_path)


def test_task_grain_reads_only_its_columns(tmp_path: Path) -> None:
    _write(
        tmp_path / "linked_model_input.csv",
        ["dataset_id", "task_id", "user_instruction", "domains", "canary_a", "canary_b"],
        [["p", "t2", "do b", "d2", CANARY, CANARY], ["p", "t1", "do a", "d1", CANARY, CANARY]],
    )
    recorder = Recorder()
    result = build_case_inputs(_task_allowlist(), tmp_path, read=recorder)
    assert recorder.calls == [("linked_model_input.csv", ("task_id", "user_instruction", "domains"))]
    assert [(c.case_key, dict(c.fields)) for c in result.cases] == [
        ("t1", {"user_instruction": "do a", "domains": "d1"}),
        ("t2", {"user_instruction": "do b", "domains": "d2"}),
    ]


def test_many_rating_rows_reduce_to_one_case(tmp_path: Path) -> None:
    rows = [["d", "c1", "ctx", "resp", CANARY]] * 5 + [["d", "c2", "ctx2", "resp2", CANARY]]
    _write(tmp_path / "linked_model_input.csv", ["d", "task_id", "user_instruction", "domains", "rater_id"], rows)
    result = build_case_inputs(_task_allowlist(), tmp_path)
    assert [c.case_key for c in result.cases] == ["c1", "c2"]


def test_case_keys_filter_limits_the_result(tmp_path: Path) -> None:
    _record_fixture(tmp_path, {"r1": "a", "r2": "b"}, {"r1": "t1", "r2": "t2"})
    assert [c.case_key for c in build_case_inputs(_record_allowlist(), tmp_path, case_keys={"t2"}).cases] == ["t2"]


def test_hash_depends_on_key_and_fields(tmp_path: Path) -> None:
    _record_fixture(tmp_path, {"r1": "a", "r2": "a", "r3": "b"}, {"r1": "t1", "r2": "t2", "r3": "t3"})
    one, two, three = build_case_inputs(_record_allowlist(), tmp_path).cases
    assert len({one.sha256, two.sha256, three.sha256}) == 3
    assert one.sha256 == build_case_inputs(_record_allowlist(), tmp_path).cases[0].sha256


def test_reader_errors_name_the_file(tmp_path: Path) -> None:
    (tmp_path / "empty.csv").write_text("", encoding="utf-8")
    with pytest.raises(CaseInputError, match="empty"):
        list(read_columns(tmp_path / "empty.csv", ["a"]))
    _write(tmp_path / "t.csv", ["a"], [["1"]])
    with pytest.raises(CaseInputError, match="'b' is missing"):
        list(read_columns(tmp_path / "t.csv", ["b"]))
    with pytest.raises(CaseInputError):
        list(read_columns(tmp_path / "absent.csv", ["a"]))
    (tmp_path / "ragged.csv").write_text('a,b\n"1"\n', encoding="utf-8")
    with pytest.raises(CaseInputError, match="fields"):
        list(read_columns(tmp_path / "ragged.csv", ["a"]))


def test_reader_yields_only_requested_columns(tmp_path: Path) -> None:
    _write(tmp_path / "t.csv", ["a", "b", "c"], [["1", CANARY, None]])
    assert list(read_columns(tmp_path / "t.csv", ["c", "a"])) == [{"c": None, "a": "1"}]


def test_write_case_inputs(tmp_path: Path) -> None:
    _record_fixture(tmp_path, {"r1": "a", "r2": "b", "r3": "c"}, {"r1": "t1", "r2": "t1", "r3": "t2"})
    result = build_case_inputs(_record_allowlist(), tmp_path)
    folder = tmp_path / "run" / "x"
    write_case_inputs(result, folder)
    lines = (folder / CASE_INPUTS_FILE).read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["case_key"] for line in lines] == ["t2"]
    assert CANARY not in "".join(lines)
    summary = json.loads((folder / EXCLUSIONS_FILE).read_text(encoding="utf-8"))
    assert summary == {"case_count": 1, "excluded": {"t1": EXCLUDED_DIFFERING}, "rows_without_case": 0}
