# Benchmark tools for the dev split

The benchmark tools turn a family plan and the author's files into a set of dev cases, keep the gold answers away from the second labeller until the labeller's answers are locked, measure author–labeller agreement, record adjudication, and seal the split. Writing the cases themselves is outside the scope of these tools: the tools check what the author writes and never generate, suggest or change a judgement.

## The dev workflow

| Step | Who | Script |
|---|---|---|
| Split every conversation into the dev reserve and the held-out reserve, once, before any family plan | Manisha Nagda runs the script and commits the file | `make_reserves.py` |
| Write the family plan and validate it against the benchmark protocol | The engine developer writes it; the tool validates it | `validate_families.py` |
| List candidate conversations per family from the dev reserve and check the pool is large enough | The engine developer runs the scripts | `find_candidates.py`, `check_pool.py` |
| Read a conversation before choosing it | The engine developer | `show_conversation.py` |
| Write the selection file and the authoring file, in a private folder outside the repository | The engine developer | — |
| Build the case input and the gold key | The engine developer runs the script | `build_cases.py` |
| Make the blank answer sheet and the commitment record, in one run | The engine developer runs the script | `make_answer_sheet.py` |
| Commit and push the commitment record, the blank sheet and the case input before labelling starts | Manisha Nagda, with Git | outside the tools |
| Label every case blind on the sheet and save the completed sheet as `labeller_answers.r<N>.csv` in the output folder | A separate annotator (the second labeller, not the author) | the sheet only |
| Check with Git that the pushed record is unchanged, then record the confirmation | Manisha Nagda checks; the script records the values she enters | `confirm_commitment.py` |
| Validate the saved answers and make the lock record | The engine developer runs the script | `lock_answers.py` |
| Write the gold key into the dev folder under the verified lock | The engine developer runs the script | `build_cases.py --round N` |
| Measure agreement, record each adjudication decision, seal | The engine developer runs the scripts; each adjudication decision and reason is entered by a person | `check_agreement.py`, `seal_split.py` |

Every script that writes takes `--output-folder`. Nothing is written without it, a missing folder is created only with `--create-output-folder`, and an existing file with other bytes is replaced only with `--overwrite`. Three read-only modes write nothing: `show_conversation.py`, `check_agreement.py report --print` (with its required folder, authoring/selection and builder-input arguments) and `seal_split.py --verify` (with its required split, folder and hashes-file arguments). Exit codes: 0 done, 1 a check failed, 2 usage or input error, 3 refused, 70 internal error.

## Working rules

- Code, tests and documents use only synthetic data with marker values. No real dev gold content goes into code, tests, specs or fixtures.
- The selection file and the authoring file stay in the private folder until a lock is verified.
- Apart from `show_conversation.py`, which prints the selected operational conversation for inspection, every script message takes its values only from a fixed set of safe kinds: numbers and true/false values, case ids, conversation ids, family ids, rater ids (only in a cohort-overlap error), file names, field and column names, locations inside an input file, check names, SHA-256 hashes, agreement statistics, and the class name of an internal error. Standard Python argument errors identify the argument only. A message never pairs a case id with a conversation id or a rater id. A failing field is reported by case id and field name, never by its value.
- No gold judgement, outcome paired with a case, family paired with a conversation, rationale or skip reason is shown, pasted or paraphrased in chat, and no gold file is printed. After a verified lock, `check_agreement.py report --print` is the one exception: for each case it shows the case id, the author's and the labeller's outcomes, and the rule numbers — nothing else.
- The labeller sees only the blank answer sheet and its instructions.
- The tools never run Git. Committing, pushing and the Git checks are done by Manisha Nagda.

## Rounds

A round is one cycle: commitment record, blind labelling, confirmation, lock. Every round file carries the suffix `.r<N>`. A rewritten or replaced case, or an invalid round, starts a new round with a new commitment record, a new blank sheet listing every case, and a new blind labelling pass of every case. No answer is carried over from an earlier round, and the files of earlier rounds are kept unchanged. A round in which an author file or the record changes after the record was made is invalid: every later step refuses it, and `check_agreement.py invalidate-round` logs it with a one-line reason.

## File locations

| File | Before the lock | After the lock is verified |
|---|---|---|
| Selection file, authoring file | private folder outside the repository | may be copied into `benchmark/dev` and committed by a person |
| Reserve file | `benchmark`, committed before any family plan | same |
| Family file, candidate lists, pool report, skip log, build and leak reports | `benchmark/dev` | same |
| `case_input.json`, blank answer sheet, commitment record | `benchmark/dev`, committed and pushed before labelling | same |
| `gold_key.json` | kept in the private folder outside the repository | written into `benchmark/dev` only through a verified lock |
| Commitment confirmation | `benchmark/dev`, made after the Git check | committed |
| Labeller answers | `benchmark/dev`, completed and saved before locking | same, unchanged |
| Lock record | — | `benchmark/dev` |
| Agreement report, initial disagreements, adjudication log | — | `benchmark/dev` |
| `split_hashes.md` | — | `benchmark`, written by the sealer |

The candidate lists and the skip log pair families with candidate and skipped conversations. They do not say which candidates became cases.

## Conversation reserves

Before any family plan exists, `make_reserves.py` splits all 350 DICES conversations into a dev reserve of 117 and a held-out reserve of 233. The order comes from the SHA-256 of the seed and each conversation id, so the split depends on no family, no candidate and no answer. The committed `benchmark/conversation_reserves.json` is the record of the split: it holds the seed, the counts, the hash of the operational table and the two id lists. `find_candidates.py` takes the reserve file and the reserve of the family plan's split, refuses any other reserve, and never searches the whole table. `check_pool.py` fails on any candidate outside the reserve, and each split must still have at least three candidates per planned case. When held-out cases are selected, the used-ids file still rejects every conversation used in dev, as a final check.

## Sealing

The sealer checks the frozen inputs, the family plan, the pool report and its reserve against the reserve file on disk, 5 cases per outcome and 20 in all, one case per conversation across the split, complete answers, a verified lock for the last round, a current agreement report, every disagreement agreed after discussion, a passing and current leak report, and no flagged-cohort rater in the gold key. It lists every failed check and writes nothing on failure. On success it adds one row to `split_hashes.md`: the split, the case count, the SHA-256 of the exact bytes of `case_input.json` and of `gold_key.json`, and the date. A row is never replaced. `seal_split.py --verify` recomputes both hashes and reports a match or a mismatch.

## Limits

- The tools cannot see Git or GitHub. The commitment works only if the record is pushed before the sheet goes to the labeller and is checked against the pushed copy before the lock.
- The commitment record proves that the author files did not change after it was made. It does not prove what was authored before it.
- In dev, the engine developer both prepares the gold judgements and builds the engine, so it already knows the gold answers. The blind separation protects the second labeller from the gold key, not the author from their own choices. Independence comes from the commitment, the second labeller and the lock.
- Agreement is agreement between the author and the second labeller. It is not independent expert validation.
- The reserves keep the same conversation out of both splits. They do not show that two different conversations share no similar content.
- The dev results are a development check of the engine, not its final measure. The final measure is the held-out split.
- The code controls what the tools print and write. It cannot control what a person or an agent prints with other programs; the working rules cover that.
