"""Lock the Answer_File, then reveal the Design_Key and write the Stage 8B comparison (rubric-evaluation task 9).

Modes
-----
``lock``     Checks ``data/rubric_eval/answers_r1_v1.json`` against the strict Answer_File model and writes its lock
             record ``answers_r1_v1.lock.json`` (SHA-256 and lock time). Refuses when a lock record exists.
``compare``  Needs the lock record to match the current Answer_File bytes. Then runs the reveal check of
             Requirement 4.4: the Guideline, the Items_File and the blank Answer_Sheet against the Commitment_Record,
             the Commitment_Record committed and unchanged, and the Design_Key and Nonce from the private folder
             against the Key_Commitment. Only then reads the Design_Key and the model attempt records and writes
             ``results/rubric_eval/comparison.json`` and ``results/rubric_eval/report.md``.

``--private-folder DIR`` (required for ``compare``) is the folder outside the repository that holds the Design_Key and
the Nonce. The results hold labels, counts and figures only; no Item text, justification text or Design_Key content
is written or printed, and the annotator is named only ``Annotator A``.

Exit codes: 0 ok; 2 a missing or invalid input; 3 refused by the lock or reveal checks.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.fileio import write_bytes_atomic  # noqa: E402
from annotation_autopsy.rubric_eval.answers import SENTENCE_PATTERN, AnswerError, LockRecord, lock_answers, read_answers  # noqa: E402
from annotation_autopsy.rubric_eval.commitment import StudyPaths, git_committed, reveal_problems  # noqa: E402
from annotation_autopsy.rubric_eval.compare import Answer, Labeller, answer_from, compare  # noqa: E402
from annotation_autopsy.rubric_eval.design_key import DesignKey  # noqa: E402
from annotation_autopsy.rubric_eval.items import ItemsFile  # noqa: E402
from annotation_autopsy.rubric_eval.protocol import ModelProtocol, count_sentences, validate_answer  # noqa: E402
from annotation_autopsy.rubric_eval.report import render_report  # noqa: E402
from annotation_autopsy.rubric_eval.runner import amended_final, run_id  # noqa: E402

KEY_NAME = "rubric_design_key_v1.json"
NONCE_NAME = "rubric_design_key_nonce_v1.txt"
DATA = Path("data/rubric_eval")
ANSWERS = DATA / "answers_r1_v1.json"
LOCK = DATA / "answers_r1_v1.lock.json"
RESULTS = Path("results/rubric_eval")
RAW = Path("data/processed/model_runs")


def study_paths(root: Path, private: Path) -> StudyPaths:
    data = root / DATA
    return StudyPaths(guideline=data / "rubric_guideline_v1.md", plan=data / "plan_v1.json", items=data / "items_v1.json",
                      sheet=data / "answer_sheet_r1.html", record=data / "commitment_r1.json",
                      design_key=private / KEY_NAME, nonce=private / NONCE_NAME)


def _sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def model_labeller(run_folder: Path, name: str, item_ids: Sequence[str]) -> tuple[Labeller, dict[str, int | None], int]:
    """Each Item's answer after re-checking its stored attempts under Amendment A2, or None with the failure category.

    Also returns how many Items the re-check made valid that the stored classification had left invalid.
    """
    answers: dict[str, Answer | None] = {}
    reasons: dict[str, str] = {}
    times: dict[str, int | None] = {}
    changed = 0
    reclassified = [0]
    for item_id in item_ids:
        records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((run_folder / "attempts").glob(f"{item_id}-attempt*.json"))]
        answer, category, used, made_valid = amended_final(records)
        for record in records:
            if record.get("answer") is None and record.get("answer_text") is not None and not record.get("error_class") \
                    and validate_answer(record["answer_text"], record.get("finish_reason"))[0] is not None:
                reclassified[0] += 1
        if answer is None:
            answers[item_id], reasons[item_id], times[item_id] = None, str(category), None
        else:
            answers[item_id], times[item_id] = answer_from(answer), (used or {}).get("request_ms")
            stored_final = max(records, key=lambda r: r["attempt"])
            changed += stored_final.get("answer") is None
    return Labeller(name=name, answers=answers, reasons=reasons), times, {"items_made_valid": changed,
                                                                         "attempts_reclassified_as_valid": reclassified[0]}


def run(argv: Sequence[str], *, out: Callable[[str], None] = print, committed: Callable[[Path], bool] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rubric_compare.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("mode", choices=["lock", "compare"])
    parser.add_argument("--private-folder", type=Path)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    if args.mode == "lock":
        try:
            record = lock_answers(root / ANSWERS, root / LOCK)
        except (AnswerError, OSError) as error:
            out(f"REFUSED {str(error).splitlines()[0]}")
            return 3
        out(f"locked {ANSWERS.name}: SHA-256 {record.answer_sha256} at {record.locked_at}")
        return 0
    if args.private_folder is None:
        out("REFUSED compare needs --private-folder")
        return 2
    private = args.private_folder.resolve()
    if private == root or root in private.parents:
        out("REFUSED the private folder must be outside the repository")
        return 2
    try:
        lock = LockRecord.model_validate_json((root / LOCK).read_bytes())
        answers = read_answers(root / ANSWERS)
    except (OSError, ValueError) as error:
        out(f"REFUSED the Answer_File or its lock record cannot be read ({type(error).__name__})")
        return 3
    if lock.answer_sha256 != _sha(root / ANSWERS):
        out("REFUSED the Answer_File differs from its lock record")
        return 3
    paths = study_paths(root, private)
    problems = reveal_problems(paths, committed or git_committed(root), answer_locked=True)
    if problems:
        for problem in problems:
            out(f"FAIL {problem}")
        return 3
    out("reveal check: PASS")
    items = ItemsFile.model_validate_json(paths.items.read_bytes(), strict=True).items
    key = DesignKey.model_validate_json(paths.design_key.read_bytes())
    protocol = ModelProtocol.model_validate_json((root / DATA / "model_protocol_v1.json").read_bytes(), strict=True)
    ids = [i.item_id for i in items]
    given = {a.item_id: a for a in answers.items}
    human = Labeller(name="Annotator A", answers={i: (answer_from(given[i].model_dump()) if i in given else None) for i in ids},
                     reasons={i: "missing from the Answer_File" for i in ids if i not in given})
    human_ms = {i: (given[i].elapsed_submission_ms if i in given else None) for i in ids}
    models, model_ms, amended = [], {}, {}
    human_counts = {"items": len(given),
                    "valid_under_original_count": sum(2 <= len(SENTENCE_PATTERN.findall(a.justification)) <= 4 for a in given.values()),
                    "valid_under_amended_count": sum(2 <= count_sentences(a.justification) <= 4 for a in given.values()),
                    "counts_differ": sum(len(SENTENCE_PATTERN.findall(a.justification)) != count_sentences(a.justification)
                                         for a in given.values())}
    for entry in protocol.models:
        labeller, times, changed = model_labeller(root / RAW / run_id(entry), entry.name, ids)
        models.append(labeller)
        model_ms[entry.name] = times
        amended[entry.name] = changed
    result = compare(items, human, models, key, human_ms, model_ms)
    result["amendment_a2"] = {
        "rule": "Justification sentences end at sentence-ending punctuation followed by whitespace and a capital letter, digit, "
                "quotation mark or bracket, or at the end of the text; stored model answers were re-checked without a new call.",
        "per_model": amended,
        "attempts_note": "A failed Item usually has two failed attempts (the first and its one retry), so attempts reclassified can be "
                         "up to twice the Items made valid.",
        "annotator": human_counts,
        "annotator_note": "The Answer_Sheet enforced the original count, which also splits numbers such as 3.8, and showed a live count; "
                          "every annotator Item stays valid as submitted, and the counts above show how many justifications the two "
                          "counts treat differently and whether any would fall outside 2 to 4 sentences under the amended count.",
    }
    folder = root / RESULTS
    folder.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(folder / "comparison.json", (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    write_bytes_atomic(folder / "report.md", render_report(result).encode("utf-8"))
    out(f"wrote {RESULTS.as_posix()}/comparison.json and report.md")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    return run(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    sys.exit(main())
