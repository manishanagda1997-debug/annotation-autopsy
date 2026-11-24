"""Task 5.6: the dossier provider interface and the sample provider."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from annotation_autopsy.app import provider as provider_module
from annotation_autopsy.app.import_result import import_result_from_dict
from annotation_autopsy.app.provider import DossierProvider, ProviderError, SampleProvider

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "data" / "demo_samples"
IMPORT = import_result_from_dict(json.loads((BUNDLE / "import" / "demo.import.json").read_text(encoding="utf-8")))


def test_sample_provider_returns_the_exact_file_bytes() -> None:
    p = SampleProvider(BUNDLE)
    assert p.get_dossier(IMPORT, "DEMO-T-001", "DEMO-A-001") == (BUNDLE / "dossiers" / "S01.dossier.json").read_bytes()
    assert p.get_dossier(IMPORT, "DEMO-T-016", None) == (BUNDLE / "dossiers" / "S16.dossier.json").read_bytes()


def test_sample_provider_unknown_case_raises_provider_error_with_plain_message() -> None:
    with pytest.raises(ProviderError, match="No dossier is available for this submission."):
        SampleProvider(BUNDLE).get_dossier(IMPORT, "DEMO-T-999", "DEMO-A-999")


def test_sample_provider_does_not_parse_or_modify_bytes(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text(json.dumps({"files": [{"kind": "dossier", "path": "x.json", "task_id": "T", "annotation_id": None}]}), encoding="utf-8")
    odd = b"\xef\xbb\xbfnot json at all\r\n"
    (tmp_path / "x.json").write_bytes(odd)
    assert SampleProvider(tmp_path).get_dossier(IMPORT, "T", None) == odd


def test_sample_provider_reports_an_unreadable_file_plainly(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text(json.dumps({"files": [{"kind": "dossier", "path": "gone.json", "task_id": "T", "annotation_id": None}]}), encoding="utf-8")
    with pytest.raises(ProviderError, match="could not be read"):
        SampleProvider(tmp_path).get_dossier(IMPORT, "T", None)


def test_provider_module_imports_no_engine_or_research_module() -> None:
    tree = ast.parse(Path(provider_module.__file__).read_text(encoding="utf-8"))
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not {m for m in modules if ".research" in m or ".engine" in m or ".evidence" in m or m.startswith(("flask", "jinja2"))}


def test_provider_interface_has_a_single_method() -> None:
    methods = [name for name in vars(DossierProvider) if not name.startswith("_")]
    assert methods == ["get_dossier"]
    assert isinstance(SampleProvider(BUNDLE), object) and callable(SampleProvider(BUNDLE).get_dossier)
