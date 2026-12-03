"""Stage 6 task 9: report generation (synthetic Stage 5 tree, made-up salts and a fixed clock)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.watch.formats import LIMITATION_STATEMENT, validate_record
from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.input import InputError, PREDICTIONS
from annotation_autopsy.watch.report import FILES, OUTPUT_DIR, generate, write_outputs
from tests.fixtures.watch_stage5 import review_for, write_stage5

SALT_A = "made-up-test-salt-AAAAAAAAAAAAAAAAAAAAAAAAAAAA"
SALT_B = "made-up-test-salt-BBBBBBBBBBBBBBBBBBBBBBBBBBBB"
CLOCK = lambda: datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)  # noqa: E731
HEX = re.compile(r"\b[0-9a-f]{64}\b")


def files(root: Path, salt: str = SALT_A) -> dict[str, bytes]:
    return generate(root, References(Salt(salt), "v1"), CLOCK, review_for(root))


def normalise(name: str, data: bytes) -> str:
    """Replace every 64-hex value by its position of first appearance; drop the manifest's generated-file hashes."""
    if name == "manifest.json":
        doc = json.loads(data)
        for entry in doc["files"]:
            entry["sha256"] = "generated-file-hash"
        data = json.dumps(doc, sort_keys=True).encode()
    seen: dict[str, int] = {}
    return HEX.sub(lambda m: f"<H{seen.setdefault(m.group(0), len(seen))}>", data.decode("utf-8"))


def test_report_is_identical_apart_from_references_for_two_salts(tmp_path: Path) -> None:
    root = write_stage5(tmp_path)
    a, b = files(root, SALT_A), files(root, SALT_B)
    assert set(a) == set(FILES) and a["watch_report.json"] != b["watch_report.json"]  # references differ
    for name in FILES:
        assert normalise(name, a[name]) == normalise(name, b[name]), name


def test_entry_order_does_not_depend_on_the_salt(tmp_path: Path) -> None:
    root = write_stage5(tmp_path)
    shape = lambda f: [[x["signal_code"] for x in e["flags"]] for e in json.loads(f["watch_report.json"])["annotator_reports"]]  # noqa: E731
    assert shape(files(root, SALT_A)) == shape(files(root, SALT_B))


def test_annotator_entries_ordered_by_first_flag_source_row(tmp_path: Path) -> None:
    report = json.loads(files(write_stage5(tmp_path))["watch_report.json"])
    refs = References(Salt(SALT_A), "v1")
    assert [e["annotator_ref"] for e in report["annotator_reports"]] == [refs.person("synworker000"), refs.person("synworker001")]
    assert [f["signal_code"] for f in report["annotator_reports"][0]["flags"]] == ["A1", "L2"]


def test_report_contains_only_flagged_simulated_annotators(tmp_path: Path) -> None:
    report = json.loads(files(write_stage5(tmp_path))["watch_report.json"])
    refs = References(Salt(SALT_A), "v1")
    listed = {e["annotator_ref"] for e in report["annotator_reports"]}
    assert refs.person("synworker002") not in listed and len(listed) == 2
    assert all(e["flags"] for e in report["annotator_reports"])


def test_real_cohorts_remain_aggregate_only(tmp_path: Path) -> None:
    report = json.loads(files(write_stage5(tmp_path))["watch_report.json"])
    real = [c for c in report["dataset_coverage"] if c["dataset_code"] != "simulation"]
    assert real and all(c["individual_status"] == "unavailable" for c in real)


def test_coverage_has_no_group_or_demographic_breakdown(tmp_path: Path) -> None:
    text = files(write_stage5(tmp_path))["watch_report.json"].decode()
    assert "group" not in text and "breakdown" not in text and "gender" not in text


def test_coverage_figures_match_committed_stage5_sources(tmp_path: Path) -> None:
    from tests.fixtures.watch_stage5 import AGGREGATE
    report = json.loads(files(write_stage5(tmp_path))["watch_report.json"])
    dices = next(c for c in report["dataset_coverage"] if c["dataset_code"] == "dices350")
    assert dices["figures"]["retained_10.L1.eligible_workers"] == AGGREGATE["evaluation"]["counts"]["retained_10"]["L1"]["eligible_workers"]


def test_constructed_observations_are_separate_and_unlinked(tmp_path: Path) -> None:
    out = files(write_stage5(tmp_path))
    observations = json.loads(out["constructed_observations.json"])
    report = json.loads(out["watch_report.json"])
    assert observations["provenance"] == "constructed_example" and observations["observations"]
    annotators = {e["annotator_ref"] for e in report["annotator_reports"]}
    assert not any(a in out["constructed_observations.json"].decode() for a in annotators)
    assert "observation" not in out["watch_report.json"].decode()


def test_manifest_lists_constructed_observation_provenance(tmp_path: Path) -> None:
    manifest = json.loads(files(write_stage5(tmp_path))["manifest.json"])
    entries = {f["name"]: f["provenance"] for f in manifest["files"]}
    assert entries["constructed_observations.json"] == "constructed_example"
    assert entries["watch_report.json"] == "constructed_demonstration"


def test_model_match_is_unavailable(tmp_path: Path) -> None:
    report = json.loads(files(write_stage5(tmp_path))["watch_report.json"])
    assert report["model_match_availability"] == {"status": "unavailable", "reason": "no_per_annotator_score_input"}


def test_limitation_text_matches_exactly(tmp_path: Path) -> None:
    out = files(write_stage5(tmp_path))
    assert json.loads(out["watch_report.json"])["limitations"]["statement"] == LIMITATION_STATEMENT
    assert LIMITATION_STATEMENT in out["readable_summary.md"].decode()


def test_serialization_is_deterministic(tmp_path: Path) -> None:
    root = write_stage5(tmp_path)
    assert files(root) == files(root)
    data = files(root)["watch_report.json"]
    assert data.endswith(b"\n") and b"\r" not in data and data.decode().startswith('{\n  "')


def test_manifest_hashes_outputs(tmp_path: Path) -> None:
    import hashlib
    out = files(write_stage5(tmp_path))
    manifest = json.loads(out["manifest.json"])
    for entry in manifest["files"]:
        assert entry["sha256"] == hashlib.sha256(out[entry["name"]]).hexdigest()
    assert {s["name"] for s in manifest["sources"]} >= {PREDICTIONS}


def test_failed_generation_writes_no_report(tmp_path: Path) -> None:
    root = write_stage5(tmp_path)
    (root / PREDICTIONS).write_text("changed")
    with pytest.raises(InputError):
        files(root)
    assert not (root / OUTPUT_DIR).exists()


def test_every_written_file_validates_and_writes_stay_in_watch_report(tmp_path: Path) -> None:
    root = write_stage5(tmp_path)
    before = {p for p in root.rglob("*")}
    written = write_outputs(root, files(root))
    new = {p for p in root.rglob("*")} - before
    assert all(p == root / OUTPUT_DIR or (root / OUTPUT_DIR) in p.parents for p in new)
    assert sorted(p.name for p in written) == sorted(FILES)
    for name in ("watch_report.json", "constructed_observations.json", "manifest.json"):
        validate_record(json.loads((root / OUTPUT_DIR / name).read_text()))


@settings(max_examples=10, deadline=None)
@given(version=st.sampled_from(["v1", "v2", "rotation-3"]))
def test_property_report_serialization_is_deterministic(tmp_path_factory, version: str) -> None:  # noqa: ANN001
    root = write_stage5(tmp_path_factory.mktemp("stage5"))
    one = generate(root, References(Salt(SALT_A), version), CLOCK, review_for(root))
    two = generate(root, References(Salt(SALT_A), version), CLOCK, review_for(root))
    assert one == two and json.loads(one["watch_report.json"])["salt_version"] == version
