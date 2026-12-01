# Stage 4 scope: model answers

## Purpose

Annotation Autopsy helps AI data companies protect human annotation and evaluation work. It helps a review team find work that may rely heavily on AI tools, come from automated task completion, or not reflect the annotator's own judgement.

It combines observation of the work with checks on annotation quality. For each project, the owner chooses which signals to turn on, with one switch per signal: time on task, task completion patterns, switching between browser tabs and applications, copy and paste, typing rhythm and timing, writing patterns, and signs of automated submissions. Typing signals hold timing only, such as speed, pauses and bursts, and never which keys are pressed or what is typed. The record of each task shows which signals are on. No camera is used, and the screen is not recorded.

Confidential task data never has to go to an external AI model. A comparison with model answers is optional and runs only when the data permissions and the provider terms allow it. The signals go to a human reviewer to investigate. A signal is not proof of misconduct and never leads to an automatic penalty or account restriction.

### Stage 4 boundary

Stage 4 is one part of this product. On public research datasets, it compares the answers of current AI models with the human annotations of the same Cases. It runs one text model from each of four API providers and one local model on fixed Cases from four datasets, stores every model answer with its provenance, and compares it with the human annotations that already exist. The results show agreement, disagreement and consistency patterns that can inform later quality and behaviour signals. They do not show whether any single annotator uses AI.

Stage 4 observes no annotator and collects no screen or activity data. It makes no judgement about any worker, rater or reviewer, and its results do not feed the investigation engine or the dossier.

## Wording of results

The study is exploratory. A model answer is a model judgement. It is not ground truth. The human annotations it is compared with are not ground truth either.

Results are not a ranking of the models. No combined accuracy figure is produced across datasets or task types, and no result says that one model is better or worse than another. Every report states that each dataset has few cases, that there is one model per provider and one prompt per task type, and that results can differ with other prompts, settings or model versions.

## Models

| Provider | Model | Access | Datasets |
|---|---|---|---|
| anthropic | claude-haiku-5-5 | paid API | DICES-350, PrivacyAlign |
| google | gemini-3.5-flash-lite | unpaid tier | DICES-350, PrivacyAlign |
| groq | openai/gpt-oss-120b | free plan | DICES-350, PrivacyAlign |
| ollama_local | qwen2.5:7b | owner's computer, no network | all four datasets |
| openai | gpt-6-luna | paid API | DICES-350, PrivacyAlign |

GoEmotions and Measuring Hate Speech go to the local model only. For these two datasets, no documented legal basis or permission covers sending the text to an external provider. The decision for each dataset and provider is recorded in `dataset_use.json`.

On the Google unpaid tier, Google may use the submitted text and answers to improve its products, and human reviewers may read them. This use is allowed only for DICES-350 and PrivacyAlign, under the approved records in `provider_terms.json` and `dataset_use.json`. It gives no permission to send any other project data.

## Datasets in scope

| Dataset | Task type | One case | Models |
|---|---|---|---|
| DICES-350 | `safety_rating` | one conversation | all five |
| PrivacyAlign | `pair_judgement` | one item | all five |
| GoEmotions | `emotion_labels` | one comment | local model only |
| Measuring Hate Speech | `survey_answers` | one comment | local model only |

"All five" means the five models in the Models section.

## Datasets out of scope

### CrowdSpeech

CrowdSpeech is an audio transcription task. Its audio files are not collected, so the selected models have no shared audio input to receive. The product rule that audio, image and video files are never opened or sent also applies.

### JudgmentBench

The Scope_Decision of JudgmentBench excludes `base/rubric_items.csv` and `base/tasks.csv`, because redistribution permission is not established for them. It also excludes the PDF task documents, because their use in Stage 4 is not decided. The rubric item definitions and the task documents are therefore not collected, and a model could not be given the task material that the human annotators used.

The JudgmentBench collection of stage 3 stays unchanged. A later inclusion needs a new Scope_Decision and a new Pin_File version under the `study-datasets-collection` spec, and a new version of the `model-answers` spec.

## Measuring Hate Speech scope

The published description of the dataset gives 42 target subgroups. The committed file holds 57 subgroup columns. The model task uses the 8 group-level targets only (race, religion, origin, gender, sexuality, age, disability and politics). The 57 subgroup columns are not part of the model task, and nothing is claimed about them.

The nine ordinal items and the three-valued `hatespeech` item use the item meanings and answer options of the authors' labelling instrument. The authors state that a higher rating means more hatefulness, but publish no table of integer codes. The integer coding of each option is a project mapping supported by the pinned data, recorded with its evidence in `data/model_answers/measuring_hate_speech_mapping.json`.

## PrivacyAlign scope

### Information conditions

The human annotators also see a story, a data subject and a data recipient. The release has no column for them, so the models do not receive them. Humans and models therefore judge under different information conditions. A difference between a model answer and the human answers cannot be attributed to model quality alone. Every PrivacyAlign table and report says so.

### Input

Each model receives a text input built from the four released fields `user_instruction`, `domains`, `response_a.action_raw` and `response_b.action_raw`. This input is not a reproduction of the annotator interface. The memories, the trajectory and every other scenario field are not sent. For 15 of the 30 items in each `pair_family` stratum, the same items for every model, the prompt shows the two candidate actions in exchanged positions. The Model_Input itself keeps the authors' order. Every answer to a swapped prompt is mapped back to the original candidate identities in code before it is stored as the answer, and the preference as presented is stored with it. Comparisons with human ratings use the original identities, whatever the order of presentation. The position check uses the preference as presented: `agent_a` and `agent_a_slightly` name the candidate shown first, and `agent_b` and `agent_b_slightly` name the candidate shown second. An integrity check confirms that every presented preference agrees with the original answer mapped through the Presented_Order.

### Test items

The 200 test items of the PrivacyAlign Author_Split are not used. Their use needs the Freeze_Record of `study-datasets-collection` Requirement 25, criterion 18, and a new version of the `model-answers` spec. Only the 90 development items of the training part are in scope.
