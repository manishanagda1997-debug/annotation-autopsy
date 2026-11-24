"""Study identity, Evidence_Summary builder and publisher (task 7.5)."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import tempfile

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study import evidence as evidence_module
from annotation_autopsy.ingest.study import publish as publish_module
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult
from annotation_autopsy.ingest.study.checks import generic
from annotation_autopsy.ingest.study.checks.catalogue import run_catalogue
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.evidence import (
    EvidenceError,
    build_study_evidence,
    can_publish_study,
    evidence_files,
    render_study_markdown,
)
from annotation_autopsy.ingest.study.pinning import raw_root
from annotation_autopsy.ingest.study.identity import (
    RawFileIdentity,
    StudyIdentity,
    collect_study_identity,
    input_problems_study,
)
from annotation_autopsy.ingest.study.publish import PublishRefused, publish_study_evidence
from tests.fixtures import study_synthetic as fx
from tests.support import study_evidence_audit as audit
from tests.support.study_loader_env import COMMIT, build_env, toy_mapping

REV = "c" * 40
DATASET = "synthetic-dataset"
JSON_REL, MD_REL = evidence_files(DATASET)


def _result(name: str = "synthetic.check", status: str = "pass", observed: object = 5) -> StudyCheckResult:
    reason = "The published total is unavailable, so the count cannot be compared." if status == "not_verifiable" else None
    return StudyCheckResult(name, ("10.1",), status, 5, observed, {"row": "secret text"}, ("src",), reason)  # type: ignore[arg-type]


def _identity(dataset_id: str = DATASET) -> StudyIdentity:
    files = (RawFileIdentity("a.csv", 3, "d" * 64),)
    return StudyIdentity(dataset_id, fx.REVISION, files, "2025-01-01T00:00:00Z", REV)


def _git(porcelain: str = "", fail: bool = False):
    def run(args: Sequence[str]) -> str:
        if fail:
            raise subprocess.CalledProcessError(128, ["git", *args])
        assert "status" in args
        return porcelain

    return run


def _publish(root: Path, git, results=None, fixture_run: bool = False, issues=()):
    return publish_study_evidence(
        root, fx.dataset_record(), results or [_result()], _identity(), issues, git, fixture_run=fixture_run
    )


def _snapshot(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.glob("*"))}


def test_clean_tree_publishes_two_files_without_details(tmp_path: Path) -> None:
    json_path, md_path = _publish(tmp_path, _git(""))
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert json_path == tmp_path / JSON_REL and md_path == tmp_path / MD_REL
    assert "secret text" not in json_path.read_text(encoding="utf-8") + md_path.read_text(encoding="utf-8")
    assert data["checks"][0].keys() == {"name", "requirements", "status", "expected", "observed", "author_sources"}
    assert data["raw_files"] == [{"name": "a.csv", "size": 3, "sha256": "d" * 64}]
    assert b"\r" not in json_path.read_bytes() + md_path.read_bytes()


def test_git_case_only_summary_paths_changed_publishes(tmp_path: Path) -> None:
    _publish(tmp_path, _git(f" M {JSON_REL}\n M {MD_REL}\n"))
    assert (tmp_path / JSON_REL).exists()


@pytest.mark.parametrize(
    "git",
    [_git(" M src/other.py\n"), _git(f" M {JSON_REL}\n M src/other.py\n"), _git(fail=True)],
    ids=["other_file_dirty", "mixed_dirty", "git_fails"],
)
def test_git_refusal_cases_leave_prefilled_folder_unchanged(tmp_path: Path, git) -> None:
    folder = tmp_path / JSON_REL
    folder.parent.mkdir(parents=True)
    (tmp_path / JSON_REL).write_bytes(b"old json")
    (tmp_path / MD_REL).write_bytes(b"old md")
    before = _snapshot(folder.parent)
    with pytest.raises(PublishRefused):
        _publish(tmp_path, git)
    assert _snapshot(folder.parent) == before


def test_failed_check_unverified_input_and_fixture_never_write(tmp_path: Path) -> None:
    with pytest.raises(PublishRefused, match="checks failed"):
        _publish(tmp_path, _git(), results=[_result(status="fail")])
    with pytest.raises(PublishRefused, match="not the verified"):
        _publish(tmp_path, _git(), issues=["size differs"])
    with pytest.raises(PublishRefused, match="fixture"):
        _publish(tmp_path, _git(), fixture_run=True)
    assert not (tmp_path / "results").exists()


def test_non_summary_value_raises_and_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(EvidenceError, match="not a summary value"):
        _publish(tmp_path, _git(), results=[_result(observed="a row of text")])
    assert not (tmp_path / "results").exists()


def test_not_verifiable_and_reported_difference_are_listed() -> None:
    results = [_result("a.one", "not_verifiable"), _result("a.two", "reported_difference"), _result("a.three")]
    data = build_study_evidence(results, _identity(), fx.dataset_record())
    assert data["not_verifiable"] == ["a.one"] and data["reported_differences"] == ["a.two"]
    assert data["summary"] == {"total": 3, "pass": 1, "reported_difference": 1, "not_verifiable": 1, "fail": 0}
    assert can_publish_study(results, _identity(), [], []) == []


def test_publish_reasons_list_each_condition() -> None:
    bad = StudyIdentity(DATASET, "r", (), "t", "abc")
    reasons = can_publish_study([_result(status="fail")], bad, ["x"], ["f.py"])
    assert len(reasons) == 4
    assert len(can_publish_study([], None, [], [])) == 1


def test_required_labels_helpsteer3_and_privacyalign() -> None:
    ok = fx.dataset_record(dataset_id="helpsteer3", required_output_labels=["released subset selected by the authors"])
    assert build_study_evidence([_result()], _identity("helpsteer3"), ok)["required_output_labels"] == [
        "released subset selected by the authors"
    ]
    for ds in ("helpsteer3", "privacyalign"):
        with pytest.raises(EvidenceError, match="lacks the wording"):
            build_study_evidence([_result()], _identity(ds), fx.dataset_record(dataset_id=ds))
    gold = fx.dataset_record(dataset_id="privacyalign", required_output_labels=["gold according to the authors' definition"])
    assert build_study_evidence([_result()], _identity("privacyalign"), gold)["dataset_id"] == "privacyalign"


def test_collect_identity_hashes_bytes_and_flags_mismatch(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_bytes(b"abc")
    pin = fx.pin_file(entries=[fx.pin_entry_data(path="a.csv", size=3, sha256=hashlib.sha256(b"abc").hexdigest())])
    now = lambda: datetime(2025, 1, 1, tzinfo=timezone.utc)  # noqa: E731
    ident = collect_study_identity(DATASET, fx.REVISION, pin.entries, tmp_path, _git_rev(), now)
    assert ident.files[0].sha256 == hashlib.sha256(b"abc").hexdigest()
    assert ident.validated_at_utc == "2025-01-01T00:00:00Z" and ident.project_revision == REV
    assert input_problems_study(ident, pin.entries) == []
    wrong = fx.pin_file(entries=[fx.pin_entry_data(path="a.csv", size=4, sha256="e" * 64)])
    assert len(input_problems_study(ident, wrong.entries)) == 2


def _git_rev():
    return lambda args: REV + "\n"


def test_identity_refuses_path_outside_and_missing_file(tmp_path: Path) -> None:
    for name in ("../x.csv", "missing.csv"):
        pin = fx.pin_file(entries=[fx.pin_entry_data(path=name)])
        with pytest.raises(EvidenceError):
            collect_study_identity(DATASET, fx.REVISION, pin.entries, tmp_path, _git_rev())


def test_evidence_and_publish_never_read_the_working_report() -> None:
    for module in (evidence_module, publish_module):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names.add(node.module or "")
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
        assert not [n for n in names if "catalogue" in n or "working" in n]


# ---------------------------------------------------------------- Property 15 (task 7.6)

AUDIT_TIMING = [{"field": "secs", "meaning": "elapsed seconds", "unit": "s", "author_source": "paper table 1"}]
AUDIT_REASONS = [
    {"field": "instructions_ref", "reason": "not collected", "author_source": "paper section 2"},
    {"field": "label_type", "reason": "one label type only", "author_source": "paper section 2"},
]
TOKENS = st.lists(st.text(alphabet="0123456789abcdef", min_size=6, max_size=10), min_size=len(audit.KINDS), max_size=len(audit.KINDS), unique=True)


def _audit_git(args: Sequence[str]) -> str:
    return COMMIT + "\n" if "rev-parse" in args else ""


def _run_fixture(root: Path, sentinels: audit.Sentinels):
    env = build_env(root, mapping=toy_mapping(with_models=False), files=audit.sentinel_files(sentinels))
    summary = env.load()
    record = fx.dataset_record(dataset_id="toy", timing=AUDIT_TIMING, missing_reasons=AUDIT_REASONS)
    base = raw_root(env.paths, env.dataset_id, env.pin)
    ctx = StudyCheckContext(env.dataset_id, record, env.scope, env.pin, env.mapping, base, summary.output_dir)
    results = [*run_catalogue(generic.generic_specs(), ctx), audit.leaky_result(sentinels)]
    now = lambda: datetime(2025, 1, 1, tzinfo=timezone.utc)  # noqa: E731
    identity = collect_study_identity(env.dataset_id, COMMIT, env.pin.entries, base, _audit_git, now)
    return record, results, identity, summary.output_dir


@settings(max_examples=15, deadline=None)
@given(tokens=TOKENS)
def test_property_15_evidence_summary_holds_summary_values_only(tokens: list[str]) -> None:
    """**Validates: Requirements 10.12, 10.13, 10.14, 10.15, 10.16**"""
    sentinels = audit.make_sentinels(tokens)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        record, results, identity, processed = _run_fixture(root, sentinels)
        assert not [r.name for r in results if r.status == "fail"]
        tables = "".join(p.read_text(encoding="utf-8") for p in processed.glob("*.csv"))
        assert audit.find_leaks(tables, sentinels), "the audit must see the sentinels in the processed tables"

        failing = [*results, _result("synthetic.failing", "fail")]
        with pytest.raises(PublishRefused):
            publish_study_evidence(root, record, failing, identity, [], _audit_git)
        assert not (root / "results").exists()

        json_path, md_path = publish_study_evidence(root, record, results, identity, [], _audit_git)
        json_text, md_text = json_path.read_text(encoding="utf-8"), md_path.read_text(encoding="utf-8")
        assert audit.find_leaks(json_text + md_text, sentinels) == []
        evidence = json.loads(json_text)
        assert audit.non_summary_values(evidence, {}) == []
        assert md_text == render_study_markdown(evidence)
        base_keys = {"name", "requirements", "status", "expected", "observed", "author_sources"}
    assert all(set(c) == base_keys | ({"reason"} if c["status"] == "not_verifiable" else set()) for c in evidence["checks"])


def test_audit_helper_detects_a_planted_sentinel() -> None:
    sentinels = audit.make_sentinels([f"{i:06x}" for i in range(len(audit.KINDS))])
    assert audit.find_leaks("clean text", sentinels) == []
    assert audit.find_leaks("x " + sentinels.values["worker_b"], sentinels) == [sentinels.values["worker_b"]]
    assert audit.non_summary_values({"checks": [{"name": "a.b", "expected": 1, "observed": "row text"}]}, {}) == ["a.b.observed"]
