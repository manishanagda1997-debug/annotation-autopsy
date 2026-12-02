# Field_Mapping: summarize_from_feedback

Status. The licence entries are confirmed, and the 19 in-scope source files are pinned in the Pin_File summarize-v1 and downloaded. Tasks 15.6 to 15.12 are open. Every statement below about loaded rows and tables describes what the loader does with this mapping.

Sources: dataset/README.md on the blob host (https://openaipublic.blob.core.windows.net/summarize-from-feedback/dataset/README.md, section Comparisons), README.md of openai/summarize-from-feedback read at branch master (section Human feedback data, Comparisons), the container listing of dataset/comparisons/, and the paper arXiv:2009.01325v3 (Sections 3.1 to 3.3, Appendices C.1, C.4 and C.5). Read in task 15.1. No data file is downloaded or read.

The 19 in-scope source files are comparisons/batch3.json to comparisons/batch20.json and comparisons/batch22.json in the folder dataset/ of the container summarize-from-feedback. Canonical paths are relative to that folder, as the README writes them (for example comparisons/batch3.json). They form one group, comparisons. The README says each file is a jsonl file in which each line represents a single comparison, so the format is jsonl although the names end in .json (Dataset_Record uncertainty file-format).

Record layout. The README example of one comparison has seven top-level keys: info (an object with id, post, title and subreddit), summaries (a list of two objects with text, policy and note), choice, worker, batch, split and extra (an object with confidence). These seven keys are the seven rows of the table below. The loader reads each line as one record and refuses a record whose key set differs from this table (Dataset_Record uncertainty record-keys). A nested object or list is kept as compact JSON text, exactly as parsed, with number literals unchanged.

Shared_Table rows. Each line is one comparison by one worker, so each record gives one Shared_Table row: worker is the worker ID and choice is the label value. The original_record_id is the flat-file form of the loader: the Canonical_Path of the file, a hash sign and the 1-based record number, for example comparisons/batch3.json#1. It is valid only within one Revision. No column is mapped to shared.reason.

Task ID. No field identifies one compared item. A task is one item: a post and its two summaries in their shown order. The task ID is the Content_Task_ID: the post ID, #, and the SHA-256 of the post ID, the post text and the two summary texts in that order (Task ID rule below). The post text is part of it because a few post IDs carry more than one post text. Repeated judgements of the same item share one task ID, so one task can hold several Shared_Table rows, one per comparison. The same two summaries shown in the other order are another item, because choice names a position (Dataset_Record uncertainty task-id-basis).

Worker IDs. The README shows a worker field and does not describe it. The paper says each labeler created a separate profile on the authors' website (Appendix C.4). The Worker_Key is the exact worker text, with no trimming and no change. The classification is unknown, so the Hash_Only_Route applies.

Notes. Each element of summaries has a note, which the README describes as the naive interpretation written by the worker before seeing the post, possibly edited afterwards, and which may be null. The text is worker-written, but no source describes it as a reason for the choice, so it is not mapped to shared.reason. It stays inside the summaries field in the linked table summary_pair. A null note stays the text null inside that JSON text, because the flat loader never converts a value inside a nested field (Dataset_Record uncertainty note-may-be-null). Whether the notes are Human_Reasons is unconfirmed.

Model text. Each element of summaries also holds the summary text and a policy that names its source, for example ref or a model policy name. A policy is never a worker. No column is a Model_Input. The summaries field cannot be one, because it holds the worker notes and the policy names next to the summary texts, and the flat loader can select one key of an object but not one key of each element of a list.

Missing codes. No source read documents a missing code for any top-level field, and none is assumed.

Timing. No source documents a duration or a timestamp of a comparison, so no Timing_Value is loaded.

## Group: comparisons

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| info | info | linked | linked.post | false | dataset/README.md, section Comparisons (example record) | [] | none documented |  | Object with the post ID, the post text, the title and the subreddit of a Reddit TL;DR post (README example). Kept whole as JSON text. The post ID inside it starts the task ID, and the post ID and post text are part of it, together with the two summary texts (Task ID rule). The post text is TL;DR content (Dataset_Record uncertainty tldr-content-in-comparisons). |
| summaries | summaries | linked | linked.summary_pair | false | dataset/README.md, section Comparisons (example record and the note sentence) | [] | none documented |  | List of the two compared summaries, each with text, policy and note (README example). Kept whole as JSON text. The note is the worker's naive interpretation written before seeing the post, possibly edited afterwards, and may be null (README). It is not a reason for the choice and not a Model_Input. The policy names the source of a summary and is never a worker. |
| choice | choice | shared | shared.label_value | false | dataset/README.md, section Comparisons (example record); paper Section 3.1, Step 1 | [] | none documented |  | The worker's selection of the better summary (paper Section 3.1). The README does not say whether it is a zero-based position in summaries. Kept as the exact text and never recoded. |
| worker | worker | shared | shared.worker_id | false | dataset/README.md, section Comparisons (example record); paper Appendix C.4 | [] | none documented |  | The worker field of a comparison. Not described by the README. Kept as the exact text. Classification unknown, Hash_Only_Route. It is the Shared_Table worker ID and appears in no other output table. |
| batch | batch | linked | linked.comparison | false | dataset/README.md, section Comparisons (example record and the sentence on batch3 to batch10) | [] | none documented |  | Batch name of the comparison. The README says the training data for sup4 is in batch3 to batch10 and later batches are primarily evaluation. Context only. |
| split | author_split | linked | linked.comparison | false | dataset/README.md, section Comparisons (the split sentence) | [] | none documented |  | Author split: always train, valid1 or valid2 (README). valid1 posts were used to select models during training, and final evaluations used valid2 labels. Kept unchanged. |
| extra | extra | linked | linked.comparison | false | dataset/README.md, section Comparisons (example record); paper Appendix C.1, Step 2 | [] | none documented |  | Object holding confidence in the README example. The paper describes a 9-point confidence scale. Its coding is not documented. Kept whole as JSON text. |

### Task ID

| key | value | author_source | location |
|---|---|---|---|
| basis | content_hash | | |
| fields | info.id; info.post; summaries[0].text; summaries[1].text | | |

## Tables

| table | grain |
| --- | --- |
| post | record |
| summary_pair | record |
| comparison | record |
