"""AST scans of the benchmark package: import layers, the output sink and forbidden constructs (task 5.5).

Design "Import layers" and "Static scans": an arrow of the layer table means "may import"; everything else is
forbidden. Only tools/output.py may print or touch standard output, standard error, logging, traceback or pprint.
Nothing in the package reads the environment or the home folder, runs a process, reads a config file, uses the
network, imports the research package, names a demographic field or holds an absolute-path-like string.
DisclosureRow appears only in review/agreement.py, ``Reporter.disclose`` is called only by commands/check_agreement.py and
``emit_conversation`` only by commands/show.py.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "annotation_autopsy" / "benchmark"
PREFIX = "annotation_autopsy.benchmark"

# Layer of a module (path relative to the package) -> internal modules it may import (prefixes, without PREFIX).
ALLOWED: dict[str, tuple[str, ...]] = {
    "__init__": (),
    "vocab": (),
    "tools": ("vocab", "tools"),
    "case": ("vocab", "tools.canonical", "case"),
    "plan": ("vocab", "tools", "plan"),
    # gold reaches the lock gate for the write permit and the reader (design Mechanism 2, task 18.1).
    "gold": ("vocab", "tools", "case.hidden_names", "plan", "gold", "commitment", "lock"),
    "commitment": ("vocab", "tools.canonical"),
    "lock": ("vocab", "tools.canonical", "commitment"),
    "annotation": ("vocab", "tools", "case"),
    "review": ("vocab", "tools", "case", "plan", "gold", "commitment", "lock", "annotation", "review"),
    "commands": ("",),
}
# One module-level exception: the reporting sink checks the VerifiedLock type of Reporter.disclose (Req 21.8).
EXTRA: dict[str, tuple[str, ...]] = {"tools/output.py": ("lock",)}
SINK_MODULE = "tools/output.py"
SINK_IMPORTS = ("logging", "traceback", "pprint")
FORBIDDEN_IMPORTS = ("subprocess", "configparser", "tomllib", "socket", "http", "urllib", "requests", "httpx", "ftplib",
                     "smtplib", "ssl", "annotation_autopsy.research")
FORBIDDEN_ATTRIBUTES = ("environ", "getenv", "expanduser", "home", "putenv")
DEMOGRAPHIC_NAMES = ("rater_gender", "rater_race", "rater_raw_race", "rater_age", "rater_education")
ABSOLUTE_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|/[A-Za-z0-9_.~-]|~|\\\\)")
DISCLOSURE_MODULE = "review/agreement.py"
SHOW_MODULE = "commands/show.py"
DISCLOSE_CALLER = "commands/check_agreement.py"


@dataclass(frozen=True)
class Finding:
    module: str
    reason: str


def layer_of(rel: str) -> str:
    first = rel.split("/", 1)[0]
    return first[:-3] if first.endswith(".py") else first


def _absolute(module: str | None, level: int, rel: str) -> str:
    if level == 0:
        return module or ""
    package = [PREFIX, *rel.split("/")[:-1]]
    base = package[: len(package) - (level - 1)]
    return ".".join([*base, *([module] if module else [])])


def _imports(tree: ast.AST, rel: str) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = _absolute(node.module, node.level, rel)
            names.append(base)
            names += [f"{base}.{a.name}" for a in node.names]
    return names


def _matches(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == p or name.startswith(p + ".") for p in prefixes)


def scan(package: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in sorted(package.rglob("*.py")):
        rel = path.relative_to(package).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        layer = layer_of(rel)
        allowed = ALLOWED.get(layer)
        if allowed is None:
            findings.append(Finding(rel, "module outside the layer table"))
            allowed = ()
        allowed = (*allowed, *EXTRA.get(rel, ()))
        imports = _imports(tree, rel)
        for name in imports:
            if name.startswith(PREFIX + ".") and layer != "commands":
                inner = name[len(PREFIX) + 1:]
                # "from pkg import name" also yields pkg.name; only the module part has to be allowed.
                if not any(inner == a or inner.startswith(a + ".") or a.startswith(inner + ".") or a == "" for a in allowed) \
                        and not _matches(inner.rsplit(".", 1)[0], allowed):
                    findings.append(Finding(rel, f"layer {layer} imports {inner}"))
            if _matches(name, FORBIDDEN_IMPORTS):
                findings.append(Finding(rel, f"forbidden import {name}"))
            if rel != SINK_MODULE and _matches(name, SINK_IMPORTS):
                findings.append(Finding(rel, f"output sink import {name}"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "print" and rel != SINK_MODULE:
                findings.append(Finding(rel, "print"))
            if isinstance(node, ast.Attribute):
                if node.attr in ("stdout", "stderr", "__stdout__", "__stderr__") and rel != SINK_MODULE:
                    findings.append(Finding(rel, f"sys.{node.attr}"))
                if node.attr in FORBIDDEN_ATTRIBUTES:
                    findings.append(Finding(rel, f"forbidden attribute {node.attr}"))
            if isinstance(node, ast.Name) and node.id in FORBIDDEN_ATTRIBUTES:
                findings.append(Finding(rel, f"forbidden name {node.id}"))
            if isinstance(node, ast.alias) and node.name in FORBIDDEN_ATTRIBUTES:
                findings.append(Finding(rel, f"forbidden name {node.name}"))
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if any(d in node.value for d in DEMOGRAPHIC_NAMES):
                    findings.append(Finding(rel, "demographic field name"))
                if ABSOLUTE_PATH.match(node.value):
                    findings.append(Finding(rel, "absolute-path-like string"))
            if isinstance(node, ast.Attribute) and node.attr == "emit_conversation" and rel != SHOW_MODULE:
                findings.append(Finding(rel, "emit_conversation outside commands/show.py"))
            if isinstance(node, ast.Attribute) and node.attr == "disclose" and rel not in (DISCLOSE_CALLER, SINK_MODULE):
                findings.append(Finding(rel, "disclose outside commands/check_agreement.py"))
            if isinstance(node, (ast.Name, ast.Attribute)) and rel != DISCLOSURE_MODULE:
                ident = node.id if isinstance(node, ast.Name) else node.attr
                if ident == "DisclosureRow":
                    findings.append(Finding(rel, "DisclosureRow outside review/agreement.py"))
        for name in imports:
            if name.endswith(".DisclosureRow") and rel != DISCLOSURE_MODULE:
                findings.append(Finding(rel, "DisclosureRow outside review/agreement.py"))
    return sorted(set(findings), key=lambda f: (f.module, f.reason))


def test_the_benchmark_package_passes_every_scan() -> None:
    assert scan(PACKAGE) == []


def test_every_existing_module_has_a_layer() -> None:
    assert {layer_of(p.relative_to(PACKAGE).as_posix()) for p in PACKAGE.rglob("*.py")} <= set(ALLOWED)


# ---------------------------------------------------------------- the scan is not vacuous


def _planted(tmp_path: Path, rel: str, source: str) -> list[Finding]:
    root = tmp_path / "benchmark"
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(source, encoding="utf-8")
    return scan(root)


@pytest.mark.parametrize(("rel", "source", "reason"), [
    ("tools/x.py", "from annotation_autopsy.benchmark.gold.schema import GoldKey\n", "layer tools imports gold.schema"),
    ("case/x.py", "from annotation_autopsy.benchmark.tools.output import Reporter\n", "layer case imports tools.output"),
    ("case/y.py", "from ..gold import store\n", "layer case imports gold"),
    ("commitment.py", "from annotation_autopsy.benchmark import case\n", "layer commitment imports case"),
    ("lock.py", "import annotation_autopsy.benchmark.gold.store\n", "layer lock imports gold.store"),
    ("plan/x.py", "print('x')\n", "print"),
    ("plan/x.py", "import sys\nsys.stderr.write('x')\n", "sys.stderr"),
    ("plan/x.py", "import logging\n", "output sink import logging"),
    ("gold/x.py", "import os\nos.environ.get('A')\n", "forbidden attribute environ"),
    ("gold/x.py", "from os import getenv\n", "forbidden name getenv"),
    ("gold/x.py", "from pathlib import Path\nPath.home()\n", "forbidden attribute home"),
    ("gold/x.py", "import subprocess\n", "forbidden import subprocess"),
    ("gold/x.py", "import urllib.request\n", "forbidden import urllib.request"),
    ("gold/x.py", "from annotation_autopsy.research import demographics\n", "forbidden import annotation_autopsy.research"),
    ("plan/x.py", "COLUMN = 'rater_' + 'x'\nOTHER = 'rater_age'\n", "demographic field name"),
    ("plan/x.py", "WHERE = 'C:\\\\data'\n", "absolute-path-like string"),
    ("plan/x.py", "WHERE = '/home/x'\n", "absolute-path-like string"),
    ("plan/x.py", "WHERE = '~/x'\n", "absolute-path-like string"),
    ("review/answers.py", "from annotation_autopsy.benchmark.review.agreement import DisclosureRow\n", "DisclosureRow outside review/agreement.py"),
    ("extra.py", "X = 1\n", "module outside the layer table"),
    ("commands/build.py", "def f(r):\n    r.emit_conversation(1, 'a', 'b')\n", "emit_conversation outside commands/show.py"),
    ("commands/seal_split.py", "def f(r, lock):\n    r.disclose(lock, [])\n", "disclose outside commands/check_agreement.py"),
    ("tools/cli.py", "from annotation_autopsy.benchmark.lock import VerifiedLock\n", "layer tools imports lock"),
])
def test_a_planted_violation_is_found(tmp_path: Path, rel: str, source: str, reason: str) -> None:
    assert Finding(rel, reason) in _planted(tmp_path, rel, source)


@pytest.mark.parametrize(("rel", "source"), [
    ("tools/x.py", "from annotation_autopsy.benchmark.vocab import CaseId\n"),
    ("case/x.py", "from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes\n"),
    ("gold/x.py", "from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES\n"),
    ("gold/y.py", "from annotation_autopsy.benchmark.plan import families\n"),
    ("lock.py", "from annotation_autopsy.benchmark.commitment import verify_commitment\n"),
    ("review/agreement.py", "from dataclasses import dataclass\n@dataclass\nclass DisclosureRow:\n    case_id: str\n"),
    ("commands/x.py", "from annotation_autopsy.benchmark.gold.store import read_gold_key\n"),
    ("tools/output.py", "import sys\nprint('x')\nsys.stdout.write('x')\n"),
    ("tools/output.py", "from annotation_autopsy.benchmark.lock import VerifiedLock\n"),
    ("plan/x.py", "SEP = '/'\nRULE = r'\\b\\d+\\.\\d+'\n"),
])
def test_allowed_code_is_not_flagged(tmp_path: Path, rel: str, source: str) -> None:
    assert _planted(tmp_path, rel, source) == []
