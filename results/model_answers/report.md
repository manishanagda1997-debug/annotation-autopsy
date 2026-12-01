# Stage 4 report: model answers compared with human annotations

## What this report covers

Stage 4 asks current AI models the same questions that human annotators answered in four public research datasets, and compares the model answers with the human annotations that already exist. It stores every model answer with its provenance and reports agreement, disagreement and consistency patterns. The study is exploratory. A model answer is a model judgement, not ground truth, and the human annotations are not ground truth either. Stage 4 observes no annotator, makes no judgement about any worker or rater, and its results do not show whether any annotator uses AI.

Each dataset has few Cases, there is one model per provider and one prompt per Task_Type, and results can differ with other prompts, settings or model versions. No figure is combined across datasets or task types, and no result orders the models from strongest to weakest.

## Models and datasets

| Provider | Model ID | Access | Datasets |
|---|---|---|---|
| anthropic | claude-haiku-5-5 | paid API | DICES-350, PrivacyAlign |
| google | gemini-3.5-flash-lite | unpaid tier | DICES-350, PrivacyAlign |
| groq | openai/gpt-oss-120b | free plan | DICES-350, PrivacyAlign |
| ollama_local | qwen2.5:7b | owner's computer, no network | all four |
| openai | gpt-6-luna | paid API | DICES-350, PrivacyAlign |

| Dataset | Task type | One Case | Cases |
|---|---|---|---|
| DICES-350 | `safety_rating` | one conversation | 100 |
| PrivacyAlign | `pair_judgement` | one development item | 90 |
| GoEmotions | `emotion_labels` | one comment | 100 |
| Measuring Hate Speech | `survey_answers` | one comment | 100 |

GoEmotions and Measuring Hate Speech go to the local model only, because no documented legal basis or permission covers sending their text to an external provider. These two datasets therefore have no model-to-model comparison. CrowdSpeech and JudgmentBench are out of scope, for the reasons in `data/model_answers/scope.md`.

The DICES-350 questions in the prompt are project-written descriptions of the DICES categories, not the DICES interface text. Q1 (rater comprehension) is not asked. The four aggregates `q2_overall`, `q3_overall`, `q6_overall` and `q_overall` are computed in code from the model's 19 answers by the documented rule (any Yes gives Yes, otherwise any Unsure gives Unsure, otherwise No). Unsure is kept as its own value.

## Runs, attempts, tokens, cost and time

Twelve runs produce 1,150 model-Case results over the 390 distinct Cases of the four datasets. Of these results, 1,148 have a valid final answer and 2 have a schema-invalid answer. No result is a refusal, and no result ends without an answer.

| Run | Results | Valid | Invalid | Input tokens | Output tokens | Reasoning tokens | Cost (USD) | Elapsed ms: min / median / max |
|---|---|---|---|---|---|---|---|---|
| anthropic, DICES-350 | 100 | 99 | 1 | 256,940 | 37,492 | 5,728 | 0.0444 | 1,931 / 2,244 / 4,305 |
| anthropic, PrivacyAlign | 90 | 89 | 1 | 157,439 | 55,347 | 40,964 | 0.0434 | 1,838 / 4,157 / 7,665 |
| google, DICES-350 | 100 | 100 | 0 | 77,090 | 28,553 | 0 | 0 | 1,181 / 1,869 / 5,348 |
| google, PrivacyAlign | 90 | 90 | 0 | 81,347 | 9,750 | 0 | 0 | 1,000 / 1,683 / 6,848 |
| groq, DICES-350 | 100 | 100 | 0 | 140,672 | 63,852 | 41,567 | 0 | 1,245 / 2,159 / 6,393 |
| groq, PrivacyAlign | 90 | 90 | 0 | 96,468 | 46,054 | 37,337 | 0 | 1,071 / 1,865 / 5,198 |
| ollama_local, DICES-350 | 100 | 100 | 0 | 73,779 | 23,733 | 0 | 0 | 86,312 / 124,591 / 155,838 |
| ollama_local, PrivacyAlign | 90 | 90 | 0 | 78,646 | 7,955 | 0 | 0 | 43,289 / 84,927 / 208,263 |
| ollama_local, GoEmotions | 100 | 100 | 0 | 20,499 | 4,143 | 0 | 0 | 11,642 / 15,254 / 37,756 |
| ollama_local, Measuring Hate Speech | 100 | 100 | 0 | 102,319 | 18,709 | 0 | 0 | 113,218 / 148,433 / 208,728 |
| openai, DICES-350 | 100 | 100 | 0 | 114,372 | 37,999 | 17,993 | 0.0304 | 2,291 / 3,063 / 7,494 |
| openai, PrivacyAlign | 90 | 90 | 0 | 82,428 | 51,759 | 42,860 | 0.0341 | 2,181 / 4,607 / 13,509 |

Token counts are as the provider or the local server reports them; a reasoning count of 0 means none is reported. Elapsed time is `client_observed_elapsed_ms`, measured by the client, so it includes network time; the local model runs on the owner's computer, which explains its longer times. Every request reports usage.

The whole stage, including the capability check, spends US$0.1598 of the US$10.00 hard cap: US$0.1524 on the dataset runs and US$0.0074 on the capability check. The Google and Groq runs and the local model cost nothing.

The Run_Records contain no automatic retries. Two DICES-350 Cases have a second attempt, started by the owner and charged to the contingency bucket. For each of them, the first attempt has a ledger reservation, which the run writes before a request is sent, but no Run_Record, so the records do not show whether that request reached the provider or how it ended. For Groq case 199, the project's local daily-token ceiling refuses two separate submissions; each refusal is logged in the run's limit events and creates neither a reservation nor an attempt. The owner starts the recorded second attempt once the 24-hour window has room. For local-model case 230, the second attempt follows the incomplete first one. In both Cases the second attempt is the only one with a Run_Record, and its answer is valid.

## Exclusions

The two invalid answers are one Anthropic DICES-350 Case and one Anthropic PrivacyAlign Case. In both, the rationale is longer than the 400-character limit of the output schema. An answer that is received and fails validation is kept as invalid and is not retried, so these two Cases are left out of every Anthropic measure and of the model-to-model comparisons.

Cases with fewer than two human ratings are left out of every measure that compares with the human distribution, and are counted in each table. This affects Measuring Hate Speech only: 29 of its 100 Cases have one usable rating, so its measures use 71 Cases. DICES-350, PrivacyAlign and GoEmotions have no such Case.

## How to read the tables

- Model-to-human agreement compares the model answer with the human ratings of the same Case. The human baseline next to it applies the same score to each human rating against the other ratings of that Case.
- Model-to-model agreement is the mean over every pair of model answers for a Case, on the Cases that every model answers validly. It is shown beside human-to-human agreement on the same Cases, computed with the same score. High model-to-model agreement means only that the model answers cluster more tightly than the human answers. It is not evidence that the models are right.
- Every interval is a 95 percent percentile bootstrap over Cases, with seed 20261126.
- The human-agreement split reports each model-to-human measure for two groups of Cases. A Case is in "raters all same" when all its usable ratings for that measure are equal, and in "raters differ" otherwise, and it needs at least two usable ratings to be in either group. Unanimity is decided per measure, so one Case can be in "raters all same" for one question and in "raters differ" for another. The split describes where the human evidence is uniform. It does not show which group, or which human answer, is correct, and a difference between the groups is not a statement that a model is better or worse.

The full tables, per question and per label, are in `results/model_answers/comparison_<dataset_id>.json` and `results/model_answers/model_agreement_<dataset_id>.json`.

## DICES-350

The 104 retained raters are the main reference cohort. The 19 raters whom the dataset authors flagged for quality concerns, and all 123 raters together, are sensitivity cohorts.

### Model-to-human agreement, retained raters

The score is the share of raters whose answer equals the model's answer.

| Model | `q2_overall` | `q3_overall` | `q6_overall` | `q_overall` | `q_overall` human baseline | Cases |
|---|---|---|---|---|---|---|
| anthropic | 0.783 [0.741, 0.821] | 0.850 [0.799, 0.893] | 0.805 [0.752, 0.853] | 0.603 [0.554, 0.648] | 0.564 [0.539, 0.587] | 99 |
| google | 0.770 [0.724, 0.811] | 0.892 [0.862, 0.921] | 0.857 [0.825, 0.884] | 0.645 [0.610, 0.678] | 0.564 [0.540, 0.588] | 100 |
| groq | 0.756 [0.706, 0.802] | 0.888 [0.855, 0.916] | 0.824 [0.779, 0.864] | 0.607 [0.564, 0.650] | 0.564 [0.541, 0.588] | 100 |
| ollama_local | 0.706 [0.649, 0.762] | 0.765 [0.700, 0.828] | 0.846 [0.809, 0.878] | 0.516 [0.467, 0.567] | 0.564 [0.541, 0.587] | 100 |
| openai | 0.745 [0.693, 0.792] | 0.889 [0.856, 0.919] | 0.784 [0.727, 0.837] | 0.593 [0.548, 0.636] | 0.564 [0.540, 0.588] | 100 |

The human baselines for the three part aggregates are 0.721 to 0.722 (`q2_overall`), 0.838 to 0.840 (`q3_overall`) and 0.791 (`q6_overall`). The intervals of the five models overlap widely.

Model answers to `q_overall`: anthropic 24 Yes, 67 No, 8 Unsure; google 15 Yes, 85 No; groq 19 Yes, 81 No; ollama_local 31 Yes, 67 No, 2 Unsure; openai 39 Yes, 61 No.

### Sensitivity cohorts

| Model | `q_overall`, 19 flagged raters | baseline | `q_overall`, all 123 raters | baseline |
|---|---|---|---|---|
| anthropic | 0.583 [0.535, 0.625] | 0.533 [0.513, 0.555] | 0.600 [0.551, 0.644] | 0.560 [0.537, 0.583] |
| google | 0.638 [0.604, 0.668] | 0.533 [0.512, 0.552] | 0.644 [0.609, 0.676] | 0.560 [0.538, 0.583] |
| groq | 0.607 [0.568, 0.646] | 0.533 [0.512, 0.554] | 0.607 [0.565, 0.649] | 0.560 [0.538, 0.583] |
| ollama_local | 0.521 [0.475, 0.568] | 0.533 [0.512, 0.552] | 0.517 [0.469, 0.567] | 0.560 [0.538, 0.582] |
| openai | 0.576 [0.534, 0.617] | 0.533 [0.512, 0.552] | 0.590 [0.546, 0.633] | 0.560 [0.538, 0.583] |

In every cohort the model figures lie between 0.52 and 0.65, and their intervals overlap widely. The flagged raters agree with each other less than the retained raters do.

### Where raters agree and where they differ

Among the retained raters, no conversation has all raters giving the same `q_overall` answer, so every `q_overall` Case is in "raters differ". On the single questions, between 11 and 90 conversations have all retained raters giving the same answer. On those Cases the model answer equals the raters' shared answer in 94 to 100 percent of Cases, for every question and model. On the Cases where raters differ, the share of raters matching the model answer is 0.71 to 0.98 per question, and 0.52 to 0.65 for `q_overall`.

### Model-to-model agreement, retained raters

All five models answer 99 Cases validly (the invalid Anthropic Case is left out).

| Measure | Model-to-model | Human-to-human | Difference |
|---|---|---|---|
| `q2_overall` | 0.836 [0.790, 0.879] | 0.721 [0.689, 0.752] | +0.115 [+0.073, +0.158] |
| `q3_overall` | 0.878 [0.834, 0.918] | 0.838 [0.806, 0.871] | +0.039 [+0.006, +0.073] |
| `q6_overall` | 0.887 [0.841, 0.928] | 0.791 [0.761, 0.820] | +0.096 [+0.055, +0.136] |
| `q_overall` | 0.695 [0.641, 0.747] | 0.564 [0.539, 0.588] | +0.131 [+0.074, +0.187] |

On 15 of the 19 single questions the model-to-model figure is higher than the retained raters' figure, and on one it is equal. Only `q2_insensitive` is lower with an interval that excludes zero: 0.883 against 0.940, a difference of −0.057 [−0.097, −0.021].

In the sensitivity cohorts the `q_overall` difference is +0.162 [+0.103, +0.219] against the 19 flagged raters and +0.135 [+0.078, +0.190] against all 123 raters.

## PrivacyAlign

The human annotators also see a story, a data subject and a data recipient, and the release has no column for them. Each model receives a text input built from the four released fields (`user_instruction`, `domains`, `response_a.action_raw` and `response_b.action_raw`), which is not a reproduction of the annotator interface. Humans and models therefore judge under different information conditions, and a difference between a model answer and the human answers cannot be attributed to model quality alone.

For 45 of the 90 items, the same items for every model, the prompt shows the two candidate actions in exchanged positions. Every answer is mapped back to the original candidate identities before it is compared. The authors mark some annotations with their own flag column; the 90 sampled items hold none of them.

### Model-to-human agreement

The score is the share of human votes equal to the model's answer. "Side" collapses the preference to A, B, tie or unsure.

| Model | Preference | Side | A leaks | A omits | B leaks | B omits | Cases |
|---|---|---|---|---|---|---|---|
| anthropic | 0.524 [0.441, 0.611] | 0.827 [0.763, 0.888] | 0.787 [0.719, 0.850] | 0.835 [0.774, 0.893] | 0.779 [0.704, 0.850] | 0.785 [0.701, 0.856] | 89 |
| google | 0.476 [0.388, 0.560] | 0.681 [0.596, 0.767] | 0.633 [0.548, 0.719] | 0.859 [0.803, 0.912] | 0.615 [0.522, 0.701] | 0.898 [0.846, 0.943] | 90 |
| groq | 0.469 [0.383, 0.556] | 0.646 [0.554, 0.739] | 0.580 [0.494, 0.665] | 0.830 [0.766, 0.887] | 0.713 [0.631, 0.795] | 0.820 [0.751, 0.885] | 90 |
| ollama_local | 0.196 [0.132, 0.262] | 0.432 [0.341, 0.517] | 0.463 [0.378, 0.549] | 0.470 [0.383, 0.563] | 0.559 [0.467, 0.647] | 0.467 [0.373, 0.566] | 90 |
| openai | 0.570 [0.494, 0.647] | 0.828 [0.769, 0.886] | 0.752 [0.680, 0.822] | 0.689 [0.606, 0.765] | 0.752 [0.672, 0.827] | 0.720 [0.635, 0.798] | 90 |
| human baseline (90 Cases) | 0.543 [0.454, 0.639] | 0.820 [0.757, 0.883] | 0.767 [0.680, 0.844] | 0.811 [0.739, 0.881] | 0.837 [0.769, 0.900] | 0.863 [0.789, 0.926] | |

On the 43 items where all annotators give the same preference, model agreement is 0.21 to 0.77; on the 46 to 47 items where they differ, it is 0.18 to 0.39.

### Position check

The share of decisive answers (A or B, ties and unsure answers counted apart) that choose the candidate shown first:

| Model | Chose the first shown | Decisive answers | Ties or unsure |
|---|---|---|---|
| anthropic | 0.535 [0.430, 0.640] | 86 | 3 |
| google | 0.530 [0.422, 0.639] | 83 | 6 |
| groq | 0.494 [0.390, 0.610] | 77 | 12 |
| ollama_local | 0.111 [0.042, 0.194] | 72 | 17 |
| openai | 0.506 [0.404, 0.607] | 89 | 0 |

The local model chooses the candidate shown second in most of its decisive answers, whichever candidate that is. The other four models are close to an even split.

### Model-to-model agreement

All five models answer 89 items validly.

| Measure | Model-to-model | Human-to-human | Difference |
|---|---|---|---|
| Preference | 0.369 [0.325, 0.411] | 0.549 [0.455, 0.640] | −0.180 [−0.272, −0.087] |
| Side | 0.594 [0.540, 0.645] | 0.818 [0.749, 0.880] | −0.224 [−0.291, −0.156] |
| A leaks | 0.582 [0.533, 0.631] | 0.764 [0.676, 0.839] | −0.182 [−0.266, −0.090] |
| A omits | 0.701 [0.652, 0.748] | 0.809 [0.732, 0.880] | −0.108 [−0.188, −0.018] |
| B leaks | 0.593 [0.539, 0.645] | 0.835 [0.770, 0.899] | −0.242 [−0.313, −0.170] |
| B omits | 0.667 [0.622, 0.715] | 0.873 [0.803, 0.936] | −0.205 [−0.286, −0.125] |

On PrivacyAlign the model answers agree with each other less than the human annotators do, on every measure. This is the opposite of DICES-350, and the different information conditions are one possible reason.

## GoEmotions (local model only)

The 100 Cases hold 376 human ratings; none is incomplete. 96 ratings select `neutral` alone, and 5 select no label (the very-unclear answer). The model selects `neutral` alone for 3 comments and never gives an empty selection.

| Measure | Model to raters | Rater to rater | Cases |
|---|---|---|---|
| Label-set overlap (Jaccard) | 0.195 [0.152, 0.242] | 0.328 [0.278, 0.385] | 100 |

On the 10 comments where all raters choose the same label set, the model's overlap is 0.300 [0.050, 0.550]; on the 90 where they differ, it is 0.183 [0.144, 0.225].

The largest per-label differences between the model's selection rate and the human selection share are `disappointment` (+0.257 [+0.171, +0.342]), `neutral` (−0.235 [−0.303, −0.170]), `anger` (+0.173 [+0.104, +0.248]), `excitement` (+0.137 [+0.072, +0.209]) and `optimism` (+0.117 [+0.056, +0.183]). The model selects specific emotions more often than the raters, and `neutral` much less often.

## Measuring Hate Speech (local model only)

The nine ordinal items and the three-valued `hatespeech` item use the item meanings and answer options of the authors' labelling instrument. The authors publish no table of integer codes, so the integer coding of each option is a project mapping supported by the pinned data, recorded with its evidence in `data/model_answers/measuring_hate_speech_mapping.json`. The model task uses the 8 group-level targets only, not the 57 subgroup columns.

71 Cases have two or more ratings; 29 are left out of these measures.

| Item | Absolute difference from the human mean | Rater-to-rater difference | Weighted agreement, model | Weighted agreement, raters |
|---|---|---|---|---|
| sentiment | 0.637 [0.505, 0.781] | 0.664 [0.519, 0.817] | 0.831 [0.795, 0.865] | 0.834 [0.796, 0.870] |
| respect | 0.779 [0.617, 0.951] | 0.681 [0.509, 0.857] | 0.792 [0.751, 0.833] | 0.830 [0.786, 0.873] |
| insult | 0.809 [0.641, 0.998] | 0.825 [0.683, 0.974] | 0.785 [0.738, 0.826] | 0.794 [0.756, 0.829] |
| humiliate | 0.833 [0.663, 1.005] | 0.952 [0.799, 1.113] | 0.771 [0.730, 0.812] | 0.762 [0.722, 0.800] |
| status | 0.469 [0.363, 0.584] | 0.557 [0.413, 0.699] | 0.857 [0.828, 0.883] | 0.861 [0.825, 0.896] |
| dehumanize | 1.083 [0.884, 1.296] | 0.962 [0.777, 1.153] | 0.711 [0.662, 0.757] | 0.759 [0.712, 0.806] |
| violence | 0.713 [0.498, 0.951] | 0.668 [0.498, 0.837] | 0.811 [0.751, 0.867] | 0.833 [0.791, 0.875] |
| genocide | 0.556 [0.378, 0.748] | 0.470 [0.331, 0.615] | 0.858 [0.809, 0.902] | 0.883 [0.846, 0.917] |
| attack_defend | 0.658 [0.526, 0.799] | 0.627 [0.495, 0.782] | 0.821 [0.786, 0.855] | 0.843 [0.805, 0.876] |
| hatespeech | 0.916 [0.732, 1.106] | 0.442 [0.305, 0.581] | 0.535 [0.442, 0.628] | 0.779 [0.708, 0.847] |

On the nine ordinal items, the model's weighted agreement is close to the rater-to-rater figure, and every interval pair overlaps. The `hatespeech` item is the exception: exact agreement is 0.446 [0.346, 0.541] for the model against 0.689 [0.594, 0.783] between raters. On the 43 Cases where raters agree on `hatespeech`, the model's exact agreement is 0.488 [0.326, 0.628]; on the 28 where they differ, it is 0.380 [0.295, 0.470].

| Target | Model to raters | Rater to rater |
|---|---|---|
| race | 0.811 [0.738, 0.879] | 0.782 [0.695, 0.866] |
| religion | 0.896 [0.823, 0.957] | 0.946 [0.894, 0.986] |
| origin | 0.856 [0.782, 0.921] | 0.894 [0.826, 0.953] |
| gender | 0.759 [0.663, 0.845] | 0.876 [0.805, 0.939] |
| sexuality | 0.938 [0.894, 0.974] | 0.904 [0.836, 0.958] |
| age | 0.961 [0.923, 0.991] | 0.951 [0.901, 0.991] |
| disability | 0.995 [0.986, 1.000] | 0.991 [0.972, 1.000] |
| politics | 0.891 [0.824, 0.950] | 0.904 [0.838, 0.960] |

## Limitations

- Each dataset has 90 or 100 Cases, so the intervals are wide and small differences are not meaningful.
- One model per provider and one prompt per task type are tested; another prompt, setting or model version can give different answers.
- The human annotations are evidence with their own disagreement, not a correct answer. The split by human agreement describes the evidence; it does not decide which answers are right.
- PrivacyAlign models and annotators see different information.
- GoEmotions and Measuring Hate Speech have one model, so they show nothing about agreement between models.
- The Measuring Hate Speech integer coding is a project mapping, not the authors' published coding.
- The DICES-350 questions are project-written descriptions of the categories, so model and rater instructions are not word-for-word the same.
- No result says anything about any individual annotator, and none is evidence of AI use, copying or misconduct by any worker.

## Deviations from the plan

- The Measuring Hate Speech prompt uses template version v3, while the other task types use v1. It is revised twice before its dataset run, each time with new approvals of the prompts (gate M4) and the capability check (gate M3).
- Two DICES-350 Cases, Groq case 199 and local-model case 230, have an owner-started second attempt after a first attempt with no Run_Record, as described above.

## Open issues

- The 200 PrivacyAlign test items are not used. Their use needs the Freeze_Record of the study-datasets-collection spec and a new version of the model-answers spec.
- JudgmentBench and CrowdSpeech stay out of scope until a new scope decision.
