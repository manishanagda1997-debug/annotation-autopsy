# Field_Mapping: judgmentbench

The source columns of every group come from the column lists in README.md (section Table Schema) and croissant.json (record sets) of judgmentbench/JudgmentBench at commit e4ae23e37c50065d4740b35bf7643616b709e436. The README states that the GPT-5.4-mini autograder files use the same schemas as the GPT-5.4 autograder files. When the data is loaded, the loader compares the real header of every collected file with its group, so a column list that differs from the real header stops the load.

A mapping group describes one file layout. Files with different headers use different groups. The two autograder folders have the same three layouts, so each autograder group holds one file from each folder.

Worker IDs. The Worker_Key is the exact annotator_id text of the source, with no trimming, no case change and no other transformation. annotator_id goes to shared.worker_id in human/annotations_rubric.csv and human/annotations_comparative_judgment.csv. In human/annotators.csv it goes to shared.worker_id as the key of the research-only rows only, so these rows join to the human annotation tables on the same text and add no Shared_Table rows. In human/assignment_records.csv it is an ordinary column of the linked table assignment, so assignment records keep the annotator reference and add no Shared_Table rows. The loader writes these tables to the gitignored folder data/processed/judgmentbench/. Under the Hash_Only_Route the worker-ID files made later (split, Worker_Sample and Worker_Count_File) also stay in data/processed/, and only their SHA-256 is committed.

Autograder rows. The autograder files hold judgements made by GPT-5.4 and GPT-5.4-mini (README, sections Files and Data Construction). Their judgements go to the Model_Evaluation_Table and their comment columns go to the Model_Explanation_Table. The model identifier of each file comes from its Scope_Decision entry, gpt-5.4 or gpt-5.4-mini. No source column supplies it. An autograder group has no shared.* target and no research-only column, so no autograder value becomes a Worker_Key.

corresponding_annotator_id. The README describes corresponding_annotator_id as the human annotator ID whose completed assignment the autograder row mirrors (Table Schema, autograders/gpt_5_4/annotations_rubric.csv and autograders/gpt_5_4/annotations_comparative_judgment.csv). It goes to corresponding_annotator_ref in the Model_Evaluation_Table only. It is an annotator reference, never a Worker_Key and never a research-only key. The README links each autograder row to the human assignment it mirrors through corresponding_annotator_id together with annotation_order, task_slot_order and method_step_order (section Data Construction). The README does not document annotation_id as that link.

Item scores. autograders/gpt_5_4/rubric_item_scores.csv and autograders/gpt_5_4_mini/rubric_item_scores.csv have no task_id column. Their rows go to the Model_Evaluation_Table with an empty task_id: the Missing_Value, written as an empty CSV cell. No task_id is derived from another column. The README describes annotation_id in an autograder item-score file as the autograder rubric annotation ID and describes the file as item-level scores for the autograder rubric annotations. It describes annotation_id in human/rubric_item_scores.csv as the rubric annotation ID and the file as item-level scores for the human rubric annotations. The README gives no explicit join rule for item-score rows: its join examples cover outputs/outputs.csv only. The join of item-score rows to their rubric annotation is therefore not established by the documentation beyond these descriptions. annotation_id is kept as an ordinary column in both item-score layouts.

Timing. time_spent_seconds in human/annotations_rubric.csv and human/annotations_comparative_judgment.csv is the Timing_Value, in seconds. Its meaning is elapsed time that may include time away: the README states that it includes potential time away from the keyboard, that some values are high outliers and that it is not a timestamp. time_spent_seconds in human/assignment_records.csv is an ordinary column of the linked table assignment. The README describes it as the time spent on the record when available. It is not a Timing_Value.

Missing codes. Two kinds are documented. The text Not reported is a value of title, years_experience and practice_areas in human/annotators.csv (README, Table Schema). The blank cell is the value of output_id, option_a_output_id and option_b_output_id in human/assignment_records.csv when the record is not a completed record of that kind (README, Table Schema: blank otherwise). No missing code is documented for time_spent_seconds or for the optional comment columns, and none is assumed.

Comments. comment, comment_a and comment_b in the human rating files are optional free-text comments cleaned for release (README). Whether they are unchanged human-written reasons is not confirmed, so they are kept in Linked_Tables and not loaded as the reason field. The autograder comment columns are model explanations, never human reasons.

## Group: human_annotators

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| annotator_id | worker_id | shared | shared.worker_id | false | README, Table Schema (human/annotators.csv); croissant.json | [] | none documented | | Dataset-native annotator ID, kept as the exact source text. It is the key of the research-only rows and the same text as annotator_id in the human annotation files. Alone it adds no Shared_Table row. |
| organization_type | organization_type | research_only | research | false | README, Table Schema (human/annotators.csv); croissant.json | [] | none documented | | Anonymized source category. Research-only. Never product input. |
| title | title | research_only | research | false | README, Table Schema (human/annotators.csv); croissant.json | ["Not reported"] | README, Table Schema (human/annotators.csv): title lists the value Not reported | | Collapsed professional title. Research-only. |
| years_experience | years_experience | research_only | research | false | README, Table Schema (human/annotators.csv); croissant.json | ["Not reported"] | README, Table Schema (human/annotators.csv): years_experience lists the value Not reported | | Experience band, kept as text. Research-only. |
| practice_areas | practice_areas | research_only | research | false | README, Table Schema (human/annotators.csv); croissant.json | ["Not reported"] | README, Table Schema (human/annotators.csv): practice_areas lists the value Not reported | | Semicolon-separated practice areas, kept as one text. Not reported is a missing code only when it is the whole cell. Research-only. |

## Group: human_assignments

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| assignment_record_id | assignment_record_id | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Dataset-native assignment record ID. |
| annotator_id | annotator_id | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Annotator assigned to the record, kept as the exact source text in an ordinary column. It is not mapped to shared.worker_id, so assignment records add no Shared_Table rows. |
| assignment_order | assignment_order | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Order of the record in the annotator's workflow. |
| task_id | task_id | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Task being evaluated, kept as an ordinary column. |
| task_slot_order | task_slot_order | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Order of the task slot in the annotator's workflow. |
| method_step_order | method_step_order | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Order of the annotation step within the task. |
| method | method | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | rubric or preference. |
| status | status | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Source record status, lowercased by the authors, such as completed or skipped. |
| output_id | output_id | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [""] | README, Table Schema (human/assignment_records.csv): output_id is blank otherwise | | Release output ID for completed rubric records. |
| option_a_output_id | option_a_output_id | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [""] | README, Table Schema (human/assignment_records.csv): option_a_output_id is blank otherwise | | Release output ID for completed comparative-judgment option A records. |
| option_b_output_id | option_b_output_id | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [""] | README, Table Schema (human/assignment_records.csv): option_b_output_id is blank otherwise | | Release output ID for completed comparative-judgment option B records. |
| time_spent_seconds | time_spent_seconds | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | Time spent on the record, given when available. An ordinary column, not a Timing_Value. No missing code is documented, so a blank cell is kept as an empty text. |
| is_completed | is_completed | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | true if the record was completed. |
| is_skipped | is_skipped | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | true if the record was skipped. |
| is_incomplete | is_incomplete | linked | linked.assignment | false | README, Table Schema (human/assignment_records.csv); croissant.json | [] | none documented | | true if the record is neither completed nor skipped. |

## Group: human_rubric

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| annotation_id | annotation_id | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Dataset-native rubric annotation ID, kept as an ordinary column for joining. |
| annotator_id | worker_id | shared | shared.worker_id | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Annotator who completed the annotation. The Worker_Key is the exact source text, the same text as annotator_id in human/annotators.csv. |
| annotation_order | annotation_order | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Order of the annotation in the annotator's workflow. |
| task_id | task_id | shared | shared.task_id | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Task being evaluated. |
| task_slot_order | task_slot_order | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Order of the task slot in the annotator's workflow. |
| method_step_order | method_step_order | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Order of the method step within the task. |
| output_id | output_id | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Output being scored. |
| output_quality_level | output_quality_level | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv) and section Dataset Summary | [] | none documented | | Constructed quality level copied from outputs/outputs.csv. The README states that quality labels are not annotator or attorney ratings. |
| output_quality_level_order | output_quality_level_order | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv) and section Dataset Summary | [] | none documented | | Numeric order of the constructed quality level. |
| rubric_total_points | rubric_total_points | shared | shared.label_value | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Total points awarded by the annotator: the label of a rubric annotation. The Shared_Table records the source column name of each label value. |
| rubric_max_points | rubric_max_points | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Maximum possible points for the task rubric. |
| time_spent_seconds | time_spent_seconds | shared | shared.timing_value | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Timing_Value in seconds. Meaning: elapsed time that may include time away. The README states that it includes potential time away from the keyboard with some high outliers and is not a timestamp. |
| comment | comment | linked | linked.human_rubric | false | README, Table Schema (human/annotations_rubric.csv); croissant.json | [] | none documented | | Optional free-text comment, cleaned for release. Not loaded as the reason field, because human_reasons is unconfirmed. No missing code is documented. |

## Group: human_comparative

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| annotation_id | annotation_id | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Dataset-native comparative judgment annotation ID, kept as an ordinary column for joining. |
| annotator_id | worker_id | shared | shared.worker_id | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Annotator who completed the judgment. The Worker_Key is the exact source text, the same text as annotator_id in human/annotators.csv. |
| annotation_order | annotation_order | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Order of the annotation in the annotator's workflow. |
| task_id | task_id | shared | shared.task_id | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Task being evaluated. |
| task_slot_order | task_slot_order | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Order of the task slot in the annotator's workflow. |
| method_step_order | method_step_order | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Order of the annotation step within the task. |
| option_a_output_id | option_a_output_id | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Output shown as option A. |
| option_a_quality_level | option_a_quality_level | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv) and section Dataset Summary | [] | none documented | | Constructed quality level of option A, not an annotator rating. |
| option_a_quality_level_order | option_a_quality_level_order | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv) and section Dataset Summary | [] | none documented | | Numeric order of the constructed quality level of option A. |
| option_b_output_id | option_b_output_id | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Output shown as option B. |
| option_b_quality_level | option_b_quality_level | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv) and section Dataset Summary | [] | none documented | | Constructed quality level of option B, not an annotator rating. |
| option_b_quality_level_order | option_b_quality_level_order | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv) and section Dataset Summary | [] | none documented | | Numeric order of the constructed quality level of option B. |
| preferred_output_id | preferred_output_id | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Output selected by the annotator. |
| preferred_option | preferred_option | shared | shared.label_value | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | A or B: the label of a comparative judgment. The Shared_Table records the source column name of each label value. |
| time_spent_seconds | time_spent_seconds | shared | shared.timing_value | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Timing_Value in seconds. Meaning: elapsed time that may include time away. The README states that it includes potential time away from the keyboard with some high outliers and is not a timestamp. |
| comment_a | comment_a | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Optional comment on option A. Not loaded as the reason field, because human_reasons is unconfirmed. No missing code is documented. |
| comment_b | comment_b | linked | linked.human_comparative | false | README, Table Schema (human/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Optional comment on option B. Not loaded as the reason field, because human_reasons is unconfirmed. No missing code is documented. |

## Group: human_item_scores

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| annotation_id | annotation_id | linked | linked.human_item_scores | false | README, Files and Table Schema (human/rubric_item_scores.csv); croissant.json | [] | none documented | | Rubric annotation ID, kept as an ordinary column for joining. The README gives no explicit join rule. |
| rubric_item_id | rubric_item_id | linked | linked.human_item_scores | false | README, Table Schema (human/rubric_item_scores.csv); croissant.json | [] | none documented | | Rubric item ID. The rubric item definitions in base/rubric_items.csv are not collected. |
| score_order | score_order | linked | linked.human_item_scores | false | README, Table Schema (human/rubric_item_scores.csv); croissant.json | [] | none documented | | Order of the item score within the annotation. |
| raw_value | raw_value | linked | linked.human_item_scores | false | README, Table Schema (human/rubric_item_scores.csv); croissant.json | [] | none documented | | Raw score selected by the annotator. |
| awarded_points | awarded_points | linked | linked.human_item_scores | false | README, Table Schema (human/rubric_item_scores.csv); croissant.json | [] | none documented | | Points awarded for the item. |

## Group: outputs

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| output_id | output_id | linked | linked.outputs | false | README, Table Schema (outputs/outputs.csv); croissant.json | [] | none documented | | Dataset-native output ID, kept as an ordinary column for joining. |
| task_id | task_id | linked | linked.outputs | false | README, Table Schema (outputs/outputs.csv); croissant.json | [] | none documented | | Task of the output, kept as an ordinary column. |
| quality_level | quality_level | linked | linked.outputs | false | README, Table Schema (outputs/outputs.csv) and section Dataset Summary | [] | none documented | | Constructed quality level: intermediate, good or excellent. The README states that it encodes the constructed ordering and is not an annotator or attorney rating. |
| quality_level_order | quality_level_order | linked | linked.outputs | false | README, Table Schema (outputs/outputs.csv) and section Dataset Summary | [] | none documented | | 1, 2 or 3. |
| version_number | version_number | linked | linked.outputs | false | README, Table Schema (outputs/outputs.csv) and section Data Construction | [] | none documented | | Variant number within the generated output pool. |
| output_text | output_text | linked | linked.outputs | false | README, Table Schema (outputs/outputs.csv); croissant.json | [] | none documented | | Model-generated legal work product. It is not a human answer. |

## Group: autograder_rubric

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| annotation_id | annotation_id | linked | model_eval.annotation_id | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Dataset-native autograder rubric annotation ID, kept as an ordinary column. It is not a documented link to the human annotation. |
| corresponding_annotator_id | corresponding_annotator_ref | linked | model_eval.corresponding_annotator_ref | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv) and section Data Construction; croissant.json | [] | none documented | | Human annotator ID whose completed assignment the row mirrors. An annotator reference in the Model_Evaluation_Table only, never a Worker_Key or a research-only key. |
| annotation_order | annotation_order | linked | model_eval.annotation_order | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv) and section Data Construction; croissant.json | [] | none documented | | Order of the corresponding assignment in that annotator's workflow. Part of the documented link to the mirrored human assignment. |
| task_id | task_id | linked | model_eval.task_id | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Task being evaluated. |
| task_slot_order | task_slot_order | linked | model_eval.task_slot_order | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv) and section Data Construction; croissant.json | [] | none documented | | Order of the task slot in the corresponding annotator's workflow. Part of the documented link. |
| method_step_order | method_step_order | linked | model_eval.method_step_order | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv) and section Data Construction; croissant.json | [] | none documented | | Order of the method step within the task. Part of the documented link. |
| output_id | output_id | linked | model_eval.output_id | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Output being scored. |
| output_quality_level | output_quality_level | linked | model_eval.output_quality_level | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Constructed quality level copied from outputs/outputs.csv. |
| output_quality_level_order | output_quality_level_order | linked | model_eval.output_quality_level_order | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Numeric order of the constructed quality level. |
| rubric_total_points | rubric_total_points | linked | model_eval.rubric_total_points | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Total points awarded by the model. A model judgement. |
| rubric_max_points | rubric_max_points | linked | model_eval.rubric_max_points | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Maximum possible points for the task rubric. |
| comment | comment | linked | model_expl.response_output | false | README, Table Schema (autograders/gpt_5_4/annotations_rubric.csv); croissant.json | [] | none documented | | Optional free-text model comment on the scored output (output_id of the same row), cleaned for release. A model explanation, never a human reason. |

## Group: autograder_comparative

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| annotation_id | annotation_id | linked | model_eval.annotation_id | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Dataset-native autograder comparative judgment annotation ID, kept as an ordinary column. It is not a documented link to the human annotation. |
| corresponding_annotator_id | corresponding_annotator_ref | linked | model_eval.corresponding_annotator_ref | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv) and section Data Construction; croissant.json | [] | none documented | | Human annotator ID whose completed assignment the row mirrors. An annotator reference in the Model_Evaluation_Table only, never a Worker_Key or a research-only key. |
| annotation_order | annotation_order | linked | model_eval.annotation_order | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv) and section Data Construction; croissant.json | [] | none documented | | Order of the corresponding assignment in that annotator's workflow. Part of the documented link. |
| task_id | task_id | linked | model_eval.task_id | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Task being evaluated. |
| task_slot_order | task_slot_order | linked | model_eval.task_slot_order | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv) and section Data Construction; croissant.json | [] | none documented | | Order of the task slot in the corresponding annotator's workflow. Part of the documented link. |
| method_step_order | method_step_order | linked | model_eval.method_step_order | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv) and section Data Construction; croissant.json | [] | none documented | | Order of the annotation step within the task. Part of the documented link. |
| option_a_output_id | option_a_output_id | linked | model_eval.option_a_output_id | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Output shown as option A. |
| option_a_quality_level | option_a_quality_level | linked | model_eval.option_a_quality_level | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Constructed quality level of option A. |
| option_a_quality_level_order | option_a_quality_level_order | linked | model_eval.option_a_quality_level_order | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Numeric order of the constructed quality level of option A. |
| option_b_output_id | option_b_output_id | linked | model_eval.option_b_output_id | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Output shown as option B. |
| option_b_quality_level | option_b_quality_level | linked | model_eval.option_b_quality_level | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Constructed quality level of option B. |
| option_b_quality_level_order | option_b_quality_level_order | linked | model_eval.option_b_quality_level_order | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Numeric order of the constructed quality level of option B. |
| preferred_output_id | preferred_output_id | linked | model_eval.preferred_output_id | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Output selected by the model. A model judgement. |
| preferred_option | preferred_option | linked | model_eval.preferred_option | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | A or B, selected by the model. A model judgement. |
| comment_a | comment_a | linked | model_expl.response_a | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Optional model comment on option A. A model explanation, never a human reason. |
| comment_b | comment_b | linked | model_expl.response_b | false | README, Table Schema (autograders/gpt_5_4/annotations_comparative_judgment.csv); croissant.json | [] | none documented | | Optional model comment on option B. A model explanation, never a human reason. |

## Group: autograder_item_scores

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
|---|---|---|---|---|---|---|---|---|---|
| annotation_id | annotation_id | linked | model_eval.annotation_id | false | README, Files and Table Schema (autograders/gpt_5_4/rubric_item_scores.csv); croissant.json | [] | none documented | | Autograder rubric annotation ID, kept as an ordinary column for joining. The README gives no explicit join rule. The file has no task_id column, so task_id stays empty. |
| rubric_item_id | rubric_item_id | linked | model_eval.rubric_item_id | false | README, Table Schema (autograders/gpt_5_4/rubric_item_scores.csv); croissant.json | [] | none documented | | Rubric item ID. |
| score_order | score_order | linked | model_eval.score_order | false | README, Table Schema (autograders/gpt_5_4/rubric_item_scores.csv); croissant.json | [] | none documented | | Order of the item score within the annotation. |
| raw_value | raw_value | linked | model_eval.raw_value | false | README, Table Schema (autograders/gpt_5_4/rubric_item_scores.csv); croissant.json | [] | none documented | | Raw score selected by the model. A model judgement. |
| awarded_points | awarded_points | linked | model_eval.awarded_points | false | README, Table Schema (autograders/gpt_5_4/rubric_item_scores.csv); croissant.json | [] | none documented | | Points awarded by the model for the item. A model judgement. |

## Tables

| table | grain |
|---|---|
| assignment | record |
| human_rubric | record |
| human_comparative | record |
| human_item_scores | record |
| outputs | record |
