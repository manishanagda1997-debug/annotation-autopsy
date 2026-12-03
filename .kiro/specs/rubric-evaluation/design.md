# Design Document

## Overview

The study has four phases: prepare (Guideline copy, plan, Coverage_Matrix, Items, Design_Key, Answer_Sheet), commit (Commitment_Record), label (the separate annotator and the four models, independently), and compare (after the Answer_File is locked and the Design_Key revealed).

```
frozen guideline ─ copy + hash ─┐
Coverage_Matrix ─ Items ─ Design_Key (private) + Nonce (private)
                     │                      │
                     ├─ Answer_Sheet ───────┼─ Commitment_Record (digests only) ─ push ─ verify ─ release
                     │                      │
                     ├─ Annotator A ─ Answer_File ─ lock ─┐
                     └─ Model_Protocol ─ runner ─ run records ─┤
                                    Design_Key + Nonce revealed ─ Key_Commitment check ─ comparison ─ results
```

## Modules

| Module | Responsibility |
|---|---|
| `rubric_eval/guideline.py` | Guideline hash check against `plan_v1.json`. |
| `rubric_eval/items.py` | Strict Item and Items_File models; the canonical Item renderer. |
| `rubric_eval/design_key.py` | Strict Design_Key and Coverage_Matrix models; the Parallel_Repeat equivalence and non-overlap check; the secure draw of the Repeat_Pairs, the A/B assignment and the item ID assignment under the balance and no-adjacent-repeat rules; the four-Scenario coverage check; Key_Commitment. |
| `rubric_eval/commitment.py` | Commitment_Record build; the release check of Requirement 4.3 over the Guideline, the plan file's Guideline hash, the Items_File, the blank Answer_Sheet and the committed Commitment_Record; the post-labelling checks. |
| `rubric_eval/sheet.py` | Builds the self-contained Answer_Sheet HTML from the Guideline and the Items_File. |
| `rubric_eval/answers.py` | Strict Answer_File model, completeness check, lock record. |
| `rubric_eval/protocol.py` | Model_Protocol model, Prompt_Wrapper text and its hash, the answer JSON schema. |
| `rubric_eval/runner.py` | Model runs through the Stage 4 adapters, ledger, cache and records; failure classification; one retry. |
| `rubric_eval/compare.py` | The metrics of Requirement 8 with the denominator rule. |
| `scripts/rubric_make_sheet.py` | Builds the Answer_Sheet and the Commitment_Record. |
| `scripts/rubric_run_models.py` | Runs one model under the Model_Protocol. |
| `scripts/rubric_compare.py` | Verifies the commitment, then writes `results/rubric_eval/`. |

## Data models

All JSON files use strict models with forbidden unknown fields, sorted keys, LF and UTF-8, through the project's atomic writer.

Item: `item_id`, `group` (`agentic` or `normal`), `prompt`, `earlier_turns` (list of role and text), `tools` (name, description, parameters), `starting_state` (object, may be empty), `responses` (`A` and `B`, each with `tool_calls` (name, arguments), `tool_results` (call index, content) and `final_reply`), `evaluator_only_evidence` (text or null), shown to every labeller exactly as the Guideline describes. Author_Only_Material is never a field of an Item. A Parallel_Repeat is a normal Item; only the Design_Key links it to its original.

`plan_v1.json`: Guideline SHA-256 (recorded only after the check of Requirement 2.4) with a note that it is the LF form of the frozen file, the item IDs i01 to i24 in presentation order, the model list and the 3-dollar ceiling. It holds no seed, repeat pair, A/B assignment or expected answer.

Design_Key: the Repeat_Pairs, the A/B assignment and the assignment of Scenarios to item IDs, all drawn with the operating system's secure random source under the balance and no-adjacent-repeat rules; then per Item the planted issues (response, dimension, severity Minor or Major, Guideline section, one-line basis), the expected better response, and the Coverage_Matrix row (exercised dimensions, exercised sections, genuinely not-applicable dimensions). It is written only in the private dev folder.

Commitment_Record: `items_sha256`, `answer_sheet_sha256`, `guideline_sha256`, `key_commitment`, `created_at` (whole-second UTC). Key_Commitment hashes the raw Design_Key file bytes followed by the 32 bytes decoded from the Nonce's hexadecimal text. The Nonce reader refuses a missing file, text other than exactly 64 hexadecimal characters and a decode other than 32 bytes. The sheet builder generates the Nonce only when no Commitment_Record exists, and refuses to overwrite an existing Nonce.

Answer_File: format version, `labeller` (`Annotator A`), `items` (per Item: the ten labels for A and B, two ratings, preference, justification, `elapsed_submission_ms`, `shown_at`, `submitted_at`), `attestation` (text and confirmed true), `completed_at`. The lock record holds its SHA-256 and the lock time.

Model answer schema: the ten labels for A and B (one of No issue, Minor, Major, Not applicable), two ratings (1 to 4), preference (one of the seven values) and justification text.

## Answer_Sheet

One HTML file with inline script and style and no external request. It shows the Guideline, an instruction to work without AI assistance, then one Item at a time in plan order. Submit is enabled only when every field of the Item is filled. A review screen lists every answer before the final submission. The final screen asks for the attestation and exports `answers_r1_v1.json` through a download; if the annotator exports again, the sheet asks for confirmation first. Elapsed time uses `performance.now()` from showing the Item to submitting it. No input listener records keys, pastes or focus.

## Model runs

The runner reads the Model_Protocol and refuses to start if the Guideline hash, the Items_File hash or the Prompt_Wrapper hash differs from the frozen values. The prompt is the Prompt_Wrapper, the Guideline and the Item text. One renderer in `items.py` turns the canonical Item into text, and both the Answer_Sheet and the prompt use its output, so no second, separately edited version of an Item or its evidence exists. Paid runs show the price check, the estimate and the maximum spend and wait for the owner. The runner refuses a paid run that would leave less than 4 US dollars of the project cap unspent for Stage 9. Free-tier runs record each rate-limit refusal. A refusal to evaluate is classified separately from a malformed answer. Both attempts are kept.

## Comparison

`compare.py` takes the locked Answer_File, the run records, the revealed Design_Key and Nonce, and refuses to run unless the Commitment_Record checks pass. For each metric it outputs its unit (Item, Scenario, Repeat_Pair or planted issue), `expected`, `valid`, `invalid` (with reasons) and `denominator`, then the value as a count over the denominator. Kappa uses only pairs with both sides valid and is printed with the rating counts and the confusion matrix. Justification features use plain text counts. Timing appears in two sections.

## Error handling

Any hash mismatch stops the step that found it and names the file. An incomplete Answer_File is refused. A run beyond the ceiling stops before the call. Errors name files and Item IDs, never Item text.

## Testing strategy

Pytest and Hypothesis on synthetic Items with fake providers: strict models refuse unknown fields; the secure draw meets the A/B balance and keeps repeats apart from their originals; for every Repeat_Pair, a check in `design_key.py` and its tests confirm the same group, the same tool names, the same number of tool calls and results and the same kind of each tool result per corresponding response (exactly one kind per result: `error` for a JSON object with a top-level key named exactly `error`; `object:` with the sorted keys of any other object; `list:empty`; `list:` with the sorted keys of a first object element, or the JSON type of any other first element; `null`; `scalar:string`, `scalar:number` or `scalar:boolean`; `text` for non-JSON text), compared by role and not by A and B, the response-role correspondence (the stronger response of the original is the stronger of the repeat, on the other side), the same planted issues with the same dimensions, severities and Guideline sections for corresponding responses, and no shared person name, number, place, date or complete sentence between the two Items, each case refused in a synthetic test; no public file holds a seed or assignment; the coverage check counts correctly; the Key_Commitment uses the decoded Nonce bytes; commitment verification fails on any changed byte; the sheet holds no external URL, no keystroke, paste or focus listener and no Design_Key text; failure classification covers every category; both attempts are kept; the cache key changes when each listed input changes on its own, one test per input; the Nonce reader refuses each malformed case; the Guideline check finds the three agreed rules; the Items_File holds exactly the 20 Scenarios of Requirement 3.2; no Author_Only_Material text reaches an Item, the sheet or a prompt; each metric uses its own expected count; the ceiling stops a run; every metric reports its four counts; an invalid answer never becomes a disagreement; an import scan shows no import of `benchmark/`, the engine or held-out paths.
