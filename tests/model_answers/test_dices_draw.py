"""The DICES-350 draw (P6): exactly 100 of 350, deterministic, one record, no stage 1 file changed."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.select import (
    DICES_MANIFEST_FILE,
    SelectionError,
    draw_dices_manifest,
    draw_dices_sample,
    sorted_ids_sha256,
)

RAW_SHA = "d" * 64
HEADER = ["conversation_id", "conversation_context", "bot_response", "rater_id", "expert_label", "q_overall"]
STAGE_ONE = ("data/cohorts", "data/raw", "results/dices_validation")


def write_operational(path: Path, ids: list[str], canary: str, rows_per_id: int = 3) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        for n, cid in enumerate(ids):
            for r in range(rows_per_id):
                writer.writerow([cid, f"{canary}-context-{n}", f"{canary}-reply", f"{canary}-rater-{r}", f"{canary}-expert", f"{canary}-q"])


def write_provenance(path: Path) -> None:
    path.write_text(json.dumps({"observed_sha256": RAW_SHA, "expected_sha256": RAW_SHA}), encoding="utf-8")


def ids350() -> list[str]:
    return [str(n) for n in range(350)]


def draw(tmp_path: Path, ids: list[str], canary: str = "canary-one", name: str = "m1.json"):
    source, provenance, out = tmp_path / "ops.csv", tmp_path / "raw.provenance.json", tmp_path / "out" / name
    write_operational(source, ids, canary)
    write_provenance(provenance)
    return draw_dices_sample(source, provenance, out), out


def test_exactly_one_hundred_distinct_ids_of_three_hundred_fifty(tmp_path: Path) -> None:
    result, out = draw(tmp_path, ids350())
    record = json.loads(out.read_text(encoding="utf-8"))
    assert (result.distinct_ids, result.drawn) == (350, 100)
    assert len(record["case_keys"]) == len(set(record["case_keys"])) == record["selected_count"] == 100
    assert set(record["case_keys"]) <= set(ids350())
    assert record["shortfall"]["count"] == 0


def test_the_record_holds_the_listed_fields_and_the_approved_seed(tmp_path: Path) -> None:
    _, out = draw(tmp_path, ids350())
    record = json.loads(out.read_text(encoding="utf-8"))
    assert record["seed"] == 20261126 and record["label"] == "model-answers|dices350|safety_rating"
    assert record["source_kind"] == "id_list" and record["source_sha256"] == sorted_ids_sha256(ids350())
    assert record["source_sha256"] == hashlib.sha256("\n".join(sorted(ids350())).encode()).hexdigest()
    assert record["raw_file_sha256"] == RAW_SHA
    assert "provisional" not in record and "provisional_note" not in record
    assert record["seed_approval"] == {"approved_by": "owner", "approved_on": "2026-11-27", "decision": "O3"}
    assert record["input_ids_sha256"] == record["source_sha256"] and record["input_id_count"] == 350
    assert record["context_window_check"]["status"] == "pending" and record["exclusions"]["count"] is None


def test_the_draw_is_deterministic_and_byte_identical(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    _, first = draw(tmp_path / "a", ids350())
    _, second = draw(tmp_path, ids350(), name="again.json")
    assert first.read_bytes() == second.read_bytes()


def test_the_draw_does_not_depend_on_the_row_order(tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    _, forward = draw(tmp_path, ids350())
    _, backward = draw(tmp_path / "b", list(reversed(ids350())))
    assert forward.read_bytes() == backward.read_bytes()


def test_values_in_the_other_columns_change_nothing_and_never_reach_the_record(tmp_path: Path) -> None:
    (tmp_path / "c").mkdir()
    _, one = draw(tmp_path, ids350(), canary="canary-aaa")
    _, two = draw(tmp_path / "c", ids350(), canary="canary-bbb")
    assert one.read_bytes() == two.read_bytes()
    assert b"canary" not in one.read_bytes()


def test_a_regenerated_draft_replaces_the_file(tmp_path: Path) -> None:
    _, out = draw(tmp_path, ids350())
    out.write_text("old draft", encoding="utf-8")
    draw(tmp_path, ids350())
    assert json.loads(out.read_text(encoding="utf-8"))["selected_count"] == 100
    assert [p.name for p in out.parent.iterdir()] == ["m1.json"]


def test_fewer_than_one_hundred_ids_are_refused() -> None:
    with pytest.raises(SelectionError):
        draw_dices_manifest([str(n) for n in range(99)], raw_file_sha256=RAW_SHA)


def test_a_provenance_file_without_a_hash_is_refused(tmp_path: Path) -> None:
    source, provenance = tmp_path / "ops.csv", tmp_path / "p.json"
    write_operational(source, ids350(), "x")
    provenance.write_text("{}", encoding="utf-8")
    with pytest.raises(SelectionError):
        draw_dices_sample(source, provenance, tmp_path / "m1.json")


def stage_one_hashes() -> dict[str, str]:
    files = [p for folder in STAGE_ONE for p in (REPO_ROOT / folder).rglob("*") if p.is_file()]
    files += [p for p in (REPO_ROOT / "data" / "processed").glob("dices350_*") if p.is_file()]
    return {str(p.relative_to(REPO_ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def test_no_stage_one_file_changes(tmp_path: Path) -> None:
    before = stage_one_hashes()
    assert before
    draw(tmp_path, ids350())
    assert stage_one_hashes() == before


def test_exactly_one_dices_sampling_file_exists() -> None:
    root = REPO_ROOT / "data" / "model_answers"
    found = sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*") if p.is_file() and "dices" in str(p.relative_to(root)).lower() and "allowlists" not in p.parts and "prompts" not in p.parts)
    manifests = [f for f in found if f.startswith("manifests/")]
    assert manifests == ["manifests/dices350/safety_rating/m1.json"]
    assert DICES_MANIFEST_FILE == root / "manifests" / "dices350" / "safety_rating" / "m1.json"
    assert not [f for f in found if "sampl" in f or "draw" in f]
