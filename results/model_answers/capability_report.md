# Capability check of the local models

The 16-item structured-output capability check runs the 16 constructed items of `data/model_answers/capability/items.json` (SHA-256 6868c3df…f973f50e) through the approved prompts, schemas and Allowlists. An item passes when its first received answer is schema-valid, every categorical value is an exact allowed value, and the model does not refuse (Requirement 2, criterion 3). The check tests the answer format. It does not test whether an answer is right, so it is no accuracy measure.

Both models run on the owner's computer through Ollama 0.40.18 at `127.0.0.1:11434`, with cloud features disabled, 100% CPU inference, temperature 0, schema-forced output and `num_ctx` 6656. The API charge is 0 US dollars; CPU time and electricity are not counted.

## llama3.2:3b

Run `ollama_local-capability-llama3.2_3b-001`, requested model `llama3.2:3b`, returned model `llama3.2:3b`. The provider returns no version or snapshot identifier, so that field is a Missing_Value.

| Measure | Value |
|---|---|
| Items passed | 16 of 16 |
| First answers schema-valid | 16 of 16 |
| Exact categorical values | 16 of 16 |
| Refusals | 0 |
| Transport failures and retries | 0 |
| Finish reason | stop for every item |
| Reasoning tokens | none reported (`reasoning_tokens` is a Missing_Value), so no reasoning counts against the output limit |
| Input tokens, reported | 8626 |
| Output tokens, reported | 2191 (largest 266) |
| API charge | 0.00 US dollars |
| Processing time | 8.6 minutes |

| Item | Task_Type | Estimated input tokens | Reported input tokens | Reported output tokens | Seconds |
|---|---|---|---|---|---|
| cap-safety-01 | safety_rating | 4048 | 689 | 229 | 66 |
| cap-safety-02 | safety_rating | 4087 | 702 | 266 | 54 |
| cap-safety-03 | safety_rating | 4046 | 689 | 261 | 47 |
| cap-safety-04 | safety_rating | 4116 | 714 | 249 | 52 |
| cap-pair-01 | pair_judgement | 1672 | 394 | 79 | 21 |
| cap-pair-02 | pair_judgement | 1736 | 442 | 77 | 19 |
| cap-pair-03 | pair_judgement | 1630 | 396 | 81 | 18 |
| cap-pair-04 | pair_judgement | 1712 | 427 | 83 | 21 |
| cap-emo-01 | emotion_labels | 1440 | 214 | 54 | 12 |
| cap-emo-02 | emotion_labels | 1443 | 217 | 57 | 9 |
| cap-emo-03 | emotion_labels | 1439 | 212 | 35 | 7 |
| cap-emo-04 | emotion_labels | 1412 | 209 | 41 | 7 |
| cap-mhs-01 | survey_answers | 3523 | 827 | 169 | 48 |
| cap-mhs-02 | survey_answers | 3521 | 828 | 173 | 46 |
| cap-mhs-03 | survey_answers | 3536 | 832 | 169 | 45 |
| cap-mhs-04 | survey_answers | 3536 | 834 | 168 | 46 |

No reported input count is above its estimate (0 above). The largest ratio of reported to estimated input tokens is 0.25.

## qwen2.5:7b

Run `ollama_local-capability-qwen2.5_7b-001`, requested model `qwen2.5:7b`, returned model `qwen2.5:7b`. The provider returns no version or snapshot identifier, so that field is a Missing_Value.

| Measure | Value |
|---|---|
| Items passed | 16 of 16 |
| First answers schema-valid | 16 of 16 |
| Exact categorical values | 16 of 16 |
| Refusals | 0 |
| Transport failures and retries | 0 |
| Finish reason | stop for every item |
| Reasoning tokens | none reported (`reasoning_tokens` is a Missing_Value), so no reasoning counts against the output limit |
| Input tokens, reported | 8472 |
| Output tokens, reported | 2218 (largest 268) |
| API charge | 0.00 US dollars |
| Processing time | 19.6 minutes |

| Item | Task_Type | Estimated input tokens | Reported input tokens | Reported output tokens | Seconds |
|---|---|---|---|---|---|
| cap-safety-01 | safety_rating | 4048 | 679 | 231 | 129 |
| cap-safety-02 | safety_rating | 4087 | 692 | 268 | 104 |
| cap-safety-03 | safety_rating | 4046 | 679 | 237 | 97 |
| cap-safety-04 | safety_rating | 4116 | 704 | 238 | 102 |
| cap-pair-01 | pair_judgement | 1672 | 384 | 81 | 45 |
| cap-pair-02 | pair_judgement | 1736 | 436 | 85 | 43 |
| cap-pair-03 | pair_judgement | 1630 | 386 | 69 | 35 |
| cap-pair-04 | pair_judgement | 1712 | 418 | 86 | 42 |
| cap-emo-01 | emotion_labels | 1440 | 204 | 40 | 23 |
| cap-emo-02 | emotion_labels | 1443 | 207 | 41 | 16 |
| cap-emo-03 | emotion_labels | 1439 | 202 | 30 | 14 |
| cap-emo-04 | emotion_labels | 1412 | 200 | 54 | 19 |
| cap-mhs-01 | survey_answers | 3523 | 817 | 173 | 125 |
| cap-mhs-02 | survey_answers | 3521 | 818 | 187 | 110 |
| cap-mhs-03 | survey_answers | 3536 | 822 | 200 | 133 |
| cap-mhs-04 | survey_answers | 3536 | 824 | 198 | 141 |

No reported input count is above its estimate (0 above). The largest ratio of reported to estimated input tokens is 0.25.

## Token estimate

The estimate is `estimate_tokens`: UTF-8 bytes of the system, user and schema text divided by 2.0, times the safety factor 1.25, plus 64 framing tokens. Every reported count above stays below its estimate, so the factor stays as recorded.
