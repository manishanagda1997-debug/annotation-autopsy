"""Sample-based manifests and the code revision (Requirement 6, criteria 2, 4, 6 and 8)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.select import (
    ORIGINAL,
    SWAPPED,
    SelectionError,
    generate_sampled_manifests,
    manifest_bytes,
    presented_order_counts,
    read_git_commit,
    read_task_sample,
    sorted_ids_sha256,
)

COMMIT = "a" * 40


def write_sample(root: Path, dataset_id: str, entries: list[dict]) -> None:
    folder = root / dataset_id / "sampling-v1"
    folder.mkdir(parents=True)
    (folder / "task_sample.json").write_text(json.dumps({"tasks": entries}), encoding="utf-8")


def build(tmp_path: Path) -> dict[str, dict]:
    samples = tmp_path / "samples"
    write_sample(samples, "goemotions", [{"task_id": f"g{n}", "stratum": "all"} for n in range(120)])
    write_sample(samples, "measuring_hate_speech", [{"task_id": f"m{n}", "stratum": "all"} for n in range(120)])
    write_sample(samples, "privacyalign", [{"task_id": f"p{n}", "stratum": f"fam{n % 3}"} for n in range(90)])
    return generate_sampled_manifests(samples, tmp_path / "out", code_commit=COMMIT)


def test_counts_shortfall_and_pending_context_check(tmp_path: Path) -> None:
    result = build(tmp_path)
    assert result["goemotions"]["selected_count"] == 100 and result["goemotions"]["shortfall"]["count"] == 0
    pa = result["privacyalign"]
    assert (pa["selected_count"], pa["shortfall"]["count"], pa["candidate_count"]) == (90, 10, 90)
    for manifest in result.values():
        assert manifest["context_window_check"]["status"] == "pending" and manifest["exclusions"]["count"] is None
        assert manifest["code_commit"] == COMMIT and manifest["seed"] == 20261126
        assert manifest["seed_approval"]["approved_on"] == "2026-11-27" and "provisional" not in manifest


def test_the_fingerprint_covers_the_sorted_input_ids(tmp_path: Path) -> None:
    result = build(tmp_path)
    ids = [f"g{n}" for n in range(120)]
    assert result["goemotions"]["input_ids_sha256"] == sorted_ids_sha256(reversed(ids))
    assert result["goemotions"]["input_id_count"] == 120


def test_only_the_privacyalign_manifest_has_strata_and_presented_order(tmp_path: Path) -> None:
    result = build(tmp_path)
    assert "presented_order" not in result["goemotions"] and result["goemotions"]["strata_used"] == []
    pa = result["privacyalign"]
    assert pa["strata_used"] == ["pair_family"] and set(pa["presented_order"]) == set(pa["case_keys"])
    strata = read_task_sample(tmp_path / "samples" / "privacyalign" / "sampling-v1" / "task_sample.json").strata
    counts = presented_order_counts(pa, strata)
    assert all(c == {SWAPPED: 15, ORIGINAL: 15} for c in counts.values()) and len(counts) == 3


def test_regeneration_is_byte_identical_and_only_ids_are_written(tmp_path: Path) -> None:
    first = build(tmp_path)
    again = build(tmp_path / "second")
    assert {k: manifest_bytes(v) for k, v in first.items()} == {k: manifest_bytes(v) for k, v in again.items()}
    assert all(p.read_bytes()[:3] != b"\xef\xbb\xbf" for p in (tmp_path / "out").rglob("m1.json"))


def test_the_commit_is_read_from_a_loose_or_packed_reference(tmp_path: Path) -> None:
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "packed-refs").write_text(f"# pack\n{COMMIT} refs/heads/main\n", encoding="utf-8")
    assert read_git_commit(git) == COMMIT
    (git / "refs" / "heads" / "main").write_text("b" * 40 + "\n", encoding="utf-8")
    assert read_git_commit(git) == "b" * 40
    (git / "HEAD").write_text("not-a-commit", encoding="utf-8")
    with pytest.raises(SelectionError):
        read_git_commit(git)
