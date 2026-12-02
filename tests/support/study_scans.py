"""Study separation scan over operational source (design D8 and C14).

THIS IS A CODE-REFERENCE SCAN, NOT RUNTIME ACCESS CONTROL.

It finds names and imports written in source. It cannot stop a person or a
script from opening the research-only file, and it cannot see a path built at
run time. The runtime protection is the tests of R5.12: pipeline output is
identical with the attribute file present or absent, and the loader never
reads it.

Operational source is every module under the ``annotation_autopsy`` package
root except the ``research`` package (the same definition as
``tests.support.separation.operational_modules``). The scan flags:

* any import of ``annotation_autopsy.research``, in every form;
* an import whose last component is ``study_attributes``;
* the texts ``read_study_attributes`` and ``read_demographics``;
* the DICES stem ``dices350_demographics_research_only``;
* the file-name pattern ``_attributes_research_only.csv`` and any text
  matching ``research_only.csv``.

The bare word ``research_only`` (the Field_Class value) is not flagged.
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

from tests.support.separation import (
    RESEARCH_PACKAGE,
    Violation,
    imported_names,
    module_name,
    operational_modules,
)

STUDY_MODULE = "study_attributes"
STUDY_FORBIDDEN_TEXT: tuple[str, ...] = (
    "read_study_attributes",
    "read_demographics",
    "dices350_demographics_research_only",
    "_attributes_research_only.csv",
    "research_only.csv",
)


def _is_research_import(name: str) -> bool:
    return name == RESEARCH_PACKAGE or name.startswith(RESEARCH_PACKAGE + ".")


def _import_reason(name: str) -> str | None:
    if _is_research_import(name):
        return f"imports {name}"
    if name.rsplit(".", 1)[-1] == STUDY_MODULE:
        return f"imports {STUDY_MODULE} ({name})"
    return None


def scan_study_module(package_root: Path, path: Path) -> list[Violation]:
    module = module_name(package_root, path)
    source = path.read_text(encoding="utf-8")
    names = dict.fromkeys(imported_names(source, module, path.name == "__init__.py"))
    violations = [Violation(module, reason) for name in names if (reason := _import_reason(name))]
    violations += [Violation(module, f"mentions {text!r}") for text in STUDY_FORBIDDEN_TEXT if text in source]
    return violations


def scan_study_separation(package_root: Path) -> list[Violation]:
    """All study-separation violations in operational source under ``package_root``."""
    return [v for path in operational_modules(package_root) for v in scan_study_module(package_root, path)]


# ======================================================================================
# Static scans of design C14 (task 9.5). Every scan takes a repository root, so a planted
# violation in a temporary tree proves it works. ``Violation.module`` holds the repository-
# relative path. These are syntax-tree scans (plus two text scans). A module name, path or
# environment name built at run time is not seen; runtime tests cover that gap.
# ======================================================================================

PACKAGE = "src/annotation_autopsy"
SRC_AND_SCRIPTS = ("src", "scripts")
ALL_CODE = ("src", "scripts", "tests")
STUDY_PACKAGE = f"{PACKAGE}/ingest/study"

NETWORK_RESTRICTED = (
    "urllib.request", "urllib.error", "urllib3", "http.client", "requests", "httpx", "aiohttp", "socket", "ssl",
)
NETWORK_NEVER = ("ssl", "socket", "http.client")
NETWORK_ALLOWED_FILES = ("scripts/fetch_study.py", "scripts/download_dices.py", "scripts/model_transport.py")
FETCH_STUDY_IMPORTERS = ("scripts/pin_study.py", "scripts/download_study.py")
URLLIB_TEST_ALLOWED = ("tests/study/test_fetch_study.py", "tests/test_download.py")
URLTEXT_FILE = f"{STUDY_PACKAGE}/urltext.py"
AI_LIBRARIES = (
    "openai", "anthropic", "google.generativeai", "google.genai", "google.ai", "google.cloud.aiplatform",
    "vertexai", "cohere", "mistralai", "langchain", "litellm", "ollama", "groq", "replicate",
)
IMAGE_LIBRARIES = ("PIL", "cv2", "imageio", "skimage", "pytesseract", "wand", "pyvips", "easyocr")
ARCHIVE_LIBRARIES = ("zipfile", "gzip", "bz2", "lzma", "zlib", "py7zr", "rarfile", "patoolib", "libarchive", "pyunpack")
# The JSON-lines reader alone may decompress ONE gzip-compressed file (format jsonl.gz, R15.9). This is stream
# decompression of a single file, not archive reading; every other module importing gzip or zlib is still flagged.
GZIP_STREAM_READER = "src/annotation_autopsy/ingest/study/tabular.py"
GZIP_STREAM_LIBRARIES = ("gzip", "zlib")
HELD_OUT_NAME = "autopsy" + "-heldout"  # built from two parts so this file does not name the folder
HELD_OUT_TEXT_SUFFIXES = (".py", ".md", ".json", ".txt", ".csv", ".ini", ".toml", ".yml", ".yaml")
HELD_OUT_DATA_FOLDERS = ("data/study_datasets", "data/samples", "data/simulated/plans")
RECORD_NAMES = ("hash_record.json", "split_generation_record.json", "sample_generation_record.json")
RECORD_NAME_FILES = (f"{STUDY_PACKAGE}/paths.py", f"{STUDY_PACKAGE}/records.py")
READ_RECORD_FILES = (
    f"{STUDY_PACKAGE}/generation.py", f"{STUDY_PACKAGE}/splitting_input.py", f"{STUDY_PACKAGE}/records.py",
)
SIMULATION_FOLDER = f"{PACKAGE}/simulation"
SIMULATION_FORBIDDEN_IMPORTS = ("annotation_autopsy.ingest", "annotation_autopsy.reference", "annotation_autopsy.research")
SIMULATION_FORBIDDEN_PATH_TEXT = (
    "data/raw", "data\\raw", "data/processed", "data\\processed", "data/study_datasets", "data\\study_datasets",
)
VIDEO_MODULE = "annotation_autopsy.simulation.video"
TIMING_COLUMN_NAMES = ("timing_value", "timing_unit", "timing_meaning", "shared.timing_value")
# simulation/timing.py names the columns of the simulated records, which design C11 fixes; the simulator may not
# import the study package (scan_simulator_isolation), and the Stage 5 detectors read the records through it.
TIMING_COLUMN_FILES = (
    f"{STUDY_PACKAGE}/tables.py", f"{STUDY_PACKAGE}/loader.py", f"{STUDY_PACKAGE}/timing.py", f"{PACKAGE}/simulation/timing.py",
)
GOVERNED_BASENAMES = ("notice", "notice.md", "readme", "readme.md", "structure.md", "dataset_record.json")
STUDY_SCRIPT_GLOBS = ("*_study*.py", "build_dices_split.py")
URL_CHECK_NAMES = ("https_url_problem", "pin_url_problems")
KEY_LIKE_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"""(?i)\b(api[_-]?key|secret|access[_-]?token)\s*=\s*["'][A-Za-z0-9_\-]{16,}["']"""),
)
ENV_KEY_NAME = re.compile(r"(?i)(^|_)(api_key|secret_key|access_token)$")


def _under(name: str, prefixes: tuple[str, ...] | list[str]) -> str | None:
    """The prefix ``name`` is equal to or below (``a.b`` is below ``a``), or ``None``."""
    return next((p for p in prefixes if name == p or name.startswith(p + ".")), None)


def code_files(root: Path, folders: tuple[str, ...] = ALL_CODE) -> list[tuple[str, Path]]:
    """Sorted ``(relative posix path, path)`` of every ``.py`` file under the folders of ``root``."""
    found = [
        (path.relative_to(root).as_posix(), path)
        for folder in folders
        if (root / folder).is_dir()
        for path in (root / folder).rglob("*.py")
        if "__pycache__" not in path.parts
    ]
    return sorted(found)


def _module_of(root: Path, path: Path) -> tuple[str, bool]:
    package_root = root / PACKAGE
    if package_root in path.parents:
        return module_name(package_root, path), path.name == "__init__.py"
    return path.stem, False


def _imports(root: Path, path: Path) -> list[str]:
    module, is_package = _module_of(root, path)
    return list(dict.fromkeys(imported_names(path.read_text(encoding="utf-8"), module, is_package)))


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"))


def _strings(node: ast.AST) -> Iterator[str]:
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            yield child.value


def _call_name(call: ast.Call) -> str:
    func = call.func
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""


def scan_network_imports(root: Path) -> list[Violation]:
    """Network modules only in the two allowed scripts; ssl, socket and http.client nowhere; fetch_study importers."""
    out: list[Violation] = []
    for rel, path in code_files(root, SRC_AND_SCRIPTS):
        for name in _imports(root, path):
            if _under(name, NETWORK_NEVER):
                out.append(Violation(rel, f"imports {name} (never allowed, not even in the fetch script)"))
            elif _under(name, NETWORK_RESTRICTED) and rel not in NETWORK_ALLOWED_FILES:
                out.append(Violation(rel, f"imports {name} outside the allowed fetch scripts"))
            elif name.rsplit(".", 1)[-1] == "fetch_study" and rel not in FETCH_STUDY_IMPORTERS and rel != "scripts/fetch_study.py":
                out.append(Violation(rel, "imports fetch_study (only pin_study.py and download_study.py may)"))
    return out


def scan_urllib_in_tests(root: Path) -> list[Violation]:
    """``urllib.request`` and ``urllib.error`` in tests only in the two listed files."""
    return [
        Violation(rel, f"imports {name}")
        for rel, path in code_files(root, ("tests",))
        if rel not in URLLIB_TEST_ALLOWED
        for name in _imports(root, path)
        if _under(name, ("urllib.request", "urllib.error"))
    ]


def scan_urltext(root: Path) -> list[Violation]:
    """``urltext.py`` imports only the standard library and, of urllib, only ``urllib.parse`` (R15.12)."""
    path = root / URLTEXT_FILE
    if not path.is_file():
        return [Violation(URLTEXT_FILE, "file is missing")]
    out: list[Violation] = []
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.ImportFrom) and node.level:
            out.append(Violation(URLTEXT_FILE, "relative import (a project module)"))
        names = (
            [a.name for a in node.names] if isinstance(node, ast.Import)
            else [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names] if isinstance(node, ast.ImportFrom) and not node.level
            else []
        )
        for name in names:
            if name.split(".")[0] not in sys.stdlib_module_names:
                out.append(Violation(URLTEXT_FILE, f"imports {name}, which is not in the standard library"))
            elif name == "urllib" and isinstance(node, ast.Import):
                out.append(Violation(URLTEXT_FILE, "imports bare urllib"))
            elif name.split(".")[0] == "urllib" and name != "urllib" and not _under(name, ("urllib.parse",)):
                out.append(Violation(URLTEXT_FILE, f"imports {name}; only urllib.parse is allowed"))
    return out


def scan_ai_libraries(root: Path) -> list[Violation]:
    return [
        Violation(rel, f"imports {name}")
        for rel, path in code_files(root)
        for name in _imports(root, path)
        if _under(name, AI_LIBRARIES)
    ]


def scan_env_and_keys(root: Path) -> list[Violation]:
    """No ``.env`` read, no dotenv import, no key-like text, no API-key environment name (R15.7)."""
    out: list[Violation] = []
    for rel, path in code_files(root, SRC_AND_SCRIPTS):
        if any(_under(n, ("dotenv",)) for n in _imports(root, path)):
            out.append(Violation(rel, "imports dotenv"))
        out += [
            Violation(rel, f"names the file {s!r}")
            for s in dict.fromkeys(_strings(_tree(path)))
            if s.replace("\\", "/").rsplit("/", 1)[-1] == ".env"
        ]
        out += [
            Violation(rel, f"names the key variable {s!r}")
            for s in dict.fromkeys(_strings(_tree(path)))
            if ENV_KEY_NAME.search(s) and re.fullmatch(r"[A-Z0-9_]+", s)
        ]
        source = path.read_text(encoding="utf-8")
        out += [Violation(rel, "contains key-like text") for pattern in KEY_LIKE_PATTERNS if pattern.search(source)]
    return out


def scan_held_out_name(root: Path) -> list[Violation]:
    """No code, test, study document or sample file names the held-out folder (R15.4, R15.5, R15.10)."""
    files = [(rel, path) for rel, path in code_files(root)]
    for folder in HELD_OUT_DATA_FOLDERS:
        if (root / folder).is_dir():
            files += [
                (p.relative_to(root).as_posix(), p)
                for p in sorted((root / folder).rglob("*"))
                if p.is_file() and p.suffix in HELD_OUT_TEXT_SUFFIXES
            ]
    return [
        Violation(rel, "names the held-out folder")
        for rel, path in files
        if HELD_OUT_NAME in path.read_text(encoding="utf-8", errors="replace").lower()
    ]


def scan_image_libraries(root: Path) -> list[Violation]:
    return [
        Violation(rel, f"imports {name}")
        for rel, path in code_files(root)
        for name in _imports(root, path)
        if _under(name, IMAGE_LIBRARIES)
    ]


def scan_archive_libraries(root: Path) -> list[Violation]:
    """Only ``tarfile`` reads archives; no ``extract``, ``extractall`` or ``unpack_archive`` call (R15.9, R23.23).

    The one exception is ``gzip`` and ``zlib`` in the JSON-lines reader, which reads a single ``jsonl.gz`` file.
    """
    out: list[Violation] = []
    for rel, path in code_files(root, SRC_AND_SCRIPTS):
        allowed = GZIP_STREAM_LIBRARIES if rel == GZIP_STREAM_READER else ()
        out += [
            Violation(rel, f"imports {n}")
            for n in _imports(root, path)
            if _under(n, ARCHIVE_LIBRARIES) and not _under(n, allowed)
        ]
        out += [
            Violation(rel, f"calls {_call_name(c)}")
            for c in ast.walk(_tree(path))
            if isinstance(c, ast.Call) and _call_name(c) in ("extract", "extractall", "unpack_archive")
        ]
    return out


def scan_generation_records(root: Path) -> list[Violation]:
    """Record file names only in ``paths.py`` and ``records.py``; ``read_record`` only in its three modules (R12.24, R12.27)."""
    out: list[Violation] = []
    for rel, path in code_files(root, ("src",)):
        tree = _tree(path)
        if rel not in RECORD_NAME_FILES:
            out += [
                Violation(rel, f"names the record file {s!r}")
                for s in dict.fromkeys(_strings(tree))
                if s in RECORD_NAMES
            ]
        if rel in READ_RECORD_FILES:
            continue
        for node in ast.walk(tree):
            used = (
                node.id if isinstance(node, ast.Name)
                else node.attr if isinstance(node, ast.Attribute)
                else node.name if isinstance(node, ast.alias | ast.FunctionDef)
                else ""
            )
            if used == "read_record":
                out.append(Violation(rel, "uses read_record"))
                break
    return out


def scan_simulator_isolation(root: Path) -> list[Violation]:
    """The simulator imports no real loader and names no raw or processed data folder (R13.14)."""
    out: list[Violation] = []
    for rel, path in code_files(root, (SIMULATION_FOLDER,)):
        out += [
            Violation(rel, f"imports {name}")
            for name in _imports(root, path)
            if _under(name, SIMULATION_FORBIDDEN_IMPORTS)
        ]
        out += [
            Violation(rel, f"names the data path {s!r}")
            for s in dict.fromkeys(_strings(_tree(path)))
            if any(text in s for text in SIMULATION_FORBIDDEN_PATH_TEXT)
        ]
    return out


def scan_video_import(root: Path) -> list[Violation]:
    """No core module imports ``simulation.video`` (R19.1). Core is everything but the ``simulation`` package."""
    return [
        Violation(rel, f"imports {name}")
        for rel, path in code_files(root, ("src",))
        if not rel.startswith(SIMULATION_FOLDER + "/")
        for name in _imports(root, path)
        if _under(name, (VIDEO_MODULE,))
    ]


def scan_timing_columns(root: Path) -> list[Violation]:
    """The timing column names appear as string values only in ``tables.py``, ``loader.py``, ``timing.py`` (D15)."""
    return [
        Violation(rel, f"names the timing column {s!r}")
        for rel, path in code_files(root, ("src",))
        if rel not in TIMING_COLUMN_FILES
        for s in dict.fromkeys(_strings(_tree(path)))
        if s in TIMING_COLUMN_NAMES
    ]


def _module_strings(tree: ast.Module) -> dict[str, str]:
    return {
        target.id: node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def _names_governed(text: str) -> bool:
    parts = text.replace("\\", "/").lower().split("/")
    return parts[-1] in GOVERNED_BASENAMES or "steering" in parts


def _is_write_call(call: ast.Call) -> bool:
    name = _call_name(call)
    if "write" in name.lower() or name in ("replace", "rename", "copyfile", "copy2", "move"):
        return True
    if name != "open":
        return False
    # ``open(path, mode)`` and ``Path.open(mode)``: the mode is among the first two positional arguments.
    modes = [s for a in call.args[:2] for s in _strings(a)]
    modes += [s for k in call.keywords if k.arg == "mode" for s in _strings(k.value)]
    return any(re.fullmatch(r"[rwaxbt+]+", m) and re.search(r"[wax+]", m) for m in modes)


def scan_governed_writers(root: Path) -> list[Violation]:
    """No write call whose target names NOTICE, README, a steering file, ``structure.md`` or ``dataset_record.json`` (R1.9, R18).

    Judges ``src/`` and ``scripts/``. Tests write fixtures of these names into temporary folders and
    are not scanned. A target held in a variable that is not a module-level text constant is not seen.
    """
    out: list[Violation] = []
    for rel, path in code_files(root, SRC_AND_SCRIPTS):
        tree = _tree(path)
        constants = _module_strings(tree) if isinstance(tree, ast.Module) else {}
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and _is_write_call(n)):
            texts = list(_strings(call))
            texts += [constants[n.id] for n in ast.walk(call) if isinstance(n, ast.Name) and n.id in constants]
            hit = next((t for t in texts if _names_governed(t)), None)
            if hit is not None:
                out.append(Violation(rel, f"writes a governed document ({hit!r})"))
    return out


def study_scripts(root: Path) -> list[tuple[str, Path]]:
    return sorted({(rel, p) for rel, p in code_files(root, ("scripts",)) if any(Path(rel).match(g) for g in STUDY_SCRIPT_GLOBS)})


def scan_no_raw_dir_option(root: Path) -> list[Violation]:
    """No ``--raw-dir``-style option and no environment variable for ``data/raw/`` in a study script (R3.40)."""
    out: list[Violation] = []
    for rel, path in study_scripts(root):
        for call in (n for n in ast.walk(_tree(path)) if isinstance(n, ast.Call)):
            name = _call_name(call)
            if name == "add_argument":
                out += [
                    Violation(rel, f"option {s!r} names a raw folder")
                    for a in call.args
                    for s in _strings(a)
                    if s.startswith("-") and "raw" in s.lower()
                ]
            if name in ("getenv", "get", "environ", "putenv"):
                out += [Violation(rel, f"environment name {s!r} for a raw folder") for s in _strings(call) if "raw" in s.lower()]
        out += [
            Violation(rel, f"environment name {s!r} for a raw folder")
            for sub in ast.walk(_tree(path))
            if isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Attribute) and sub.value.attr == "environ"
            for s in _strings(sub.slice)
            if "raw" in s.lower()
        ]
    return out


def call_events(tree: ast.Module, function: str, seen: frozenset[str] = frozenset()) -> list[str]:
    """Names called by module-level ``function`` in source order, inlining module-level helpers it calls."""
    defs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    calls = sorted((n for n in ast.walk(defs[function]) if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset))
    events: list[str] = []
    for call in calls:
        name = _call_name(call)
        events.append(name)
        if name in defs and name not in seen and name != function:
            events += call_events(tree, name, seen | {function})
    return events


def scan_script_order(root: Path, rel: str, order: tuple[tuple[str, ...], ...]) -> list[Violation]:
    """In ``rel``, some function runs every group of ``order`` and its first calls follow that order (R3.40, D24)."""
    path = root / rel
    if not path.is_file():
        return [Violation(rel, "file is missing")]
    tree = _tree(path)
    assert isinstance(tree, ast.Module)
    complete = 0
    out: list[Violation] = []
    for node in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
        events = call_events(tree, node.name)
        firsts = [next((i for i, e in enumerate(events) if e in group), None) for group in order]
        if any(f is None for f in firsts):
            continue
        complete += 1
        if firsts != sorted(firsts):
            out.append(Violation(rel, f"{node.name} calls {' then '.join(g[0] for g in order)} in a different order"))
    if not complete:
        out.append(Violation(rel, "no function runs all of the required checks"))
    return out


def scan_script_orders(root: Path) -> list[Violation]:
    """``check_path_set``, then the URL check, then ``ensure_anchor`` (the anchor runs last, design D24)."""
    full = (("check_path_set",), URL_CHECK_NAMES, ("ensure_anchor",))
    return (
        scan_script_order(root, "scripts/pin_study.py", full)
        + scan_script_order(root, "scripts/download_study.py", full)
        # load_study.py reaches the two functions through the shared helpers of ``script_steps``
        + scan_script_order(root, "scripts/load_study.py", (("check_paths",), ("check_anchor",)))
    )


def scan_all(root: Path) -> list[Violation]:
    """Every C14 scan of task 9.5 over ``root``."""
    return (
        scan_network_imports(root) + scan_urllib_in_tests(root) + scan_urltext(root) + scan_ai_libraries(root)
        + scan_env_and_keys(root) + scan_held_out_name(root) + scan_image_libraries(root)
        + scan_archive_libraries(root) + scan_generation_records(root) + scan_simulator_isolation(root)
        + scan_video_import(root) + scan_timing_columns(root) + scan_governed_writers(root)
        + scan_no_raw_dir_option(root) + scan_script_orders(root)
    )
