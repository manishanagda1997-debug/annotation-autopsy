# Implementation Plan: investigation-engine

## Overview

Stage 9. Tasks run in order. Manisha Nagda runs every command that uses the network and every Git command. No task reads a gold key except tasks 9 and 11, after the run they score.

## Cross-cutting rules

- Synthetic data and the fake provider in every test. No network in tests.
- No conversation text, QC reason or model text in printed output.
- Held-out files, caches and per-case results stay in the held-out folder.
- A revised item shown for approval needs fresh approval.

## Tasks

- [ ] 1. Spec approval
  - Approval: Manisha Nagda approves requirements.md, design.md and tasks.md.
  - _Requirements: 1.1 to 11.4_

- [ ] 2. Guideline clauses, Guideline_Relations and rule candidates
  - `engine/guideline.py`, `engine/relations.py`, `data/engine/guideline_relations_v1.json`, `engine/candidates.py` and tests: every relation found on its line, and each relation itself checked (each exception pair matches the sentence "This is an exception to rule N" of the exception's own clause, each opposing pair holds two clauses whose texts give opposite answers for the named situation, each phrase belongs to the rule it names); the determinism property.
  - Approval (required, not a formality): Manisha Nagda approves the Guideline_Relations file, entry by entry, before the first dev run. The file states that line checks show each entry exists and that the approval covers whether each relationship is right and complete.
  - _Requirements: 3.1 to 3.6, 4.4 to 4.6_

- [ ] 3. Investigation inputs
  - `engine/inputs.py` and tests for both input kinds, the version refusal and the excluded fields.
  - _Requirements: 2.1 to 2.5, 1.3, 1.4_

- [ ] 4. Fixed checks and Judgement checks
  - `engine/fixed_checks.py`, `engine/validate.py`, `engine/prompt.py` and property tests: exact spans reject any changed character; reporting-only and process-only Judgements end as insufficient_evidence; an unlisted exception, opposing pair or phrase is refused; an explicit exception, a merely narrower rule and an exception whose span is missing are each tested.
  - _Requirements: 4.1 to 4.9, 6.1 to 6.3, 5.2_

- [ ] 5. Judgement step, records and cache
  - `engine/judge.py`, `engine/records.py`, `engine/config.py` with the fake provider; retry, Engine_Failure, cache reuse, budget stop and freeze check tests.
  - _Requirements: 5.1, 5.3, 5.4, 6.4 to 6.6, 7.1, 7.3, 8.1 to 8.6_

- [ ] 6. Dossier assembly and the run command
  - `engine/dossier.py`, `scripts/run_engine.py`; every dossier validates against `report/dossier_format.py`; the field mapping table; held-out root refusal with links; per-configuration folders; import-layer scan for engine, evaluation and both scripts.
  - _Requirements: 1.1 to 1.5, 9.1 to 9.6, 8.3, 8.6_

- [ ] 7. Scorer
  - `evaluation/score.py`, `scripts/score_engine.py`; refusal unless every expected Run_Record is complete and matches its configuration name and hash, input-file hash, case count and, for held-out, the `engine-v1` commit; hand-computed reference example; bootstrap seed; non-overlapping exercised-rule split; agreement figures from the sealed records.
  - _Requirements: 10.1 to 10.7_

- [ ] 8. Checkpoint - full suite passes
  - _Requirements: 11.1 to 11.4_

- [ ] 9. Configurations and the first dev run
  - Approval: Manisha Nagda approves `data/engine/configurations.json`, including the external model and its price record, before any call.
  - She runs both configurations on the sealed dev Case_Input_File; then the scorer reads the dev gold key.
  - _Requirements: 7.2, 10.2, 10.3_

- [ ] 10. Development on dev only, then freeze
  - Changes to prompts, candidates or checks are made on dev results only and recorded with their dev scores. The dossiers of the dev cases are regenerated for the app.
  - Approval: Manisha Nagda approves the freeze; she creates the `engine-v1` tag.
  - _Requirements: 7.3_

- [ ] 11. Held-out run (Stage 10)
  - Manisha Nagda runs both frozen configurations once on the held-out Case_Input_File with folders inside the held-out folder, then the scorer.
  - _Requirements: 7.4, 7.5, 10.4 to 10.6_
