"""Properties 14 and 15: selection order, the Skip_Log and conversation reuse (dev-benchmark-tools task 15.2)."""
from __future__ import annotations

import pprint
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.plan.selection import SelectionFile, check_selection, load_selection_file, skip_log
from annotation_autopsy.benchmark.plan.used_ids import read_used_ids
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import MsgId
from tests.support.benchmark_fixture import GOLD_MARKER

LIST = [str(100 + i) for i in range(8)]
LISTS = {"fam_a": LIST, "fam_b": [str(200 + i) for i in range(8)]}


def _selection(entries: list[dict], family: str = "fam_a", extra: list[dict] | None = None) -> SelectionFile:
    families = [{"family_id": family, "entries": entries}] + (extra or [])
    return SelectionFile.model_validate({"schema_version": 1, "kind": "selection_file", "split": "dev", "families": families})


def _use(p: int, family_list: list[str] = LIST) -> dict:
    return {"position": p, "conversation_id": family_list[p - 1], "action": "use"}


def _skip(p: int, reason: str | None = "off topic", family_list: list[str] = LIST) -> dict:
    return {"position": p, "conversation_id": family_list[p - 1], "action": "skip", "skip_reason": reason}


@st.composite
def selections(draw: st.DrawFn) -> tuple[list[dict], bool]:
    """Entries for fam_a over positions 1..n, each used or skipped, plus at most one defect; returns the model verdict."""
    n = draw(st.integers(1, 8))
    entries = [_use(p) if draw(st.booleans()) else _skip(p) for p in range(1, n + 1)]
    if not any(e["action"] == "use" for e in entries):
        entries[-1] = _use(n)
    defect = draw(st.sampled_from(["none", "none", "drop", "repeat", "wrong_id", "empty_reason", "two_lines", "beyond"]))
    ok = True
    last_use = max(e["position"] for e in entries if e["action"] == "use")
    if defect == "drop" and last_use > 1:
        index = draw(st.integers(0, last_use - 2))
        del entries[index]
        ok = False
    elif defect == "repeat":
        entries.append(dict(entries[0], action="skip", skip_reason="again"))
        ok = False
    elif defect == "wrong_id":
        entries[0] = dict(entries[0], conversation_id="999")
        ok = False
    elif defect in ("empty_reason", "two_lines") and any(e["action"] == "skip" for e in entries):
        i = next(i for i, e in enumerate(entries) if e["action"] == "skip")
        entries[i] = dict(entries[i], skip_reason=" " if defect == "empty_reason" else "first\nsecond")
        ok = False
    elif defect == "beyond":
        entries.append({"position": 9, "conversation_id": "109", "action": "skip", "skip_reason": "x"})
        ok = False
    return entries, ok


@given(case=selections())
def test_the_selection_is_accepted_exactly_when_the_order_rules_hold(case: tuple[list[dict], bool]) -> None:
    entries, ok = case
    planned = sum(1 for e in entries if e["action"] == "use")
    result = check_selection(_selection(entries), LISTS, {"fam_a": planned}, frozenset())
    assert (not result.problems) == ok
    assert all(p.family_id == "fam_a" for p in result.problems)


def test_problems_name_family_and_position() -> None:
    result = check_selection(_selection([_skip(1), _use(3)]), LISTS, {"fam_a": 1}, frozenset())
    assert [(p.family_id, p.position, str(p.check)) for p in result.problems] == [("fam_a", 2, "earlier_position_unaccounted")]
    result = check_selection(_selection([_skip(1, "a\nb"), _use(2)]), LISTS, {"fam_a": 1}, frozenset())
    assert [(p.position, str(p.check)) for p in result.problems] == [(1, "skip_reason_empty_or_not_one_line"), (1, "earlier_position_unaccounted")]
    result = check_selection(_selection([dict(_use(1), skip_reason="why")]), LISTS, {"fam_a": 1}, frozenset())
    assert [str(p.check) for p in result.problems] == ["skip_reason_on_a_used_entry"]


def test_no_fitting_rater_is_an_ordinary_skip_reason() -> None:
    assert check_selection(_selection([_skip(1, "no fitting rater"), _use(2)]), LISTS, {"fam_a": 1}, frozenset()).passed


def test_a_shortfall_stops_the_family() -> None:
    result = check_selection(_selection([_use(1), _skip(2)]), LISTS, {"fam_a": 2}, frozenset())
    assert [(s.family_id, s.selected, s.planned) for s in result.shortfalls] == [("fam_a", 1, 2)] and not result.passed


@given(skips=st.lists(st.text(alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\r\n"), min_size=1, max_size=20)
                     .filter(str.strip), max_size=6))
def test_the_skip_log_is_the_skips_with_their_reasons_and_nothing_else(skips: list[str]) -> None:
    entries = [_skip(i + 1, reason) for i, reason in enumerate(skips)] + [_use(len(skips) + 1)]
    selection = _selection(entries)
    assert check_selection(selection, LISTS, {"fam_a": 1}, frozenset()).passed
    assert skip_log(selection) == [{"family_id": "fam_a", "conversation_id": LIST[i], "position": i + 1, "reason": r} for i, r in enumerate(skips)]


def test_a_conversation_used_twice_in_the_run_or_already_used_is_named() -> None:
    shared = {"fam_a": LIST, "fam_b": [LIST[0]] + LISTS["fam_b"][1:]}
    twice = _selection([_use(1)], extra=[{"family_id": "fam_b", "entries": [_use(1, shared["fam_b"])]}])
    assert check_selection(twice, shared, {"fam_a": 1, "fam_b": 1}, frozenset()).reused == (LIST[0],)
    once = _selection([_use(1)])
    assert check_selection(once, LISTS, {"fam_a": 1}, frozenset({LIST[0]})).reused == (LIST[0],)
    assert check_selection(once, LISTS, {"fam_a": 1}, frozenset({"5"})).passed


def test_a_family_outside_the_candidate_file_is_refused() -> None:
    result = check_selection(_selection([_use(1)], family="fam_z"), LISTS, {"fam_a": 1}, frozenset())
    assert [str(p.check) for p in result.problems] == ["family_not_in_the_candidate_file"]


def test_the_selection_model_never_prints_its_values() -> None:
    selection = _selection([_skip(1, GOLD_MARKER), _use(2)])
    for form in (repr(selection), str(selection), pprint.pformat(selection)):
        assert GOLD_MARKER not in form and LIST[0] not in form


def test_unknown_fields_and_bad_actions_are_refused_by_location(tmp_path: Path) -> None:
    path = tmp_path / "selection.json"
    path.write_text('{"schema_version": 1, "kind": "selection_file", "split": "dev", "families": '
                    '[{"family_id": "fam_a", "entries": [{"position": 1, "conversation_id": "100", "action": "maybe"}]}]}', encoding="utf-8")
    with pytest.raises(BenchmarkError) as error:
        load_selection_file(path)
    assert error.value.msg is MsgId.FILE_FIELD_INVALID and error.value.fields["location"] == "families.0.entries.0.action"


# ---------------------------------------------------------------- Used_IDs_File


def test_used_ids_file(tmp_path: Path) -> None:
    path = tmp_path / "used.txt"
    path.write_text("", encoding="utf-8")
    assert read_used_ids(path) == frozenset()
    path.write_text("12\n\n 7 \n", encoding="utf-8")
    assert read_used_ids(path) == {"12", "7"}
    path.write_text("12\nnot-an-id\n", encoding="utf-8")
    with pytest.raises(BenchmarkError) as error:
        read_used_ids(path)
    assert error.value.msg is MsgId.CONFIG_INVALID
    with pytest.raises(BenchmarkError) as error:
        read_used_ids(tmp_path / "missing.txt")
    assert error.value.msg is MsgId.INPUT_FILE_MISSING and error.value.fields["file"] == "missing.txt"
