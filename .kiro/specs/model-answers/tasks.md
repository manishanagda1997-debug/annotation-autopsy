# Implementation Plan: model-answers

## Overview

The plan builds everything that needs no provider first, on fixtures, Fake_Providers and Fake_Transports (groups 1 to 8). Then it prepares the approvals, runs the Capability_Check and a dry run, and only after the owner approves it makes live requests, one dataset at a time (group 11). The comparison code is written and tested on fixtures before any live result exists (group 10). The language is Python 3.13.

The datasets are DICES-350, PrivacyAlign, GoEmotions and Measuring Hate Speech. CrowdSpeech and JudgmentBench are excluded (R1.4, R1.5). Gate number M8 is not used.

No live request, no network use, no key access and no commit happens in any task without the approval named on it. Tasks leave their work uncommitted. The owner commits or approves each commit. No task edits `requirements.md`, `design.md` or any file of another spec, a Field_Mapping, a Dataset_Record, a committed sample, a DICES file or the held-out set, and no task changes shared code, pins or an existing test except as approved at gate M1.

## Cross-cutting rules

- Network and live-call tasks ask first and wait for an explicit yes. The development agent never reads `.env`, never asks for a key, never prints one, and never runs a command with `--live`. The owner loads keys only into a separate terminal that the owner opens, never a Kiro terminal, and starts every live run there (R3.6, R10.8).
- No file under `src/` or `scripts/` contains a key variable name, a key value or the file name `.env`. The variable names live in `data/model_answers/providers.json` (R3.6, D16).
- Tests use Fake_Providers and Fake_Transports only, and no test reads real data, `.env` or a key (R10.9). Fixtures are synthetic and written for the test.
- No Forbidden_Field in any builder, template, fixture prompt or Capability_Check item (R5). Canary tests run in every checkpoint.
- The full suite (`python -m pytest`) runs at each checkpoint, including the existing static scans.
- Every function is small, typed and tested (`tech.md`).
- A revised draft of anything shown for approval voids the earlier approval of that gate (R11.3).
- Stage 1 files, the PrivacyAlign test items and the held-out set are never read for selection or written (R1.7, R1.8, R6.7).
- The M2, M3, M4 and M5 packs may be presented in one chat. Each stays a separate approval with its own `approvals/<gate>.json` (R11.2), and no approval implies another.

## Coverage register

| Requirement | Covered by |
|---|---|
| R1 | 1.2, 6.1, 11.4, 12.2 |
| R2 | 9.1 to 9.4 |
| R3 | 2.1, 3.1, 8.1, 8.2, 8.3 |
| R4 | 4.1, 5.1, 5.2 |
| R5 | 3.1, 5.3 (P1 to P4, P17, P23) |
| R6 | 6.1, 6.2, 7.2 |
| R7 | 8.4 (P14 to P16, P20, P22) |
| R8 | 10.1, 10.2 (P19) |
| R9 | 7.1, 7.2, 7.4, 8.4 (P9, P11) |
| R10 | 8.3, 8.4 (P10, P18) |
| R11 | 2.1, 8.4, 11.1, gate matrix |
| R12 | 12.1, 12.2 |

## Gate matrix

| Gate | What the owner approves | Blocks start | Blocks completion |
|---|---|---|---|
| M1 | The `structure.md` change (new package, `data/model_answers/`, `results/model_answers/`, `tests/model_answers/`, scripts line, `model_runs` line, committed-folders paragraph), the exact-path allow-list entry `scripts/model_transport.py` in the five scan and test files of design "Existing tests and scans amended at gate M1" (`tests/support/study_scans.py`, `tests/support/network_scan.py`, `tests/test_project_hygiene.py`, `tests/study/test_no_network_outside_fetch.py`, `tests/study/test_static_scans.py`), approved at M1 and applied in task 8.3 together with `scripts/model_transport.py` with no further approval, the `model_answers` hook area in `scripts/hook_tests.py`, `.kiro/hooks/fast-tests-on-save.json` and `tests/test_hook_tests_script.py`, and open issue I9 | 3.1 onward | none |
| M2 | `provider_terms.json` for the three providers (exact paid-tier terms, training exclusion, retention, abuse monitoring, human review, deletion, the Google paid tier) and `dataset_use.json` with an explicit `approved` or `refused` decision, evidence, source and date for each of the 12 dataset and provider combinations, including unresolved rights (I7, R3.8). No dataset text leaves for a provider before its combination is approved | 9.2, 11.1 | none |
| M3 | Candidate model IDs, `prices.json`, `plan.json` Settings with output limits per provider and Task_Type, retry limits, the capability plan (items, thresholds, maximum cost of the check) | 9.2 (live capability run) | none |
| M3R | Capability results: which models pass, the final model IDs | 11.1 | none |
| M4 | Prompt set: templates, DICES question texts (I1), Output_Schemas, Allowlists, the Stage 4 table columns, the Measuring Hate Speech item wording, response options, numeric mapping, scale direction and 0 to 2 scale verified from the authors' published source with its location (I5, R4.6), and open issues I2 and I3 wording | 9.1, 11.1 | 5.4 |
| M5 | Case_Manifests of every dataset, the DICES-350 draw and seed, the PrivacyAlign Presented_Order assignment, open issue I4 | 11.1 | 6.2 |
| M6 | Dry_Run report from real manifests, prompts and prices: projected maximum cost against the Planned_Budget and the Hard_Cap, tokens per provider, the plan version of the cap and buckets | 11.1 | 7.4 |
| M7 | Live run start, per dataset stage: all of M2 to M6 hold | each stage of 11.x | none |
| M8 | Withdrawn with decision O1 (JudgmentBench). The number is not reused. | none | none |
| M9 | Commit of the committed files of this feature, and of results | none | 12.3 |

## Approval register

| Id | Task | Approved item | Who |
|---|---|---|---|
| A1 | 2.1 | M1 amendments, shown as exact before and after text | owner |
| A2 | 8.2 | M2 provider terms and dataset use (owner fills the file) | owner |
| A3 | 9.1 | M3 candidate IDs, prices, Settings and output limits, capability plan | owner |
| A4 | 9.4 | M3R capability results and final IDs | owner |
| A5 | 5.4 | M4 prompt set and Stage 4 table columns | owner |
| A6 | 6.2 | M5 manifests, DICES-350 draw, Presented_Order | owner |
| A7 | 7.4 | M6 projected cost | owner |
| A8 | 11.1 to 11.4 | M7 live run, per dataset | owner |
| A9 | 12.3 | M9 commit | owner |

## Tasks

- [x] 1. Read-only preparation
  - Depends on: none
  - Gates: none
  - Approval: none
  - [x] 1.1 Re-verify the facts of the design against the committed files
    - Depends on: none
    - Gates: none
    - Approval: none
    - Re-read the facts F2 to F17 of `design.md` against the current committed files and the processed table headers (headers, counts and ID columns only), and report any difference. Check the unverified items U3, U4 and the two items that cannot be settled offline (U1, U2). Do not edit any file under `data/`, any Field_Mapping or any Dataset_Record.
    - Done: every name used by an Allowlist is confirmed, or listed as an open issue.
    - _Requirements: 3.3, 4.3 to 4.6, 7.6_
  - [x] 1.2 Write `data/model_answers/scope.md`
    - Depends on: 1.1
    - Gates: none
    - Approval: none
    - Record the purpose, the exploratory wording, the four datasets, the CrowdSpeech exclusion reason (audio not collected, no shared audio input among the three models), the JudgmentBench exclusion reason (rubric item definitions and PDF task documents not collected, F16; the stage 3 collection stays unchanged), the Measuring Hate Speech scope (the published description gives 42 subgroups, the committed file holds 57 subgroup columns, the model task uses the 8 groups only, and nothing is claimed about the 57, I6), the PrivacyAlign information-condition statement (annotators also see a story, a data subject and a data recipient that the release does not contain, so differences cannot be attributed to model quality alone, I3), the PrivacyAlign input description (four released fields, not the annotator interface) and the PrivacyAlign test-item exclusion.
    - Done: file exists and matches R1.4, R1.5, R1.8, R4.4 and R4.6.
    - _Requirements: 1.1 to 1.5, 1.8_

- [x] 2. Structure and test-support amendments
  - Depends on: 1.1
  - Gates: M1
  - Approval: APPROVAL REQUIRED, A1
  - [x] 2.1 Gate M1
    - Depends on: 1.1
    - Gates: M1 (this task clears it)
    - Approval: APPROVAL REQUIRED: show in chat the exact before and after text of every `structure.md` line of design "Change to `structure.md`", the exact change of each of the five files in design "Existing tests and scans amended at gate M1", the hook area, and open issue I9; edit only after an explicit yes; a requested change means a revised draft and any earlier approval is void
    - After approval apply the `structure.md` edits and the hook area. The five allow-list edits are approved here and applied in task 8.3, in the same change that creates `scripts/model_transport.py`; no further approval is needed then. No other existing file or test is edited, and `requirements.txt`, `tech.md` and `.gitignore` are not edited.
    - Done: the existing suite passes.
    - _Requirements: 10.10, 11.5_

- [x] 3. Configuration, allowlists and the Key_Join
  - Depends on: 2.1
  - Gates: M1
  - Approval: none
  - [x] 3.1 Models, allowlist loader, Key_Join and Case_Inputs
    - Depends on: 2.1
    - Gates: M1
    - Approval: none
    - Create the package skeleton and `config.py` (frozen pydantic models, `extra="forbid"`: Plan, Settings, PriceRecord, ProviderTerms, ProvidersFile, Approval, Allowlist) and `allowlist.py` with the mapping check that rejects `research_only`, `derived` true, label, reason, worker and timing targets and every Forbidden_Field. Write the four Allowlists as committed JSON and `providers.json` with the key variable names (names only, no value). The licence check reads the Dataset_Records through the existing models and refuses an unconfirmed licence; the DICES-350 licence is read from the recorded constant of `NOTICE`.
    - Tested by: `tests/model_answers/test_allowlist.py` (P2, P3), model validation tests with synthetic documents, a test that no file under `src/` or `scripts/` contains a key variable name, and a test that `providers.json` holds names only.
    - Done: invalid documents are rejected, the four Allowlists load and pass the mapping check.
    - Implement `case_inputs.py`: for GoEmotions and Measuring Hate Speech, read only `original_record_id` and `task_id` of the Shared_Table and the Allowlist column of `linked_model_input.csv`, reduce to one Case_Input per task, and exclude and count a task whose texts differ; for PrivacyAlign and DICES-350, read only the Allowlist columns and the key. Write Case_Inputs to the Run_Folder.
    - Tested by: `test_case_inputs.py` (P4): canaries in every other column, an instrumented reader that records the requested columns, a task with differing texts, a record that has no task.
    - Done: only the permitted columns are read, and the canary test fails when a column is added.
    - _Requirements: 3.3, 3.6, 5.1, 5.2, 5.3, 5.4_

- [x] 4. Output schemas and validation
  - Depends on: 3.1
  - Gates: M1
  - Approval: none
  - [x] 4.1 Schemas and validator, DICES aggregates and presented-order mapping
    - Depends on: 3.1
    - Gates: M1
    - Approval: none
    - Create `schemas.py` with the four Output_Schemas and `validate_answer`, and the four committed files `data/model_answers/schemas/<task_type>.v1.json`, generated from the Output_Schemas, with a test that fails when a committed file and its Output_Schema differ. Invalid answers return a reason and are never repaired. The rationale limit is 400 characters. GoEmotions: 28 names, no duplicates, `neutral` only alone, empty allowed and not `neutral`. Measuring Hate Speech: nine integers 0 to 4, `hatespeech` 0 to 2, eight booleans. PrivacyAlign: booleans and six preference values.
    - Tested by: `test_schemas.py` (P12: wrong value, missing field, extra field, duplicate label, a 29th GoEmotions name, `neutral` with another label, `neutral` alone, an empty selection, an empty selection that is never equal to `neutral`, a string where a boolean is required).
    - Done: all invalid forms are rejected and all valid forms pass.
    - Implement `derive_aggregates` by the documented rule, Q1 excluded.
    - Tested by: `test_dices_aggregates.py` (table cases and a hypothesis property).
    - Done: rule matches the mapping, section B.
    - Implement `map_presented_to_original` for the PrivacyAlign answer: exchange the two assessments and the preference values `agent_a`↔`agent_b` and `agent_a_slightly`↔`agent_b_slightly` for a swapped Case, leave the rest, and return both forms.
    - Tested by: `test_presented_order.py` (P8): a swapped Case is always mapped back to the original candidate identity before storage and before any metric, an unswapped Case is unchanged, mapping twice is the identity, `tie` and `unsure` are unchanged, identities of the candidates never change.
    - Done: tests pass on all six preference values.
    - _Requirements: 4.2 to 4.7, 6.8_
  - [x] 4.2 Checkpoint: run the full suite.

- [x] 5. Prompts and request builders
  - Depends on: 3.1, 4.1
  - Gates: M1, M4
  - Approval: APPROVAL REQUIRED at 5.4, A5
  - [x] 5.1 Templates for DICES-350, GoEmotions and Measuring Hate Speech
    - Depends on: 3.1, 4.1
    - Gates: M1
    - Approval: none
    - Write the Prompt_Templates, the builders and the draft DICES `questions.v1.json` (project-written, not the demonstration guideline, I1). Placeholders match the Allowlist. The prompt asks for a short explanation, not step-by-step reasoning. Write `data/model_answers/measuring_hate_speech_mapping.json` as R4.6 sets out (author evidence, dataset evidence, secondary evidence kept apart; the integer coding and the position of `unclear` marked as a project mapping; the `status` reversal between levels 0 and 1 stated). The Measuring Hate Speech prompt paraphrases the item meanings and uses the option labels of the authors' instrument with the integer coding of the mapping record, and states nothing beyond them (I5, R4.6). Add a real-data test, marked `real_data`, that recomputes the per-level row count and mean `hate_speech_score` from the pinned file, compares them with the mapping record, and checks that the lowest level of every item has a lower mean than the highest; it does not require every adjacent pair to rise. The GoEmotions prompt states that `neutral` is chosen alone.
    - Tested by: `test_builders_simple.py`, `test_render.py`.
    - Done: renders on synthetic fixtures with a stable Prompt_Hash.
    - _Requirements: 4.2, 4.3, 4.5, 4.6_
  - [x] 5.2 Template for PrivacyAlign
    - Depends on: 3.1, 4.1
    - Gates: M1
    - Approval: none
    - Write the template and builder for the four-field input and the Presented_Order. The prompt describes the input as a text input and names no source model, no stratum, no split. The renderer swaps only the two action texts for a `swapped` Case and labels the positions A and B.
    - Tested by: `test_builders_privacyalign.py` (P8): a swapped Case shows the original B action first, the field names `model_a`, `model_b` and `pair_family` never appear, the original A and B identities are kept in the stored record.
    - Done: renders for both orders, no model identity field appears.
    - _Requirements: 4.4, 5.3, 6.8_
  - [x] 5.3 Label-leakage tests, boundary scan and key-scan test
    - Depends on: 3.1, 5.1, 5.2
    - Gates: M1
    - Approval: none
    - Create `tests/model_answers/test_label_leakage.py`: a synthetic fixture with a unique canary string in every Forbidden_Field of every dataset; assert no canary appears in any Rendered_Prompt and in any Capability_Check item. Assert a builder rejects a non-listed field and that every placeholder is on its Allowlist.
    - Done: P1 and P2 pass, and a deliberately planted canary field makes the test fail (checked once by a temporary edit that is reverted).
    - Add `tests/model_answers/test_boundaries.py`: request modules import no comparison module and no table reader except `case_inputs.py` (P17), only `scripts/model_transport.py` imports a network module, a planted `urllib.request` import at any other Stage 4 path or at a near-miss path (for example `scripts/model_transport_x.py` or `src/annotation_autopsy/model_answers/model_transport.py`) is flagged by both scans, nothing imports `ssl`, `socket` or `http.client`, no source file contains a key variable name, and a template contains no dataset text.
    - Done: scan passes and fails on a planted import.
    - Tested by: a test that the unchanged `scan_env_and_keys` still reports a secret value planted anywhere in a temporary tree under `src/` and `scripts/` (P23).
    - _Requirements: 3.6, 5.1, 5.5, 5.6, 10.2_
  - [x] 5.4 Approval gate M4
    - Depends on: 5.1, 5.2, 5.3
    - Gates: M4 (this task clears it)
    - Approval: APPROVAL REQUIRED: show the four templates, the DICES question texts, the schemas and Allowlists, one rendered fixture example per Task_Type (including both PrivacyAlign orders), the two Stage 4 table column lists with the O6 coverage mapping, the Measuring Hate Speech mapping record with the source location of each author statement and the dataset evidence (gate M4 is not approved without it), and the open issues I1 and I2; stop; the owner writes `approvals/M4.json`
    - Done: owner has approved, or sent changes.
    - _Requirements: 4.3, 7.6, 11.1, 11.2_

- [x] 6. Case selection and manifests
  - Depends on: 3.1
  - Gates: M1, M5
  - Approval: APPROVAL REQUIRED at 6.2, A6
  - [x] 6.1 Selector, DICES-350 draw and presented-order assignment
    - Depends on: 3.1
    - Gates: M1
    - Approval: none
    - Implement `select_cases` (`sha256-order-v1` through the existing `order_key`, label `model-answers|<dataset_id>|<task_type>`, maximum 100, shortfall and reason) and `build_manifest` (IDs only). The selector has no parameter for a label, a Rating_Count or any human value.
    - Tested by: `test_select.py` (P5, P7): determinism, subset, not the first 100, unchanged when human columns change, shortfall (PrivacyAlign 90), no Rating_Count filter.
    - Done: tests pass on synthetic samples.
    - Implement `draw_dices_sample`: read only the `conversation_id` column of `dices350_operational.csv`, sort the 350 distinct texts, draw exactly 100, and write the one DICES-350 sampling record, `manifests/dices350/safety_rating/m1.json` (IDs, seed, label, SHA-256 of the sorted list, SHA-256 of the raw file from its provenance file), marked provisional. Create no second record, copy or competing file. A regenerated draft replaces that file. The seed stays provisional until the manifest is generated and verified (a second run is byte-identical and the counts match), then M5 approves it. The draw reads the `conversation_id` column of the real file and prints counts only.
    - Tested by: `test_dices_draw.py` (P6, a test that exactly one DICES-350 sampling file exists): exactly 100 distinct IDs of a 350-ID fixture, deterministic, order-independent, a fixture with canary values in the other columns, and SHA-256 of every stage 1 file path under `data/cohorts/`, `data/processed/dices350_*`, `data/raw/` and `results/dices_validation/` equal before and after.
    - Done: tests pass, and the real draw gives 100 IDs from 350.
    - Implement `assign_presented_order` by stratum with the label `model-answers|privacyalign|presented-order`: exactly floor(n/2) swapped per stratum, the first floor(n/2) in order, recorded in the manifest.
    - Tested by: `test_presented_order_assignment.py` (P8): balance per stratum for odd and even sizes, determinism, same result for every provider, no human value is an input.
    - Done: tests pass.
    - _Requirements: 6.1 to 6.8_
  - [x] 6.2 Manifests and approval gate M5
    - Depends on: 1.1, 6.1, 7.2
    - Gates: M5 (this task clears it)
    - Approval: APPROVAL REQUIRED: the four manifests (IDs only), counts, shortfalls, exclusions, the DICES-350 draw with its seed, the PrivacyAlign Presented_Order counts per stratum, and open issue I4; stop. Generate the manifests only after the owner has approved the plan seed.
    - Done: manifests are committed-ready, same Cases for all providers, and no stage 1 file changed.
    - _Requirements: 6.1 to 6.8_

- [x] 7. Budget and dry run
  - Depends on: 5.1
  - Gates: M1, M6
  - Approval: APPROVAL REQUIRED at 7.4, A7
  - [x] 7.1 Token estimate and cost, ledger, buckets and `may_send`
    - Depends on: 3.1
    - Gates: M1
    - Approval: none
    - Implement `estimate_tokens` (conservative character bound) and `max_cost`.
    - Tested by: `test_budget_estimate.py`.
    - Done: estimates are never below a fixed reference count on fixtures.
    - Implement the append-only Ledger (reserve, actual, correction), the Planned_Budget and Contingency_Reserve buckets, the total check against the Hard_Cap, unresolved reservations, and `may_send`.
    - Tested by: `test_ledger.py` (P9, P11): property test over price, token, bucket and ledger sequences; interrupted-write case; corrupt line stops the run; a timeout stays reserved until a correction; a retry draws on the contingency bucket; a bucket never lends.
    - Done: neither bucket nor the total is exceeded in any generated sequence.
    - _Requirements: 9.1 to 9.3, 9.5 to 9.7_
  - [x] 7.2 Dry-run report and context-window exclusion
    - Depends on: 5.1, 5.2, 6.1, 7.1
    - Gates: M1
    - Approval: none
    - Render every prompt for every Case and provider, estimate tokens, apply `max_cost`, list the longest prompts, and write a committed summary of counts and costs against the Planned_Budget and the Hard_Cap. No network.
    - Tested by: `test_dry_run.py` with synthetic manifests and prices.
    - Done: report shows the total against both limits.
    - Add the exclusion of Cases whose rendered prompt exceeds a model's context window, with the window sizes read from `prices.json`.
    - Tested by: `test_select_context.py`.
    - Done: exclusions are counted and listed.
    - _Requirements: 6.4, 9.3_
  - [x] 7.3 Checkpoint: run the full suite.
  - [x] 7.4 Approval gate M6
    - Depends on: 5.4, 6.2, 7.2, 9.4
    - Gates: M6 (this task clears it)
    - Approval: APPROVAL REQUIRED: the Dry_Run report from the real manifests, approved prompts and price records, with the Hard_Cap, the Planned_Budget, the Contingency_Reserve and the capability spend so far; stop
    - Done: owner has approved the projected cost, or reduced the plan.
    - _Requirements: 9.3, 9.8, 11.1_

- [x] 8. Provider layer and run script
  - Depends on: 7.1
  - Gates: M1, M2
  - Approval: APPROVAL REQUIRED at 8.2, A2
  - [x] 8.1 Provider terms file template
    - Depends on: 3.1
    - Gates: M1
    - Approval: none
    - Create the empty `provider_terms.json` and `dataset_use.json` structures (one record for each of the 12 combinations, with the fields of R3.8) and a refusal in the run script when a provider has no entry, Google is not on the paid tier, or a combination has no `approved` record that matches its approval hash. The agent does not read the web for this.
    - Tested by: `test_provider_terms.py`.
    - Done: the script refuses without a valid file.
    - _Requirements: 3.1 to 3.3_
  - [x] 8.2 Owner fills provider terms (gate M2)
    - Depends on: 8.1
    - Gates: M2 (this task clears it)
    - Approval: APPROVAL REQUIRED: owner fills the provider terms and decides each of the 12 dataset and provider combinations in `dataset_use.json`: licence applies to the actual text and permits reuse, processing and disclosure (with source), text publicly released by the authors, paid-tier terms exclude training, retention, abuse-monitoring, human-review and deletion terms recorded, unresolved rights recorded (including Reddit users and other social media posters), documented legal basis or permission where needed, evidence, date checked, explicit approval or refusal; an unresolved material rights issue blocks approval without a documented legal basis or permission; a refused dataset may still have a local-only record under R3.9; stop
    - Done: `approvals/M2.json` holds the file hash.
    - _Requirements: 3.1 to 3.3_
  - [x] 8.3 Scrub, error classes, retry policy, adapters, Fake_Provider and the transport script
    - Depends on: 3.1, 4.1
    - Gates: M1
    - Approval: none
    - Implement `scrub` (removes the key value from any text), the error classes of R10.5, `classify_error` and `RetryPolicy` (closed classification table of the design, limits from the plan).
    - Tested by: `test_scrub.py`, `test_retry.py` (P10, P18): every class, no retry after a received model response, limits per Case, per run and for consecutive errors, `Retry-After` cap, a canary key inside an error body.
    - Done: the policy is a pure function and the tests pass.
    - Implement the Provider and Transport protocols, the FakeProvider and FakeTransport (success, refusal, invalid answer, each error class, timeout, oversize, malformed, usage present and absent), the three pure adapters, and `scripts/model_transport.py` (`urllib.request`, certificate verification by default, timeouts, response size bound, no redirect to another host, no logging of headers). Read each provider's request and response format from its documentation first, and record the source and date in the task report (U2). Keys are read from the environment variable named in `providers.json` at run time only.
    - Tested by: `test_providers_fake.py`, `test_adapters_shape.py` (constructed bodies from the published shape, error mapping, request ID and usage extraction, a missing version is a Missing_Value, `usage_missing` keeps the maximum cost, no secret in any error text), `test_transport_script.py` (the call site is replaced by a fake; no network), the exact-importer tests (`scripts/model_transport.py` is the only added importer of `urllib.request`), and `test_boundaries.py` (a planted `urllib.request` import at exactly `scripts/model_transport.py` is accepted by both scans and `ssl`, `socket` and `http.client` there are still flagged).
    - Apply the five allow-list edits of design "Existing tests and scans amended at gate M1" in the same change that creates `scripts/model_transport.py`, under the M1 approval.
    - Done: adapters map a constructed response into the Run_Record fields, the five allow-list edits and `scripts/model_transport.py` land in the same change, and the scans accept `scripts/model_transport.py`.
    - _Requirements: 2.5, 3.6, 3.7, 7.2, 10.2 to 10.7, 10.9_
  - [x] 8.4 Run script, gate check, storage and tables
    - Depends on: 3.1, 5.1, 5.2, 7.1, 8.1, 8.3
    - Gates: M1
    - Approval: none
    - Implement `scripts/run_model_answers.py`: dry-run by default, `--live` only with matching approval hashes, licence and per-combination `dataset_use` approval check, key-variable check (name only), the Key_Join, sequential loop, reserve, send, validate, map presented order, write the Run_Record and ledger line before the next attempt, reuse of a stored response only on an identical cache key (provider, exact model ID, template version, Prompt_Hash, Case_Input hash, Settings_Hash, schema version), `--new-attempt`, retry under the policy, stop at the first budget refusal and at the retry limits.
    - Tested by: `test_run_script.py` with a Fake_Provider (P9, P10, P13, P18): one attempt per Case on a non-retryable failure, retry bounds, stop on budget, refusal on a changed artefact, exit codes, reuse without a request on an identical key and no reuse when any one key part changes (P21), a combination without an approved record sends nothing (P24), no secret in output.
    - Done: dry run and fake-provider live run behave as specified.
    - Write the Run_Folder files and the two Stage 4 tables to `data/processed/<dataset_id>/` (DICES-350: `data/processed/dices350/`) with `write_table`, and the committed run summary with hashes. Implement `to_evaluation_rows` and `to_explanation_rows`.
    - Tested by: `test_storage.py` (P14 to P16, P20, P22: every explanation row links to exactly one evaluation row by `evaluation_id`, and no evaluation row has two): no dataset text in committed paths, no Worker_Key in model rows, the study leading columns match, every O6 item maps to a column, a field named `client_observed_elapsed_ms`, the Loader's `model_evaluation.csv` is never touched, reasoning content is not copied into a table.
    - Done: tests pass on fake runs.
    - _Requirements: 4.2, 7.1 to 7.8, 9.2, 9.5 to 9.7, 10.1, 10.6, 10.8, 10.12, 11.2_
  - [x] 8.5 Checkpoint: run the full suite.
  - [x] 8.6 Local provider
    - Depends on: 8.4
    - Gates: M1
    - Approval: none
    - Implement the `ollama_local` adapter for `/api/chat` (`format` with the JSON schema, `stream` false, `options.num_ctx`, `options.temperature`), the registry entry, the fixed endpoint constant, the plain-HTTP exception in `scripts/model_transport.py` limited to that exact endpoint with proxies bypassed, the `local_model.json` structure and its refusal check, the four local `dataset_use.json` records (decisions empty), and the `num_ctx` oversize refusal.
    - Tested by: `test_local_provider.py` (constructed `/api/chat` bodies, usage from `prompt_eval_count` and `eval_count`, refusal of every non-permitted URL form and of a redirect, proxy settings ignored, oversize refusal, missing or stale `local_model.json` refusal, a local answer never labelled as an external provider). Fake transport only; no download and no live run.
    - Done: the run script runs a fake local provider end to end, and every refused form is refused.
    - _Requirements: 13.1 to 13.9, 3.9_

- [x] 9. Capability check
  - Depends on: 8.4, 5.1
  - Gates: M1, M2, M3, M3R
  - Approval: APPROVAL REQUIRED at 9.1 and 9.4
  - [x] 9.1 Capability plan and gate M3
    - Depends on: 5.4, 8.2
    - Gates: M3 (this task clears it)
    - Approval: APPROVAL REQUIRED: candidate model IDs, `prices.json` (owner fills from each pricing page with URL and date), `plan.json` Settings with the maximum output tokens per provider and Task_Type (set before the first request, R9.5), retry limits, at least three constructed items per Task_Type including one with offensive language, the pass thresholds, and the maximum cost of the check against the Planned_Budget; stop
    - The capability-item leakage test in `tests/model_answers/test_label_leakage.py` runs on the committed capability items, no longer skips, and fails on a planted canary (checked once by a temporary edit that is reverted).
    - Done: `approvals/M3.json` exists, and the capability-item leakage test passes without a skip.
    - _Requirements: 2.1 to 2.3, 2.6, 9.4, 9.5_
  - [x] 9.2 Run the capability check
    - Depends on: 9.1
    - Gates: M2, M3
    - Approval: APPROVAL REQUIRED before the first live request: network use, and keys loaded by the owner only into a separate terminal the owner opened (never a Kiro terminal); the owner runs the command there
    - The owner runs the check with `--live` in the separate terminal the owner opened, one model at a time, sequentially. The development agent does not run it. The run stops on any budget refusal.
    - Done: Run_Records and ledger lines exist for every item.
    - _Requirements: 2.2 to 2.6, 9.6_
  - [x] 9.3 Capability report
    - Depends on: 9.2
    - Gates: none
    - Approval: none
    - Report per model: schema-valid rate, exact-value compliance, refusals, returned model ID and any exposed version, usage, cost, and whether reasoning tokens counted against the output limit (U5). For every request the report compares the estimated input tokens of `estimate_tokens` with the provider-reported input tokens; the report keeps every raw reported count. The estimate factor is set separately for each provider and model ID: if any reported count of that model is above its estimate, its factor is raised until every request of that model is covered, and each factor is recorded before gate M6.
    - Done: report is written, no dataset text, no ranking, and no reported input count is above its estimate under the recorded factor.
    - _Requirements: 2.3 to 2.5_
  - [x] 9.4 Approval gate M3R
    - Depends on: 9.3
    - Gates: M3R (this task clears it)
    - Approval: APPROVAL REQUIRED: which models passed and the final model IDs; a failed model is replaced only by a new owner decision, followed by a new M3; stop
    - Done: `approvals/M3R.json` exists.
    - _Requirements: 2.3, 11.1_

- [x] 10. Comparison code
  - Depends on: 4.1, 8.4
  - Gates: M1
  - Approval: none
  - [x] 10.1 Metrics
    - Depends on: 4.1
    - Gates: M1
    - Approval: none
    - Implement the per-dataset metrics of the design with human baselines, bootstrap intervals (fixed seed) and the "Needs 2+" partition. The human reference is read only here, and rater IDs are used only inside a metric.
    - Tested by: `test_metrics_*.py` on synthetic human distributions and model answers with hand-computed values (P19): every measure marked "Needs 2+" excludes a one-rating Case and reports the count left out; a one-rating Case stays in the Case list and the descriptive table; no output uses the words consensus, majority or gold for it; the first-position rate uses original identities.
    - Done: every metric has a hand-computed test and a test for exactly one human rating.
    - _Requirements: 8.1 to 8.6_
  - [x] 10.2 Comparison script and safe summaries
    - Depends on: 8.4, 10.1
    - Gates: M1
    - Approval: none
    - Implement `compare_model_answers.py`, which reads the Human_Reference only after the runs are stored, and writes aggregates to `results/model_answers/`. Alphabetical provider order, no combined figure, no demographic field, no rater ID in any output.
    - Tested by: `test_compare_script.py` (no combined metric key, provider order, no row-level text, no rater ID, no import from the request modules, no read of any research-only file).
    - Done: runs on a fake run folder and a synthetic table.
    - _Requirements: 5.6, 8.7, 8.8, 1.6_

- [x] 11. Live runs
  - Depends on: 7.4, 9.4, 6.2, 5.4, 10.2
  - Gates: M2 to M7
  - Approval: APPROVAL REQUIRED at 11.1 and before each stage, A8
  - Order of stages, cheapest first by prompt size: GoEmotions, Measuring Hate Speech, DICES-350, PrivacyAlign. Each stage runs three providers in a fixed order, one request at a time, and stops after the stage for the owner to see the status counts, the ledger state and the remaining budget in both buckets before the next stage starts.
  - [x] 11.1 Gate M7 and GoEmotions stage
    - Depends on: 5.4, 6.2, 7.4, 9.4
    - Gates: M2 to M7
    - Approval: APPROVAL REQUIRED: owner confirms prompt set (M4), manifests (M5), model IDs (M3R), projected cost (M6), and starts the command in the owner's own separate terminal; stop after the stage
    - Done: stage summary shows counts, attempts, tokens, cost, remaining budget.
    - _Requirements: 9.1, 11.1_
  - [x] 11.2 Measuring Hate Speech stage
    - Depends on: 11.1
    - Gates: M7
    - Approval: APPROVAL REQUIRED: owner starts the stage in the owner's own terminal after reading 11.1 results; the stage records refusals and does not replace them
    - Done: stage summary written.
    - _Requirements: 2.4, 9.1_
  - [x] 11.3 DICES-350 stage
    - Depends on: 11.2
    - Gates: M7
    - Approval: APPROVAL REQUIRED: owner starts the stage in the owner's own terminal
    - Done: stage summary written.
    - _Requirements: 4.3, 9.1_
  - [x] 11.4 PrivacyAlign stage
    - Depends on: 11.3
    - Gates: M7
    - Approval: APPROVAL REQUIRED: owner starts the stage in the owner's own terminal; only the 90 development items are used
    - Done: stage summary written.
    - _Requirements: 4.4, 9.1, 1.8_

- [x] 12. Comparison, report and wrap-up
  - Depends on: 11.4
  - Gates: none
  - Approval: APPROVAL REQUIRED at 12.3
  - [x] 12.1 Run the comparison
    - Depends on: 10.2, 11.4
    - Gates: none
    - Approval: none
    - Run the comparison script on the stored runs. Offline.
    - Before the run: the R8.6 split of every model-to-human measure into Cases where the raters all agree and Cases where they differ, and the DICES-350 model-to-model table per cohort with `retained_104` as the main table (design, "Metrics"). Tested by `tests/model_answers/test_human_agreement_split.py`: one-rating, zero-rating and missing-value Cases, all four datasets, group counts, seeded reproducibility, the three cohorts with hand-computed baselines, and a missing or extra cohort refused.
    - Done: aggregates are written to `results/model_answers/`.
    - _Requirements: 8.1 to 8.8_
  - [x] 12.2 Write the report
    - Depends on: 12.1
    - Gates: none
    - Approval: none
    - Write the safe summary report: Case counts by status, attempts and retries, tokens, cost, `client_observed_elapsed_ms` range, metric tables with human baselines and intervals, the single-rating counts, limitations, exclusions with reasons, open issues, deviations. No ranking words, no per-case text.
    - Tested by: a wording check of the report for the forbidden words of R12.3 and for the words consensus, majority and gold next to a single rating.
    - Done: report written.
    - _Requirements: 1.2, 1.3, 8.4, 12.1 to 12.4_
  - [x] 12.3 Commit approval
    - Depends on: 12.2
    - Gates: M9
    - Approval: APPROVAL REQUIRED: list of files to commit (prompts, manifests, summaries, ledger, results, approvals); confirm no Run_Folder file, no Stage 4 table and no dataset text is in the list
    - Done: owner commits or approves the commit.
    - _Requirements: 7.4, 11.5_

- [x] 13. Free providers: Gemini on the unpaid tier and Groq
  - Depends on: 8.3, 10.2
  - Gates: M2, M3, M3R, M6, M7
  - Approval: APPROVAL REQUIRED at 13.2 and at each later gate
  - [x] 13.1 Unpaid tier, Groq adapter, quota stops and pacing
    - Depends on: 8.3
    - Gates: none
    - Approval: none
    - Allow the Google unpaid tier for DICES-350 and PrivacyAlign only (R3.2); split the terms item into `model_training_use` and `product_improvement_use` and rename the dataset-use item to `terms_exclude_data_use` (R3.1, R3.8); add the `groq` provider (OpenAI-compatible Chat Completions, strict JSON schema, pinned `reasoning_effort`, reasoning text kept out of the response); add the limit-stop classes `quota`, `unclassified_429` and `rate_limit_paused`, the limit stop and the resume of limit-stopped Cases (R10.5, R10.6, R10.15); add token-aware pacing from the plan, required for Google and Groq (R10.14); count limit-stopped Cases apart in the comparison and give the matched Cases of two runs (R12.1, R12.5); fill the draft records of `provider_terms.json`, `dataset_use.json` and `providers.json`.
    - Tested by: `test_provider_terms.py`, `test_adapters_shape.py`, `test_retry.py`, `test_run_script.py`, `test_pacing.py`, `test_outbound_payload.py`, `test_compare_script.py`, `test_registry.py`, `test_key_names.py`, `test_local_provider.py`, `test_boundaries.py`.
    - Done: the full suite passes apart from the tests that read the recorded gate M2, which pass once 13.2 is done.
    - _Requirements: 3.1, 3.2, 3.8, 10.5, 10.6, 10.14, 10.15, 12.1, 12.5_
  - [x] 13.2 Owner records the Groq Data Controls setting and re-approves gate M2
    - Depends on: 13.1
    - Gates: M2 (this task clears it again)
    - Approval: APPROVAL REQUIRED: owner reads the changed `provider_terms.json` and `dataset_use.json`, replaces the Data Controls placeholder with the setting seen in the Groq console and its date, and records `approvals/M2.json` with the new hashes
    - Done: the tests that read the recorded gate M2 pass.
    - _Requirements: 3.1, 3.2, 3.8, 11.2_

## Dependency waves

| Wave | Tasks |
|---|---|
| 0 | 1.1 |
| 1 | 1.2, 2.1 |
| 2 | 3.1 |
| 3 | 4.1, 6.1, 7.1, 8.1 |
| 4 | 4.2, 5.1, 5.2, 8.2, 8.3, 10.1 |
| 5 | 5.3, 7.2, 8.4 |
| 6 | 5.4, 6.2, 7.3, 8.5, 10.2 |
| 7 | 9.1 |
| 8 | 9.2 |
| 9 | 9.3 |
| 10 | 9.4 |
| 11 | 7.4 |
| 12 | 11.1 |
| 13 | 11.2, 11.3, 11.4 (in order, each after owner review) |
| 14 | 12.1, 12.2, 12.3 |
| 15 | 13.1, then 13.2 |
