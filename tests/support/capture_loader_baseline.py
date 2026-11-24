"""Capture loader outputs for the before-and-after comparison of a shared loader change.

Usage (from the repository root, with the project virtual environment):

    python tests/support/capture_loader_baseline.py --out <folder outside the repository>

Run it once with the unchanged code (``before``) and once with the changed code (``after``), each into its own new
folder, then compare the two folders with ``tests/support/compare_loader_baseline.py``. Two runs of the changed code
are not a valid comparison.

Each case is loaded through ``load_dataset`` into ``<out>/<case>/out`` (tables and ``load_checks.json``) and
``<out>/<case>/attrs`` (the research-only file):

* ``synthetic/<name>``: the existing synthetic fixtures, built from invented values and, for the dataset-shaped
  fixtures, the committed Field_Mapping of that dataset. Their raw files are written under ``<out>/<case>/root``.
* ``real/<dataset_id>``: PrivacyAlign, JudgmentBench and GoEmotions, loaded from the verified raw files under
  ``data/raw/<dataset_id>/`` with the committed documents. A dataset whose Pin_File or any pinned raw file is
  missing is skipped and recorded as skipped. ``data/processed/`` is never read or written, and no validation
  script runs.

CrowdSpeech is not captured: its own Field_Mapping changes with the shared change, so its outputs are expected to
differ and are checked by its own tests.

``<out>/manifest.json`` records, per case, the status (``captured``, ``skipped`` or ``error``), a reason for a skip
or an error, and the SHA-256 of every input document, so the compare helper can tell a changed input from a changed
loader. An error of a real case is recorded by exception type only, because a loader message can quote a task ID.
No cell value is printed. The process exits 1 when any case ends in ``error``, otherwise 0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _entry in (str(ROOT), str(ROOT / "src")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document  # noqa: E402
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, read_study_mapping  # noqa: E402
from annotation_autopsy.ingest.study.loader import load_dataset  # noqa: E402
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.pinning import raw_root  # noqa: E402
from tests.fixtures import study_goemotions as gx  # noqa: E402
from tests.fixtures import study_judgement_lists as jl  # noqa: E402
from tests.fixtures import study_judgmentbench as jb  # noqa: E402
from tests.fixtures import study_privacyalign as pa  # noqa: E402
from tests.fixtures import study_synthetic as fx  # noqa: E402
from tests.fixtures.study_flat_regression import build_flat_env  # noqa: E402
from tests.support.study_loader_env import COMMIT, Env, FileSpec, build_env  # noqa: E402

MANIFEST = "manifest.json"
REAL_DATASETS: tuple[str, ...] = ("privacyalign", "judgmentbench", "goemotions")
DOCUMENT_NAMES: tuple[str, ...] = ("dataset_record.json", "scope_decision.json", "pin_file.json", "field_mapping.md")
FIXTURE_MODULES: tuple[str, ...] = (
    "tests/fixtures/study_flat_regression.py", "tests/fixtures/study_synthetic.py", "tests/support/study_loader_env.py",
    "tests/fixtures/study_judgement_lists.py", "tests/fixtures/study_goemotions.py",
    "tests/fixtures/study_judgmentbench.py", "tests/fixtures/study_privacyalign.py",
)
PRIVACYALIGN_RAW_PATH = "data/privacyalign.jsonl"


@dataclass(frozen=True)
class Outcome:
    status: str
    reason: str | None
    inputs: Mapping[str, str]


# ------------------------------------------------------------------ small helpers


def sha256_of(path: Path) -> str | None:
    """SHA-256 of a file's bytes, or None when the file does not exist."""
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def attributes_name(dataset_id: str) -> str:
    return f"{dataset_id}_attributes_research_only.csv"


def dataset_folder(dataset_id: str) -> Path:
    return ROOT / "data" / "study_datasets" / dataset_id


def document_hashes(dataset_id: str) -> dict[str, str]:
    """SHA-256 of each committed document of one dataset; a missing document is recorded as ``missing``."""
    return {f"{dataset_id}/{name}": sha256_of(dataset_folder(dataset_id) / name) or "missing" for name in DOCUMENT_NAMES}


def fixture_hashes() -> dict[str, str]:
    return {name: sha256_of(ROOT / name) or "missing" for name in FIXTURE_MODULES}


def load_env(env: Env, case_dir: Path, dataset_id: str) -> None:
    env.load(output_dir=case_dir / "out", attributes_path=case_dir / "attrs" / attributes_name(dataset_id))


def committed_mapping(dataset_id: str) -> StudyMapping:
    return read_study_mapping(dataset_folder(dataset_id) / "field_mapping.md")


def committed_scope(dataset_id: str) -> ScopeDecision:
    return read_document(dataset_folder(dataset_id) / "scope_decision.json", ScopeDecision)


def committed_record(dataset_id: str) -> DatasetRecord:
    return read_document(dataset_folder(dataset_id) / "dataset_record.json", DatasetRecord)


# ------------------------------------------------------------------ document-shaped synthetic environments


def synthetic_scope(draft: ScopeDecision) -> ScopeDecision:
    """The collected files of a committed Scope_Decision with path, group, format, delimiter and model_id kept."""
    files = [
        fx.scope_file_data(path=f.path, group=f.group, format=f.format, delimiter=f.delimiter, model_id=f.model_id)
        for f in draft.files
        if f.role == "collect"
    ]
    return fx.scope_decision(files=files, audio_policy=draft.audio_policy)


def document_env(root: Path, dataset_id: str, texts: Mapping[str, str], record: DatasetRecord) -> Env:
    """Raw files under ``root``, a commit Pin_File over them and the dataset's committed mapping and scope layout."""
    paths = StudyPaths(root)
    entries = []
    for path, text in texts.items():
        body = text.encode("utf-8")
        target = paths.raw_dir(dataset_id).joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                         revision=COMMIT, identifiers=[], unclassified=[]))
    pin = fx.pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries)
    scope = synthetic_scope(committed_scope(dataset_id))
    return Env(root, paths, committed_mapping(dataset_id), record, scope, pin, dataset_id)


# ------------------------------------------------------------------ synthetic cases


def case_flat_regression(case_dir: Path) -> None:
    load_env(build_flat_env(case_dir / "root"), case_dir, "flatreg")


def case_toy(case_dir: Path) -> None:
    load_env(build_env(case_dir / "root"), case_dir, "toy")


def case_judgement_list_source_ids(case_dir: Path) -> None:
    load_env(jl.build_jl_env(case_dir / "root"), case_dir, jl.DATASET_ID)


def case_judgement_list_derived_ids(case_dir: Path) -> None:
    records = [
        jl.parent_json(jl.q("doc#1 a"), jl.list_json([jl.derived_element("w1"), jl.derived_element("w2", label=jl.q("drop"))])),
        jl.parent_json(jl.q("doc2"), "[]", topic='"kites"'),
        jl.parent_json(jl.q("7"), jl.list_json([jl.derived_element("w1")]), topic='"boats"'),
    ]
    mapping = jl.jl_mapping(jl.jl_group(element_ids=False))
    load_env(jl.build_jl_env(case_dir / "root", records, mapping=mapping), case_dir, jl.DATASET_ID)


def case_privacyalign_shaped(case_dir: Path) -> None:
    records = jl.pa_records(fx.privacyalign_nested_items([2, 0, 1, 3]))
    load_env(jl.build_pa_env(case_dir / "root", records), case_dir, jl.PA_DATASET_ID)


def case_goemotions_documents(case_dir: Path) -> None:
    record = fx.dataset_record(dataset_id=gx.DATASET_ID, timing=[])
    load_env(document_env(case_dir / "root", gx.DATASET_ID, gx.files(), record), case_dir, gx.DATASET_ID)


def case_judgmentbench_documents(case_dir: Path) -> None:
    timing = [t.model_dump(mode="json") for t in committed_record(jb.DATASET_ID).timing]
    record = fx.dataset_record(dataset_id=jb.DATASET_ID, timing=timing)
    load_env(document_env(case_dir / "root", jb.DATASET_ID, jb.FILES, record), case_dir, jb.DATASET_ID)


def case_privacyalign_documents(case_dir: Path) -> None:
    text = pa.source_jsonl(pa.source_records(pa.all_six_items()))
    files = [FileSpec(PRIVACYALIGN_RAW_PATH, "main", text, "jsonl", None)]
    env = build_env(case_dir / "root", dataset_id=pa.DATASET_ID, mapping=committed_mapping("privacyalign"),
                    files=files, timing=[])
    load_env(env, case_dir, pa.DATASET_ID)


SYNTHETIC_CASES: dict[str, tuple[Callable[[Path], None], tuple[str, ...]]] = {
    "flat_regression": (case_flat_regression, ()),
    "toy": (case_toy, ()),
    "judgement_list_source_ids": (case_judgement_list_source_ids, ()),
    "judgement_list_derived_ids": (case_judgement_list_derived_ids, ()),
    "privacyalign_shaped": (case_privacyalign_shaped, ()),
    "goemotions_documents": (case_goemotions_documents, ("goemotions",)),
    "judgmentbench_documents": (case_judgmentbench_documents, ("judgmentbench",)),
    "privacyalign_documents": (case_privacyalign_documents, ("privacyalign",)),
}


def run_synthetic(name: str, case_dir: Path) -> Outcome:
    run, datasets = SYNTHETIC_CASES[name]
    inputs = {**fixture_hashes(), **{k: v for d in datasets for k, v in document_hashes(d).items()}}
    try:
        run(case_dir)
    except Exception as error:  # a failed case is recorded, never hidden
        return Outcome("error", f"{type(error).__name__}: {error}", inputs)
    return Outcome("captured", None, inputs)


# ------------------------------------------------------------------ real cases


def missing_raw(dataset_id: str, pin: PinFile) -> int:
    """Number of pinned raw files that are absent."""
    base = raw_root(StudyPaths(ROOT), dataset_id, pin)
    return sum(1 for e in pin.entries if not base.joinpath(*e.path.split("/")).is_file())


def run_real(dataset_id: str, case_dir: Path) -> Outcome:
    inputs = document_hashes(dataset_id)
    pin_path = dataset_folder(dataset_id) / "pin_file.json"
    if not pin_path.is_file():
        return Outcome("skipped", "no committed Pin_File", inputs)
    try:
        pin = read_document(pin_path, PinFile)
        absent = missing_raw(dataset_id, pin)
        if absent:
            return Outcome("skipped", f"{absent} pinned raw file(s) missing under data/raw/{dataset_id}/", inputs)
        load_dataset(StudyPaths(ROOT), dataset_id, committed_mapping(dataset_id), committed_record(dataset_id),
                     committed_scope(dataset_id), pin, output_dir=case_dir / "out",
                     attributes_path=case_dir / "attrs" / attributes_name(dataset_id))
    except Exception as error:  # type only: a real-data message can quote a task ID
        return Outcome("error", type(error).__name__, inputs)
    return Outcome("captured", None, inputs)


# ------------------------------------------------------------------ command line


def check_out(out: Path) -> str | None:
    """A problem with the output folder, or None. It must be new or empty and lie outside the repository."""
    resolved = out.resolve()
    if resolved == ROOT or ROOT in resolved.parents:
        return "the --out folder must lie outside the repository (real outputs hold real text and worker IDs)"
    if resolved.exists() and (not resolved.is_dir() or any(resolved.iterdir())):
        return "the --out folder exists and is not empty; use a new folder for every capture"
    return None


def capture(out: Path) -> dict[str, Outcome]:
    outcomes: dict[str, Outcome] = {}
    for name in SYNTHETIC_CASES:
        outcomes[f"synthetic/{name}"] = run_synthetic(name, out / "synthetic" / name)
    for dataset_id in REAL_DATASETS:
        outcomes[f"real/{dataset_id}"] = run_real(dataset_id, out / "real" / dataset_id)
    return outcomes


def write_manifest(out: Path, outcomes: Mapping[str, Outcome]) -> None:
    cases = {k: {"status": o.status, "reason": o.reason, "inputs": dict(sorted(o.inputs.items()))} for k, o in outcomes.items()}
    text = json.dumps({"schema_version": 1, "cases": cases}, indent=2, sort_keys=True) + "\n"
    (out / MANIFEST).write_text(text, encoding="utf-8", newline="\n")


def report(outcomes: Mapping[str, Outcome]) -> list[str]:
    return [f"{name}: {o.status}" + (f" ({o.reason})" if o.reason else "") for name, o in outcomes.items()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture loader outputs into a new folder outside the repository.")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    problem = check_out(args.out)
    if problem:
        print(f"refused: {problem}")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    outcomes = capture(args.out)
    write_manifest(args.out, outcomes)
    print("\n".join(report(outcomes)))
    return 1 if any(o.status == "error" for o in outcomes.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
