"""Static scan for network use in ``src/``, ``scripts/`` and ``tests/`` (R15.2).

The scan reads the syntax tree (not the text). It reports imports of network-capable modules in
every form (``import x``, ``from x import y``, relative, aliased, ``import_module("x")``,
``__import__("x")``), uses of such modules as attributes, calls such as ``urlopen`` or
``*.create_connection``, and process calls (``subprocess.*``, ``os.system``, ``os.popen``,
``os.exec*``, ``os.spawn*``) whose literal command text names a network tool or a git
subcommand that is not local.

Limits (it is a static scan, not a sandbox): a module name or command built at run time
(concatenation, a variable) is not seen. A process call whose git subcommand is not a literal
(for example ``["git", *args]``) is not judged. A helper that wraps ``subprocess`` (such as
``_run`` in ``scripts/make_lock.py``) is judged at its ``subprocess`` call only.
The runtime protection in tests is the ``no_real_network`` fixture in ``tests/study/conftest.py``.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
import re

NETWORK_MODULES: tuple[str, ...] = (
    "urllib.request", "urllib3", "http.client", "http.server", "socket", "socketserver", "ssl",
    "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc.client", "requests", "httpx",
    "aiohttp", "websockets", "paramiko", "pycurl", "webbrowser",
)
NETWORK_CALLS: frozenset[str] = frozenset({
    "urlopen", "create_connection", "getaddrinfo", "gethostbyname", "open_connection",
    "start_server", "create_server", "create_datagram_endpoint", "open_unix_connection",
})
NETWORK_COMMANDS: frozenset[str] = frozenset({
    "curl", "wget", "invoke-webrequest", "invoke-restmethod", "iwr", "irm", "ssh", "scp", "sftp",
    "ftp", "nc", "ncat", "telnet", "ping", "nslookup", "bitsadmin", "certutil", "pip", "pip3",
    "conda", "npm",
})
LOCAL_GIT_SUBCOMMANDS: frozenset[str] = frozenset({
    "rev-parse", "status", "diff", "log", "ls-files", "show", "check-ignore",
})
PROCESS_CALLS: frozenset[str] = frozenset({
    "subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call",
    "subprocess.check_output", "subprocess.getoutput", "subprocess.getstatusoutput",
    "os.system", "os.popen",
})
PROCESS_PREFIXES: tuple[str, ...] = ("os.exec", "os.spawn", "os.posix_spawn")
IMPORT_FUNCTIONS: frozenset[str] = frozenset({"import_module", "__import__", "find_spec"})

URLLIB_REQUEST_ALLOWED_FILES: tuple[str, ...] = (
    "scripts/download_dices.py",
    "scripts/fetch_study.py",
    "scripts/model_transport.py",
)
URLLIB_REQUEST_NAMES: frozenset[str] = frozenset({"urllib.request", "urlopen"})
FETCH_STUDY_IMPORTERS: tuple[str, ...] = ("scripts/pin_study.py", "scripts/download_study.py")
# Test files that import a network-related module (found by this scan; nothing else is listed).
NETWORK_IMPORT_ALLOWED_TESTS: tuple[str, ...] = (
    "tests/study/conftest.py",
    "tests/study/test_fetch_study.py",
    "tests/study/test_path_set.py",
    # Investigation app tests: they use socket only to block connections and to prove they are blocked.
    "tests/app/conftest.py",
    "tests/app/test_journey.py",
    "tests/app/test_boundaries.py",
    # Stage 6 watch report script test: it replaces socket functions only to prove the script opens no connection.
    "tests/watch/test_watch_report_script.py",
    # Live recorder and published-summary tests: they replace socket functions only to prove no connection is opened.
    "tests/app/live/test_boundaries.py",
    "tests/app/live/test_journeys.py",
    "tests/app/results/test_engine_dev_summary.py",
)

_SPLIT = re.compile(r"[\s;&|\"'`(),]+")


@dataclass(frozen=True)
class Finding:
    """One thing the scan found: kind is import, use, call, command or fetch_study."""

    kind: str
    name: str
    line: int


def network_module(name: str) -> str | None:
    """The network module that ``name`` is or lies under, else None."""
    for module in NETWORK_MODULES:
        if name == module or name.startswith(module + "."):
            return module
    return None


def _dotted(node: ast.AST) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _aliases(tree: ast.AST) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                if item.asname:
                    found[item.asname] = item.name
                else:
                    found[item.name.split(".")[0]] = item.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            for item in node.names:
                found[item.asname or item.name] = f"{base}.{item.name}" if base else item.name
    return found


def _resolve(dotted: str, aliases: dict[str, str]) -> str:
    head, _, rest = dotted.partition(".")
    target = aliases.get(head, head)
    return f"{target}.{rest}" if rest else target


def _import_findings(node: ast.AST) -> Iterator[Finding]:
    if isinstance(node, ast.Import):
        names = [item.name for item in node.names]
    elif isinstance(node, ast.ImportFrom):
        base = node.module or ""
        names = [base] + [f"{base}.{item.name}" if base else item.name for item in node.names]
    else:
        return
    for name in names:
        module = network_module(name) if name else None
        if module:
            yield Finding("import", module, node.lineno)
        if name.split(".")[-1] == "fetch_study":
            yield Finding("fetch_study", "fetch_study", node.lineno)
        if isinstance(node, ast.ImportFrom) and name.rsplit(".", 1)[-1] in NETWORK_CALLS:
            yield Finding("call", name.rsplit(".", 1)[-1], node.lineno)


def _string_args(node: ast.Call) -> Iterator[str]:
    for arg in [*node.args, *(k.value for k in node.keywords)]:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            yield arg.value


def _flatten(node: ast.AST) -> list[str | None]:
    """Literal words of a command argument in order; ``None`` marks a part not known statically."""
    if isinstance(node, ast.Constant):
        return [w for w in _SPLIT.split(node.value) if w] if isinstance(node.value, str) else []
    if isinstance(node, (ast.List, ast.Tuple)):
        return [word for item in node.elts for word in _flatten(item)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _flatten(node.left) + _flatten(node.right)
    if isinstance(node, ast.JoinedStr):
        return [word for part in node.values for word in _flatten(part)]
    return [None]


def _tool_name(word: str) -> str:
    base = word.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return base[:-4] if base.endswith(".exe") else base


def _git_subcommand(words: Sequence[str | None]) -> str | None:
    """First word after ``git`` that is not an option (``-C path`` skips its path); None if unknown."""
    skip_next = False
    for word in words:
        if word is None:
            return None
        if skip_next:
            skip_next = False
        elif word == "-c":
            skip_next = True
        elif not word.startswith("-"):
            return word
    return None


def _command_findings(node: ast.Call) -> Iterator[Finding]:
    words: list[str | None] = []
    for arg in node.args:
        words.extend(_flatten(arg))
    for keyword in node.keywords:
        if keyword.arg in ("args", "command", "cmd"):
            words.extend(_flatten(keyword.value))
    names = [None if w is None else _tool_name(w) for w in words]
    for index, name in enumerate(names):
        if name in NETWORK_COMMANDS:
            yield Finding("command", str(name), node.lineno)
        if name == "git":
            sub = _git_subcommand(names[index + 1:])
            if sub is not None and sub not in LOCAL_GIT_SUBCOMMANDS:
                yield Finding("command", f"git {sub}", node.lineno)


def _is_process_call(resolved: str) -> bool:
    return resolved in PROCESS_CALLS or resolved.startswith(PROCESS_PREFIXES)


def _call_findings(node: ast.Call, aliases: dict[str, str]) -> Iterator[Finding]:
    dotted = _dotted(node.func)
    resolved = _resolve(dotted, aliases) if dotted else ""
    last = resolved.rsplit(".", 1)[-1] if resolved else getattr(node.func, "attr", "")
    if last in NETWORK_CALLS:
        yield Finding("call", last, node.lineno)
    if last in IMPORT_FUNCTIONS:
        for text in _string_args(node):
            module = network_module(text)
            if module:
                yield Finding("import", module, node.lineno)
            if text.split(".")[-1] == "fetch_study":
                yield Finding("fetch_study", "fetch_study", node.lineno)
    if _is_process_call(resolved):
        yield from _command_findings(node)


def scan_source(source: str) -> list[Finding]:
    """Findings in one piece of Python source."""
    tree = ast.parse(source)
    aliases = _aliases(tree)
    found: list[Finding] = []
    for node in ast.walk(tree):
        found.extend(_import_findings(node))
        if isinstance(node, ast.Attribute):
            dotted = _dotted(node)
            module = network_module(_resolve(dotted, aliases)) if dotted else None
            if module:
                found.append(Finding("use", module, node.lineno))
        if isinstance(node, ast.Call):
            found.extend(_call_findings(node, aliases))
    return sorted(set(found), key=lambda f: (f.line, f.kind, f.name))


def scan_file(path: Path) -> list[Finding]:
    """Findings in one file (UTF-8)."""
    return scan_source(path.read_text(encoding="utf-8"))


def violations(rel: str, findings: Sequence[Finding]) -> list[str]:
    """Findings not allowed for the file ``rel`` (a repository-relative POSIX path)."""
    problems: list[str] = []
    in_tests = rel.startswith("tests/")
    for finding in findings:
        if finding.kind == "command":
            ok = False
        elif finding.kind == "fetch_study":
            ok = in_tests or rel in FETCH_STUDY_IMPORTERS
        elif in_tests:
            ok = rel in NETWORK_IMPORT_ALLOWED_TESTS
        else:
            ok = rel in URLLIB_REQUEST_ALLOWED_FILES and finding.name in URLLIB_REQUEST_NAMES
        if not ok:
            problems.append(f"{rel}:{finding.line}: {finding.kind} {finding.name}")
    return problems


def scan_tree(repo_root: Path, folders: Sequence[str]) -> dict[str, list[Finding]]:
    """Scan every ``*.py`` file under the folders; keys are repository-relative POSIX paths."""
    result: dict[str, list[Finding]] = {}
    for folder in folders:
        for path in sorted((repo_root / folder).rglob("*.py")):
            if ".venv" in path.parts or "__pycache__" in path.parts:
                continue
            result[path.relative_to(repo_root).as_posix()] = scan_file(path)
    return result
