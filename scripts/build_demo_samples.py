"""Write the constructed demonstration bundle and the dossier test fixtures from the sample builders.

Usage: python scripts/build_demo_samples.py

Targets, and nothing else:
- data/demo_samples/       sample dossiers S01 to S25, decision files D01 to D04, import results, manifest.json
- tests/fixtures/dossiers/ invalid dossiers (I01, I03 to I25), decision files D05 to D15M, the S06 variant, manifest.json

All content is fictional constructed demonstration data. A file is written only when its bytes differ.
The script refuses to run on a folder that is not the repository root of this project.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from annotation_autopsy.app.import_result import import_result_from_dict  # noqa: E402
from annotation_autopsy.report.constructed_samples import PROVENANCE_STATEMENT, serialise, sha256_hex  # noqa: E402
from annotation_autopsy.report.sample_dossiers import SAMPLES, sample  # noqa: E402
from annotation_autopsy.report.sample_fixtures import DECISION_SAMPLES, IMPORT_RESULTS, INVALID_FIXTURES, s06_variant_bytes  # noqa: E402

BUNDLE = Path("data") / "demo_samples"
FIXTURES = Path("tests") / "fixtures" / "dossiers"
TARGETS = (BUNDLE, FIXTURES)
ROOT_MARKER = Path(".kiro") / "specs" / "investigation-app" / "design.md"


class BuildError(Exception):
    """The bundle was not written."""


def _manifest(entries: list[dict[str, object]]) -> bytes:
    return serialise({"data_provenance": {"kind": "constructed_demonstration", "statement": PROVENANCE_STATEMENT}, "files": entries})


def planned_files() -> dict[Path, bytes]:
    """Every file of both targets, as relative path and exact bytes."""
    files: dict[Path, bytes] = {}
    bundle: list[dict[str, object]] = []
    fixtures: list[dict[str, object]] = []

    for sample_id in SAMPLES:
        obj = sample(sample_id)
        data = serialise(obj)
        rel = Path("dossiers") / f"{sample_id}.dossier.json"
        files[BUNDLE / rel] = data
        bundle.append({"kind": "dossier", "sample_id": sample_id, "path": rel.as_posix(), "sha256": sha256_hex(data), "task_id": obj["case"]["task_id"], "annotation_id": obj["case"]["annotation_id"], "dossier_id": obj["dossier_id"]})

    for name, build in IMPORT_RESULTS.items():
        raw = build()
        import_result_from_dict(raw)  # refuse to write an import result that breaks the contract
        data = serialise(raw)
        rel = Path("import") / f"{name}.import.json"
        files[BUNDLE / rel] = data
        bundle.append({"kind": "import", "sample_id": name, "path": rel.as_posix(), "sha256": sha256_hex(data)})

    for d in DECISION_SAMPLES:
        data = d.content()
        name = f"{d.decision_id}.decision.json"
        entry: dict[str, object] = {"kind": "decision", "sample_id": d.sample_id, "paired_dossier": d.paired_dossier, "expected": d.expected, "sha256": sha256_hex(data)}
        if d.committed_in_bundle:
            rel = Path("decisions") / name
            files[BUNDLE / rel] = data
            bundle.append({**entry, "path": rel.as_posix()})
        else:
            rel = Path("decisions") / name
            files[FIXTURES / rel] = data
            fixtures.append({**entry, "path": rel.as_posix()})

    for fixture in INVALID_FIXTURES:
        if not fixture.committed:
            continue
        data = fixture.build()
        rel = Path("invalid") / f"{fixture.fixture_id}.dossier.json"
        files[FIXTURES / rel] = data
        fixtures.append({"kind": "invalid_dossier", "sample_id": fixture.fixture_id, "path": rel.as_posix(), "sha256": sha256_hex(data), "rules": list(fixture.rules), "error_view": fixture.error_view})

    variant = s06_variant_bytes()
    files[FIXTURES / "S06-variant.dossier.json"] = variant
    fixtures.append({"kind": "dossier_variant", "sample_id": "S06-variant", "path": "S06-variant.dossier.json", "sha256": sha256_hex(variant)})

    files[BUNDLE / "manifest.json"] = _manifest(bundle)
    files[FIXTURES / "manifest.json"] = _manifest(fixtures)
    return files


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def build(root: Path) -> list[Path]:
    """Write the planned files under ``root``. Returns the relative paths that changed."""
    if not (root / ROOT_MARKER).is_file():
        raise BuildError(f"{root} is not the repository root of this project; nothing was written")
    changed: list[Path] = []
    for rel, data in planned_files().items():
        if not any(rel.is_relative_to(target) for target in TARGETS):
            raise BuildError(f"refusing to write outside the target folders: {rel}")
        target = root / rel
        if target.is_file() and target.read_bytes() == data:
            continue
        _write(target, data)
        changed.append(rel)
    return changed


def main(argv: list[str] | None = None) -> int:
    if argv:
        print(__doc__.strip().splitlines()[2])
        return 2
    try:
        changed = build(REPO_ROOT)
    except BuildError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"{len(changed)} file(s) written" if changed else "all files are up to date")
    for rel in changed:
        print(f"  {rel.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
