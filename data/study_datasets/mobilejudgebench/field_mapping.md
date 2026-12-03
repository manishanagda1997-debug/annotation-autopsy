# Field_Mapping: mobilejudgebench

Sources: README.md and FORMAT.md of the Hugging Face dataset WesleyWzq/MobileJudgeBench at commit 2170e51c79ba52d8c8d1e0e224c8f7f42b004324, and the paper arXiv:2608.11434 (Section 3.2 and Appendix A).

The collected file annotations.csv forms the group metadata. FORMAT.md (section annotations.csv) documents its ten columns: trajectory_id, benchmark, agent, task_id, task_category, app, goal, success, n_steps and n_screenshots. The ten rows of the group table are these ten names. The other files of the group metadata (manifest.json, SHA256SUMS, CHECKSUMS_files.sha256 and the Metadata_Archive) are not tables and have no mapping.

Rows. Each row of annotations.csv is one trajectory: one run of one agent on one task, with its final human label. Each row gives one Shared_Table row. trajectory_id is the task ID, because the trajectory is the unit that the annotators label. The source task_id names the benchmark task, which up to four trajectories share, and is kept in a Linked_Table.

Worker IDs. The dataset is a Group_Level_Dataset. No column identifies an annotator, and the label is the final label that the annotators agree after discussion. No row gives a Worker_Key.

Label. success is the final human label: 1 means the task is completed successfully and 0 means it is not completed (FORMAT.md). It is kept as written.

Agent and model. agent names the agent model that produced the trajectory (FORMAT.md, section Identifiers). It is task metadata, never a Worker_Key and never a Model_Input field.

Trajectory members. Only trajectory.json and ui_elements.json of each sampled Eligible_Trajectory are read, directly from the Screenshot_Archive (R23.12, R23.25). Every field that holds an image path is dropped (R23.13). No image bytes, image path or embedded image data enter any table or any Model_Input. The two paragraphs below list every field of the two members, from FORMAT.md, and how each is handled.

trajectory.json fields. trajectory_id is the key that links the member to its sampled trajectory and to its row of annotations.csv. benchmark, agent, task_id, task_category and app repeat annotations.csv and are dropped. goal is the task instruction given to the agent and is the Model_Input field goal. human_success is the human label, the same as success, and is dropped so that the label cannot reach a Model_Input. n_steps and n_screenshots repeat annotations.csv and are dropped. screenshots is a list of image paths and is dropped (R23.13). In each element of steps, step is the original step index; action is the action the agent requested, with null-valued action properties removed; and reasoning is the agent's stated reasoning, not a human reason. Actions and reasoning keep their original step indices and alignment. A missing required step, action or reasoning value makes the trajectory a shortfall; no later action or reasoning moves to another index. Pixel coordinates x and y in an action are numbers on the 1080x2400 grid, not image data. An action without x and y is a request the runner could not execute.

ui_elements.json fields. trajectory_id is the key that links the member to its sampled trajectory. elements holds one entry per screenshot, each a list of accessibility-tree elements (text, content description, hint text, class name, resource name, package name, a pixel bounding box and state flags), or null when no element list is available. A present elements field with JSON null stays null; a missing elements field makes the trajectory a shortfall. A null entry inside the elements list also stays null. It is the Model_Input field elements. The entries hold no image data and no image path.

Model_Input. The Text_Accessibility_Condition has four fields, in this order: goal, actions, reasoning and elements. goal is the goal of trajectory.json. actions and reasoning are the action and the reasoning of every step, in step order, without the screenshot of the step. elements is the elements list of ui_elements.json. The Model_Input is a text input built from these released fields. It is not what the annotators saw: they watched the screenshots, and the paper does not list the accessibility tree among what they saw (Dataset_Record uncertainty annotator-visible-context).

Missing codes. FORMAT.md documents three kinds of missing value. Null fields are removed from action objects, so an action has only the fields that apply. An action that the runner could not execute has no resolved x and y. An entry of the elements list is null when no element list is available, and ui_elements.json is absent for UI-TARS trajectories. No missing code is documented for any column of annotations.csv, and none is assumed. An absent ui_elements.json makes the trajectory ineligible (R23.5) and is recorded as an exclusion, never as a Missing_Value.

Timing. No column or field is a duration or a timestamp of the annotation, so no Timing_Value is loaded. The step index is an order, not a time.

## Group: metadata

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| trajectory_id | trajectory_id | shared | shared.task_id | false | FORMAT.md, sections Identifiers and annotations.csv | [] | none documented |  | `<benchmark>/<agent>/<task_id>`, also the directory path of the trajectory in its archive. The unit the annotators label. |
| benchmark | benchmark | linked | linked.trajectory | false | FORMAT.md, sections Identifiers and annotations.csv | [] | none documented |  | One of spa_bench, android_world, a3, android_arena, bmoca and android_lab. |
| agent | agent | linked | linked.trajectory | false | FORMAT.md, sections Identifiers and annotations.csv | [] | none documented |  | The agent model that produced the trajectory. Task metadata only, never a Worker_Key and never a Model_Input field. |
| task_id | source_task_id | linked | linked.trajectory | false | FORMAT.md, sections Identifiers and annotations.csv | [] | none documented |  | The source benchmark's task name. Up to four trajectories share it. |
| task_category | task_category | linked | linked.trajectory | false | FORMAT.md, section annotations.csv | [] | none documented |  | single_app or cross_app. It describes the app scope of the task and is not a task type. |
| app | app | linked | linked.trajectory | false | FORMAT.md, section annotations.csv | [] | none documented |  | Lower-case app identifier; cross-app tasks list their apps separated by a semicolon. Kept as written. |
| goal | goal | linked | linked.trajectory | false | FORMAT.md, sections annotations.csv and tasks.csv | [] | none documented |  | The task instruction given to the agent. The Model_Input takes the goal of trajectory.json, not this column. |
| success | success | shared | shared.label_value | false | FORMAT.md, section annotations.csv; paper Section 3.2 | [] | none documented |  | Human label: 1 for completed successfully, 0 for not completed. The final label agreed by the annotators after discussion, not one annotator's judgement. Never a Model_Input field. |
| n_steps | n_steps | linked | linked.trajectory | false | FORMAT.md, section annotations.csv | [] | none documented |  | Number of agent steps. |
| n_screenshots | n_screenshots | linked | linked.trajectory | false | FORMAT.md, sections annotations.csv and Screenshots | [] | none documented |  | Number of screenshots, n_steps or n_steps + 1. A count only; it holds no image data or path. |

## Tables

| table | grain |
| --- | --- |
| trajectory | task |

## Model Input

| field | source_member | json_path | alignment_path | expected_type | required | missing_handling |
| --- | --- | --- | --- | --- | --- | --- |
| goal | trajectory.json | $.goal |  | non_empty_string | true | missing_key_is_shortfall |
| actions | trajectory.json | $.steps[*].action | $.steps[*].step | ordered_action_objects | true | missing_step_or_action_is_shortfall_preserve_source_indices_drop_null_action_properties |
| reasoning | trajectory.json | $.steps[*].reasoning | $.steps[*].step | ordered_non_empty_strings | true | missing_step_or_reasoning_is_shortfall_preserve_source_indices |
| elements | ui_elements.json | $.elements |  | ordered_screen_lists_or_null | true | missing_key_is_shortfall_present_json_null_and_per_screen_null_are_preserved |
