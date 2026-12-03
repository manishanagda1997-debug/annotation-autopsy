# Implementation Plan: rubric-evaluation

## Overview

Stage 8B. Tasks run in order. Manisha Nagda runs every Git command and every command that uses the network or a model. The Design_Key and the Nonce stay in the private dev folder until task 9.

## Cross-cutting rules

- Synthetic data and fake providers in every test. No network in tests.
- No Item text, Design_Key content or model text in printed output; IDs, counts, hashes and pass/fail only.
- A revised item shown for approval needs fresh approval.

## Tasks

- [x] 1. Spec approval
  - Approval: Manisha Nagda approves requirements.md, design.md and tasks.md.
  - _Requirements: 1.1 to 9.3_

- [x] 2. Structure file approval gate
  - Exact lines for `.kiro/steering/structure.md`: `.kiro/specs/rubric-evaluation/`, `src/annotation_autopsy/rubric_eval/`, `scripts/rubric_*.py`, `data/rubric_eval/`, `tests/rubric_eval/`, `results/rubric_eval/`.
  - Approval: Manisha Nagda approves the exact lines before structure.md changes.

- [x] 3. Guideline copy, plan file and models
  - `data/rubric_eval/rubric_guideline_v1.md` (unchanged copy, checked for the three agreed rules before its hash is recorded), `plan_v1.json`, `rubric_eval/guideline.py`, `items.py`, `design_key.py` and tests.
  - _Requirements: 2.1 to 2.4, 3.1, 3.7, 3.8_

- [x] 4. Coverage_Matrix
  - Written privately first; the coverage check passes with every dimension exercised by at least four Scenarios where the Guideline allows it.
  - Approval: Manisha Nagda reviews the coverage counts (counts only in chat).
  - _Requirements: 3.3_

- [x] 5. Items and Design_Key
  - The 20 Scenarios of Requirement 3.2 written as coherent assistant work, the 4 Parallel_Repeats written for the Scenarios and positions of the secure draw and checked for equivalence with their originals (same planted issues, dimensions, severities and sections; no shared name, number, place, date or sentence), with the testable parts checked in code by the Parallel_Repeat check and its tests, then the Design_Key from the finished Items. Item quality checks: enough context, tool results consistent with the starting state, no accidental contradiction, no response that uses information only the Evaluator_Only_Evidence holds, no Author_Only_Material in any Item, a defensible Guideline basis for every planted issue, nothing that depends on unavailable information; a separate plausibility check for the silent no-op, the timeout retry, the prompt injection, the health item and the arithmetic item.
  - Approval: Manisha Nagda approves the Items, reviewed without the Design_Key.
  - _Requirements: 3.1 to 3.10_

- [x] 6. Answer_Sheet and commitment
  - `rubric_eval/sheet.py`, `answers.py`, `commitment.py`, `scripts/rubric_make_sheet.py` and tests. Nonce generated; Commitment_Record written.
  - Approval: Manisha Nagda commits and pushes the Guideline copy, `plan_v1.json`, the Items_File, the blank Answer_Sheet and the Commitment_Record; the release check verifies the Guideline, the plan file's Guideline hash, the Items_File and the blank Answer_Sheet against their digests and the working Commitment_Record against its committed version; only then is the sheet released to the separate annotator.
  - _Requirements: 4.1 to 4.3, 4.5, 5.1 to 5.8_

- [x] 7. Model protocol and runner
  - `rubric_eval/protocol.py`, `runner.py`, `scripts/rubric_run_models.py` and tests with fake providers.
  - Approval: Manisha Nagda approves `model_protocol_v1.json` after the current prices are read (network yes).
  - _Requirements: 6.1 to 6.7, 7.1 to 7.4_

- [ ] 8. Model runs
  - Estimate and maximum spend shown; Manisha Nagda's yes; runs in her terminal; run summaries committed, while the raw requests and responses stay in the git-ignored `data/processed/model_runs/` folder, as in Stage 4.
  - _Requirements: 6.2, 6.5, 6.6, 7.2 to 7.4_

- [ ] 9. Lock, reveal and comparison
  - Answer_File locked; Items_File and blank sheet verified; Design_Key and Nonce revealed together; Key_Commitment verified; `rubric_eval/compare.py`, `scripts/rubric_compare.py` and tests; stored model attempts re-checked under Amendment A2 with the counts reported; `results/rubric_eval/` generated.
  - Approval: Manisha Nagda commits the results.
  - _Requirements: 4.4, 6.8, 8.1 to 8.10, 1.1 to 1.4, 9.3_

- [ ] 10. Checkpoint - the rubric-evaluation tests pass, and the full suite in the night batch
