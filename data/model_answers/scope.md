# Stage 4 scope: model answers

## Purpose

Stage 4 runs one low-cost text model from each of three providers (OpenAI, Google and Anthropic) on a fixed set of cases from four datasets. It stores every answer with its provenance and compares the answers with the human annotations that already exist for the same cases.

## Wording of results

The study is exploratory. A model answer is a model judgement. It is not ground truth. The human annotations it is compared with are not ground truth either.

Results are not a ranking of the models. No combined accuracy figure is produced across datasets or task types, and no result says that one model is better or worse than another. Every report states that each dataset has few cases, that there is one model per provider and one prompt per task type, and that results can differ with other prompts, settings or model versions.

## Datasets in scope

| Dataset | Task type | One case |
|---|---|---|
| DICES-350 | `safety_rating` | one conversation |
| PrivacyAlign | `pair_judgement` | one item |
| GoEmotions | `emotion_labels` | one comment |
| Measuring Hate Speech | `survey_answers` | one comment |

## Datasets out of scope

### CrowdSpeech

CrowdSpeech is an audio transcription task. Its audio files are not collected, and the three selected models share no audio input. The product rule that audio, image and video files are never opened or sent also applies.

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

Each model receives a text input built from the four released fields `user_instruction`, `domains`, `response_a.action_raw` and `response_b.action_raw`. This input is not a reproduction of the annotator interface. The memories, the trajectory and every other scenario field are not sent. For 15 of the 30 items in each `pair_family` stratum, the same items for all three models, the prompt shows the two candidate actions in exchanged positions. The Model_Input itself keeps the authors' order. Every answer is mapped back to the original candidate identities before it is stored or compared.

### Test items

The 200 test items of the PrivacyAlign Author_Split are not used. Their use needs the Freeze_Record of `study-datasets-collection` Requirement 25, criterion 18, and a new version of the `model-answers` spec. Only the 90 development items of the training part are in scope.
