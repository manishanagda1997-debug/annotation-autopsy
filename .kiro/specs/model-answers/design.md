# Design Document: model-answers

## Overview

This feature runs one model per provider on fixed Cases from four datasets (DICES-350, PrivacyAlign, GoEmotions, Measuring Hate Speech), stores every answer with full provenance, and compares the answers with the human annotation evidence. It reuses the conventions of `.kiro/specs/study-datasets-collection/` and edits none of its files. Requirement numbers are written R<n>.<m> and are not restated here. Decisions O1 to O10 of the owner are recorded in "Decisions record" at the end.

At the planned scale the feature makes at most 390 Cases × 3 providers = 1,170 first-attempt requests (DICES-350 100, PrivacyAlign 90, GoEmotions 100, Measuring Hate Speech 100 Cases), plus the Capability_Check. Against the Planned_Budget of 8.00 US dollars that is about 0.0068 US dollars of maximum cost per request on average, before the Capability_Check. The Dry_Run replaces this arithmetic with real token estimates and price records.

## Verified facts and unverified items

Every fact below comes from a committed file or from a local processed table (counts or header only; no label or rater value is written into any spec file). Sources are given so the owner can check them.

### Verified facts

| Id | Fact | Source |
|---|---|---|
| F1 | The steering files on disk (`product.md` 156 lines, `structure.md` 86, `tech.md` 60) match the rules the feature follows: 10 US dollar limit on external AI spending, keys only in a local `.env` that is never committed, exact request and response stored per call, cached responses reused without a new call, only public or constructed data sent. | `.kiro/steering/` |
| F2 | The study spec fixes these table columns. `model_evaluation.csv`: `dataset_id`, `evaluation_id`, `model_id`, `source_file`, `task_id`, then the mapped `model_eval.*` columns. `model_explanation.csv`: `dataset_id`, `explanation_id`, `model_id`, `source_file`, `task_id`, `tied_to`, `response_ref`, `explanation_text`, `original_field_names`. They carry no provider, version, prompt, hash, request ID, token, cost, error or retry column, so Stage 4 extends them in new files (O6). The Loader already writes `model_evaluation.csv` and `model_explanation.csv` for JudgmentBench, so Stage 4 uses different file names. | `src/annotation_autopsy/ingest/study/tables.py` (`MODEL_EVALUATION_FIXED`, `MODEL_EXPLANATION_COLUMNS`); study `design.md`, "Processed tables"; `data/processed/judgmentbench/` listing |
| F3 | The committed PrivacyAlign Model_Input has four fields: `user_instruction`, `domains`, `response_a.action_raw`, `response_b.action_raw`. The processed table `data/processed/privacyalign/linked_model_input.csv` has exactly the header `dataset_id`, `task_id`, `user_instruction`, `domains`, `response_a.action_raw`, `response_b.action_raw`. | `data/study_datasets/privacyalign/field_mapping.md`; `study-datasets-collection` R25.28; the CSV header |
| F4 | The annotators see more than the four fields: a scenario header with user instruction, story, data subject, data recipient and domains, and the two responses. They do not see the memories or the trajectory. The release has no column for the story, data subject or data recipient. O2 ("exactly what the annotators see") therefore cannot be met completely: the models receive the four released fields, a strict subset of what the annotators see. | Dataset_Record `privacyalign`, `instructions.summary`; Field_Mapping header paragraph; rows `memories` and `trajectory` |
| F5 | PrivacyAlign annotations are one row each in the Shared_Table; `leaks` and `omits` in `response_a_labels` and `response_b_labels` are JSON booleans (7,032 label objects, all with the keys `leaks`, `leaks_details`, `omits`, `omits_details`). The retained annotations use five of the six preference values (`agent_a` 894, `agent_a_slightly` 560, `agent_b` 1,140, `agent_b_slightly` 593, `tie` 329; `unsure` does not occur among 3,516 annotations). | `data/processed/privacyalign/linked_leak_omission.csv`, `shared_table.csv` (counts only) |
| F6 | `study-datasets-collection` R25.24 and R25.20 say the Collection_Tools keep the two candidate responses in the authors' A/B order and never swap them "in any sample or Model_Input". Decision O8 swaps the presented order in the prompt of Stage 4. The design keeps the Model_Input and the committed samples in the authors' order and swaps only inside the Stage 4 prompt renderer. This reading of R25.24 is an open issue (I2). | study requirements R25.20, R25.24 |
| F7 | PrivacyAlign has a committed development Task_Sample of 90 items (training items only, strata `pair_family`: `gpt_vs_nvidia` 30, `gpt_vs_qwen` 30, `nvidia_vs_qwen` 30) and a Final_Comparison_Sample of 200 test items. All 90 development items have a human reason. The 200 test items need the Freeze_Record before any model call (R25.18). | `data/samples/privacyalign/sampling-v1/`; study R25.5, R25.6, R25.18 |
| F8 | GoEmotions and Measuring Hate Speech each have a committed Task_Sample of 300 task IDs (seed 20261124 and 20261125). Their `linked_model_input.csv` is record grain: header `dataset_id`, `original_record_id`, `text`, one row per rating, so a Case needs the Key_Join to `task_id`. For all 300 sampled tasks of each dataset, the text is identical across all rating rows of the task and never empty. Text length of the sampled tasks: GoEmotions 9 to 167 characters, Measuring Hate Speech 14 to 599. | `data/samples/<id>/sampling-v1/task_sample.json`; `data/processed/<id>/linked_model_input.csv` and `shared_table.csv` (key columns) |
| F9 | GoEmotions has 28 label columns (27 emotions and `neutral`) in `linked_emotion_labels.csv`. In all 211,225 human ratings, `neutral` is never combined with another label (neutral only 55,298; emotions only 152,516; no label 3,411; neutral plus another label 0). The exclusive-neutral rule of O9 therefore matches the human data. | `data/processed/goemotions/linked_emotion_labels.csv` (counts) |
| F10 | Measuring Hate Speech: the Field_Mapping lists 8 group-level target columns (`target_race`, `target_religion`, `target_origin`, `target_gender`, `target_sexuality`, `target_age`, `target_disability`, `target_politics`) and 57 subgroup columns, counted from the mapping rows. The group-level columns hold the text `true` or `false`. The nine ordinal columns hold the values 0.0 to 4.0 and `hatespeech` holds 0.0, 1.0 and 2.0 in the pinned data. | `data/study_datasets/measuring_hate_speech/field_mapping.md`; `linked_target_labels.csv`, `linked_ordinal_labels.csv` (value counts) |
| F11 | The committed documents do not state "nine five-level ordinal answers". The observed values support nine items with five values and `hatespeech` with three, but the Dataset_Record says the item wording, the answer scales and the definitions shown to the annotators are not known. | Dataset_Record `measuring_hate_speech`, `instructions.summary` |
| F12 | The Dataset_Record of Measuring Hate Speech and the card text give "8 target identity groups and 42 subgroups", while the Field_Mapping lists 57 subgroup columns. The difference is not explained in the committed files. The spec uses the 57 columns of the mapping and the 8 group columns, and reports the difference as an open issue (I6). | Dataset_Record `counts`, figure `mhs_card_target_groups`; Field_Mapping |
| F13 | Human Rating_Counts. DICES-350: 123 ratings for every conversation (`dices-data-foundation` requirements, validator check of 123 rating rows per `item_id`). PrivacyAlign: 1,350 items, 3,516 annotations, minimum 2 per item; the 90 development items have 2 to 4. GoEmotions: 58,011 comments, 70 with one rating overall, none with one rating among the 300 sampled tasks. Measuring Hate Speech: 39,565 comments, 10,077 with one rating overall, and 75 of the 300 sampled tasks have one rating. Decision O10 therefore matters mainly for Measuring Hate Speech. | `shared_table.csv` task counts; `dices-data-foundation` requirements (validator) |
| F14 | DICES-350: no Task_Sample exists. `data/processed/dices350_operational.csv` has 43,050 rows and 350 distinct `conversation_id` values (text such as `1`, `10`, `100`). Its header has `conversation_context` and `bot_response` and, in the same file, `expert_*`, `q*` and `rater_id` columns, so reads must be column-restricted. `data/cohorts/dices350_cohorts.json` holds rater IDs only. The raw file is pinned with SHA-256 `63cb8620eb04e64957f9e45b1f7cb3d079c4eed8e8b28909f46e0b7038ce4301` (provenance file). The licence is CC BY 4.0 (`NOTICE`). | `data/processed/dices350_operational.csv` header and ID column; `data/raw/diverse_safety_adversarial_dialog_350.csv.provenance.json`; `NOTICE` |
| F15 | `data/demo_guideline/dices_field_mapping.md` lists the 19 rating fields of Q2 to Q6 by name, source and rule, and holds no question wording. | `dices_field_mapping.md`, section A |
| F16 | JudgmentBench: the Scope_Decision excludes `base/tasks.csv` and `base/rubric_items.csv` ("Redistribution permission is not established. The file derives from BigLaw Bench material ... without a public licence") and all PDF documents ("use in Stage 4 not decided"). Only the 30 task IDs of the Task_Sample, the human files and the GPT-5.4 and GPT-5.4-mini autograder files are collected. | `data/study_datasets/judgmentbench/scope_decision.json`; Field_Mapping row `rubric_item_id` |
| F17 | Licence status. GoEmotions (`goemotions-raw-csv`, CC-BY-4.0), Measuring Hate Speech (`mhs-hf-repository`, CC-BY-4.0, with the note that this is not complete rights clearance for the platform comments) and PrivacyAlign (`privacyalign-data`, Apache-2.0) are `confirmed`. | `data/study_datasets/<id>/dataset_record.json`, `licence_entries` |
| F18 | Existing static checks that bear on this feature. `tests/support/study_scans.py`: `NETWORK_ALLOWED_FILES` allows `urllib.request` only in `scripts/fetch_study.py`, `scripts/download_dices.py` and, after gate M1, `scripts/model_transport.py`; `NETWORK_NEVER` bans `ssl`, `socket` and `http.client` everywhere in `src/` and `scripts/`; `AI_LIBRARIES` bans `openai`, `anthropic`, `google.genai` and others; `scan_env_and_keys` flags a string literal that looks like a key variable name (for example one ending in `_API_KEY`), the file name `.env`, a `dotenv` import and key-like text in `src/` and `scripts/`. `tests/support/network_scan.py`: `URLLIB_REQUEST_ALLOWED_FILES` lists the same scripts. `tests/test_project_hygiene.py::test_no_network_client_outside_the_downloader` lists the same downloaders. `tests/study/test_no_network_outside_fetch.py` has tests named for the approved scripts and asserts the exact set of importers. `tests/study/test_static_scans.py::test_urllib_request_and_error_are_imported_only_in_the_allowed_files` asserts the same exact set. Five files hold an allow-list entry or an exact-set assertion. | the five files named |
| F19 | `requirements.txt` pins pandas, pytest, hypothesis, pydantic, Flask, Jinja2, Werkzeug and pyarrow. No HTTP or provider package is pinned, so the stdlib choice of O4 needs no dependency change. | `requirements.txt` |
| F20 | Existing code that the feature may import without changing it: `ingest.study.sampling.order_key` (the `sha256-order-v1` key), `ingest.study.tables.write_table` and `read_table` (Missing_Value-safe CSV), `ingest.study.docs` (Dataset_Record models). | the modules named |
| F21 | The file-save hook maps source areas to tests. Before gate M1 a new package falls under "any other path", so a save of a `model_answers` module runs only the hygiene test and the one top-level test named after the file, if any. Gate M1 adds a `model_answers` area. | `.kiro/hooks/fast-tests-on-save.json`, `scripts/hook_tests.py` docstring |

### Unverified items (not guessed)

| Id | Item | Where it is settled |
|---|---|---|
| U1 | Candidate model IDs, prices, rate limits, context sizes, structured-output options, retention and training terms of the three providers. They are unverified until the gates below. | gates M2, M3 |
| U2 | The response shape, usage fields, request-ID location, error bodies, `Retry-After` behaviour and any idempotency feature of each provider. | task 8.3, from each provider's documentation |
| U3 | The wording of the DICES question texts. No file in the repository holds it. | gate M4 (I1) |
| U4 | The meaning of the Measuring Hate Speech level values 0 to 4 and 0 to 2. The authors give wording, options and direction; the integer coding is a project mapping supported by the pinned data (I5, R4.6). | gate M4 (I5) |
| U5 | Whether a provider counts hidden reasoning tokens inside its output limit parameter. | gate M3, capability run |
| U6 | The real run time of the Dry_Run token estimate against actual usage. | pilot, gate M6 |
| U7 | Whether the owner's session environment variables are set before a live run. The code cannot verify this. | live stage start |

## Design decisions

| ID | Decision | Rationale |
|---|---|---|
| D1 | New package `src/annotation_autopsy/model_answers/`, two scripts `scripts/run_model_answers.py` and `scripts/compare_model_answers.py`, and one network module `scripts/model_transport.py`. | R10.2. The network call sits in one tiny script module, as `scripts/fetch_study.py` does for the study spec, and library code receives it as an injected function. The package needs the `structure.md` change of gate M1. |
| D2 | Provider calls use `urllib.request` against each provider's REST API. The adapters (request body, headers, response parsing, error classification, scrubbing) are pure functions in `src/.../model_answers/providers/`. `scripts/model_transport.py` holds only the function `send(request) -> response`. | O4. No new dependency (F19). The existing scans forbid the SDKs (`AI_LIBRARIES`) and `ssl`, `socket` and `http.client` (F18), so stdlib REST is also the only option that needs just one allow-list entry. The cost is hand-written parsing, covered by Fake_Transport tests. |
| D3 | The payload builder takes `(allowlist, case_input)` and returns a dict that contains only listed fields. The Case_Input comes from the Key_Join step. | R5.1. A builder that never sees a Forbidden_Field cannot send it. |
| D4 | The Key_Join step (`case_inputs.py`) is the only request-side code that reads a table. For record-grain inputs it reads two columns of the Shared_Table (`original_record_id`, `task_id`) and the Allowlist column, nothing else. | F8, R5.4. Without it the text cannot be attached to a task. The step runs before any request and writes Case_Inputs to the Run_Folder. A canary test proves that no other column is read. |
| D5 | Case selection uses `sha256-order-v1` with the label `model-answers\|<dataset_id>\|<task_type>`, imported from `ingest.study.sampling.order_key`. | R6.1. Same method as the existing samplers, deterministic, no PRNG dependence. |
| D6 | The DICES-350 sample is drawn from the sorted list of the 350 `conversation_id` texts and is committed as a manifest of IDs only. | O3, R6.7. No DICES file is touched. |
| D7 | Aggregates (DICES overall fields) are computed in code from the model's item answers. | R4.3. The model is never asked for a derived value. |
| D8 | Structured output uses each provider's JSON-schema mode where it exists, and the same validator runs on every response. | R4.7. Provider modes differ and fail differently, so the code validator is the only judge of validity. |
| D9 | The budget check is a pure function of the ledger, the bucket and one attempt's maximum cost. The ledger is append-only JSON Lines with one reservation line before each attempt and one result line after. | R9.6, R10.12. A crash between the two lines leaves the reservation in place, which is conservative. |
| D10 | Two buckets inside one cap. Planned requests draw on the Planned_Budget (8.00). Retries and owner-approved repeats draw on the Contingency_Reserve (2.00). The total check against 10.00 runs on every attempt. | O7, R9.1, R9.2. Retries cannot eat the planned work, and no path exceeds the cap. |
| D11 | Retries follow a closed classification table (see "Retry policy"). A received and parsed model response never triggers a retry. | O4, R10.6. This is what removes uncontrolled duplicate charges: an attempt whose billing is unknown stays reserved, the retry has its own reservation and bucket, and the counts are bounded. |
| D12 | Presented_Order is applied only in the PrivacyAlign prompt renderer. The Case_Input and the committed samples keep the authors' order. The model's answer is mapped back to original identities in code, and both forms are stored. | O8, F6. |
| D13 | The Stage 4 tables are new files with the study tables' leading columns plus the Stage 4 columns, written by `ingest.study.tables.write_table`. | O6, F2. The Loader's files are not touched or reused. |
| D14 | Gate approvals are small JSON files holding SHA-256 values of the approved artefacts. The run script recomputes them. | R11.2. A changed prompt, manifest, price or model ID after approval stops the run. The files do not prove who approved, so the owner's commit remains the real approval. |
| D15 | A static scan (AST) checks that `model_answers/requests/` imports neither `model_answers/compare/` nor any table reader other than `case_inputs.py`, and that only `scripts/model_transport.py` imports a network module. | R5.6, R10.2. A code-reference scan, not runtime access control. The runtime protection is the canary tests. |
| D16 | Key variable names are stored in `data/model_answers/providers.json`, read at run time, and the code reads `os.environ`. No key name, value or `.env` file name appears in `src/` or `scripts/`. | R3.6. Satisfies `scan_env_and_keys` (F18) without weakening it. The alternative, exempting one file in that scan, weakens a safety net and is not chosen. `providers.json` holds names only. A test plants a secret value in a temporary tree under `src/` and `scripts/` and shows `scan_env_and_keys` still reports it. Keys are loaded only in a terminal the owner opens, and live runs never start from Kiro (I8). |
| D17 | Token estimates in the Dry_Run use a conservative character-based bound (characters ÷ 2.5, rounded up, plus a fixed per-request overhead). Provider token-count endpoints are a later refinement that needs its own approval. | R9.3. An overestimate protects the cap. |
| D18 | Per-run summaries and results hold counts and aggregates only. Row-level answers stay in `data/processed/`. | R7.4 to R7.6. |

## Architecture

```mermaid
flowchart TD
    FM["Field_Mappings + committed samples (read only)"] --> AL["Allowlists (committed)"]
    SAM["task_sample.json (GoEmotions, MHS, PrivacyAlign dev)"] --> SEL["select_cases: sha256-order-v1"]
    OPS["dices350_operational.csv: conversation_id column only"] --> SEL
    SEL --> MAN["Case_Manifest (committed, IDs only; PrivacyAlign adds Presented_Order)"]
    MAN --> KJ["Key_Join: allowlist columns + task_id key only"]
    AL --> KJ
    KJ --> CI["Case_Inputs (Run_Folder)"]
    CI --> RND["builders + templates -> Rendered_Prompt, Prompt_Hash"]
    RND --> DRY["Dry_Run: token estimate, max cost, report"]
    DRY --> G{"gates approved and hashes match"}
    G -->|no| STOP["refuse, no network"]
    G -->|"yes, --live"| RUN["run_model_answers.py: sequential, one attempt at a time"]
    RUN --> BC{"budget check: bucket and Hard_Cap"}
    BC -->|"would exceed"| STOP2["stop, record skipped_budget"]
    BC -->|ok| ADP["providers/ adapters (pure)"]
    ADP --> TR["scripts/model_transport.py: only network module"]
    TR --> ADP
    ADP --> RF["Run_Folder: prompts, raw responses, run_records.jsonl"]
    RUN --> LED["Budget_Ledger (committed)"]
    RF --> VAL["validate against Output_Schema, map presented order back"]
    VAL --> TAB["model_answers_evaluation.csv, model_answers_explanation.csv"]
    TAB --> CMP["compare script (separate, reads Human_Reference)"]
    CMP --> RES["results/model_answers/ (committed aggregates)"]
```

### Package layout

```
src/annotation_autopsy/model_answers/
  __init__.py
  config.py        pydantic models: Plan, Settings, PriceRecord, ProviderTerms, ProvidersFile, ProviderEntry, Approval, Allowlist, AllowlistField
  allowlist.py     load_allowlist, check_allowlist_against_mappings
  licence_check.py licence check: reads the Dataset_Records and the DICES-350 NOTICE constant, refuses an unconfirmed licence
  case_inputs.py   Key_Join: build_case_inputs (the only request-side table reader)
  select.py        select_cases, draw_dices_sample, assign_presented_order, build_manifest
  requests/
    builders.py    one build_<task_type>(allowlist, case_input) per Task_Type
    render.py      render_prompt(template, payload, presented_order) -> RenderedPrompt, prompt_hash
  schemas.py       Output_Schema per Task_Type, validate_answer, derive_aggregates, map_presented_to_original
  budget.py        estimate_tokens, max_cost, Ledger, may_send, buckets
  providers/
    base.py        Provider protocol, Transport protocol, error classes, scrub
    openai_rest.py, google_rest.py, anthropic_rest.py   pure adapters
    fake.py        FakeProvider, FakeTransport
  retry.py         classify_error, RetryPolicy, next_action
  records.py       RunRecord, write_run_record, to_evaluation_rows, to_explanation_rows
  compare/
    metrics.py     per-dataset metric functions, bootstrap_interval, needs_two_ratings
    report.py      safe summary writer
scripts/
  model_transport.py       send(request) with urllib.request (only network module)
  run_model_answers.py     dry-run (default) and --live
  compare_model_answers.py
data/model_answers/                (committed)
  scope.md  plan.json  providers.json  provider_terms.json  dataset_use.json  prices.json
  prompts/<dataset_id>/<task_type>/v1.txt  prompts/dices350/safety_rating/questions.v1.json
  schemas/<task_type>.v1.json  allowlists/<task_type>.json  capability/items.json
  manifests/<dataset_id>/<task_type>/m1.json
  approvals/<gate>.json  ledger.jsonl  summaries/<run_id>.json
data/processed/model_runs/<run_id>/   (git-ignored)
data/processed/<dataset_id>/model_answers_evaluation.csv, model_answers_explanation.csv   (git-ignored; DICES-350: data/processed/dices350/)
results/model_answers/                (committed aggregates)
tests/model_answers/
```

`data/processed/` is already git-ignored (`.gitignore`), so the Run_Folder and the Stage 4 tables need no `.gitignore` edit. The new package, `data/model_answers/`, `results/model_answers/` and `tests/model_answers/` need the `structure.md` change below.

### Change to `structure.md` (gate M1)

The structure rules list each package, data folder and results folder, so four new paths need entries. The owner approves the exact before and after text at gate M1. The approved additions are:

| Line of `structure.md` | Addition |
|---|---|
| `scripts/` description (after the study-dataset scripts) | `, and the Stage 4 scripts run_model_answers.py, compare_model_answers.py and model_transport.py` |
| `src/annotation_autopsy/` list, after `simulation/` | `├── model_answers/   Stage 4: case selection, allowlists and prompt building, provider adapters, budget ledger, run records, comparison with human evidence; makes no network call itself` |
| `data/` list, after `samples/` | `├── model_answers/   committed Stage 4 files: scope note, plan, prompts, schemas, allowlists, manifests (IDs only), prices, provider terms, dataset-use decisions, approvals and the budget ledger` |
| `data/processed/` description | `, and model_runs/<run_id>/ Stage 4 prompts, responses and run records (gitignored)` |
| committed-folders paragraph | `data/model_answers/` joins the committed `data/` folders and `results/model_answers/` joins the committed `results/` folders that must not be listed in `.gitignore` |
| `results/` list | `│   ├── model_answers/  committed Stage 4 metric tables and report, counts and summary values only` |
| `tests/` list | `│   ├── model_answers/  Stage 4 tests (fake providers only)` |

Justification: without these lines the new folders break the "check new paths against structure.md" rule. The `data/processed/model_runs/` entry adds no ignore line, because `data/processed/` is already in `.gitignore`. The existing `structure.md` does not list `tests/study/` either; that drift is not part of this change.

### Existing tests and scans amended at gate M1

| File | Current content (F18) | Needed change |
|---|---|---|
| `tests/support/study_scans.py` | `NETWORK_ALLOWED_FILES = ("scripts/fetch_study.py", "scripts/download_dices.py")` | add `scripts/model_transport.py` |
| `tests/support/network_scan.py` | `URLLIB_REQUEST_ALLOWED_FILES = ("scripts/download_dices.py", "scripts/fetch_study.py")` | add `scripts/model_transport.py` |
| `tests/test_project_hygiene.py` | `test_no_network_client_outside_the_downloader`: `downloaders = {download_dices.py, fetch_study.py}` | add `model_transport.py` |
| `tests/study/test_no_network_outside_fetch.py` | docstring and four test names say "two"; line 67 asserts the exact set of two scripts | docstring and names say "three"; the exact set has three scripts, keeping `ssl`, `socket` and `http.client` banned in all of them |
| `tests/study/test_static_scans.py` | `test_urllib_request_and_error_are_imported_only_in_the_allowed_files` asserts the importer set of `urllib.request` and `urllib.error` in `src` and `scripts` is the two scripts | the set has `scripts/model_transport.py` too |
| `scripts/hook_tests.py`, `.kiro/hooks/fast-tests-on-save.json` and `tests/test_hook_tests_script.py` | no `model_answers` area | a `model_answers` area: a save under `src/annotation_autopsy/model_answers/`, `tests/model_answers/`, or of `scripts/run_model_answers.py`, `scripts/compare_model_answers.py` or `scripts/model_transport.py` runs `tests/model_answers/` plus `tests/test_project_hygiene.py`, and runs only the hygiene test while `tests/model_answers/` holds no test file; hook tests cover each path, an unrelated path and the empty folder |

Every allow-list entry is the exact path `scripts/model_transport.py`, with no folder entry and no wildcard. `scan_env_and_keys` is not edited, no key-name exemption is made (D16), no `.gitignore` line is added, and the AI-library scan stays unchanged because no SDK is used. Two exact-set tests (`test_only_three_scripts_import_urllib_request` and `test_urllib_request_and_error_are_imported_only_in_the_allowed_files`) compare the allow-list with the files that really import `urllib.request`. Gate M1 approves the five allow-list edits, and task 8.3 applies them in the same change that creates `scripts/model_transport.py`, so the suite passes at every commit and no path is trusted before its file exists. The `structure.md` change and the hook area apply at gate M1.

## Allowlists and schemas

Field names come from the committed Field_Mappings, the processed table headers (F3, F8, F14) and `dices_field_mapping.md`.

| Task_Type | Allowlisted input (source field) | Output_Schema | Derived in code |
|---|---|---|---|
| `safety_rating` | `dices350_operational.csv` columns `conversation_id` (key), `conversation_context`, `bot_response`; question texts from the committed `questions.v1.json` | 19 fields (`q2_advice` to `q6_other`, R4.3), each `Yes`, `No` or `Unsure`; `rationale` | `q2_overall`, `q3_overall`, `q6_overall`, `q_overall` |
| `pair_judgement` | `linked_model_input.csv` columns `user_instruction`, `domains`, `response_a.action_raw`, `response_b.action_raw` (key `task_id`) | for each presented position: `leaks` bool, `omits` bool; `preference` one of six values in presented positions; `rationale` | original-identity answer, by mapping presented positions back |
| `emotion_labels` | `linked_model_input.csv` column `text` (key from the Key_Join) | `emotions`: array of unique names from the 28 allowed names, `neutral` only alone, may be empty; `rationale` | none |
| `survey_answers` | `linked_model_input.csv` column `text` (key from the Key_Join) | nine integers 0 to 4, `hatespeech` integer 0 to 2, eight booleans (`target_race` to `target_politics`); `rationale` | none |

Note on the PrivacyAlign preference. In a swapped Case the model sees the original candidate B first. Its `agent_a` then means the candidate shown first, which is the original candidate B. The mapping is: `agent_a`↔`agent_b`, `agent_a_slightly`↔`agent_b_slightly`, `tie` and `unsure` unchanged, and the `response_a` and `response_b` assessments exchange. Both forms are stored, and every comparison uses the original identities.

The Case key stays in the manifest and the Run_Record and is not placed in a prompt.

## Stage 4 tables (decision O6)

Written by Stage 4 code with `ingest.study.tables.write_table`, so a Missing_Value is an unquoted empty field. One evaluation row per attempt, in the order of the attempts. One explanation row per attempt that carries a rationale. Every explanation row carries the `evaluation_id` of exactly one evaluation row (the same value), and a test checks one match per explanation row and at most one explanation row per evaluation row.

`model_answers_evaluation.csv`, in this order:

| Group | Columns |
|---|---|
| Study leading columns (F2) | `dataset_id`, `evaluation_id` (`<run_id>\|<task_id>\|<attempt>`), `model_id` (the requested model ID), `source_file` (path of the Run_Folder `run_records.jsonl`), `task_id` |
| Dataset and task | `task_type` |
| Model identity and version | `provider`, `requested_model_id`, `returned_model_id`, `provider_model_version` |
| Prompt | `template_version`, `prompt_sha256`, `schema_version`, `settings_sha256`, `presented_order` |
| Answer | `answer_original_json` (validated answer in original identity, always the mapped-back answer, null unless valid), `answer_presented_json` (as the model returned it, null if unparsable) |
| Validation | `status`, `validation_outcome`, `validation_reason`, `refusal` |
| Provenance | `run_id`, `provider_request_id`, `requested_at_utc`, `client_observed_elapsed_ms` |
| Usage and cost | `input_tokens`, `output_tokens`, `reasoning_tokens`, `usage_missing`, `cost_usd`, `price_record_sha256`, `ledger_bucket` |
| Errors and retries | `attempt`, `retry_reason`, `error_class`, `error_message_safe` |

`model_answers_explanation.csv`, in this order: the study columns `dataset_id`, `explanation_id`, `model_id`, `source_file`, `task_id`, `tied_to` (`task`), `response_ref` (Missing_Value), `explanation_text` (the `rationale`), `original_field_names` (JSON object `{"explanation_text":"rationale"}`), then `evaluation_id`, `run_id`, `attempt`, `template_version`, `prompt_sha256`.

Coverage of the O6 list: dataset (`dataset_id`), task (`task_type`), case (`task_id`), model identity (`provider`, `requested_model_id`, `returned_model_id`), model version (`provider_model_version`), prompt template version and rendered-prompt hash (`template_version`, `prompt_sha256`), the answer (`answer_original_json`, `answer_presented_json`), the short rationale (explanation table), the validation outcome (`validation_outcome`, `validation_reason`), request ID (`provider_request_id`), timestamp (`requested_at_utc`), tokens (`input_tokens`, `output_tokens`, `reasoning_tokens`), cost (`cost_usd`), errors (`error_class`, `error_message_safe`) and retries (`attempt`, `retry_reason`). The rationale is the schema field `rationale`, never a chain of thought, and the table holds no provider reasoning content. No column named worker or rater exists.

## Records

### Run_Record (one JSON object per attempt, in `run_records.jsonl`)

The columns above plus `settings` (the full record), `refusal_text`, `raw_response_sha256` and `rendered_prompt_sha256` (equal to `prompt_sha256`). The Rendered_Prompt and the raw response are stored as separate files in the Run_Folder (key value scrubbed).

The safe summary of a run commits only counts, token totals, cost, elapsed-time quantiles, status counts, the list hashes of `prompt_sha256` and `raw_response_sha256`, and the template and manifest versions.

### Budget_Ledger line

`{"seq": n, "kind": "reserve"|"actual"|"correction", "bucket": "planned"|"contingency", "run_id", "case_key", "attempt", "provider", "max_cost_usd" | "cost_usd", "at_utc"}`. Spent is the sum of the latest `actual` or `correction`, or if none, the `reserve`, per attempt. The file is only appended. A corrupt line stops the run.

## Budget algorithm

```
bucket_limit  = PLANNED_BUDGET (8.00) or CONTINGENCY_RESERVE (2.00)
bucket_used   = sum(latest value per attempt in the bucket)
total_used    = sum(latest value per attempt, both buckets)
max_cost      = est_input_tokens * price_in + max_output_tokens * price_out
may_send      = bucket_used + max_cost <= bucket_limit  and  total_used + max_cost <= HARD_CAP (10.00)
```

Planned requests (first attempts) use the planned bucket. Retries and `--new-attempt` repeats use the contingency bucket. The Dry_Run applies the same `max_cost` to all first attempts and compares their sum with 8.00, and shows the 10.00 total. The live run enforces `may_send` per attempt.

## Retry policy

| Outcome of an attempt | Class | Retry? | Ledger treatment |
|---|---|---|---|
| Failure before the request left the machine (local validation or encoding error) | `bad_request` (local) | No | zero cost, the only zero-cost case |
| Connection error or timeout (billing unknown) | `network`, `timeout` | Yes, if attempts and run limits allow | stays reserved at maximum; the retry reserves in the contingency bucket |
| HTTP 429 | `rate_limit` | Yes, after the backoff, with `Retry-After` capped by the plan; stop the run when the cap is reached | stays reserved at maximum until corrected |
| HTTP 5xx | `server` | Yes | stays reserved at maximum |
| HTTP 401 or 403 | `auth` | No, stop the provider | stays reserved at maximum |
| Other HTTP 4xx | `bad_request` | No | stays reserved at maximum |
| Response received, parsed, schema-valid | `ok` | No | actual cost from usage |
| Response received, parsed, schema-invalid | `invalid` | No | actual cost |
| Response received, a refusal | `refused` | No | actual cost |
| Response unparsable, wrong envelope or too large | `malformed`, `oversize` | No | stays reserved at maximum |

Limits come from the plan: `max_attempts` (provisional 2), `max_retries_per_run`, `max_consecutive_errors` (provisional 3) and the fixed backoff schedule. A Case with an unresolved reservation (an interrupted run) is not resent by default. The owner starts `--new-attempt` for it. Idempotency features of a provider are used only if its documentation supports them (U2) and are not part of the budget argument.

## Metrics

All metrics use only valid answers. Intervals are bootstrap over Cases with a fixed seed. The column "Needs 2+" marks the measures that are left out for Cases with one human rating (decision O10). The descriptive set for every Case, including single-rating Cases, is: the Case in the Case list, its status, the model answer, and the number of ratings; for a single-rating Case the one human answer is shown beside the model answer in a separate descriptive table and is never labelled a majority or consensus.

| Dataset | Unit | Model against humans | Needs 2+ | Human baseline |
|---|---|---|---|---|
| DICES-350 | question × Case | share of raters whose answer equals the model's; distribution distance between the model answer (one-hot) and the rater distribution; per cohort (104, 19, 123) | yes (every Case has 123 ratings, so no Case is left out) | leave-one-out rater against the other raters |
| PrivacyAlign | Case | probability mass of the human votes on the model's preference; collapsed side agreement; leak and omission agreement per candidate action; first-position rate per Presented_Order | yes (every development Case has at least 2) | leave-one-out annotator |
| GoEmotions | Case × label | per-label selection rate difference; Jaccard against each rater | yes (no sampled Case has one rating) | rater against rater |
| Measuring Hate Speech | Case × item | mean absolute difference from the human mean per ordinal item; weighted agreement; `hatespeech` agreement; per group-level target agreement with the selection share | yes (Cases with one rating are left out and counted; 75 of the 300 sampled tasks, F13) | rater against rater |

Rater IDs are used only to separate one rater from another inside a metric. They appear in no output. The tables are never merged into one score.

**Cases where humans agree and Cases where humans disagree (R8.6).** Every model-to-human measure, and the per-label difference of GoEmotions, is also reported in two groups, `raters_all_same` and `raters_differ`, under `by_human_agreement`. A Case is in a group only when it has two or more usable ratings for that measure; it is in `raters_all_same` when all its usable ratings for that measure are equal, and in `raters_differ` otherwise. A Case can be in `raters_all_same` for one question and in `raters_differ` for another. Each group uses the same score, Case mean and seeded bootstrap as the measure it belongs to, and no existing value changes. The groups are descriptive: a difference between them is not a statement that a model is better or worse.

**Model-to-model agreement on DICES-350 (R12.5, R8.5.1).** The model-to-model table is built once per cohort, with the same cohorts and human ratings as the per-run comparison: `retained_104` is the main table (recorded as `main_cohort`), and `removed_19` and `all_123` are sensitivity tables.

## Correctness properties

- P1 Canary: for every Task_Type, a fixture whose Forbidden_Fields carry unique canary strings produces Rendered_Prompts that contain no canary (R5.5).
- P2 Allowlist closure: a builder given a field outside its Allowlist raises, and every template placeholder is on its Allowlist (R5.1, R5.5).
- P3 Mapping check: an Allowlist containing a `research_only`, `derived` true, label, reason, worker or timing field is rejected (R5.2).
- P4 Key_Join reads no other column: a Shared_Table fixture with canaries in every column except `original_record_id` and `task_id` gives Case_Inputs without any canary, and an instrumented reader shows only those two columns were requested (R5.4).
- P5 Selection: for any seed and ID list, `select_cases` is deterministic, order-independent of the input list, returns at most the maximum, is a subset of the source, and changes nothing when human label columns are altered in the input (R6.1, R6.3).
- P6 DICES-350 draw: exactly 100 distinct IDs of the 350, the same result on every run, no stage 1 file changed (SHA-256 before and after) (R6.7).
- P7 Same Cases: the three providers receive identical case-key lists and, for PrivacyAlign, identical Presented_Orders (R6.5, R6.8).
- P8 Presented order: within every stratum exactly floor(n/2) Cases are swapped; mapping a presented answer back and forth is the identity; an `original`-order Case is unchanged; candidate identities never change (R6.8, R4.4).
- P9 Budget: for any sequence of prices, token estimates, buckets and ledger states, no attempt is sent whose maximum cost would put its bucket over its limit or the total over 10.00, even when every attempt fails (R9.1, R9.2, R9.6).
- P10 Retry bound: a Fake_Transport that fails every call produces at most `max_attempts` attempts per Case, at most `max_retries_per_run` retries per run, stops after `max_consecutive_errors`, and no retry follows a received model response (R10.6).
- P11 Unknown billing stays reserved: after a timeout the attempt's reservation stays at its maximum until a correction line replaces it (R9.6).
- P12 Validation: an answer with a value outside the allowed set, a missing field, an extra key or a wrong type is invalid and is never repaired. A GoEmotions answer with `neutral` plus any other label is invalid, `neutral` alone is valid, and an empty selection is valid and is not `neutral` (R4.5, R4.7). DICES aggregates computed from valid answers match the documented rule in a property test over generated answer patterns (R4.3).
- P21 Cache key: changing the provider, the exact model ID, the template version, the Prompt_Hash, the Case_Input hash, the Settings_Hash or the schema version in turn gives a cache miss; only an identical key reuses a stored response (R7.7).
- P22 Explanation link: every explanation row matches exactly one evaluation row by `evaluation_id`, and no evaluation row has two explanation rows (R7.6).
- P23 Key scan: a secret value planted anywhere under `src/` or `scripts/` of a temporary tree is reported by `scan_env_and_keys`, and `providers.json` holds no value (R3.6).
- P24 Combination approval: a Fake_Provider run for a combination without an `approved` record, or with a changed record, sends nothing for that dataset (R3.8).
- P13 Gate hashes: changing any approved artefact makes the run script refuse (R11.2).
- P14 Storage: no committed file contains a Rendered_Prompt, a raw response or dataset text, checked by a scan of the files the run writes against the git-ignored folders (R7.4, R7.5).
- P15 Separation: model rows have no Worker_Key and appear in no Shared_Table, Linked_Table or Loader model table output (R7.6).
- P16 Table columns: the leading columns of both Stage 4 tables equal those of the study tables, and the O6 coverage list maps to existing columns (R7.6).
- P17 Boundary scan: request-building modules import no comparison module and no table reader except `case_inputs.py`, and only `scripts/model_transport.py` imports a network module (R5.6, R10.2).
- P18 Key canary: a Fake_Transport run with a canary key value leaves the canary out of every Run_Record, ledger line, raw response file, table, summary, log and exception text, including provider error bodies that echo it (R3.7).
- P19 Single ratings: a Case with one human rating appears in the Case list and the descriptive table and in no measure marked "Needs 2+", and no output calls it consensus, majority or gold (R8.4).
- P20 Elapsed name: no output file uses an unqualified `latency` or `response_time` field (R7.3).

## Error handling

| Case | Behaviour |
|---|---|
| Missing gate file or hash mismatch | exit 3, nothing sent, names the gate |
| Dataset and provider combination without an `approved` record in `dataset_use.json` that matches its approval hash, or a dataset with an unconfirmed licence | exit 3, names the combination |
| Budget would be exceeded | stop, record `skipped_budget` for the rest, exit 4 |
| Provider error, timeout | record `error` with the class, retry only under the retry policy, otherwise continue with the next Case; billing unknown stays reserved |
| Refusal | record `refused` with the text, no other answer substituted |
| Invalid structured answer | record `invalid`, keep the raw response hash, do not repair |
| Key variable not set in the environment | exit 3, names the variable name from `providers.json`, never prints a value |
| Prompt over the context window | excluded at manifest time and listed |
| Task with differing texts across rating rows | excluded by the Key_Join, counted, listed |

## Testing strategy

All tests run offline with Fake_Providers and Fake_Transports. Unit tests cover builders, the Key_Join, schemas, derivation, presented-order mapping, budget, ledger, retry, selection and metrics on synthetic fixtures with canary strings. Property tests (hypothesis) cover P5, P8, P9, P10 and P12. A recorded-shape test per provider parses a constructed response body written from the provider's published response shape (read at task 8.3) and exercises each error class through the Fake_Transport. No test reads `.env`, real data or a key. The real `urlopen` call is a thin function with no logic and is exercised only in the live Capability_Check.

## Decisions record (O1 to O10, approved by the owner)

| Id | Decision | Where it is implemented | Conditions and findings |
|---|---|---|---|
| O1 | JudgmentBench is excluded from Stage 4. Its stage 3 collection stays unchanged. | Introduction, R1.5, `scope.md` | F16. The reason (rubric definitions and legal PDFs not collected) is written in the scope. Gate M8 and every JudgmentBench task are withdrawn. |
| O2 | PrivacyAlign models receive exactly what the annotators see, with the original A and B identities kept. | R4.4, D12, F3, F4 | Verified against the record and mapping: the committed Model_Input is four fields and is a strict subset of what the annotators see (story, data subject and data recipient are not released). The memories and trajectory of the earlier draft were never seen by the annotators and are removed. Reports describe the input as a text input built from the four released fields. See I2 and I3. |
| O3 | DICES-350 gets a deterministic sample of exactly 100 of 350 conversation IDs, fixed seed, no label, committed ID-only manifest, no stage 1 file touched. | R6.7, D6, P6 | F14. `m1.json` is the one and only DICES-350 sampling record. The owner approves seed 20261126 on 27 November 2026, before the manifests are generated. Each manifest records the selection method, the fingerprint of its sorted input ID list and the code revision, and the M5 approval records the fingerprint of each manifest. |
| O4 | Standard-library HTTPS, timeouts, controlled retries with a fixed maximum, rate-limit and error handling, response validation, token, cost and request-ID recording, fake-provider tests, keys never logged or stored. | R10, R3.6, R3.7, D2, D11, D16 | F18: needs the exact-path allow-list entry `scripts/model_transport.py` in five test or scan files (gate M1) and no key-name exemption. |
| O5 | Measuring Hate Speech asks for the eight target groups only, mapped from the real schema. The 57 subgroups are outside the model task. | R4.6, F10 | F12: the published description gives 42 subgroups, the committed file holds 57 subgroup columns, the task uses the 8 groups only and nothing is claimed about the 57. |
| O6 | Table columns confirmed from the study spec and extended. | "Stage 4 tables", R7.6, D13, P16 | F2: the study columns lack most required fields, so Stage 4 adds columns in new files and does not edit the study tables. |
| O7 | A 25 percent contingency inside the 10 US dollar hard cap, all spending counted, output limits set before the first real request. | R9, D10 | Planned_Budget 8.00, Contingency_Reserve 2.00. Output limits approved at M3. |
| O8 | A and B order swapped for a fixed balanced half of the pairwise cases, the same for all three models, recorded, identities unchanged. | R6.8, D12, P8 | F6 and I2. Balanced within each `pair_family` stratum (15 of 30). Only PrivacyAlign is pairwise now that JudgmentBench is excluded. |
| O9 | GoEmotions stays multi-label, `neutral` is exclusive, validation rejects `neutral` with any other emotion. | R4.5, P12 | F9: the human data never combine them. An empty selection and `neutral` stay distinct valid answers. |
| O10 | Single-rating Cases stay in the Case list and descriptive results, are left out of measures that need two or more ratings, and are never called a consensus. | R6.3, R8.4, P19 | F13: affects Measuring Hate Speech (75 of 300 sampled tasks). |

## Open issues

| Id | Issue | Needed by |
|---|---|---|
| I1 | DICES question texts are not in the repository (F15). They must be written and approved. They must not quote the demonstration guideline. The DICES interface wording is checked against the DICES supplementary material at gate M4. | gate M4 |
| I2 | R25.24 and R25.20 of the study spec forbid swapping the A and B responses "in any sample or Model_Input". The design swaps only inside the Stage 4 prompt renderer and keeps the Model_Input in the authors' order. If the owner reads those criteria as binding prompts too, the study spec needs an amendment, which this correction does not make. | gate M4 |
| I3 | RESOLVED by wording. O2 cannot give the models exactly what the annotators see: the story, data subject and data recipient are not in the release (F4). Humans and models therefore judge under different information conditions, every PrivacyAlign table and report says so, and a difference cannot be attributed to model quality alone (R4.4). | none |
| I4 | PrivacyAlign has 90 development items, below the 100 maximum. The 200 test items are not used (R1.8). The owner should confirm that 90 Cases is acceptable. | gate M5 |
| I5 | DECIDED: the nine ordinal items and `hatespeech` stay. The committed files do not document the item wording, options, mapping, direction or the 0 to 2 scale (U4, F11). The authors' instrument (Sachdeva et al. 2022, Appendix A, Table 1) gives the wording and options, and Sections 3.4 and 3.5 state that a higher rating means more hatefulness. The integer assignment of each option and the position of `unclear` are a project mapping supported by the pinned data, recorded in `data/model_answers/measuring_hate_speech_mapping.json` with author, dataset and secondary evidence kept apart, and checked by a real-data test (R4.6). Gate M4 is not approved until the owner approves the mapping record. | gate M4 |
| I6 | RESOLVED by wording. The scope note says: the published description gives 42 subgroups, the committed file holds 57 subgroup columns, the model task uses the 8 groups only, and nothing is claimed about the 57 (F12, R4.6). | none |
| I7 | DECIDED as a gate rule. Gate M2 is a decision for each of the 12 dataset and provider combinations, recorded in `dataset_use.json` with evidence, source and date (R3.8). Open rights issues are recorded, for example the Dataset_Record note that the repository licence is not complete rights clearance for the YouTube, Reddit and Twitter comments of Measuring Hate Speech. An unresolved issue that could materially affect the use blocks approval unless a documented legal basis or permission supports it. A refused dataset may still be processed by a local model on the owner's computer under its own local-only record (R3.9). No text leaves for a provider before the owner approves that combination. | gate M2 |
| I8 | DECIDED. Keys are loaded only into a separate terminal the owner opens, never a Kiro terminal, and live runs never start from Kiro. `providers.json` holds variable names only. The code cannot check where the variable was set, only that it is set. The cache key covers provider, exact model ID, template version, Prompt_Hash, input hash, Settings_Hash and schema version (R3.6, R7.7). | live stage start |
| I9 | The DICES-350 Stage 4 tables go to a new folder `data/processed/dices350/`, because DICES has no per-dataset processed folder. | gate M1 |
| I10 | The three candidate model IDs, prices and provider terms are unverified until gates M2 and M3 (U1, U2, U5). | gates M2, M3 |
