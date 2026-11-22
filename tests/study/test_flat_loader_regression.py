"""Flat-loader regression (task 9.7, step 1; R9.12, R9.15).

Every file the loader writes for the fixed flat fixture must keep the SHA-256 recorded below.
The comparison is on raw file bytes, never on row counts.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from tests.fixtures.study_flat_regression import ATTRIBUTES_NAME, build_flat_env

# Recorded from commit dd50382 (the loader before Judgement_List support) and must never be
# recomputed from changed code. Keys are "output/<path>" for the output folder and
# "attributes/<path>" for the folder given as attributes_path's parent.
EXPECTED_SHA256: dict[str, str] = {
    "attributes/flatreg_attributes_research_only.csv": "729bd89e99629774c6002df737d7e68aa517b68261568fd80cfc012cf5197f27",
    "output/linked_extra.csv": "d5ca8972cafa821d244e2a88d48f568da455809428c658dd4e13334c76facf09",
    "output/linked_model_input.csv": "dc654cb8f1b24a164d22b8e51a53ee4d6b1e215ef4cebac77dfdf0af2dec36fc",
    "output/linked_task_info.csv": "73fecd5bf4c9e11f5819e47194fa17b26d01b728852f3542a379016a9c121041",
    "output/load_checks.json": "0630c9fcd46ec84d5e8c6439855eff84b105e74ff4a90207e7f726213b3945da",
    "output/model_evaluation.csv": "232a9e7fc88617f5bc1aa45966326cfebff962daf3b85b154956088e8413774d",
    "output/model_explanation.csv": "de3de43cf8cb1e322c7a0be129688229f7df336ead14f214f5ee32faf21a1b5f",
    "output/shared_table.csv": "b44ca857a0102677bd57fa46f9accd5fb7ac7c2b429f954d70fbe731b1265999",
}


def collect_hashes(output_dir: Path, attributes_dir: Path) -> dict[str, str]:
    """SHA-256 of the raw bytes of every file under both folders, subfolders included."""
    found: dict[str, str] = {}
    for prefix, folder in (("output", output_dir), ("attributes", attributes_dir)):
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                found[f"{prefix}/{path.relative_to(folder).as_posix()}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def run_flat_load(base: Path) -> dict[str, str]:
    """Load the fixture into ``base/out`` and ``base/attrs`` and return the file hashes."""
    env = build_flat_env(base / "raw")
    output_dir, attributes_dir = base / "out", base / "attrs"
    env.load(output_dir=output_dir, attributes_path=attributes_dir / ATTRIBUTES_NAME)
    return collect_hashes(output_dir, attributes_dir)


def test_flat_loader_output_files_are_byte_identical(tmp_path: Path) -> None:
    observed = run_flat_load(tmp_path)
    assert set(observed) == set(EXPECTED_SHA256)
    for name, digest in EXPECTED_SHA256.items():
        assert observed[name] == digest, name
