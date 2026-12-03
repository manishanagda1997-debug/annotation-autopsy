"""Code layout of the study work (study task 22.7, R17.1).

A static scan over ``src/annotation_autopsy/`` by file path and names: every module that belongs to
the study work lies in an allowed place, and no module outside ``research/`` reads a
Research_Only_File. Code that builds a path at run time is not covered.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src" / "annotation_autopsy"
ALLOWED_PLACES = ("ingest/study/", "research/study_attributes.py", "simulation/", "reference/dices_split.py")
# The study library interface: the study modules that other features may import.
LIBRARY_INTERFACE = (
    "annotation_autopsy.ingest.study.classes",
    "annotation_autopsy.ingest.study.docs",
    "annotation_autopsy.ingest.study.field_mapping",
    "annotation_autopsy.ingest.study.gitstate",
    "annotation_autopsy.ingest.study.licence",
    "annotation_autopsy.ingest.study.sampling",
    "annotation_autopsy.ingest.study.tables",
    "annotation_autopsy.ingest.study.timing",
)
# Approved library consumers outside the study folders, one entry per module: path -> reason.
# A consumer may import only the library interface and is still scanned for research-only reads.
LIBRARY_CONSUMERS: dict[str, str] = {
    "patterns/real_data.py": "Stage 5 real-data adapters read the study Shared_Table timing columns through the study timing registry",
    "model_answers/allowlist.py": "Stage 4 Allowlists check fields against the study Field_Mapping and its classes and timing names",
    "model_answers/licence_check.py": "Stage 4 checks the study Dataset_Record licence entries before any request",
    "model_answers/mhs_mapping.py": "Stage 4 reads the committed Measuring Hate Speech mapping record as a study document",
    "model_answers/questions.py": "Stage 4 reads the committed question texts as a study document",
    "model_answers/records.py": "Stage 4 writes its run tables with the study table writer",
    "model_answers/runner.py": "Stage 4 reads the committed plan and approvals as study documents",
    "model_answers/select.py": "Stage 4 selects Cases with the study SHA-256 ordering",
    "rubric_eval/commitment.py": "Rubric evaluation checks that the committed answer sheet and commitment record are unchanged in Git with the study Git-state check",
}

DESIGN_LAYOUT_NAMES = ("study_attributes.py", "dices_split.py")
RESEARCH_ONLY_NAMES = ("read_study_attributes", "read_demographics", "_attributes_research_only", "dices350_demographics_research_only")


def _study_imports(tree: ast.AST) -> list[str]:
    """Every study module a file imports, by its full name."""
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("annotation_autopsy.ingest.study"):
            found.append(node.module)
        elif isinstance(node, ast.ImportFrom) and node.module == "annotation_autopsy.ingest" and any(a.name == "study" for a in node.names):
            found.append("annotation_autopsy.ingest.study")
        elif isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.startswith("annotation_autopsy.ingest.study")]
    return found


def _names(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, ast.alias):
            found.add(node.name.rsplit(".", 1)[-1])
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
    return found


def layout_problems(package: Path) -> list[str]:
    problems: list[str] = []
    for path in sorted(package.rglob("*.py")):
        rel = path.relative_to(package).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = _study_imports(tree)
        is_study = "study" in rel or path.name in DESIGN_LAYOUT_NAMES or bool(imports)
        if is_study and not rel.startswith(ALLOWED_PLACES):
            if rel not in LIBRARY_CONSUMERS or "study" in rel:
                problems.append(f"{rel}: study module outside the allowed places")
            else:
                problems += [f"{rel}: imports {name}, which is not in the study library interface" for name in imports if name not in LIBRARY_INTERFACE]
        if not rel.startswith("research/"):
            names = _names(tree)
            hits = [n for n in RESEARCH_ONLY_NAMES if n in names or any(n in value for value in names)]
            if hits:
                problems.append(f"{rel}: names a research-only reader or file ({hits[0]})")
    return problems


def test_the_real_package_follows_the_layout() -> None:
    assert layout_problems(PACKAGE) == []


def test_every_library_consumer_has_a_reason_and_exists() -> None:
    for rel, reason in LIBRARY_CONSUMERS.items():
        assert reason.strip(), rel
        assert (PACKAGE / rel).is_file(), f"stale entry: {rel}"


def test_a_consumer_importing_outside_the_library_interface_fails(tmp_path: Path) -> None:
    _plant(tmp_path, "model_answers/allowlist.py", "from annotation_autopsy.ingest.study.loader import load_dataset\n")
    assert layout_problems(tmp_path) == [
        "model_answers/allowlist.py: imports annotation_autopsy.ingest.study.loader, which is not in the study library interface"
    ]


def _plant(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_planted_study_module_in_a_wrong_folder_fails(tmp_path: Path) -> None:
    _plant(tmp_path, "ingest/study/loader.py", "x = 1\n")
    _plant(tmp_path, "timing/study_helper.py", "x = 1\n")
    _plant(tmp_path, "report/uses_study.py", "from annotation_autopsy.ingest.study.docs import read_document\n")
    assert layout_problems(tmp_path) == [
        "report/uses_study.py: study module outside the allowed places",
        "timing/study_helper.py: study module outside the allowed places",
    ]


def test_a_planted_research_only_reader_outside_research_fails(tmp_path: Path) -> None:
    _plant(tmp_path, "research/study_attributes.py", "def read_study_attributes() -> None: ...\n")
    _plant(tmp_path, "app/peek.py", "from annotation_autopsy.research.study_attributes import read_study_attributes\n")
    _plant(tmp_path, "app/name.py", "NAME = 'mhs" + "_attributes_research_only.csv'\n")
    assert layout_problems(tmp_path) == [
        "app/name.py: names a research-only reader or file (_attributes_research_only)",
        "app/peek.py: names a research-only reader or file (read_study_attributes)",
    ]
