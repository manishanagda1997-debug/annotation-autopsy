# Field_Mapping: crowdspeech

Sources: README.md of Toloka/CrowdSpeech at commit 7a43b79ef02bd91790b9d499136e3b9697e1123d (section Data), the paper arXiv:2107.01091v2 (Sections 4.1 to 4.3 and Appendices A and B), annotation/interface.json at the same commit, and the Hugging Face card toloka/CrowdSpeech (sections Data Fields and Annotations).

The five collected files data/crowdspeech-dev-clean-crowd.tsv, data/crowdspeech-dev-other-crowd.tsv, data/crowdspeech-test-clean-crowd.tsv, data/crowdspeech-test-other-crowd.tsv and data/crowdspeech-train-clean-crowd.tsv form one group, crowd. The README (section Data) says: The first one contains three columns INPUT:audio — an audio file given to crowd workers, OUTPUT:transcription — worker's transcription and ASSIGNMENT:worker_id — a unique worker identifier. The three rows of the table below are these three names.

Header not read. The header line of the files was not read for this draft, because no request limited to the first bytes was available without a shell or a full download. The README does not say in so many words that the crowd files have a header row, while it says that the ground-truth files have none. The exact header text, its order, the encoding, a byte-order mark, the line endings and the quoting are therefore open for the capture and load tasks (Dataset_Record uncertainty header-not-read). The loader compares the real header with this table before any data row is read, so a file without a header row, a different name or a byte-order mark stops the load. Order is not compared.

Rows. The README describes each row as one worker's transcription of one recording. Each source record therefore gives one Shared_Table row: ASSIGNMENT:worker_id is the worker ID, INPUT:audio is the task ID and OUTPUT:transcription is the human response. The original_record_id is the flat-file form of the loader: the Canonical_Path of the file, a hash sign and the 1-based data-record number, the header not counted. It is valid only within one Revision. The part before the hash sign keeps the file of the row, which is also the LibriSpeech subset of the recording (dev-clean, dev-other, test-clean, test-other or train-clean). The crowd group needs no linked table.

Worker IDs. The paper (Section 4.3, Privacy Remark) says: The Toloka crowdsourcing platform associates workers with unique identifiers and returns these identifiers to the requester. To further protect the data, we additionally encode each identifier with an integer that is eventually reported in our released datasets. The Worker_Key is the exact ASSIGNMENT:worker_id text, with no trimming and no change. A stable integer links all transcriptions of one worker in the release, so the IDs are pseudonymous and not anonymous. Hash_Only_Route.

Audio. INPUT:audio is a reference to the recording that the worker heard. It is kept as task ID text only. It is never fetched, opened, decoded or sent, and it is not a Model_Input. The format of its value is not documented for the TSV files.

Missing codes. No source read documents a missing code for any column, and none is assumed. An empty transcription cell stays an empty text and never becomes a Missing_Value. interface.json shows that a worker who answered No to the question whether the audio plays properly got no text field, and the README does not say whether such submissions are in the files.

Timing. None of the three columns is a duration or a timestamp, so no Timing_Value is loaded.

Ground-truth reference files. The five files data/crowdspeech-dev-clean-gt.txt, data/crowdspeech-dev-other-gt.txt, data/crowdspeech-test-clean-gt.txt, data/crowdspeech-test-other-gt.txt and data/crowdspeech-train-clean-gt.txt form the group ground_truth. The README (section Data) says: The second file contains two tab-separated columns without header: an audio file and the ground-truth transcription. The files have no header, so gt_audio_ref and gt_transcription are names given by this project to position 1 and position 2. They are not source header names. The reference text is the dataset-provided LibriSpeech transcription of the recording (Dataset_Record gold_definition). It is not an expert review and not anyone's judgement about a worker. It is kept exactly as stored. Any lowercased or punctuation-free form for comparison is a separate derived value and never replaces it, and no such value is loaded. The group has no worker column: a reference gives no Shared_Table row, no Worker_Key and is never a worker submission. Its task ID only keys the task-grain table reference_transcription. Whether the first-column text equals the INPUT:audio text of the crowd files is not documented and is checked at load.

Records. Each group declares a Records sub-section. The crowd group requires a task link and a worker link in every record (Requirement 8.4): a record whose INPUT:audio is empty or whose ASSIGNMENT:worker_id is not a usable worker ID stops the load, and the error names the file, the record number and the missing link, never the transcription. The ground_truth group declares header_row absent with position 1 (gt_audio_ref) and position 2 (gt_transcription), from the README sentence quoted above, and requires a task link only. Nothing is detected: the header row of the crowd files is the default, and the ground-truth files are read without a header only because the README says they have none.

## Group: crowd

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| INPUT:audio | audio_ref | shared | shared.task_id | false | README.md, section Data | [] | none documented |  | README: an audio file given to crowd workers. Used as the task ID text: the recording that was transcribed. Never fetched, opened, decoded or sent, and never a Model_Input. The value format in the TSV is not documented. |
| OUTPUT:transcription | transcription | shared | shared.human_response | false | README.md, section Data; annotation/interface.json (output transcription) | [] | none documented |  | README: worker's transcription. The text the worker typed, kept exactly as stored. It is a human answer, not a reason and not a label. Whether the released text was post-processed is not stated (paper Section 5). An empty cell stays an empty text. |
| ASSIGNMENT:worker_id | worker_id | shared | shared.worker_id | false | README.md, section Data; paper Section 4.3, Privacy Remark | [] | none documented |  | README: a unique worker identifier. Paper: each Toloka identifier is encoded with an integer reported in the released datasets. Kept as the exact text. Pseudonymous, not anonymous. Whether one worker has the same integer in all five files is not stated. |

### Records

| key | value | author_source | location |
| --- | --- | --- | --- |
| required_links | task_id worker_id | Requirement 8.4; README: INPUT:audio is an audio file given to crowd workers and ASSIGNMENT:worker_id is a unique worker identifier | README.md of Toloka/CrowdSpeech at commit 7a43b79ef02bd91790b9d499136e3b9697e1123d, section Data |

## Group: ground_truth

| source_column | internal_name | field_class | target | derived | source_location | missing_codes | missing_code_source | marker | note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gt_audio_ref | audio_ref | shared | shared.task_id | false | README.md, section Data (first of two columns, no header) | [] | none documented |  | Position 1. README: an audio file. The task ID of the reference, used only as the key of the task-grain table reference_transcription. It adds no Shared_Table row and no Worker_Key. Never fetched, opened, decoded or sent. Whether it equals INPUT:audio of the crowd files is not documented. |
| gt_transcription | reference_transcription | linked | linked.reference_transcription | false | README.md, section Data (second of two columns, no header); paper Section 3 (LibriSpeech) | [] | none documented |  | Position 2. README: the ground-truth transcription. A dataset-provided LibriSpeech reference transcription, kept exactly as stored. Not an expert review, not a judgement about a worker and not a human answer of this task. No normalised form replaces it. |

### Records

| key | value | author_source | location |
| --- | --- | --- | --- |
| header_row | absent | README: The second file contains two tab-separated columns without header: an audio file and the ground-truth transcription. | README.md of Toloka/CrowdSpeech at commit 7a43b79ef02bd91790b9d499136e3b9697e1123d, section Data |
| position.1 | gt_audio_ref |  |  |
| position.2 | gt_transcription |  |  |
| required_links | task_id | Requirement 8.4; README: the first column is an audio file, the recording the reference belongs to | README.md of Toloka/CrowdSpeech at commit 7a43b79ef02bd91790b9d499136e3b9697e1123d, section Data |

## Tables

| table | grain |
| --- | --- |
| reference_transcription | task |
