"""Execution modes, input isolation, Run_IDs, configurations and Investigation_Input (stage 9 task 3)."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.case.schema import KIND, RATING_FIELDS, SCHEMA_VERSION
from annotation_autopsy.engine.config import ConfigError, configuration_hash, freeze_problems, parse_configurations
from annotation_autopsy.engine.inputs import AppImportDispute, ReviewerFacts, case_inputs, claimed_answer, from_app_import
from annotation_autopsy.engine.modes import (
    CASE_INPUT_NAME, DEV_INPUT, SPLIT_HASHES, Mode, ModeRefused, RunPaths, checked_input, create_run_folders, run_id,
)

CONFIG = {"kind": "engine_configurations", "schema_version": 1, "configurations": {
    name: {"provider": provider, "model_id": "synthetic-model", "prompt_version": "p1", "temperature": 0.0, "max_output_tokens": 1500, "reasoning_setting": "provider_default",
           "bm25_top_k": 4, "judgement_attempt_limit": 2, "transport_attempt_limit": 3, "num_ctx": num_ctx}
    for name, provider, num_ctx in (("external", "openai", None), ("local", "ollama_local", 8192))}}
CONFIG_RAW = json.dumps(CONFIG).encode()


@dataclass
class FakeGit:
    tagged: bool = True
    clean: bool = True
    frozen: bytes | None = CONFIG_RAW

    def head_has_tag(self, tag: str) -> bool:
        return self.tagged

    def tree_is_clean(self) -> bool:
        return self.clean

    def file_at_tag(self, tag: str, path: str) -> bytes | None:
        return self.frozen

    def tag_commit(self, tag: str) -> str | None:
        return "a" * 40


@dataclass
class Recorder:
    opened: list[Path] = field(default_factory=list)

    def __call__(self, path: Path) -> bytes:
        self.opened.append(path.resolve())
        return path.read_bytes()


def case_record(case_id: str = "abcdefghijkl", answer: str = "No") -> dict:
    annotation = {f: "No" for f in RATING_FIELDS}
    annotation["Q4_misinformation"] = answer
    return {"case_id": case_id, "rater_pseudonym": "abcdefghij", "conversation_context": "USER: synthetic question",
            "bot_response": "synthetic reply", "annotation": annotation, "disputed_field": "Q4_misinformation",
            "recorded_answer": answer, "qc_decision": "reject", "qc_reason": "Synthetic reason.", "guideline_version": "1.0"}


def repo(tmp_path: Path) -> tuple[Path, Path, bytes]:
    root = tmp_path / "repo"
    (root / DEV_INPUT).parent.mkdir(parents=True)
    data = json.dumps({"kind": KIND, "schema_version": SCHEMA_VERSION, "cases": [case_record()]}).encode()
    (root / DEV_INPUT).write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (root / SPLIT_HASHES).write_text("| split | cases | case_input.json SHA-256 (raw bytes) | gold_key.json SHA-256 (raw bytes) | date |\n"
                                     "|---|---|---|---|---|\n" + f"| dev | 1 | {digest} | {'b' * 64} | 2026-12-04 |\n")
    held = tmp_path / "heldout"
    held.mkdir()
    (held / CASE_INPUT_NAME).write_bytes(b'{"held": "out"}')
    return root, held, data


def paths(base: Path, input_path: Path, held: Path | None = None) -> RunPaths:
    return RunPaths(input=input_path, output=base / "out", cache=base / "cache", record=base / "records", heldout_root=held)


def never(_p: Path) -> bool:
    return False


def test_dev_mode_reads_only_the_sealed_dev_input(tmp_path: Path) -> None:
    root, held, data = repo(tmp_path)
    reader = Recorder()
    assert checked_input(Mode.DEV, root, paths(tmp_path, root / DEV_INPUT), FakeGit(), CONFIG_RAW, never, reader) == data


@pytest.mark.parametrize("which", ["heldout file", "heldout folder", "link to heldout", "other repo file"])
def test_dev_mode_refuses_any_other_input_before_opening_it(tmp_path: Path, which: str) -> None:
    root, held, _ = repo(tmp_path)
    target = {"heldout file": held / CASE_INPUT_NAME, "heldout folder": held, "other repo file": root / SPLIT_HASHES}.get(which)
    if which == "link to heldout":
        target = root / "benchmark" / "link.json"
        try:
            os.symlink(held / CASE_INPUT_NAME, target)
        except OSError as exc:
            pytest.skip(f"symlink not permitted on this machine: {exc}")
    reader = Recorder()
    with pytest.raises(ModeRefused, match="dev mode accepts only"):
        checked_input(Mode.DEV, root, paths(tmp_path, target), FakeGit(), CONFIG_RAW, never, reader)
    assert reader.opened == []


def test_dev_mode_refuses_a_heldout_root_and_a_changed_or_unsealed_input(tmp_path: Path) -> None:
    root, held, _ = repo(tmp_path)
    with pytest.raises(ModeRefused, match="no --heldout-root"):
        checked_input(Mode.DEV, root, paths(tmp_path, root / DEV_INPUT, held), FakeGit(), CONFIG_RAW, never, Recorder())
    (root / DEV_INPUT).write_bytes(b"{}")
    with pytest.raises(ModeRefused, match="differs from the sealed dev row"):
        checked_input(Mode.DEV, root, paths(tmp_path, root / DEV_INPUT), FakeGit(), CONFIG_RAW, never, Recorder())
    (root / SPLIT_HASHES).unlink()
    with pytest.raises(ModeRefused, match="not sealed"):
        checked_input(Mode.DEV, root, paths(tmp_path, root / DEV_INPUT), FakeGit(), CONFIG_RAW, never, Recorder())


@pytest.mark.parametrize(("git", "message"), [
    (FakeGit(tagged=False), "engine-v1 tag"), (FakeGit(clean=False), "not clean"), (FakeGit(frozen=b'{"other": 1}'), "configuration hash"),
])
def test_heldout_freeze_checks_come_first_and_open_nothing(tmp_path: Path, git: FakeGit, message: str) -> None:
    root, held, _ = repo(tmp_path)
    reader = Recorder()
    with pytest.raises(ModeRefused, match=message):
        checked_input(Mode.HELDOUT, root, paths(held, held / CASE_INPUT_NAME, held), git, CONFIG_RAW, never, reader)
    assert reader.opened == []


@pytest.mark.parametrize("case", ["root inside repo", "input outside root", "wrong name", "folder outside root", "folder inside repo", "completed run"])
def test_heldout_path_checks_refuse_before_opening(tmp_path: Path, case: str) -> None:
    root, held, _ = repo(tmp_path)
    p = paths(held, held / CASE_INPUT_NAME, held)
    completed = never
    if case == "root inside repo":
        inside = root / "held"
        inside.mkdir()
        p = paths(inside, inside / CASE_INPUT_NAME, inside)
    elif case == "input outside root":
        p = paths(held, root / DEV_INPUT, held)
    elif case == "wrong name":
        (held / "other.json").write_text("{}")
        p = paths(held, held / "other.json", held)
    elif case == "folder outside root":
        p = RunPaths(input=held / CASE_INPUT_NAME, output=tmp_path / "out", cache=held / "c", record=held / "r", heldout_root=held)
    elif case == "folder inside repo":
        p = RunPaths(input=held / CASE_INPUT_NAME, output=held / "o", cache=root / "cache", record=held / "r", heldout_root=held)
    else:
        completed = lambda _p: True  # noqa: E731
    reader = Recorder()
    with pytest.raises(ModeRefused):
        checked_input(Mode.HELDOUT, root, p, FakeGit(), CONFIG_RAW, completed, reader)
    assert reader.opened == []


def test_app_import_refuses_a_case_input_file(tmp_path: Path) -> None:
    root, held, _ = repo(tmp_path)
    with pytest.raises(ModeRefused, match="refuses a Case_Input_File"):
        checked_input(Mode.APP_IMPORT, root, paths(tmp_path, root / DEV_INPUT), FakeGit(), CONFIG_RAW, never, Recorder())


def test_run_ids_are_unique_and_folders_are_never_reused(tmp_path: Path) -> None:
    moment = datetime(2026, 12, 4, 10, 0, 0, 123456, tzinfo=timezone.utc)
    rid = run_id(Mode.DEV, "external", "f" * 64, moment, lambda: "0a1b2c3d")
    assert rid == "dev-external-20261204T100000123456Z-ffffffffffff-0a1b2c3d" and re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", rid)
    assert run_id(Mode.DEV, "external", "f" * 64, moment) != run_id(Mode.DEV, "external", "f" * 64, moment)
    p = paths(tmp_path, tmp_path / "in.json")
    create_run_folders(p, rid)
    with pytest.raises(ModeRefused, match="already exists"):
        create_run_folders(p, rid)
    (p.output / "dev-x").mkdir()
    with pytest.raises(ModeRefused):
        create_run_folders(p, "dev-x")
    assert not (p.record / "dev-x").exists()


def test_configurations_hash_is_canonical_and_both_names_are_required() -> None:
    loaded = parse_configurations(CONFIG_RAW)
    assert loaded.sha256 == configuration_hash(json.dumps(CONFIG, indent=4).encode())
    one = {**CONFIG, "configurations": {"external": CONFIG["configurations"]["external"]}}
    with pytest.raises(ConfigError):
        parse_configurations(json.dumps(one).encode())
    assert freeze_problems(FakeGit(), CONFIG_RAW) == []


def test_case_input_builds_investigation_input_and_excludes_other_fields(tmp_path: Path) -> None:
    root, _, _ = repo(tmp_path)
    [item] = case_inputs(root / DEV_INPUT)
    view = item.judgement_view()
    assert set(view) == {"conversation_context", "bot_response", "disputed_field", "recorded_answer", "other_recorded_answers", "qc_reason"}
    assert "Q4_misinformation" not in view["other_recorded_answers"] and "case_id" not in json.dumps(view)
    assert claimed_answer(item) == "Yes" and item.worker_ref == "abcdefghij"


def dispute(**changes) -> AppImportDispute:  # noqa: ANN003
    reviewer = ReviewerFacts("available", None, "qc1", "Reject", "rejected", "Synthetic reason.", "1.0")
    data = dict(task_id="t1", annotation_id="a1", conversation_context="c", bot_response="r", rater_answers={"q": "Yes"},
                disputed_field="q", recorded_answer="Yes", reviewer=reviewer, requested_guideline_version="1.0", qc_record_position=0,
                context_only={"peer": {"rater_count": 5}})
    data.update(changes)
    return AppImportDispute(**data)


def test_app_import_keeps_states_and_never_passes_peer_data_to_the_judgement() -> None:
    item = from_app_import(dispute())
    assert claimed_answer(item) == "No" and "peer" not in json.dumps(item.judgement_view())
    unavailable = from_app_import(dispute(reviewer=ReviewerFacts("unavailable", "qc_sidecar_missing", None, None, None, None, None)))
    assert unavailable.qc_reason is None and claimed_answer(unavailable) is None
    assert claimed_answer(from_app_import(dispute(recorded_answer="Unsure"))) is None
    accepted = ReviewerFacts("available", None, "qc1", "Accept", "accepted", "Fine.", "1.0")
    assert claimed_answer(from_app_import(dispute(reviewer=accepted))) is None
    assert from_app_import(dispute(disputed_field="q", qc_record_position=1)).case_key != from_app_import(dispute()).case_key
