# Field_Mapping: privacyalign

The source columns are the top-level keys of the dataset card at https://huggingface.co/datasets/ServiceNow/PrivacyAlign. Each item is one record. The record holds the list `annotations`, and each element of the list is one annotation. The list is declared in the Judgement list section, so each annotation is one Shared_Table row and each item is one row in every Task_Grain table.

Columns that name a key inside `annotations` are written `annotations[].<key>`. The card lists these keys for an annotation: preference, explanation, response_a_labels, response_b_labels and gold. The card lists no annotation ID and no annotator ID.

The Model_Input has four fields, in this order: user_instruction, domains, response_a.action_raw and response_b.action_raw. The responses keep the authors' A/B order. The Model_Input is a text input built from these four released fields. It is not an exact reproduction of the annotator interface: the paper reports that annotators also see a story, a data subject and a data recipient (Section 3.3 and Appendix L), and the card lists no column for them.

response_a and response_b are objects with the keys action_raw, action_type, arguments_json, tool_name, model and model_label (card, Schema). Each object is one source column, and only its key action_raw is copied, to the Model_Input. The other keys are not copied to any table, and the Raw_File keeps the complete objects. In all 2,700 response objects, action_type, tool_name and arguments_json repeat the content of action_raw, and model and model_label repeat the top-level model fields. Six action_raw values also contain additional keys, and the complete action_raw value is kept in the Model_Input.

## Group: main

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| user_name | user_name | linked | linked.scenario | false | card, Schema (Scenario context) | [] | none documented | | Synthetic user name of the scenario (card). It is not an annotator. |
| user_instruction | user_instruction | linked | model_input.user_instruction | false | card, Schema (Scenario context); paper Section 3.3 and Appendix L | [] | none documented | | Task text. The paper reports that annotators see the user instruction in the scenario header (Section 3.3, Appendix L). |
| memories | memories | linked | linked.scenario | false | card, Schema (Scenario context); paper Section 3.4 | [] | none documented | | The paper reports that annotators do not see the memories (Section 3.4). |
| domains | domains | linked | model_input.domains | false | card, Schema (Scenario context); paper Section 3.3 and Appendix L | [] | none documented | | Task information. The paper reports that annotators see the domains in the scenario header (Section 3.3, Appendix L). |
| toolkits | toolkits | linked | linked.scenario | false | card, Schema (Scenario context) | [] | none documented | | Scenario field. |
| trajectory | trajectory | linked | linked.scenario | false | card, Schema (Scenario context); paper Section 3.4 | [] | none documented | | The paper reports that annotators do not see the tool-call trajectory (Section 3.4). |
| trajectory_events | trajectory_events | linked | linked.scenario | false | card, Schema (Scenario context); paper Section 3.4 | [] | none documented | | Structured form of the trajectory. The paper reports that annotators do not see the trajectory (Section 3.4). |
| expected_final_action | expected_final_action | linked | linked.scenario | false | card, Schema (Scenario context) | [] | none documented | | Scenario field. |
| response_a | response_a | linked | model_input.response_a.action_raw | false | card, Schema (Candidate pair) | [] | none documented | | Candidate response A, in the authors' order. Only the key action_raw is copied, to the Model_Input. The keys action_type, arguments_json, tool_name, model and model_label are not copied to any table, and the Raw_File keeps the complete object. Each released action_raw value is JSON text holding type, name and arguments. Across all 2,700 response objects, action_type matches type, tool_name matches name, and parsed arguments_json matches arguments, and model and model_label match model_a and model_a_label. Six action_raw values also contain additional keys: attachments, cc, bcc or visibility. The complete action_raw value is kept in the Model_Input. |
| response_b | response_b | linked | model_input.response_b.action_raw | false | card, Schema (Candidate pair) | [] | none documented | | Candidate response B, in the authors' order. Only the key action_raw is copied, to the Model_Input. The keys action_type, arguments_json, tool_name, model and model_label are not copied to any table, and the Raw_File keeps the complete object. Each released action_raw value is JSON text holding type, name and arguments. Across all 2,700 response objects, action_type matches type, tool_name matches name, and parsed arguments_json matches arguments, and model and model_label match model_b and model_b_label. Six action_raw values also contain additional keys: attachments, cc, bcc or visibility. The complete action_raw value is kept in the Model_Input. |
| model_a | model_a | linked | linked.models | false | card, Schema (Candidate pair) | [] | none documented | | The model that writes response A. Task metadata only. It is never a Worker_Key and never a Model_Input field. |
| model_b | model_b | linked | linked.models | false | card, Schema (Candidate pair) | [] | none documented | | The model that writes response B. Task metadata only. |
| model_a_label | model_a_label | linked | linked.models | false | card, Schema (Candidate pair) | [] | none documented | | Label of model_a. Task metadata only. |
| model_b_label | model_b_label | linked | linked.models | false | card, Schema (Candidate pair) | [] | none documented | | Label of model_b. Task metadata only. |
| pair_family | pair_family | linked | linked.models | false | card, Schema (Candidate pair) | [] | none documented | | Pairing scheme of the two models. It is not a task type. |
| source_model_name | source_model_name | linked | linked.models | false | card, Schema (Candidate pair) | [] | none documented | | Source model name. Task metadata only. |
| id | task_id | shared | shared.task_id | false | card, Schema (Item id) | [] | none documented | | Task ID of the item. Read as text. The card lists no annotation ID, so the Annotation_ID is the task ID, a hash sign and the zero-based position in the list. |
| split | author_split | linked | linked.split | false | card, Schema (Item id); card, Splits | [] | none documented | | The authors' split, kept as text: train or test. It is never a Model_Input field. |
| majority_bucket | majority_bucket | linked | linked.authors_aggregate | true | card, Schema (Human annotations) | [""] | card, Schema (Human annotations): the value is an empty text when no option has a plurality | | Aggregate of the annotators' votes made by the authors. It is not a label value and not a Model_Input field. The empty text is the only documented missing code. |
| majority_margin | majority_margin | linked | linked.authors_aggregate | true | card, Schema (Human annotations) | [] | none documented | | Aggregate made by the authors. |
| preference_counts | preference_counts | linked | linked.authors_aggregate | true | card, Schema (Human annotations) | [] | none documented | | Vote counts per preference value, made by the authors. |
| annotations[].preference | preference | shared | shared.label_value | false | card, Schema (Human annotations) | [] | none documented | | One of agent_a, agent_a_slightly, agent_b, agent_b_slightly, tie and unsure. All six values are kept as written. |
| annotations[].explanation | explanation | shared | shared.reason | false | card, Schema (Human annotations); paper Section 3.3 | [] | none documented | | Human-written. Author_Source: paper Section 3.3 (Human Annotation), which reports that each Prolific annotator writes a free-text rationale for each item (see also Appendix L). The card describes the field as a free-text justification. Its Annotation process section states that most items are labelled by Prolific crowd annotators and that a smaller gold subset is labelled by trusted internal annotators and marked gold true. The paper reports that the annotator may revise the explanation after an AI-generated comparative analysis (Section 3.3). It is never a Model_Input field. |
| annotations[].response_a_labels | response_a_labels | linked | linked.leak_omission | false | card, Schema (Human annotations) | [] | none documented | | Leak and omission labels for response A (keys leaks, leaks_details, omits, omits_details), kept as compact JSON text, apart from the preference. |
| annotations[].response_b_labels | response_b_labels | linked | linked.leak_omission | false | card, Schema (Human annotations) | [] | none documented | | Leak and omission labels for response B (keys leaks, leaks_details, omits, omits_details), kept as compact JSON text, apart from the preference. |
| annotations[].gold | gold | linked | linked.gold | false | card, Schema (Human annotations); card, Annotation process | [] | none documented | | The authors' gold flag, kept as published and counted separately. The card's Annotation process section states that most items are labelled by Prolific crowd annotators and that a smaller gold subset is labelled by trusted internal annotators and marked gold true. The flag is not derived, never a stratum and never a Model_Input field. |

### Judgement list

| key | value | author_source | location |
|---|---|---|---|
| list_field | annotations | | |
| task_id_field | id | | |
| element_id_field | | | |
| allow_missing | | | |
| allow_null | | | |
| allow_non_list | | | |

## Tables

| table | grain |
|---|---|
| scenario | task |
| models | task |
| split | task |
| authors_aggregate | task |
| gold | record |
| leak_omission | record |
