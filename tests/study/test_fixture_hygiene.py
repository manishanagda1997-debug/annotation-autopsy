"""Fixture and document hygiene (study task 22.6; R14.3, R14.6).

Scan targets, found by glob at run time so a file added later is scanned without a list change:

* every file in ``tests/study/``, the helpers ``tests/support/study_*.py`` and the study fixtures
  ``tests/fixtures/study_*.py``: every string literal of the code (not comments) is checked for
  worker-ID-like values, email-like text and Demographic_Field marker values;
* the study fixtures only: every fixture text value (a literal with whitespace inside it) must carry
  the synthetic mark (see ``tests.support.study_fixture_scan``);
* the committed study documents under ``DOCUMENT_FOLDERS``: the whole text is checked for
  worker-ID-like values outside a Permitted_Worker_ID_File, email-like text and marker values.

Copied raw text in a test literal is checked by ``test_fixture_text_not_in_raw.py``.

What these checks cannot detect: a paraphrased or lightly edited real text, short real strings,
real IDs that match no pattern, text built by concatenation, f-string expressions or read from a
data file at run time, and anything inside an allow-listed file, which is trusted as written.
"""
from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

import pytest

from tests.fixtures.study_measuring_hate_speech import ANNOTATOR_SENTINEL
from tests.support.study_fixture_scan import (
    documented_missing_codes,
    fixture_dataset,
    fixture_files,
    is_marked,
    scan_files,
    string_values,
    unmarked_texts,
)
from tests.support.study_id_patterns import (
    ALLOWED_PATTERN_IN_FILE,
    ALLOWED_VALUES,
    PERMITTED_WORKER_ID_FILES,
    email_like,
    worker_id_like,
)

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT_FOLDERS = ("data/study_datasets", "data/samples", "data/simulated/plans", "results/study_datasets_validation")
DOCUMENT_SUFFIXES = (".md", ".json", ".jsonl", ".csv", ".txt")
# Demographic_Field marker values: the text placed in research-only columns of a fixture to show a leak.
DEMOGRAPHIC_MARKERS = (ANNOTATOR_SENTINEL,)
MARKER_FIXTURE_FILES: dict[str, str] = {
    "tests/fixtures/study_measuring_hate_speech.py": "builds the marker values of the research-only columns",
    "tests/study/test_measuring_hate_speech.py": "checks that the marker values stay out of every output",
    "tests/study/test_study_separation.py": "separation property test with marker values in every research-only column",
    "tests/study/test_demographic_vocab.py": "vocabulary test of the demographic column names",
}
# Files that hold pattern or marker text by purpose; their literals are not pattern-checked.
HYGIENE_ALLOWED_FILES: dict[str, str] = {
    "tests/support/study_fixture_scan.py": "the scan itself",
    "tests/support/study_scans.py": "the separation scan; holds the forbidden file names it looks for",
    "tests/support/study_id_patterns.py": "the worker-ID and email patterns and their allow-lists",
    "tests/study/test_fixture_hygiene.py": "this test; its planted defects are built from fragments at run time",
    "tests/study/test_study_separation.py": "tests of the separation scan, with planted forbidden names",
    "tests/study/test_repository_hygiene.py": "repository hygiene test; reads the real worker IDs at run time",
}
# Fixtures exempt from the synthetic-mark rule only (the pattern and marker checks still apply).
MARK_EXEMPT_FIXTURES: dict[str, str] = {
    "tests/fixtures/study_flat_regression.py": (
        "fixed input of the flat-loader regression test: the outputs built from it are pinned by SHA-256 in "
        "test_flat_loader_regression.py, so its text cannot change; every value in it is invented"
    ),
}


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def pattern_problems(name: str, values: list[str]) -> list[str]:
    """Worker-ID-like values and email-like text in ``values`` that no allow-list entry covers."""
    found: list[str] = []
    for value in values:
        ids = [v for pattern, v in worker_id_like(value) if (name, pattern) not in ALLOWED_PATTERN_IN_FILE]
        found.extend(v for v in [*ids, *email_like(value)] if (name, v) not in ALLOWED_VALUES)
    return sorted(set(found))


def marker_problems(name: str, values: list[str]) -> list[str]:
    if name in MARKER_FIXTURE_FILES:
        return []
    return sorted({marker for value in values for marker in DEMOGRAPHIC_MARKERS if marker in value})


def mark_problems(source: str, codes: set[str]) -> list[str]:
    """Unmarked fixture text values; ``codes`` are the documented missing codes of the fixture's own dataset only."""
    return sorted({text for text in unmarked_texts(source, 1) if text not in codes})


def fixture_codes(path: Path) -> set[str]:
    dataset_id = fixture_dataset(ROOT, path)
    return documented_missing_codes(ROOT, [dataset_id]) if dataset_id else set()


SOURCE_FILES = [pytest.param(p, id=_rel(p)) for p in scan_files(ROOT) if _rel(p) not in HYGIENE_ALLOWED_FILES]


def test_the_scan_finds_every_kind_of_target() -> None:
    names = {_rel(p) for p in scan_files(ROOT)}
    assert "tests/study/conftest.py" in names and "tests/study/test_fixture_hygiene.py" in names
    assert "tests/support/study_id_patterns.py" in names and "tests/fixtures/study_synthetic.py" in names
    assert len([n for n in names if n.startswith("tests/fixtures/")]) >= 10


@pytest.mark.parametrize("path", SOURCE_FILES)
def test_source_literals_hold_no_worker_id_email_or_marker(path: Path) -> None:
    values = string_values(path.read_text(encoding="utf-8"))
    assert not pattern_problems(_rel(path), values), "worker-ID-like or email-like literal"
    assert not marker_problems(_rel(path), values), "Demographic_Field marker value outside the marker fixtures"


@pytest.mark.parametrize("path", [pytest.param(p, id=_rel(p)) for p in fixture_files(ROOT) if _rel(p) not in MARK_EXEMPT_FIXTURES])
def test_fixture_text_values_carry_the_synthetic_mark(path: Path) -> None:
    unmarked = mark_problems(path.read_text(encoding="utf-8"), fixture_codes(path))
    assert not unmarked, f"fixture text without the synthetic mark: {[t[:40] for t in unmarked]}"


def _documents() -> list[Path]:
    found = [p for folder in DOCUMENT_FOLDERS for p in (ROOT / folder).rglob("*") if p.is_file()]
    return sorted(p for p in found if p.suffix in DOCUMENT_SUFFIXES)


@pytest.mark.parametrize("path", [pytest.param(p, id=_rel(p)) for p in _documents()])
def test_study_documents_hold_no_worker_id_email_or_marker(path: Path) -> None:
    name = _rel(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    ids = [] if any(fnmatchcase(name, p) for p in PERMITTED_WORKER_ID_FILES) else pattern_problems(name, [text])
    emails = [e for e in email_like(text) if (name, e) not in ALLOWED_VALUES]
    assert not ids and not emails, "worker-ID-like or email-like text in a study document"
    assert not marker_problems(name, [text]), "Demographic_Field marker value in a study document"


def test_every_allow_list_entry_names_an_existing_file_and_gives_a_reason() -> None:
    for table in (MARKER_FIXTURE_FILES, HYGIENE_ALLOWED_FILES, MARK_EXEMPT_FIXTURES):
        for name, reason in table.items():
            assert (ROOT / name).is_file(), f"stale entry: {name}"
            assert reason.strip(), name
    assert _documents(), "no study document found"


def test_the_mark_exemption_leaves_every_other_check_on_the_regression_fixture() -> None:
    exempt = [ROOT / name for name in MARK_EXEMPT_FIXTURES]
    assert len(exempt) == 1 and exempt[0].name == "study_flat_regression.py"
    source_ids = {_rel(p) for p in scan_files(ROOT) if _rel(p) not in HYGIENE_ALLOWED_FILES}
    assert all(_rel(p) in source_ids for p in exempt), "the pattern, marker and raw checks must still read the file"
    assert (ROOT / "tests" / "study" / "test_flat_loader_regression.py").is_file(), "its SHA-256 regression check must stay"


def test_missing_codes_are_exempt_only_in_the_fixture_of_their_own_dataset() -> None:
    code = "Not " + "reported"
    assert code in fixture_codes(ROOT / "tests" / "fixtures" / "study_judgmentbench.py")
    assert code not in fixture_codes(ROOT / "tests" / "fixtures" / "study_crowdspeech.py")
    assert fixture_codes(ROOT / "tests" / "fixtures" / "study_synthetic.py") == set()


# ---------------------------------------------------------------- the checks are not vacuous


def _planted(tmp_path: Path, body: str) -> str:
    path = tmp_path / "planted.py"
    path.write_text(body, encoding="utf-8")
    return path.read_text(encoding="utf-8")


def test_a_planted_worker_id_email_and_marker_are_found(tmp_path: Path) -> None:
    worker = "A" + "B2C3D4" + "E5F6" + "7"
    email = "person" + "@" + "mail" + ".org"
    source = _planted(tmp_path, f'W = "{worker}"\nE = "write to {email}"\nM = "{ANNOTATOR_SENTINEL}_age_x"\n')
    values = string_values(source)
    assert pattern_problems("tests/study/test_x.py", values) == sorted([worker, email])
    assert marker_problems("tests/study/test_x.py", values) == [ANNOTATOR_SENTINEL]
    assert marker_problems("tests/fixtures/study_measuring_hate_speech.py", values) == []


def test_a_planted_unmarked_fixture_text_is_found_and_marked_forms_pass(tmp_path: Path) -> None:
    plain = "zq" + "xv kw" + "jb qq"
    code = "Not " + "reported"
    source = _planted(tmp_path, "\n".join((
        f'A = "{plain}"',
        'B = "synthetic-' + 'row text"',
        'C = "SYNTHETIC ' + 'REFERENCE 1"',
        'D = "Synthetic, ' + 'quoted note"',
        'S = "SYNTHETIC_' + 'RESPONSE"',
        'E = f"SYNTHETIC ' + 'REFERENCE {1}, Kept ' + 'As Stored"',
        'F = f"{S} one ' + 'for {2}"',
        'G = "synworker06 "',
        f'H = "{code}"',
        "",
    )))
    assert mark_problems(source, {code}) == [plain]
    assert mark_problems(source, set()) == sorted([plain, code])
    assert not is_marked("synthet" + "ics are") and is_marked("Synthetic")


@pytest.mark.parametrize(
    ("text", "marked"),
    [
        ("synthetic", True), ("SYNTHETIC REF", True), ("Synthetic, x", True), ("synthetic-1", True),
        ("synthetic_x", True), ("synthetic1", True), ("syntheticé", False), ("SYNTHETICÉ", False),
        ("syntheticж", False), ("synthetic字", False), ("synthetics", False), ("synth", False), ("a synthetic", False),
    ],
)
def test_the_mark_boundary_is_any_non_letter_in_any_script(text: str, marked: bool) -> None:
    assert is_marked(text) is marked


def test_only_a_single_module_level_marked_constant_marks_an_f_string(tmp_path: Path) -> None:
    source = _planted(tmp_path, "\n".join((
        'S = "SYNTHETIC_' + 'RESPONSE"',
        'T = "SYNTHETIC_' + 'NOTE"',
        "T = make()",
        'U = "SYNTHETIC_' + 'OTHER"',
        "def f():",
        "    global U",
        '    return f"{T} zq ' + 'kw {1}", f"{U} zq ' + 'jb {1}", f"{S!r} zq ' + 'xv {1}", f"x{S} zq ' + 'qq {1}"',
        "",
    )))
    assert mark_problems(source, set()) == sorted([" zq " + "kw ", " zq " + "jb ", " zq " + "xv ", " zq " + "qq "])


def _marked_constant_case(tmp_path: Path, body: tuple[str, ...]) -> list[str]:
    head = ('S = "SYNTHETIC_' + 'RESPONSE"',)
    return mark_problems(_planted(tmp_path, "\n".join((*head, *body, ""))), set())


SHADOWING_CASES = {
    "parameter": ("def f(S):", '    return f"{S} zq ' + 'kw {1}"'),
    "keyword-only parameter": ("def f(*, S=1):", '    return f"{S} zq ' + 'kw {1}"'),
    "lambda parameter": ('g = lambda S: f"{S} zq ' + 'kw {1}"',),
    "local assignment": ("def f():", "    S = make()", '    return f"{S} zq ' + 'kw {1}"'),
    "local import": ("def f():", "    import os as S", '    return f"{S} zq ' + 'kw {1}"'),
    "local from-import": ("def f():", "    from os import sep as S", '    return f"{S} zq ' + 'kw {1}"'),
    "nested function": ("def f():", "    def S():", "        pass", "    def g():", '        return f"{S} zq ' + 'kw {1}"'),
    "for target": ("def f(rows):", "    for S in rows:", '        yield f"{S} zq ' + 'kw {1}"'),
    "comprehension target": ('g = [f"{S} zq ' + 'kw {1}" for S in range(2)]',),
    "with target": ("def f(h):", "    with h as S:", '        return f"{S} zq ' + 'kw {1}"'),
    "walrus": ("def f():", "    (S := make())", '    return f"{S} zq ' + 'kw {1}"'),
    "except name": ("def f():", "    try:", "        pass", "    except ValueError as S:", '        return f"{S} zq ' + 'kw {1}"'),
    "class name": ("class S:", "    pass", 'g = f"{S} zq ' + 'kw {1}"'),
    "match capture": ("def f(v):", "    match v:", "        case [S]:", '            return f"{S} zq ' + 'kw {1}"'),
    "run-time rebinding": ('globals()["S"] = make()', 'g = f"{S} zq ' + 'kw {1}"'),
    "wildcard import": ("from os import *", "def f():", '    return f"{S} zq ' + 'kw {1}"'),
    "wildcard import inside a block": ("if make():", "    from os.path import *", 'g = f"{S} zq ' + 'kw {1}"'),
}


@pytest.mark.parametrize("body", list(SHADOWING_CASES.values()), ids=list(SHADOWING_CASES))
def test_a_marked_constant_that_any_scope_could_shadow_does_not_mark(tmp_path: Path, body: tuple[str, ...]) -> None:
    assert _marked_constant_case(tmp_path, body) == [" zq " + "kw "]


def test_an_unshadowed_marked_constant_still_marks(tmp_path: Path) -> None:
    body = ("def f(rows):", "    for r in rows:", '        yield f"{S} zq ' + 'kw {r}"')
    assert _marked_constant_case(tmp_path, body) == []


def test_structural_skips_hold_for_the_mark_rule(tmp_path: Path) -> None:
    words = "zq " + "kw jb"
    source = _planted(tmp_path, "\n".join((
        f'"""{words}"""',
        "import pytest",
        "def f():",
        f'    assert "{words}" != ""',
        f'    with pytest.raises(ValueError, match="{words}"):',
        "        pass",
        f'    pytest.skip("{words}")',
        f'    return {{"{words}": 1}}',
        "",
    )))
    assert mark_problems(source, set()) == []
