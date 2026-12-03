# Implementation Plan: investigation-engine

## Overview

Stage 9. Tasks run in order. Manisha Nagda runs every command that uses the network and every Git command. No task reads a gold key except tasks 9 and 11, after the run they score.

## Cross-cutting rules

- Synthetic data and the fake provider in every test. No network in tests.
- No conversation text, QC reason or model text in printed output.
- Held-out files, caches and per-case results stay in the held-out folder.
- A revised item shown for approval needs fresh approval.

## Tasks

- [x] 1. Spec approval
  - Approval: Manisha Nagda approves requirements.md, design.md and tasks.md.
  - _Requirements: 1.1 to 13.4_

- [x] 2. Guideline clauses, Guideline_Relations and rule candidates
  - `engine/guideline.py`, `engine/relations.py`, `data/engine/guideline_relations_v1.json`, `engine/candidates.py` and tests: every relation found on its line, and each relation itself checked (each exception pair matches the sentence "This is an exception to rule N" of the exception's own clause, each opposing pair holds two clauses whose texts give opposite answers for the named situation, each phrase belongs to the rule it names); the determinism property; each exception's `implied_answer` and `parent_implied_answer`, refused unless both are Yes or No and opposites; a synthetic relation entry that is found on its line but states a wrong relationship is refused.
  - Approval (required, not a formality): Manisha Nagda approves the Guideline_Relations file, entry by entry, before the first dev run. The file states that line checks show each entry exists and that the approval covers whether each relationship is right and complete.
  - _Requirements: 3.1 to 3.6, 4.7 to 4.9_

- [ ] 3. Execution modes and investigation inputs
  - `engine/modes.py`, `engine/inputs.py`, and the first part of `engine/config.py` (loading the Configurations, the canonical configuration hash and the `engine-v1` freeze helper, which `modes.py` needs; task 5 adds the rest), with tests for both input kinds, a batch stopped by a missing or corrupt guideline manifest, a case-level unknown version that writes a no-call dossier while the run continues, the version refusal and the excluded fields; the three modes; a held-out file or folder given in dev mode, and in held-out mode before the freeze checks pass, refused before it is opened (recording opener); the dev path and SHA-256 check; held-out checks in their stated order; a second held-out run of a configuration refused; an app import refused in dev and held-out mode; Run_ID format and uniqueness, and a Run_ID folder that already exists refusing the run before anything is written.
  - _Requirements: 2.1 to 2.5, 1.3, 1.4, 1.6, 7.1, 7.3, 12.1 to 12.6, 13.1_

- [ ] 4. Pre-judgement checks, post-judgement checks and the Judgement schema
  - `engine/precheck.py`, `engine/fixed_checks.py`, `engine/validate.py`, `engine/prompt.py` and property tests: Pre_Judgement_Checks choose no deciding rule or outcome; exact Spans reject any changed character and a wrong offset, and a repeated phrase is told apart by its offsets; the post-judgement order; reporting-only and process-only Judgements end as insufficient_evidence with outcome_basis no_rule_decides, only with a non-empty list, tested against every relevant original outcome and basis, with the model's own outcome, basis and deciding rules kept; the final-pair assertion on every case path (valid Judgement, override, Engine_Failure, unknown or absent guideline version, unavailable or ambiguous reviewer record); `section_8_introduction` is a Clause_ID and never a deciding rule; an empty deciding_rules list with every outcome and basis; every outcome and basis pair; an unlisted exception, opposing pair or phrase is refused; an explicit exception, a merely narrower rule and an exception whose Span is missing are each tested; an applied exception whose QC reason claims `Yes` gets `contradicts_reviewer_reason` and one whose QC reason claims `No` gets `supports_reviewer_reason`, each refusing the opposite quoted direction, tested end to end from a synthetic Investigation_Input of each kind through `claimed_answer`; a non-binary recorded answer and a QC decision that is not a rejection each give `context_only` for both input kinds; the retry message names the failed checks, repeats the clauses and holds no outcome; rule-quote directions checked against clause roles (an opposing pair needs opposite directions, an ambiguous phrase is context_only).
  - _Requirements: 4.1 to 4.13, 6.1 to 6.4, 5.2_

- [ ] 5. Judgement step, records and cache
  - `engine/judge.py`, `engine/records.py` and the rest of `engine/config.py` with the fake provider; retry, malformed output and second-failure Engine_Failure, cache reuse only on an exact key, budget stop and freeze check tests; the maximum spend counts transport retries at their maximum allowance and every remaining dev and held-out configuration, estimated per request against its own cache key; a cached first attempt that failed a check keeps the retry's allowance; the 4.00 US dollar Stage 9 allocation and the 10.00 US dollar cap are each enforced; a provider wait that cannot be met stops the run; no earlier run record is overwritten.
  - _Requirements: 5.1, 5.3, 5.4, 6.4 to 6.6, 7.1, 7.3, 8.1 to 8.7, 13.2, 13.3_

- [ ] 6. Dossier assembly and the run command
  - `engine/dossier.py`, `scripts/run_engine.py`; every dossier validates with `report/dossier_validate.validate_dossier_bytes`; `test_dossier_field_mapping` covers every row of Appendix A for both input kinds, including the Engine_Failure dossier (an available guideline card with no clauses, no reason code and no finding, with the failure and its check names in the `engine_failure` missing-information item) and the cases that end without a model call; one synthetic dossier whose findings carry different directions; two disputes of one submission with different dossier IDs; held-out root refusal with links; per-configuration folders named by Run_ID; import-layer scan for engine, evaluation and both scripts.
  - _Requirements: 1.1 to 1.5, 9.1 to 9.7, 8.3, 8.6_

- [ ] 7. Scorer
  - `evaluation/score.py`, `scripts/score_engine.py`; the expected run set is fixed by the configurations file; refusal before the gold key is opened when an expected configuration is omitted, a held-out record is missing or duplicated, a record is incomplete or does not match its configuration name and hash or input-file hash, a case output is missing, duplicated or extra, or, for held-out, the `engine-v1` commit differs; hand-computed reference example; bootstrap seed; non-overlapping exercised-rule split; agreement figures from the sealed records.
  - _Requirements: 10.1 to 10.7_

- [ ] 8. Checkpoint - full suite passes
  - _Requirements: 11.1 to 11.4_

- [ ] 9. Configurations and the first dev run
  - Approval: Manisha Nagda approves `data/engine/configurations.json`, including the external model and its price record, before any call.
  - She runs both configurations on the sealed dev Case_Input_File; then the scorer reads the dev gold key.
  - _Requirements: 7.2, 10.2, 10.3_

- [ ] 10. Development on dev only, then freeze
  - Changes to prompts, candidates or checks are made on dev results only and recorded with their Run_IDs, the change and their dev scores. Every dev run keeps its own immutable records; none is overwritten or reused from another revision. The dossiers of the dev cases are regenerated for the app.
  - Approval: Manisha Nagda approves the freeze; she creates the `engine-v1` tag.
  - _Requirements: 7.3, 13.1 to 13.4_

- [ ] 11. Held-out run (Stage 10)
  - Manisha Nagda runs both frozen configurations once on the held-out Case_Input_File with folders inside the held-out folder, then the scorer.
  - _Requirements: 7.4, 7.5, 10.4 to 10.6, 12.3, 12.4_
