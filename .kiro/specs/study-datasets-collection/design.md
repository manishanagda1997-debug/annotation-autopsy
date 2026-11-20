# Design Document: study-datasets-collection

## Overview

This feature collects nine Study_Datasets (eight core entries plus the blocked AgentRewardBench entry) into a verified, licence-gated, reproducible form, and adds the sampling, splitting, simulation and validation tools that Stages 4 and 5 need. It follows the DICES foundation (`.kiro/specs/dices-data-foundation/design.md`) and reuses its code wherever the code is not DICES-specific. Requirement numbers are written R<n>.<m> and are never restated here.

What is delivered, by requirement group:

| Group | Delivered | Requirements |
|---|---|---|
| Gates and sources | Licence gate, Dataset_Record, Scope_Decision, Pin_File, pin procedure, verified downloader | R1, R2, R3, R4 |
| Mapping and loading | Field_Mapping reader, delimiter-aware text loader, table writers, research-only separation, timing registry | R5 to R9, R21, R22 |
| Validation | Per-dataset check catalogues, Validation_Report, Evidence_Summary | R10 |
| Samples and splits | Task_Sample, Worker_Sample, Worker_Count_File, Final_Comparison_Sample, Dataset_Worker_Split, DICES split | R11, R12, R16, R20, R25 |
| Generation control | Worker-ID routes, generation records, generation guard, no-overwrite rule, verification rerun | R12.19 to R12.28, R14, R16.13 to R16.15 |
| Simulation | Simulated workers, patterns, controls, after-core Video_Test | R13, R19 |
| Special sources | tar reading (MobileJudgeBench), PrivacyAlign, HelpSteer3 label, Parquet reader proposal | R22 to R25 |
| Safeguards | Static scans, network/AI/held-out rules, approval-gated documents | R15, R17, R18 |

### Design decisions and rationale

| ID | Decision | Rationale |
|---|---|---|
| D1 | New sub-package `ingest/study/`; no DICES module, script, test, mapping, cohort or evidence file is edited | R17.3. DICES code is DICES-hard-wired (fixed names, `COMMIT`, `CSV_SOURCE`, two-value `Status`), so generalised copies of small pieces are cheaper and safer than parametrising it. |
| D2 | Committed documents (Dataset_Record, Scope_Decision, Pin_File, plans, records) are JSON validated by frozen pydantic models with `extra="forbid"`; the Field_Mapping is a Markdown table file | tech.md names pydantic for input schemas. The mapping follows `data/demo_guideline/dices_field_mapping.md` (R5.1). JSON is written with sorted keys, 2-space indent, LF, trailing newline. |
| D3 | All network access sits in ONE new script module `scripts/fetch_study.py`; library code receives an injected `Fetch` callable | R15.2 and the existing hygiene test shape. Tests pass a fetch that fails the test if called (R1.10). |
| D4 | The licence gate is a pure function that runs before any fetch object is built; the fetch is then wrapped so it can only reach URLs of cleared files | R1.3 to R1.5, R1.8, R1.12. Defence in depth. |
| D5 | Selection and shuffling use SHA-256 ordering: sort items by `sha256(f"{seed}|{label}|{item}")`, take the first k | Deterministic across Python versions, no dependence on a PRNG algorithm, easy to test (R11.4, R12.4, R16.5, R20.6). The method string `sha256-order-v1` is recorded in every output. |
| D6 | Generated artefacts hold no time and no revision. Times and revisions live only in generation records and the Evidence_Summary | Byte-identical reruns (R11.13, R12.18, R14.13, R16.6, R20.8). |
| D7 | A Missing_Value is an unquoted empty CSV field; every other value, including the empty text, is quoted. Uses `csv.QUOTE_NOTNULL` (Python 3.12 and later) | R6.6, R6.7. `""` (empty text), `"0"`, `"NA"` and an unquoted empty field stay distinct on write and read. |
| D8 | The Field_Class literal for research-only columns is written as the plain, readable literal `"research_only"` (no concatenation anywhere). This is option (b) of conflict C2: the DICES separation scan in `tests/support/separation.py` is narrowed (one constant: remove `research_only`, add `research_only.csv`) so it checks the real research-only file names and paths and imports of the research module, not every use of the words. The narrowing waits for the owner's approval (gate G8). The only reader of study research-only attribute files is `read_study_attributes(path: Path, dataset_id: str, expected_columns: Sequence[str]) -> pd.DataFrame` in `src/annotation_autopsy/research/study_attributes.py` (R5.9), as `research/demographics.read_demographics` is for DICES. The study scan in `tests/support/study_scans.py` checks operational source (everything under `src/annotation_autopsy` except `research/`) for the function name `read_study_attributes`, the module name `study_attributes` as an import target, `read_demographics`, the DICES stem `dices350_demographics_research_only`, and the file-name pattern `_attributes_research_only.csv`. Imports of the research package in every form stay blocked (AST). The bare Field_Class value `"research_only"` stays allowed. THIS IS A CODE-REFERENCE SCAN, NOT RUNTIME ACCESS CONTROL: it finds names and imports written in source. It cannot stop a person or a script from opening the file, and it cannot see a path built at run time. The runtime protection is the tests of R5.12 (pipeline output identical with the attribute file present or absent, and the loader never reading the file) and the rule that the loader receives the file path from a script and writes without reading | Keeps the value readable in code and still blocks the real leaks (file names, paths, research-package imports, reader names). No existing test file is edited and every existing assertion stays valid (see C2). Until G8 (C2) is approved, modules that spell the literal are written but not committed. |
| D9 | The generation guard is a new function using `git status --porcelain=v1 -z --untracked-files=all` (ignored files are omitted by default) | `identity.tracked_changes` uses `--untracked-files=no`, which cannot see new files in guarded paths (R12.19, R12.23). |
| D10 | Generation records are written by `records.py` and read only by two whitelisted modules | R12.24, R12.27. A static scan enforces it, a runtime test proves records cannot change output. |
| D11 | Each generator owns a fixed set of files and refuses only on those (existence check, no read) | R12.25, R12.28. Task-sample generator, worker-file generator and splitter are independent. |
| D12 | Verification rerun writes only to an OS temp folder and compares against the CURRENT ON-DISK files and records. It does not check whether records are committed | R12.26. Records may be untracked between runs. |
| D13 | Raw files are hashed while streaming (single pass), then verified against the pin | Multi-GB archives (R23) must not be read twice. |
| D14 | Pin-capture quarantines bytes under a `.captured/` folder, in the same order as C2. For `content_pinned` datasets (D16) the files first go into `data/raw/<id>/snapshots/.pending-<pin_version>/.captured/<canonical_path>`, because the Revision is not known yet. Once the Revision is known, the pending folder is renamed with one `os.replace` to `snapshots/<revision-hex>/`, and the `.captured/` folder stays inside it (C2 step 2). An existing snapshot is never touched. Before that rename, `safe_snapshot_rename` checks that the final destination and its parent are safe (the final path is not a link, junction or reparse point and does not exist, every existing component from the anchor is not a link, the resolved final path is inside the anchor, the pending folder is not a link, fail closed on any inspection failure), and the same check is repeated immediately before the single `os.replace`; on failure the pending folder is left untouched and every existing snapshot stays byte-identical (R3.39). For the other revision kinds the quarantine is `data/raw/<dataset_id>/.captured/`. Every destination is checked first with `check_path_set` and `safe_destination` (C2, "Path safety"). The downloader adopts a captured file (atomic move, no network) only after the owner-approved pin matches its size and SHA-256 | R3.7: download once under the licence gate, pin not trusted until approved. |
| D15 | Timing values carry a `<dataset_id>:<source_column>` meaning key and the unit in every row. No function pools or compares timing across keys | The DICES and JudgmentBench timing fields measure different things (R7.5, R7.6). |
| D16 | A source with no immutable Revision of the allowed kinds (Hugging Face commit, GitHub commit, Zenodo version DOI) uses revision kind `content_pinned`. For such a dataset EVERY collected file goes through `capture`: the SHA-256 is computed by this project and labelled `computed_by_download`, even when the host publishes an ETag or MD5 (kept only as `unclassified`). The Revision is `content-sha256:<SHA-256 of the canonical Snapshot_Manifest bytes>`. URLs are kept exactly as given and are part of the manifest. Selected sources: `summarize_from_feedback` and `goemotions`. These Revisions identify a snapshot captured by this project, not an official release, and the Dataset_Record, the Pin_File and the NOTICE draft say so. Every snapshot lives in its own raw folder `data/raw/<id>/snapshots/<64 hex of the Revision>/` | R3.15 to R3.27. A manifest rebuilt from the entries (single source of truth, no second file) reproduces the Revision, so a tampered Pin_File or a changed remote file is detected, and a changed capture never replaces a verified Raw_File. |

### Research notes

These notes come from the repository code and from standard-library behaviour as I know it. Nothing was fetched from the network for this design. Each assumption that matters is covered by a test, so a wrong assumption fails visibly. They are repeated as open assumptions in "Open decisions and assumptions".

- `csv.QUOTE_NOTNULL` (added in Python 3.12): the writer quotes every non-None field and writes `None` as an unquoted empty field. The reader returns `None` for an unquoted empty field. Property P6 verifies this on the pinned interpreter.
- `tarfile.open(path, "r:")` on a plain `.tar` reads headers and seeks over member data, so the data of members that are never opened is not read. A `.tar.gz` is read in stream mode (`"r|gz"`), which decompresses past other members without keeping them (R23.22, R23.23).
- `git status --porcelain=v1 -z` prints `XY path` entries separated by NUL, `??` for untracked files and omits ignored files unless `--ignored` is given. `--untracked-files=all` lists each untracked file, not the folder.
- `json.loads(text, parse_float=str, parse_int=str)` keeps number literals as their exact text.
- `os.replace` within one volume is atomic (as in `ingest/fileio.write_atomic`).

## Architecture

```mermaid
flowchart TD
    DR["dataset_record.json + scope_decision.json (committed)"] --> LG{"licence gate"}
    LG -->|"refused: no network, nothing written"| STOP1["error names dataset, file, status"]
    LG -->|"all covering entries confirmed"| UC["URL check: no_query, query_confirmed_by_owner, token_suspected stops"]
    UC --> PIN["pin step: route (per file, or content_pinned for the whole dataset)"]
    PIN -->|published_sha256| PF["pin_file.json (committed, approved)"]
    PIN -->|"needs_pin_capture, or every file of a content_pinned dataset"| CAP["pin-capture: download once, quarantine, PROPOSED pin file (+ Content_Pinned_Revision)"]
    CAP -->|"owner approves (G6)"| PF
    PF --> DL["download_study.py: verify pin (and manifest Revision), temp file, size+SHA-256, atomic move, provenance"]
    DL --> RAW["raw_root(pin): data/raw/dataset_id/ or data/raw/dataset_id/snapshots/revision-hex/ (gitignored)"]
    RAW --> LD["load_study.py: header check, text-only load, field mapping"]
    FM["field_mapping.md (committed)"] --> LD
    LD --> SH["shared_table.csv"]
    LD --> LK["linked_*.csv"]
    LD --> ME["model_evaluation.csv, model_explanation.csv"]
    LD --> RO["research-only attribute file (research/ is the only reader)"]
    LD --> LC["load_checks.json"]
    SH --> VAL["validate_study.py: check catalogue vs author figures"]
    LC --> VAL
    VAL --> VR["validation_report.json/.md (processed, gitignored)"]
    VAL --> PG{"publish gate"}
    PG -->|"no fail, clean tree"| EV["results/study_datasets_validation/ (committed)"]
    SH --> GG{"generation guard"}
    SP["sampling plan / split plan (committed)"] --> GG
    GG --> TS["sample_study.py: Task_Sample, Final_Comparison_Sample + sample record (committed)"]
    GG --> WS["sample_study_workers.py: Worker_Sample, Worker_Count_File + record"]
    GG --> SPL["split_study.py: Dataset_Worker_Split + record"]
    WS -.->|"SHA-256 check of Worker_Count_File only"| SPL
    GG --> RR["verification rerun: temp folder, compare, delete"]
```

The three generators (task-sample, worker-file, splitter) are separate scripts that share a guard and plan files and never touch one another's files (D11). The simulator and the after-core Video_Test sit outside this flow and read no real data (R13.10).

### End-to-end flow by dataset class

Script order is the same for both classes up to the load step. `*` marks files committed to Git. Everything under `data/raw/` and `data/processed/` is gitignored.

| Step | Script | Worker-ID dataset (CrowdSpeech, JudgmentBench, others with a Usable_Worker_ID) | Group-level dataset (PrivacyAlign, MobileJudgeBench, HelpSteer3 if no IDs) |
|---|---|---|---|
| 0 | owner gates | G5 licence, then G6 pin approval | same |
| 1 | `pin_study.py` | runs the URL check, then proposes `pin_file.json` (listing and checksum reads only; capture only for files with no accepted SHA-256; for a `content_pinned` dataset (Summarize from Feedback, GoEmotions) every file is captured and the proposed Pin_File carries the Content_Pinned_Revision) | same |
| 2 | `download_study.py` | `raw_root(pin)/...` + provenance (`data/raw/<id>/` or, for `content_pinned`, `data/raw/<id>/snapshots/<revision hex>/`) | same; MobileJudgeBench archives only after the R23 approval |
| 3 | `load_study.py` | `shared_table.csv`, `linked_*.csv`, model tables, attribute file, `load_checks.json` in `data/processed/<id>/` | same; worker_id is a Missing_Value in every row (R8.6) |
| 4 | `validate_study.py` | `validation_report.*` in processed; `results/study_datasets_validation/<id>_validation_evidence.*` * on full pass | same |
| 5 | `sample_study.py` | `data/samples/<id>/<sampling-vN>/task_sample.json` *, `sample_generation_record.json` * | same; PrivacyAlign also writes `final_comparison_sample.json` * |
| 6 | `sample_study_workers.py` | Hash_Only (default): `worker_sample.json`, `worker_counts.json` in `data/processed/<id>/<sampling-vN>/`, `hash_record.json` * in the plan version folder. Committed_ID_Route (G4): the two files in `data/samples/<id>/<sampling-vN>/` * and `split_generation_record.json` * | not run: reports "No usable individual worker IDs are available in the collected source files." and writes nothing (R12.8) |
| 7 | `split_study.py` | Hash_Only: `worker_split.json` in `data/processed/<id>/<split-vN>/`, `hash_record.json` * in `plans/<split-vN>/`. Committed route: `data/cohorts/<id>/<split-vN>/worker_split.json` * and `split_generation_record.json` * | not run: reports Group_Level_Dataset (R20.10) |
| 8 | `verify_study_generation.py` | verification rerun of any plan version | verification rerun for sample files only |

Committed under both routes: `dataset_record.json`, `scope_decision.json`, `pin_file.json`, `field_mapping.md`, plan files, Task_Sample, Final_Comparison_Sample, `sample_generation_record.json`, Evidence_Summary. Never committed: Shared_Table, Linked_Tables, model tables, the research-only attribute file, Validation_Report, and under the Hash_Only_Route every file that holds a worker ID.

### Package layout

New items only. Existing DICES modules are listed in "Reuse map". `structure.md` changes are a proposal (section "Proposed change to structure.md").

```
src/annotation_autopsy/
  ingest/study/
    __init__.py               (empty: importing it must not import pandas)
    paths.py                  StudyPaths, record file-name constants (the only place the three record names appear)
    docs.py                   pydantic models: DatasetRecord, ScopeDecision, PinFile, SamplingPlan, SplitPlan, records
    licence.py                LicenceGate, gate_files, GatedFetch
    pinning.py                PinRoute, decide_pin_route, parse_checksum_file, build_proposed_pin_file, check_pin_file, check_url_has_no_token, raw_root
    snapshot.py               PathProblem, canonical_path_problems, canonical_path, check_path_set (all pure text functions, no os.path, pathlib or ntpath), Inspection, Inspector, os_inspect, safe_destination, safe_snapshot_rename (the only functions that touch the file system: link inspection and containment, fail closed), manifest_bytes, content_revision, check_revision (golden constants live in the test, not here). `paths.py` already holds StudyPaths, so the path rules stay in `snapshot.py`
    download.py               download_one, adopt_captured, verify_raw_against_pin, Provenance
    classes.py                FIELD_CLASSES (plain `"research_only"` literal, D8), Derived marker helpers
    field_mapping.py          read_study_mapping, StudyMapping, missing-code conversion
    tabular.py                delimiter-aware header and record readers (CSV, TSV, JSONL, JSON)
    archives.py               tar reading with the permit-list (stdlib tarfile only)
    parquet.py                Parquet_Reader (created only after gate G2; see Parquet section)
    tables.py                 table schemas, StudyTableWriter/Reader (QUOTE_NOTNULL), simulated-record rejection
    loader.py                 load_dataset: mapping, tables, research-only split, load_checks
    timing.py                 TimingMeaning, TimingSeries, MixedTimingError
    worker_ids.py             is_usable_worker_id, count_tasks, assign_volume_groups
    sampling.py               task sample, worker sample, worker counts, final comparison sample (pure)
    splitting.py              dataset worker split (pure), DICES split lives in reference/dices_split.py
    guard.py                  generation guard (git status parse, exemption), GuardError
    records.py                write_record, read_record (called only from generation.py and splitting_input.py), existing_paths
    splitting_input.py        verify_worker_count_file: the splitter's single SHA-256 read of the Worker_Count_File record
    generation.py             generator drivers, route handling, verification rerun
    model_input.py            PrivacyAlign Model_Input builder (no model call)
    evidence.py               study evidence builder and publish gate
    publish.py                study evidence publisher (uses write_atomic_pair)
    identity.py               study identity (hashes of Raw_Files, revision, UTC time)
    checks/
      __init__.py
      base.py                 StudyCheckResult (four statuses), figure resolution, is_study_summary_value
      generic.py              checks shared by all datasets
      catalogue.py            run_catalogue, CATALOGUES registry, name-uniqueness helper
      <dataset_id>.py         one module per dataset (nine), each exports build_catalogue()
  reference/dices_split.py    DICES worker split builder (R16)
  research/study_attributes.py  read_study_attributes(path, dataset_id, expected_columns) -> pd.DataFrame: the only reader of study research-only attribute files
  simulation/
    __init__.py
    plan.py                   pydantic models for Simulation_Plan
    rng.py                    seeded per-worker random.Random from sha256(seed|worker)
    patterns.py               timing, labelling and writing pattern generators
    controls.py               legitimate human controls
    generate.py               group assignment, ground-truth table, writers, readers with rejection
    video.py                  after-core Video_Test (R19)
scripts/
  fetch_study.py              the only new module that imports urllib.request
  pin_study.py  download_study.py  load_study.py  validate_study.py
  sample_study.py  sample_study_workers.py  split_study.py  build_dices_split.py
  verify_study_generation.py  simulate_workers.py  simulate_video_test.py
tests/
  study/                      new test folder with its own conftest.py (marker skip) and __init__.py
  support/study_*.py          new helpers: static scans, fixtures, git fakes, demographic vocabulary
  fixtures/study_synthetic.py synthetic fixtures for each Study_Dataset layout
```

`src/annotation_autopsy/benchmark/` already exists in the repository and is not listed in `structure.md`. It is not touched by this feature.

## Reuse map

"Unchanged" means imported as is. "Generalised" means the algorithm is reused in a new module because the DICES version is hard-wired. "New" has no DICES counterpart.

| DICES item | Use here | How |
|---|---|---|
| `ingest/fileio.write_atomic`, `write_bytes_atomic`, `sha256_file` | Unchanged | All writers. |
| `ingest/publish.write_atomic_pair` | Unchanged | Evidence_Summary JSON and Markdown. |
| `ingest/identity.GitRunner`, `make_git_runner`, `read_revision`, `format_utc`, `utc_now` | Unchanged | Injected git in every guard and record writer. |
| `ingest/identity.tracked_changes` (`--untracked-files=no`) | Unchanged, used only for the evidence publish gate | The generation guard is a new function (D9). |
| `ingest/evidence.dirty_paths(porcelain, allowed)` | Unchanged | Evidence gate, with `allowed` set to the dataset's two summary paths. |
| `ingest/evidence.is_summary_value` | Reused inside a wrapper | New `is_study_summary_value` handles strings per check and a wider key pattern, and delegates numbers, bools, None and short numeric lists. |
| `ingest/evidence.can_publish`, `build_evidence`, `render_evidence_markdown`, `DatasetIdentity`, `input_problems` | Generalised | DICES versions take `CheckResult` with two statuses and pinned DICES hashes. Study versions take four statuses and per-dataset pins. |
| `ingest/checks/base.CheckResult`, `Status` | Generalised | `StudyCheckResult` adds `not_verifiable` and `reported_difference`. `missing_columns` and `JsonValue` are imported unchanged. |
| `ingest/checks/catalogue.run_all` idea (a raising check becomes `fail`, the run continues) | Generalised | `run_catalogue` in `checks/catalogue.py`. |
| `ingest/header.HeaderProblems`, `HeaderError`, `compare_header` | Unchanged | Pure comparison. |
| `ingest/header.read_header_line`, `check_header` | Generalised | They use the default comma delimiter. `tabular.read_header_line(path, delimiter)` strips one trailing CRLF or LF as the DICES function does. |
| `ingest/loader._read_records`, `load_text_csv` | Generalised | `tabular.read_records(path, header, delimiter)`: `csv.reader(strict=True, delimiter=...)`, `newline=""`, field-count check per record. |
| `ingest/mapping` (Markdown table reading: `_sections`, `_first_table_rows`, `_clean_cell`) | Idea reused | Study mapping has more columns and per-file sections (D2). The DICES functions are private, so the logic is rewritten, not imported. |
| `ingest/operational.write_table_csv` (QUOTE_ALL) | Generalised | `tables.write_table` uses QUOTE_NOTNULL (D7). |
| `ingest/split.check_demographic_consistency`, `find_inconsistent_raters` | Idea reused | New `loader.check_attribute_consistency(worker_key -> field values)` reports Worker_Key and field names only (R5.7). |
| `ingest/report.write_reports`, `render_markdown`, `exit_code` | Generalised | Study report adds a `warnings` section and four statuses. Same JSON/Markdown shape, no timestamps. |
| `reference/cohorts.read_cohort_file`, `CohortSet`, `build_cohorts` | Unchanged | The DICES split builder reads the cohort file with `read_cohort_file`. |
| `research/demographics.read_demographics` | Unchanged | New `research/study_attributes.py` sits beside it. |
| `scripts/download_dices.py` flow (temp file in destination, verify, `os.replace`, provenance next to the file, existing file verified and never replaced) | Generalised in `ingest/study/download.py` | Adds nested paths, single-pass hashing, pin trust, captured-file adoption. The DICES script is not imported (it lives in `scripts/`). |
| `scripts/validate_dices.py` flow (pin check, fingerprints before and after, invalidate working report on source failure, gate, exit codes 0 to 4) | Generalised in `scripts/validate_study.py` | Same exit-code meaning plus new codes in the scripts table. |
| `scripts/make_lock.py` | Unchanged | Run again only if gate G2 adds a dependency (R14.8). |
| `tests/conftest.py` hypothesis profiles `dices` (100) and `hook` (25), `derandomize=True` | Unchanged | Study tests inherit them (`tests/study/` is under `tests/`). |
| `tests/support/real_data.py`, `real_data` marker | Unchanged, plus a new per-dataset marker | `tests/study/conftest.py` skips `study_dataset("<id>")` tests when `data/raw/<id>/` is missing, so the existing hook (`-m "not real_data"`) still excludes them. |
| `tests/support/separation.py` (`scan_operational_code`) | One constant amended (waiting for approval, gate G8); scan logic and all existing tests unchanged | Runs over the new modules too. Conflict C2 below. |
| `tests/support/pins.py`, `tests/test_project_hygiene.py` pin and network tests | Unchanged | Conflicts C1, C3, C4 below. |
| `tests/support/pipeline.py` (`fake_git`, `FIXED_NOW`, synthetic stage runner) | Idea reused | New `tests/support/study_pipeline.py` with a fake git that serves porcelain text. |
| `tests/support/evidence_audit.py` | Idea reused | New `study_evidence_audit.py` audits every string and key of an Evidence_Summary. |
| `tests/fixtures/synthetic.py` | Idea reused | New `tests/fixtures/study_synthetic.py`; no copied real strings (R14.3). |


## Components and Interfaces

All functions are typed. Pure functions take plain values and return plain values. File and network access sit in `generation.py`, `download.py`, `loader.py` and the scripts. Paths are always built through `StudyPaths(root: Path)` so that tests can run in temporary roots.

### C1. Licence gate and Dataset_Record (R1, R2, R18.1) - `docs.py`, `licence.py`

```python
LicenceStatus = Literal["confirmed", "unconfirmed", "blocked"]
class LicenceEntry(BaseModel):            # frozen, extra="forbid"
    entry_id: str; licence_id: str; covers: tuple[str, ...]     # file paths or Scope_Decision group ids
    source_url: str | None; checked_on: str | None; recorded_by: str | None
    recorded_on: str | None; attribution: str | None; status: LicenceStatus
def is_complete_confirmed(entry: LicenceEntry) -> bool           # status confirmed AND every R1.2 field present
@dataclass(frozen=True)
class GateRefusal: dataset_id: str; file: str; entries: tuple[tuple[str, str], ...]; reason: str
def gate_files(record: DatasetRecord | None, scope: ScopeDecision | None, files: Sequence[str]) -> list[GateRefusal]
class LicenceRefused(Exception): refusals: list[GateRefusal]
def require_cleared(record, scope, files) -> frozenset[str]      # raises LicenceRefused; opens no connection
def make_gated_fetch(fetch: Fetch, cleared_urls: Mapping[str, str]) -> Fetch   # raises before calling fetch for any other URL
```

- `gate_files` refuses a file when: the record is missing or unparseable, the Scope_Decision is missing, the file is covered by no entry, or ANY covering entry is not a complete `confirmed` entry (R1.4, R1.5). One refusal per file lists every covering entry and its status.
- Scripts call `require_cleared` first, then build the fetch with `make_gated_fetch`. Pin-capture, listing reads and checksum-file reads use the same two calls (R1.12). Existing raw files are gated before verification (R1.8).
- No code writes `dataset_record.json` (R1.9). Status values are set only by the owner's commit after the approval message (R18.1). A test builds the document set and asserts that no module opens a Dataset_Record for writing.
- The same function serves every dataset. `agentrewardbench` is refused only because its committed entry is `blocked` (R1.6, R1.7). Test R1.11 runs the real committed record through `gate_files`.
- Record contents (R2) are validated by `DatasetRecord`: required sections (version, release date, collection period, instructions kind `original` or `reconstructed` with source list, annotators, uncertainties, `author_figures`, `licence_entries`, `human_reasons` in `exist|do_not_exist|unconfirmed`, `worker_id_basis`, `timing`, `missing_reasons`, `required_output_labels`, and the dataset-specific sections of R2.12). A validator rejects row text, worker IDs and Demographic_Field values by pattern checks on the committed JSON in tests (R2.10). The 19 flagged DICES raters are only described as "human participants" (R2.11).

### C2. Scope_Decision, Pin_File and the pin procedure (R3) - `docs.py`, `pinning.py`, `scripts/pin_study.py`

`scope_decision.json` lists every file as `role: collect|exclude` with `group`, `format`, `delimiter`, covering `licence_entries`, `approval_required_for_download` and `approval`, and a `reason` for each exclusion. It carries `scope_version`. `pin_file.json` carries `pin_version`, the `scope_version` it matches, `status` (`proposed|approved`), the revision kind and dataset-level Revision, a `capture` block, an `approval` block and per-file `entries` (format in Data Models). R3.4 asks for the Revision per collected file: every entry therefore repeats the SAME dataset-level Revision (enforced equal to the top-level value by `check_pin_file`) next to its own path, size and SHA-256, so one entry alone says which snapshot it belongs to and what its bytes must be.

Adding files later (for example the JudgmentBench PDFs, gate G3) means a new `scope_version` and `pin_version` committed together. No code names a file path; every code path iterates the Scope_Decision, so this is a data change.

```python
PinIdentifierType = Literal["lfs_sha256", "git_blob_id", "xet_hash", "author_sha256_file"]
PinRoute = Literal["published_sha256", "needs_pin_capture"]
@dataclass(frozen=True)
class FileListing: path: str; url: str; size: int | None; identifiers: tuple[tuple[PinIdentifierType, str], ...]; unclassified: tuple[tuple[str, str], ...]
@dataclass(frozen=True)
class PinDecision: route: PinRoute; sha256: str | None; label: str | None; problems: tuple[str, ...]
def decide_pin_route(listing: FileListing) -> PinDecision
def parse_checksum_file(text: str) -> dict[str, str]            # "<64 hex>  <path>" lines -> author_sha256_file values
def build_proposed_pin_file(scope, listings, captured) -> PinFile   # status always "proposed"
def check_pin_file(pin, scope) -> list[str]                      # R3.5, R3.26 problems: Revision, URL, size, SHA-256 label, entry Revision equals top-level Revision
UrlCheck = Literal["no_query", "query_confirmed_by_owner", "token_suspected"]
def check_url_has_no_token(url: str) -> UrlCheck                 # pin-time URL rule (below); a design rule, see gaps
def raw_root(pin: PinFile, raw_base: Path) -> Path               # where this pin's Raw_Files live; used by downloader, loader and validator
```

`decide_pin_route` is a per-file decision (inputs: that file's identifiers only):

1. Accept a SHA-256 only from an `lfs_sha256` or `author_sha256_file` identifier that is 64 lowercase hex characters. If two accepted values differ, return a problem and route `needs_pin_capture` (the owner decides).
2. `git_blob_id` and `xet_hash` are stored as additional identifiers and never as the SHA-256 (R3.13). Host values with no type (a plain MD5, an ETag) go to `unclassified` and never into any typed field (conflict C6).
3. Route is `published_sha256` only when an accepted SHA-256 AND a byte size are known. Otherwise `needs_pin_capture` (R3.7).

What each source type usually publishes. This is an EXPECTATION to check for every file at pin time, not a fact. No listing was read for this design.

| Source type | Usual identifiers (expectation) | Likely route |
|---|---|---|
| Hugging Face file stored with Git LFS | LFS object id (a SHA-256) and size in the file listing | `published_sha256` (`lfs_sha256`) |
| Hugging Face file not in LFS | git blob id; an Xet hash for Xet-stored files | `needs_pin_capture` |
| GitHub raw file | git blob id only | `needs_pin_capture`, unless the authors ship a checksum file |
| Authors' checksum file (for example `SHA256SUMS`) | SHA-256 per file | `published_sha256` (`author_sha256_file`) |
| Zenodo record | file checksums, often MD5 | `unclassified`, so `needs_pin_capture` |
| Plain blob-storage host | ETag or Content-MD5, or nothing | `unclassified`, so `needs_pin_capture` |

`pin_study.py` has two modes. The FIRST step of both modes, for every revision kind, is `check_path_set` on the complete list of Scope_Decision `collect` paths (see "Path safety" below), before the URL check, any fetch, any directory creation and any file write. The SECOND step is `ensure_anchor` (R3.40), which runs only after that list check has passed and may create `data/raw/` itself; the URL check and any fetch follow. `list` reads only the listing and checksum files through the gated fetch and writes a PROPOSED Pin_File whose `needs_pin_capture` entries have a null SHA-256. `capture` downloads each such file once through the gated fetch into `.captured/<path>` (`data/raw/<dataset_id>/.captured/` for `commit` and `doi` datasets; for `content_pinned` datasets see step 2 below), after `safe_destination(anchor, root, ".captured/" + path)` has passed for that file (R3.36 binds pin-capture as well as the Downloader), computes size and SHA-256 while streaming, and fills the entry with label `computed_by_download` (D14). The tools write `status: "proposed"` only. The owner flips it to `approved` in a commit (G6). A size-only HTTP HEAD request is not made unless gate G6 allows it, because whether it counts as a "file listing" under R3.12 is open.

**Content-pinned route (D16, R3.15 to R3.21).** When the Dataset_Record states that the source provides no immutable Revision of the allowed kinds (and says why, R3.16), the dataset uses revision kind `content_pinned`. For such a dataset the per-file route is not used: EVERY collected file goes through `capture` and gets a SHA-256 computed by this project with label `computed_by_download` (R3.17). A host ETag or MD5 is kept only as `unclassified` information and is never the SHA-256. Selected sources: `summarize_from_feedback` (files on `openaipublic.blob.core.windows.net`) and `goemotions` (the three original CSV files `goemotions_1.csv`, `goemotions_2.csv`, `goemotions_3.csv`, on Google Cloud Storage per the owner; hosting URLs and file sizes are read at pin time, not fixed here). These two Revisions identify a snapshot captured by this project, not an official release or a version published by the dataset authors. The Dataset_Record, the Pin_File (`revision_note`) and the NOTICE draft say so, and the Dataset_Record never calls the Revision the authors' version (R3.15). `capture` for a `content_pinned` dataset:

0. Run `check_path_set` on the whole `collect` list first (see "Path safety"). A failure stops with nothing fetched, created or written, including no `snapshots/.pending-<pin_version>/` folder and no `data/raw/` folder. 0a. Only after step 0 has passed, run `ensure_anchor(repo_root, whole_list_ok=True)` (see "Path safety").
1. Run `check_url_has_no_token` on every selected URL BEFORE the Pin_File is approved and before any capture (it runs after the path check); record the result per entry as `url_check`. URLs are kept EXACTLY as given. They are never rewritten, stripped, re-encoded or normalised, because they are part of the manifest.
2. For each file: download once through the gated fetch into `data/raw/<id>/snapshots/.pending-<pin_version>/.captured/<canonical_path>`. The Revision is known only after all files are captured, so the folder carries the pin version until then. When the Revision is computed, the folder `.pending-<pin_version>` is renamed with one `os.replace` to `snapshots/<64 hex of the NEW Revision>/`, which leaves the quarantine at `snapshots/<hex>/.captured/`. Before the rename, `safe_snapshot_rename(anchor, pending, final)` runs (R3.39), and it runs again immediately before the `os.replace`. If `snapshots/<hex>/` already exists as a folder, the capture stops and reports that the content equals an existing snapshot; if it exists as a link, junction or reparse point, it is refused as a link first. On any failure the pending folder is left untouched and every existing snapshot stays byte-identical. Nothing outside the pending folder is written, so an existing snapshot is never touched (R3.25).
3. Build the manifest entries (exactly `path`, `url`, `size`, `sha256`; a manifest entry carries no source label, R3.17 and R3.18), call `manifest_bytes` and `content_revision`, write the PROPOSED Pin_File whose entries carry the same four values plus the label `computed_by_download` on the Pin_File entry only, with `revision_kind: "content_pinned"`, the Revision, and the `capture` block (provenance, never part of the digest, R3.20).
4. The owner approves by committing `status: "approved"`, the `approval` block with `approved_revision` equal to the Revision, and `confirmed_query_urls` for every URL whose check is `query_confirmed_by_owner` (G6).

`check_url_has_no_token(url)` parses with `urllib.parse.urlsplit` and `parse_qsl(keep_blank_values=True)` and never changes the URL:

| Condition | Result | Effect |
|---|---|---|
| userinfo present (`user:password@host`) | `token_suspected` | `capture` stops |
| query or fragment with a parameter NAME that looks like a credential or signature, compared case-insensitively: `sig`, `se`, `sp`, `sv`, `st`, `token`, `key`, `signature`, `access_token`, or a name starting `x-goog-` or `x-amz-` | `token_suspected` | `capture` stops. The error names the URL host, the path and the parameter NAMES only, never values; no proposed Pin_File is written |
| any other query string or fragment | `query_confirmed_by_owner` once the owner lists the URL in `approval.confirmed_query_urls`; until then it is a problem and status cannot become `approved` (`check_pin_file`) | owner confirmation at pin time |
| no query and no fragment | `no_query` | none |

The check is a design rule that the requirements do not state. It is a retained pin-time gate (see S5 in "Open gaps in R3.18 and the content-pinned rules"). It runs before the Pin_File is approved and before any capture. `token_suspected` stops the capture and no proposed Pin_File is written. Any other URL with a query string or fragment needs the owner's confirmation in `approval.confirmed_query_urls`. A URL with no query and no fragment passes as `no_query`. The owner's source check says the current URLs carry no query strings or tokens; the design does not verify this statement, because no URL was read.

**Path safety (R3.28 to R3.39) - `ingest/study/snapshot.py`.** The same rules apply in the path validator, in `pin_study.py` (`list` and `capture`) and in `download_study.py`, for ALL revision kinds.

```python
@dataclass(frozen=True)
class PathProblem: path: str; rule: str; segment: str | None; detail: str | None; other_path: str | None   # rule is a stable id such as "backslash", "reserved_name", "case_collision"
def canonical_path_problems(path: str) -> list[PathProblem]           # pure text, no os.path / pathlib / ntpath, same answer on every OS (R3.32)
def canonical_path(path: str) -> str                                  # returns path unchanged; raises ManifestError naming the path and the rule
def check_path_set(paths: Sequence[str]) -> list[PathProblem]         # whole-list check (R3.33, R3.34)
@dataclass(frozen=True)
class Inspection: is_dir: bool; is_file: bool; is_symlink: bool; is_junction: bool; is_reparse_point: bool
class Inspector(Protocol):                                             # inspects ONE path without following a final link
    def __call__(self, path: Path) -> Inspection: ...                  # raises FileNotFoundError if absent; any other OSError means "cannot inspect"
def os_inspect(path: Path) -> Inspection                               # default: os.lstat, os.path.islink, os.path.isjunction, and on Windows st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT
def safe_destination(anchor: Path, root: Path, canonical_path: str, inspect: Inspector = os_inspect) -> Path   # R3.36, R3.37; raises UnsafeDestinationError naming path and reason
def safe_snapshot_rename(anchor: Path, pending: Path, final: Path, inspect: Inspector = os_inspect) -> None    # R3.39; raises UnsafeDestinationError, or SnapshotExistsError for an existing snapshot folder
def ensure_anchor(repo_root: Path, whole_list_ok: bool, inspect: Inspector = os_inspect, make_dir: Callable[[Path], None] = os.mkdir) -> Path   # R3.36, R3.40, R3.41; returns the resolved anchor `data/raw/` used by safe_destination and safe_snapshot_rename; raises UnsafeDestinationError (exit 3) naming path and reason
```

- `canonical_path_problems` reports every broken rule, not only the first. Rules: `/` is the only separator and a backslash is rejected; a drive-qualified path (`C:`, `C:name`), an absolute path (leading `/`), a UNC path (leading `//` or `\\`) and an empty, `.` or `..` segment are rejected (R3.28); a segment containing `<`, `>`, `:`, `"`, `|`, `?`, `*` or a control character of Unicode category Cc (U+0000 to U+001F, U+007F, U+0080 to U+009F) is rejected, naming path, segment and character (R3.29); a segment whose part before the first `.`, after removal of trailing spaces, equals (case-insensitively) `CON`, `PRN`, `AUX`, `NUL`, `CONIN$`, `CONOUT$`, `COM1` to `COM9`, `LPT1` to `LPT9`, or `COM` or `LPT` followed by U+00B9, U+00B2 or U+00B3, is rejected with or without an extension and in any segment including directory names (R3.30); a segment ending in a space or a dot is rejected (R3.31); a segment containing a lone surrogate (any code point U+D800 to U+DFFF) is rejected with the rule name `lone_surrogate`, and the problem names the path in escaped form (S2; a design rule, the requirements do not state it). The existing rules (empty text, leading `./`) stay.
- Case-insensitive comparison for the device names uses `str.casefold()` on the stem. The superscript digits are compared as code points, so `COM¹` is matched after case folding without any normalisation.
- `check_path_set` first runs `canonical_path_problems` on each path, then compares paths segment by segment with `str.casefold()`: two paths equal after folding are a collision, and a path that is a file while another path uses the same folded path as a directory prefix (`a` and `a/b`, `A` and `a/b`) is a file/directory conflict (R3.33). Each problem names both paths and the rule. `str.casefold()` is a conservative choice: it rejects at least every pair that Windows treats as equal, and may reject a few more (for example `ß` and `ss`). No normalisation is applied (S3).
- `ensure_anchor(repo_root, whole_list_ok, inspect, make_dir)`, `safe_destination(anchor, root, canonical_path, inspect)` and `safe_snapshot_rename(anchor, pending, final, inspect)` are the only functions of this group that touch the file system. Pin-capture and the Downloader both call them (R3.36 and R3.40 bind both). `safe_destination` and `safe_snapshot_rename` are repeated immediately before the move or rename they guard (R3.37, R3.39).
  - **Anchor (`ensure_anchor`, R3.36, R3.40, R3.41).** The trusted anchor is the folder `data/raw/` of the repository, and it must be an ORDINARY FOLDER inside the repository. `ensure_anchor(repo_root, whole_list_ok, inspect, make_dir)` resolves the repository root ONCE with `os.path.realpath`; that value is the base of every comparison. It then inspects `data/` and `data/raw/` with `inspect`. If either is a symbolic link, a junction or any other reparse point, it stops and names the path (`UnsafeDestinationError`, exit code 3, like the other link refusals). The real location of `data/raw/` must lie inside the real location of the repository root (`os.path.commonpath`, a `ValueError` counts as outside). If `data/` is missing, it stops and names `data/`; `data/` is never created. If `data/raw/` is missing, it is created as an ordinary folder with a single, non-recursive `make_dir` call (default `os.mkdir`) ONLY IF `whole_list_ok` is true. `whole_list_ok` is the proof that the whole-list `check_path_set` of R3.34 has passed; a failing list creates nothing, so `data/raw/` stays missing. After creating it, `ensure_anchor` inspects `data/raw/` again under the same rule (ordinary folder, not a link, inside the repository) and stops if that check fails. Any inspection or resolve error other than "not found" fails closed: stop, write nothing, name the path and the reason. The returned path is the resolved anchor; `safe_destination` and `safe_snapshot_rename` receive it as `anchor` and use it unchanged. Components above the repository root are not inspected. There is NO option, setting or environment variable that points `data/raw/` outside the repository: the study scripts have no `--raw-dir`-style option (unlike `download_dices.py`), and tests inject a temporary repository root as a function argument, not through the command line. An external storage location for `data/raw/` would need the owner's explicit approval later AND a change of the requirements, so it is not designed.
  - **Chain.** The destination root is the snapshot folder (the pending folder while capturing) for `content_pinned`, otherwise `data/raw/<dataset_id>/`. The inspected chain, from the anchor down, is: for `content_pinned` datasets `data/raw/<id>/`, `data/raw/<id>/snapshots/`, the snapshot folder (the destination root ITSELF), then every component of `canonical_path` below it; for the other kinds `data/raw/<id>/` (the destination root itself) and every component below it. A root that is not below the anchor is refused.
  - **Inspection.** Each existing component is inspected with `inspect(path)` in order from the anchor. A symbolic link (`os.path.islink`), a junction (`os.path.isjunction`, Python 3.12 and later) or any other reparse point (on Windows `os.lstat(...).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT`) stops the operation and the error names that path. A link that points to another place inside the root is refused too. Once a component is not found, the remaining components are missing and need no inspection.
  - **Containment.** The resolved destination is `os.path.realpath(<deepest existing component>, strict=True)` joined with the missing components. It must lie inside the resolved anchor, decided with `os.path.commonpath` (a `ValueError`, for example for another drive, counts as outside), never with a text prefix comparison alone.
  - **Fail closed.** If a component cannot be inspected (any `OSError` other than "not found", for example `PermissionError` or an I/O error) or `os.path.realpath` fails, the function refuses, writes nothing and names the path and the reason. Only "not found" is accepted, as a missing component. The `Inspector` is injectable so that this behaviour is testable on every operating system; a realpath failure is injected by patching the module-level `_realpath` that both functions use.
  - **`safe_snapshot_rename`.** It checks, in this order: the final path is not a link, junction or reparse point (a link at the final path is refused as a link before anything else); the final path does not exist (an existing folder raises `SnapshotExistsError`, reported as "content equals an existing snapshot"); the parent `snapshots/` and every existing component from the anchor are not links; the resolved final destination is inside the resolved anchor; the pending folder exists, is a directory and is not a link. The same fail-closed rule applies. On any failure nothing is renamed, the pending folder stays as it is and every existing snapshot is byte-identical.
- Order in `pin_study.py` (`list` and `capture`) and `download_study.py`: (1) `check_path_set` on the COMPLETE list of Scope_Decision `collect` paths, before the URL check, before any fetch and before any directory creation (including `snapshots/.pending-<pin_version>/`) or file write. A failure stops with the existing "documents invalid" exit code 2 (see the Scripts table), writes nothing, and names every offending path and rule. (1a) Only after that check has passed: `anchor = ensure_anchor(repo_root, whole_list_ok=True, ...)`, which may create `data/raw/` and stops (exit 3) on a link, a missing `data/` or an inspection error (R3.40); the anchor is created before the URL check and before any fetch. (1b) Then the URL check and any fetch. (2) For each file, `safe_destination(anchor, root, path)` before creating directories, again before the temporary file is written (after the directories exist), and once more immediately before `os.replace` (R3.36, R3.37); the first and last are required, the middle one only narrows a window (S9). For a content-pinned capture, `safe_snapshot_rename(anchor, pending, final)` runs before the pending folder is renamed and again immediately before the `os.replace` of the rename (R3.39). On failure the temp file is deleted, the pending folder is left untouched and existing verified files and snapshots stay byte-identical (R3.37, R3.39, R4.3).
- A source file whose original path breaks a rule is listed as `exclude` in the Scope_Decision with the reason and is listed in the Dataset_Record. It is never renamed or rewritten (R3.35).
- Residual limitation (S9, accepted by the owner as a documented limitation): every check is path-based and so is every later operation, so each operation has a window between its check and its use. The checks reduce these windows and cannot close them with the standard library on Windows. The guarantees hold in normal use, not during a filesystem race. S9 in "Open gaps" states the limitation in full.

### C3. Verified downloader (R4) - `download.py`, `scripts/fetch_study.py`, `scripts/download_study.py`

```python
Fetch = Callable[[str], Iterable[bytes]]
@dataclass(frozen=True) class PinEntry: path: str; url: str; size: int; sha256: str; sha256_label: str; revision: str   # path is the Canonical_Path; revision is the dataset-level Revision
def download_one(entry: PinEntry, raw_dir: Path, fetch: Fetch, now: Clock) -> Provenance   # raw_dir = raw_root(pin)
def adopt_captured(entry: PinEntry, raw_dir: Path, now: Clock) -> Provenance | None    # no network
def verify_raw(raw_dir: Path, entries: Sequence[PinEntry]) -> list[RawProblem]           # size + SHA-256 only (R4.14)
```

`download_one` generalises the DICES `download_one`:

1. Destination `safe_destination(anchor, raw_dir, <path>)` (nested original relative path, R3.9; the containment check runs before any directory is created or file written). If it exists: verify, never fetch, never replace (R4.5, R4.6).
2. Else if a captured file exists and matches the approved pin: `safe_destination` again immediately before the move, then `os.replace` into place, write provenance, no network.
3. Else, after the directories exist, run `safe_destination` again and stream the fetch into `tempfile.mkstemp(dir=<destination folder>, prefix=".dl-", suffix=".part")`, updating a SHA-256 and a byte counter per chunk (D13). Flush, fsync, compare with the pin. On any mismatch or retrieval error delete the temp file and raise `DownloadError` naming file, expected and observed values or the URL (R4.3, R4.4).
4. Success: repeat `safe_destination` immediately before the move; if it fails, delete the temp file, leave existing verified files byte-identical and raise `UnsafeDestinationError` naming the path (R3.37). Otherwise `os.replace`, then write `<file>.provenance.json` (fields of the DICES `Provenance` plus `pin_version` and `sha256_label`).

`download_study.py` order: (1) parse documents; (1a) `check_path_set` on the COMPLETE list of Scope_Decision `collect` paths, before the URL check, any fetch, any directory creation or any file write; a failure exits with code 2 ("documents invalid"), writes nothing and names every offending path and rule (R3.34); (1b) only after (1a) has passed, `anchor = ensure_anchor(repo_root, whole_list_ok=True)` (R3.40; exit 3 on a link, a missing `data/` or an inspection error; it may create `data/raw/` and nothing else), then the URL check and any download; (2) `require_cleared` (R1); (3) the Pin_File is `approved`; (4) its `scope_version` equals the Scope_Decision's; (5) `check_pin_file` has no problems (R3.5, R3.26: every entry has `path`, `url`, `size`, `sha256` with label `computed_by_download`, and its `revision` equals the top-level one; every query URL is in `approval.confirmed_query_urls`); (6) for `content_pinned`: rebuild the manifest from the entries, recompute the Revision with `content_revision`, and require it to equal BOTH the top-level `revision` and `approval.approved_revision` (`check_revision`, R3.22; the approved value is what stops a tampered Pin_File from validating itself; on a difference the error names expected and recomputed values and no network call is made); (7) restrict to files that are `collect` in the scope and listed in the pin (R3.8); (8) refuse every file of an `approval_required_for_download` group without a recorded approval (R3.11, R23.10); (9) per file, `safe_destination(anchor, raw_dir, path)` first, then download to a temp file (after a further check once the directories exist), check size and SHA-256 (R4.2), then `safe_destination` again immediately before `os.replace` (R3.36, R3.37). A missing remote file (HTTP not found) or a size or content mismatch refuses naming file, expected and observed values (R3.23, R4.3), and the temp file is deleted. A remote change or an unavailable source leaves every existing verified Raw_File and `.provenance.json` byte-identical and writes nothing (R3.24, R4.3, R4.4, R4.6). A changed remote file is never adopted automatically (R3.25): the owner must run `pin_study.py capture` again with a NEW `pin_version`, which writes a new proposed Pin_File, and the new bytes go to a different snapshot folder.

**Raw layout and `raw_root(pin)` (D16).** One function decides where a pin's Raw_Files live, and the downloader, the loader and the validator all call it:

| Revision kind | `raw_root(pin, raw_base)` |
|---|---|
| `commit`, `doi` | `data/raw/<id>/` (unchanged) |
| `content_pinned` | `data/raw/<id>/snapshots/<64 hex of the Revision>/` for EVERY snapshot, including the first. Each file sits at `<canonical_path>` with `<file>.provenance.json` beside it |

The downloader keeps the rest of the algorithm above, with `raw_dir = raw_root(pin)`. The existing-file rule (verify, never refetch, never replace) applies inside one snapshot folder; an older snapshot folder is never read or written when a newer pin is processed. Bytes are stored unchanged (R4.7). `data/raw/` and `data/processed/` are gitignored already (R4.11). `fetch_study.py` and `download.py` import only the standard library (R4.10); document parsing with pydantic happens in `docs.py` and the script converts parsed pins to plain `PinEntry` values before calling `download_one`.

### C4. Field_Mapping (R5, R9.3, R9.11, R7.3) - `classes.py`, `field_mapping.py`

```python
FIELD_CLASSES = ("shared", "linked", "research_only", "dropped")      # D8 (option b): the plain literal is allowed once the C2 scan amendment is approved (G8)
@dataclass(frozen=True)
class MappedColumn: source_column: str; internal_name: str; field_class: str; target: str; derived: bool
    source_location: str; missing_codes: tuple[str | SourceNull, ...]; missing_code_source: str; marker: str; note: str
@dataclass(frozen=True)
class GroupMapping: group_id: str; columns: tuple[MappedColumn, ...]
@dataclass(frozen=True)
class StudyMapping: dataset_id: str; groups: Mapping[str, GroupMapping]; linked_tables: Mapping[str, LinkedTableSpec]
class StudyMappingError(Exception)
def read_study_mapping(path: Path) -> StudyMapping
def check_columns(header: Sequence[str], group: GroupMapping) -> HeaderProblems      # reuses compare_header
def apply_missing_code(cell: str, column: MappedColumn) -> str | None                  # None only on an exact documented code
def is_demographic_name(name: str, explicit: frozenset[str]) -> bool                   # test support
```

Rules enforced by `read_study_mapping` (each raises `StudyMappingError` and returns no partial mapping):

- Every source column of a group has exactly one `field_class` and one `derived` value. A column in the data that is not in the mapping, or the reverse, fails with each column named (R5.3).
- `derived: true` forbids class `shared` and any target `shared.label_value` or `model_input.*` (R5.5, R25.15, R25.20).
- Class `research` + `_only` has target `research`; `dropped` has a non-empty note (R5.2); a mapped timing column has no `marker` and its source column exists in the Dataset_Record `timing` entries (R7.1); a column with marker `content_time` or `event:<name>` can only target `linked.<table>` (R7.3, R7.4).
- Every column has a non-empty `missing_code_source`: an Author_Source and location, or the text `none documented` with an empty code list (R5.15).
- `apply_missing_code` returns `None` only when `cell == code` for some documented code: case-sensitive, no trimming. `NA`, `" na "`, empty and whitespace-only texts are returned unchanged (R5.15, R5.16, R9.4). `SourceNull` is a special code form for formats with real nulls (conflict C7).
- Human reasons: a `shared.reason` target needs a note citing the Author_Source that says the column is human-written; otherwise the loader leaves the reason as a Missing_Value and the Dataset_Record lists the column as an uncertainty (R21.1, R21.2, R25.10).

`is_demographic_name` and the regression test of R5.13: the test vocabulary is (a) an explicit per-dataset set of names, filled from the committed mapping's research-only rows and checked by a human at mapping time, plus (b) the pattern `^(annotator|rater|worker|labeler|crowdworker)[_ .-]?(gender|sex|race|ethnic\w*|age|education|income|ideology|religion|nationality|experience|occupation|job\w*|title|organi[sz]ation\w*|years\w*|practice\w*)` matched case-insensitively against the START of the name. A test fails if a `shared` or `linked` column matches it, or if a matching column is not research-only. Regression cases: `annotator_race` is flagged, `target_race` and `target_gender` are not.

### C5. Tabular readers and loader (R6, R8, R9, R21) - `tabular.py`, `archives.py`, `parquet.py`, `loader.py`, `tables.py`

```python
def read_header_line(path: Path, delimiter: str = ",") -> list[str]           # binary first line, strips one CRLF or LF, BOM kept
def read_records(path: Path, header: Sequence[str], delimiter: str = ",") -> Iterator[list[str]]
def read_json_records(path: Path, kind: Literal["jsonl", "json"], record_path: str | None) -> Iterator[dict[str, JsonText]]
def load_dataset(paths: StudyPaths, dataset_id: str, mapping: StudyMapping, record: DatasetRecord, scope: ScopeDecision, pin: PinFile) -> LoadSummary
```

- Delimiter and format come from the Scope_Decision (`csv`, `tsv`, `jsonl`, `json`, `tar-member`, `parquet`). TSV needs only `delimiter="\t"`. Header names with colons (`ASSIGNMENT:worker_id`) are plain strings in the mapping's `source_column` cell, mapped to an internal name without a colon.
- CSV and TSV: `open(path, "r", encoding="utf-8", newline="")`, `csv.reader(strict=True, delimiter=...)`, field count checked per record, duplicate headers fail before any row is read (R9.1, R9.2). CRLF files: the header reader strips the trailing CR exactly as `ingest/header.read_header_line` does, the record reader receives `\r\n` row terminators from the csv module, and quoted cells keep embedded `\r\n` unchanged. Raw bytes are never rewritten. A CRLF fixture test is required (JudgmentBench).
- JSON and JSONL: `json.loads(line, parse_float=str, parse_int=str)` keeps number literals as exact text. Booleans become `true` and `false`. A nested list or object is stored as compact JSON text with `sort_keys=False, ensure_ascii=False`, and its element count goes to `load_checks.json` (R9.9). A JSON `null` is the text `null` for code matching and is stored as a Missing_Value only if `null` is a documented code of that column (conflict C7).
- The loader streams: each source record is routed field by field into the open writers of the shared table, linked tables, model tables and research-only file. Dropped columns are discarded after the header check, so `author` values (GoEmotions) never reach an output (test required). Rows and order are preserved (R9.5).
- Worker identity: `worker_id` cell goes through `apply_missing_code` only. `is_usable_worker_id(v) = v is not None and v.strip() != ""`. An empty, whitespace-only, `NA` or `" na "` ID is stored exactly as read (R9.11, R5.16). Classification as usable or not is a separate pure function that changes no cell (`worker_ids.py`).
- Model evaluations: records from files whose Scope_Decision group is `model_evaluation` go to `model_evaluation.csv` and their comment fields to `model_explanation.csv`. They never touch the shared table and never produce a Worker_Key (R8.1 to R8.3, R21.4 to R21.6). JudgmentBench `corresponding_annotator_id` is mapped, at the owner's choice at mapping time, to a column named `corresponding_annotator_ref` in the Model_Evaluation_Table or dropped. No function reads that column as a worker identity, and a test asserts it (R8.3).
- One shared row per individual judgement (R8.7, R22.5): HelpSteer3 aggregate labels go to a task-grain linked table.
- Research-only: all columns of class research-only go to the research-only attribute file `<dataset_id>_attributes_research_only.csv`, keyed by Worker_Key. `check_attribute_consistency` verifies one value per Worker_Key and field; an inconsistent worker gets no row and is reported by key and field name only (R5.7). The loader receives the file path from the script, writes the file and never reads it (R5.9). `read_study_attributes(path, dataset_id, expected_columns)` in `research/study_attributes.py` is the only reader: it reads the file as text only through the shared header check and text loader, keyed by `worker_id`, and fails unless the header equals `dataset_id`, `worker_id` plus `expected_columns`. The scan that guards this is a code-reference scan, not runtime access control (D8, C14).
- Raw root and pin check: `load_dataset` receives the Raw_File folder as `raw_root(pin)` from the Pin_File (D16), not a fixed path. Before loading, it compares the size and SHA-256 of each Raw_File with its Pin_File entry (`verify_raw`); a difference stops the load naming file, expected and observed values. For a `content_pinned` dataset the loaded snapshot is the one named by the approved Pin_File, and `load_checks.json` records the Revision.
- Summarize from Feedback (`content_pinned`): loaded as described for its Scope_Decision groups, with its separate Licence_Entries and the two-licence rule kept (R2.13). Its Dataset_Record `version` field holds the Content_Pinned_Revision, labelled "project snapshot, not an official release" (R3.15). Column lists and file names are recorded at pin time, not here.
- GoEmotions (`content_pinned`): the three CSV files `goemotions_1.csv`, `goemotions_2.csv`, `goemotions_3.csv` are loaded as ONE dataset in that order, with row order preserved within each file, and a `source_file` value (the Canonical_Path) is kept per row in a linked table so the origin of every row stays known. No Parquet is needed. The `author` column stays `dropped` (existing rule) and `created_utc` stays `content_time`. Row counts and the column list are recorded at pin time and checked against the mapping; none is fixed here.
- Timing: see C6. Simulated-record rejection: `tables.read_shared_table` raises `SimulatedRecordError` naming the record when a row has a worker ID starting `SIM-`, a dataset name starting `simulated_`, or an `is_simulated` value of `true` (R13.6, R19.10).
- A missing, unreadable, empty file, or an undecodable file raises `LoadError` naming file and reason and returns no partial table. Writers go through `write_atomic`, so a failed write leaves no partial file (R9.6, R9.7). Output is CSV only (R9.8).
- `archives.py` (R23, stdlib `tarfile` only):

```python
def open_archive(path: Path, expected_kind: Literal["tar", "tar.gz"]) -> ArchiveHandle     # verifies kind from headers; wrong kind -> ArchiveFormatError
def read_permitted(handle: ArchiveHandle, permitted: Mapping[str, str], max_bytes: int) -> Iterator[tuple[str, bytes]]
```

`permitted` maps an EXACT member path to its sampled trajectory id. It is built from `manifest.json` and `CHECKSUMS_files.sha256` before any screenshot archive is downloaded (R23.5, R23.8). A member is read only if its full path is a key (R23.25). For a plain `.tar` the loader iterates headers (seeks past data) and calls `extractfile` only for permitted members. For a `.tar.gz` it uses stream mode and keeps no other member. `extract` and `extractall` are never called. Eligibility (R23.5) is decided from published files only. The Field_Mapping classifies every image path or image reference `dropped` (R23.13). Both permitted members of each sampled trajectory are checked after download and every unreadable trajectory is a reported shortfall, never replaced (R23.14).

- `parquet.py` exists only after gate G2 (see C15).

### C6. Timing registry (R7) - `timing.py`

```python
@dataclass(frozen=True)
class TimingMeaning: meaning_id: str; unit: str; text: str; items_covered: int | None; author_source: str   # meaning_id = "<dataset_id>:<source_column>"
class MixedTimingError(ValueError)
@dataclass(frozen=True)
class TimingSeries: meaning: TimingMeaning; values: tuple[float, ...]          # __post_init__: one meaning, one unit
def timing_series(rows: Iterable[SharedRow], meaning_id: str) -> TimingSeries   # MixedTimingError on any other dataset, meaning or unit
```

- The Dataset_Record `timing` list defines the meanings. `shared.timing_value` is filled only from a mapped column that has such an entry. Otherwise the three timing fields are Missing_Values in every row and the record says "no annotation timing recorded" with its source (R7.1, R7.2).
- Two meanings exist in the project and are never the same measure. DICES `answer_time_ms`: total milliseconds per rater-conversation record, handled by the DICES pipeline and not loaded into Study_Dataset tables. JudgmentBench `time_spent_seconds`: seconds of elapsed time that may include time away from the task, stored in seconds with exactly that meaning text.
- No function accepts two series or a table with several `meaning_id` values. A test fails if any module other than `tables.py`, `loader.py` and `timing.py` names the timing columns, and a runtime test fails if a mixed input does not raise (D15). GoEmotions `created_utc` is `content_time` and cannot become a timing value (R7.3, test R7.7). A fixture with only submission or content timestamps yields no timing (R7.8).
- The simulator declares its own meanings: `simulated_core_v1:record_total_ms` (a stand-in for a total-per-record measure) and `simulated_core_v1:elapsed_with_absence_s` (a stand-in for an elapsed measure that includes absence). Each timing pattern is defined and generated inside one meaning, and no function converts between them.

### C7. Checks, Validator, reports and Evidence_Summary (R10, R22.3, R25.9) - `checks/`, `evidence.py`, `publish.py`, `scripts/validate_study.py`

```python
StudyStatus = Literal["pass", "fail", "not_verifiable", "reported_difference"]
@dataclass(frozen=True)
class StudyCheckResult: name: str; requirements: tuple[str, ...]; status: StudyStatus
    expected: JsonValue; observed: JsonValue; details: JsonValue; author_sources: tuple[str, ...]
def resolve_figures(record: DatasetRecord, figure_id: str) -> list[AuthorFigure]
def status_for(figures: Sequence[AuthorFigure], observed: JsonValue, record: DatasetRecord, check_id: str) -> list[StudyStatus]
def run_catalogue(specs: Sequence[StudyCheckSpec], ctx: StudyCheckContext) -> list[StudyCheckResult]
def is_study_summary_value(value: JsonValue, check: str, allowed_strings: Mapping[str, frozenset[str]]) -> bool
def build_study_evidence(results, identity, record) -> dict[str, JsonValue]
def can_publish_study(results, identity, input_issues, dirty) -> list[str]
```

- `status_for`: no author figure gives `not_verifiable` with reason (R10.4). A figure whose `definition_status` is `definition_unchecked` gives `not_verifiable` listing every published value with unit, version and source, and never `fail` (R10.19). Equal values give `pass`. A difference gives `reported_difference` only if the Dataset_Record already has an acknowledged uncertainty with date and name for that figure, else `fail` (R10.8). Two author sources with different values produce two results, each against its own value (R10.6). The Measuring Hate Speech row-count-versus-annotation-count gap is one check whose details list both values, units and versions, with status `not_verifiable` until the owner records the definition check (R10.7, R10.19).
- Every check runs; a check that raises becomes `fail` and the run continues (as `run_all`). Violations go to `details` only. The working report is complete even on failure (R10.9), has no timestamps, and adds a `warnings` section: `Suspicious_Missing_Code_Value` counts by column and exact stored value, never changing a cell (R20.20). Exit code is non-zero if any status is `fail` (R10.10).
- Generic checks (every dataset): `files.present`, `files.pins_match`, `mapping.complete`, `header.matches_mapping`, `rows.source_count`, `tables.row_counts`, `missing.counts_by_field`, `timing.rules`, `research.consistent_per_worker`, `worker_ids.counts` (total rows, usable, missing, unique usable, included, excluded, R20.18), `quality.model_rows_not_workers`. Dataset checks live in `checks/<dataset_id>.py`: for example `crowdspeech.transcription_links`, `judgmentbench.autograder_not_workers`, `mhs.count_gap`, `goemotions.no_timing`, `goemotions.author_not_loaded`, `helpsteer3.released_subset_label`, `mobilejudgebench.members_readable`, `privacyalign.six_preference_values`, `privacyalign.gold_counts`, `privacyalign.test_item_count`, `summarize.two_licences_recorded`. A test lists every name and fails on a duplicate (R17.2).
- `is_study_summary_value` delegates None, bool, numbers and short numeric lists to `evidence.is_summary_value`, adds per-check allowed strings and a key pattern `[a-z][a-z0-9_]*`. The evidence builder raises `EvidenceError` on any violation, as in DICES.
- Evidence_Summary (R10.12 to R10.15): published to `results/study_datasets_validation/<dataset_id>_validation_evidence.json` and `.md` with `write_atomic_pair`, only when no status is `fail`, the Raw_Files match their pins, and `dirty_paths(tracked_changes(git), allowed=<these two paths>)` is empty. It holds Dataset_ID, Revision, name, size and SHA-256 of each Raw_File, every check with status, expected, observed and Author_Source, `reported_difference` and `not_verifiable` lists, the label from `required_output_labels` (HelpSteer3: "released subset selected by the authors", R22.3), validation time and project revision. A failed or fixture run never writes, replaces or deletes anything there (R10.15). It is the only study artefact that holds a time and is excluded from byte-reproducibility (R10.18).
- PrivacyAlign counts of annotations with `gold` true are a separate check with a numeric observed value, and the Markdown text says "gold according to the authors' definition" (R25.9).

### C8. Samplers (R11, R12, R25) - `worker_ids.py`, `sampling.py`, `generation.py`

```python
def eligible_tasks(shared: Table, linked: Mapping[str, Table], plan: SamplingPlan) -> list[TaskRecord]
def allocate(stratum_sizes: Mapping[str, int], plan: SamplingPlan) -> dict[str, int]
def draw_task_sample(tasks: Sequence[TaskRecord], plan: SamplingPlan) -> TaskSampleResult          # selected, shortfalls
def task_counts(shared: Table, eligible: frozenset[str]) -> TaskCounts                          # counts, excluded_rows
def assign_volume_groups(counts: Mapping[str, int], rule: VolumeGroupRule) -> dict[str, VolumeGroup]
def draw_worker_sample(counts, groups, plan) -> WorkerSampleResult
def final_comparison_items(tasks: Sequence[TaskRecord], plan: SamplingPlan, reported_test_count: int | None) -> FinalComparisonResult
```

- `draw_*` order candidates by SHA-256 of `seed|stratum|id` (D5) and take the first planned number. A stratum with too few eligible items reports the shortfall (name, both counts) and never borrows (R11.6, R12.7). Plans name strata by internal field names. `validate_plan_against_mapping` rejects a stratum field that is research-only or in the Dataset_Record's `strata_forbidden` list (PrivacyAlign: `gold`) (R11.2, R25.9).
- Task_Count is the number of DISTINCT eligible tasks per Worker_Key (conflict C8). Rows without a Usable_Worker_ID are excluded from every count and from the sample, never merged into one worker, and the excluded count is reported (R12.15).
- Volume_Group rule: with ascending counts `c[0..n-1]`, `t1 = c[ceil(n/3)-1]` and `t2 = c[ceil(2n/3)-1]`; low is `count <= t1`, medium `t1 < count <= t2`, high `count > t2`. Equal counts at a boundary go to the lower group (documented tie rule, R12.3). The plan may give explicit bounds instead. All equal counts give one group and a reported shortfall in the others (test R12.12). The same function serves the sampler and the splitter and the two plans must carry an equal `volume_group_rule` (R12.14); the splitter checks that.
- Selection reads no Research_Only_File, no Model_Evaluation or Model_Explanation text, no worker score, no timing (R11.8, R12.6). The Task_Sample carries `has_human_reason` per task as a bool and no text (R21.7). A group-level dataset writes no Worker_Sample (R12.8).
- PrivacyAlign: the development eligibility rule takes only items whose Author_Split is in the plan's `development_splits`, and `draw_task_sample` raises `SplitLeakError(task_id)` if a test item would be drawn (R25.5). `final_comparison_items` takes every item of the plan's `final_splits` in source order, reports both counts if they differ from the author-reported figure and never adds or removes items (R25.16). It shares no item with any development sample (R25.17).

### C9. Generation machinery (R12.19 to R12.28, R14.10 to R14.19, R20.22 to R20.30) - `guard.py`, `records.py`, `generation.py`

```python
@dataclass(frozen=True) class GuardSpec: dataset_id: str | None; plan_file: str | None; extra_files: tuple[str, ...]
def parse_porcelain_z(raw: str) -> list[tuple[str, str]]                       # (XY, path); rename entries give both paths
def guarded_changes(git: GitRunner, spec: GuardSpec) -> list[str]             # paths to refuse on, normalised with "/"
class GuardError(Exception): paths: list[str]
def is_record_path(path: str, dataset_id: str) -> bool                        # exact Generation_Record_Path only
def existing_paths(paths: Sequence[Path]) -> list[Path]                       # Path.exists only; never opens a file
def run_generation(kind: GeneratorKind, layout: StudyPaths, git: GitRunner, now: Clock, ...) -> GenerationResult
def verify_generation(kind: GeneratorKind, layout: StudyPaths, git: GitRunner, ...) -> list[RerunResult]
```

Guard (`guarded_changes`): runs `git status --porcelain=v1 -z --untracked-files=all`, which omits ignored files. A path is guarded if it is under `src/annotation_autopsy/` or `scripts/`, one of `requirements.txt`, `requirements-lock.txt`, `.gitattributes`, under `data/study_datasets/<dataset_id>/` of the dataset being processed, or in `extra_files` (the plan file, the DICES cohort file). Every status counts (modified, staged, deleted, renamed, untracked). Exemption: a path is skipped only if `is_record_path` is true (exact regex `data/study_datasets/<dataset_id>/plans/(sampling|split)-<id>/(hash_record|split_generation_record|sample_generation_record).json`, same dataset, nothing deeper) AND the status is one of `??`, `A `, `AM`, ` M`, `M `, `MM`. A deleted or renamed record, a record-like file at any other path, a plan file, and another dataset's folder behave as the requirement says. The guard fails closed: if git cannot run, generation is refused. The DICES builder uses the same function with `dataset_id=None`, so no exemption applies (R16.13, R16.14).

Responsibilities (D11). Each generator owns exactly these files for its plan version and refuses, naming each path, if any exists (existence check only, R12.25):

| Generator | Script | Owns |
|---|---|---|
| Task-sample | `sample_study.py` | `task_sample.json`, `final_comparison_sample.json` (PrivacyAlign), `sample_generation_record.json` (always committed folder) |
| Worker-file | `sample_study_workers.py` | `worker_sample.json`, `worker_counts.json`, and `hash_record.json` (Hash_Only) or `split_generation_record.json` (Committed_ID_Route) in the sampling plan folder |
| Splitter | `split_study.py` | `worker_split.json` and its `hash_record.json` or `split_generation_record.json` in the split plan folder |

Normal run, in order: (1) read plan, Dataset_Record route and verified Raw_Files; (2) guard; (3) no-overwrite check on owned paths; (4) read the Generation_Base_Revision (`read_revision`) BEFORE any write; (5) compute with pure functions; (6) render bytes and SHA-256 of each data file; (7) write data files, then the record, each atomically; on any exception remove what this run wrote. Route comes from the Dataset_Record `worker_id_basis.route`; a missing basis refuses the run (R20.22). The route is `committed` only if the basis documents pseudonymous or non-identifying IDs, the covering Licence_Entry is a complete `confirmed` one that permits redistribution, and the owner approval with the R18.9 acknowledgement is recorded; else `hash_only` (R14.13, R14.19, G4).

Record readers (D10): `records.read_record` is called only from `generation.verify_generation` and from `splitting_input.verify_worker_count_file` (one function: reads only the stored SHA-256 for `worker_counts.json`, then compares it with the file; missing file, changed file, missing record or missing SHA-256 stops the splitter with file name, expected and observed SHA-256 or the missing path, writes nothing and modifies neither file, R20.28 to R20.30). All other code may call `existing_paths` only.

Verification rerun (`verify_generation`, R12.26), algorithm:

1. Apply the same guard as a generation run (records at their exact paths are exempt).
2. Re-verify the Raw_Files against the Pin_File.
3. Create the temp folder with `tempfile.mkdtemp(prefix="aa-rerun-")`; refuse if it lies under the repository root.
4. Call the same pure generator functions with the layout pointed at the temp folder. For the splitter, first run the Worker_Count_File SHA-256 check (R20.29).
5. For each regenerated data file compare bytes and SHA-256 with (a) the current on-disk file at its route path and (b) the SHA-256 in the current on-disk record entry. Records are read from disk as they are. THE RERUN DOES NOT ASK GIT WHETHER RECORDS ARE COMMITTED, because they may be untracked between runs.
6. Report match or mismatch per file. A mismatch fails with file name, expected and observed SHA-256.
7. `shutil.rmtree` the temp folder in a `finally` block. Nothing in the repository is created, replaced or modified, and a test compares all files before and after.

### C10. Splitters (R16, R20) - `splitting.py`, `reference/dices_split.py`, `scripts/split_study.py`, `scripts/build_dices_split.py`

```python
def order_by_seed(items: Sequence[str], seed: int, label: str) -> list[str]
def split_group(ids: Sequence[str], seed: int, label: str, development_size: int) -> tuple[list[str], list[str]]
def split_workers(counts: Mapping[str, int], rule: VolumeGroupRule, seed: int, odd_rule: str) -> WorkerSplit
def build_dices_split(cohorts: CohortSet, cohort_sha256: str, seed: int) -> DicesSplit
```

- Dataset splitter conditions (R20.2): every covering Licence_Entry confirmed, Raw_Files verified against the Pin_File, `mapping.complete` passed in `load_checks.json` for the same source hash, at least one Usable_Worker_ID, Split_Plan committed. It refuses if any file under `experiments/*/results/` has the Dataset_ID in its path (R20.3, assumption A6). Groups are Volume_Groups from the Worker_Count_File (the version named by the Split_Plan, R20.27), and each group is shuffled with `order_by_seed` and divided so the two sides differ by at most one. Odd rule (default): the extra Worker_Key of the first odd-sized group in the order low, medium, high goes to the Development_Group, then the following odd-sized groups alternate. Every row of a Worker_Key follows its key. Rows with no Usable_Worker_ID get no group.
- A dataset with no Usable_Worker_ID in any row is reported as a Group_Level_Dataset and nothing is written (R20.10). A new split needs a new Split_Plan version and owner approval, and earlier versions stay at their paths (R20.12, R20.25).
- DICES split (R16): reads rater IDs from `data/cohorts/dices350_cohorts.json` through `read_cohort_file` (unchanged), checks its SHA-256 against the recorded `dataset.cohort_file_sha256` of the committed DICES evidence report, checks 104 and 19 raters, assigns `retained_104` 52 and 52 and `removed_19` 9 development and 10 evaluation by `order_by_seed`. Output `data/cohorts/dices350_worker_split.json` (no times) and `data/cohorts/dices350_split_generation_record.json`. If the split file exists and the regenerated bytes are equal, nothing is written (idempotent, R16.11). If they differ the builder refuses. DICES files are never modified (R16.1, R16.8). The 19 raters are written as "human participants flagged by the dataset authors for quality concerns".

### C11. Simulator and Video_Test (R13, R19) - `simulation/`

```python
def generate_group(plan: SimulationPlan, group: Literal["development", "evaluation"]) -> SimulatedGroup
def satisfies(pattern_id: str, records: Sequence[SimRecord], params: Mapping[str, JsonValue]) -> bool
def read_simulated_records(path: Path) -> list[SimRecord]            # rejects any record lacking all three labels or with an inconsistent set
```

- The committed `data/simulated/plans/simulation_plan_v1.json` defines the nine automation-like patterns (R13.1), six legitimate controls (R13.2), the difficulty scale, label set, reason vocabulary and templates (R13.3, R13.15), the signal combinations (R13.16), the hard cases that may overlap a pattern (R13.19), and two groups with different integer seeds (R13.9, R13.17). The Simulator's per-worker generator is `random.Random(int)` seeded from `sha256(seed|worker_id)`, with no AI call and no real data (R13.10, R13.15).
- Output goes to `data/simulated/generated/<group>/` only: `records.csv` (columns `dataset_id`, `worker_id`, `is_simulated`, `task_id`, `difficulty`, `label`, `reason`, `timing_value`, `timing_unit`, `timing_meaning`) and a separate `ground_truth.csv` (`worker_id`, `group`, `signals`, `pattern_id`, `params_json`). Labels: worker ID prefix `SIM-`, dataset name `simulated_<name>`, `is_simulated` `true` (R13.4). Real-data readers reject any such record (`SimulatedRecordError`); simulated readers reject records missing any label (R13.6, R13.7, R13.12).
- Video_Test (`video.py`, `simulate_video_test.py`, R19) is a separate after-core module set that no core module imports (static test). Records hold three separate fields `video_length_ms`, `playback_time_ms`, `submission_time` (R19.5). The automation-like pattern generates `playback_time_ms < video_length_ms` with a plan-defined shortfall range; controls generate `playback_time_ms >= video_length_ms` including pauses and replays (R19.6, R19.7). No function derives a playback time from submission times (R19.8, test R19.12). Plan file `data/simulated/plans/video_test_plan_v1.json`.
- Terms in all outputs: "simulated worker" and "automation-like pattern" only. No real worker, and none of the 19 flagged DICES raters, is described as a bot or AI user (R13.11).

### C12. Dataset notes - what is selected, what is gated

The facts in the second column are the owner's field-check findings. Each is re-verified from its source at collection time and recorded in the Dataset_Record; none is hard-coded.

| Dataset | Selected source (owner finding) | Format and reader | Mapping and handling | Open |
|---|---|---|---|---|
| `crowdspeech` | Authors' GitHub TSV files `data/*-crowd.tsv`, one row per transcription, worker column `ASSIGNMENT:worker_id`. Not the Hugging Face loading script. Original instructions: `annotation/instructions.html` (kind `original`, cited) | TSV via `tabular` with `delimiter="\t"` | Colon header names mapped to internal names. Default Hash_Only_Route. Audio not collected (R3.2, R3.3). Every transcription keeps its worker and task link (R8.4) | G7 (audio), G4 |
| `judgmentbench` | CSV files with CRLF line endings. `annotators.csv` (job title, organisation type, years of experience, practice areas) | CSV, CRLF-safe | `annotators.csv` columns are research-only. Autograder files go to Model_Evaluation_Table, their comments to Model_Explanation_Table; `corresponding_annotator_id` never becomes a Worker_Key. `time_spent_seconds` is a Timing_Value in seconds: "elapsed time that may include time away from the task". PDFs are `exclude` with reason "use in Stage 4 not decided". Separate Licence_Entries per file group if terms differ | G3 |
| `measuring_hate_speech` | Parquet only. Two Parquet files: the 2022 root file and a December 2025 `data/train` file | `parquet.py` after G2 | `target_*` columns are labels (shared or linked per mapping). `annotator_*` columns are research-only. Count gap per R10.7 and R10.19 | G1, G2 |
| `goemotions` | Three original CSV files `goemotions_1.csv`, `goemotions_2.csv`, `goemotions_3.csv` on Google Cloud Storage (owner finding); no Parquet. Card states Apache 2.0 (Licence_Entry stays `unconfirmed`). Revision kind `content_pinned` (D16): a project snapshot, not an official release | CSV, three files loaded as one dataset in order 1, 2, 3 | `author` (Reddit usernames) is `dropped` with that reason; `created_utc` is `content_time`; `source_file` kept in a linked table. Hosting URLs, sizes and the full column list are recorded at pin time | G5, G6 (G12 closed) |
| `summarize_from_feedback` | Data files are on OpenAI storage (`openaipublic.blob.core.windows.net`), not Hugging Face. Scope source type `openai_blob`. Revision kind `content_pinned` (D16): a project snapshot, not an official release; the Dataset_Record `version` is the Content_Pinned_Revision and says so | per Scope_Decision | Two Licence_Entries; the comparison-file entry names both licences (R2.13). Worker field in comparisons | G5, G6 (G12 closed) |
| `helpsteer3` | Released annotations are a subset selected by the authors | per Scope_Decision | Label "released subset selected by the authors" on every report, summary and sample file (R22.3). One shared row per released judgement | G4 if IDs exist |
| `mobilejudgebench` | Group-level. Metadata archive `.tar.gz`, screenshot archives plain `.tar` | `archives.py` | Text_Accessibility_Condition from `trajectory.json` and `ui_elements.json` only. Screenshots stored and never opened | G7 |
| `privacyalign` | Group-level, six preference values, authors' train/test split | per Scope_Decision | Final_Comparison_Sample of test items, model-input builder (C13), Freeze_Record gate | G10 |
| `agentrewardbench` | Terms are research-only | none | Entry `blocked`; no catalogue, no download | G5 |

### C13. PrivacyAlign and MobileJudgeBench model inputs (R23.19, R25.20 to R25.25) - `model_input.py`

```python
def build_model_input(dataset_id: str, rows: Sequence[Mapping[str, str | None]]) -> ModelInput    # keys: task_info, response_a, response_b, in source order
```

The builder reads only the Linked_Table of columns whose mapping target is `model_input.*`. No other table is opened, so human votes, leak and omission labels, reasons, `gold`, `has_human_reason`, `model_a`, `model_b`, derived columns, annotator data and the Author_Split cannot enter. Responses stay in the authors' A/B order and are never swapped (R25.24). `model_a` and `model_b` stay in a Linked_Table for later bias analysis and are written into no prompt (R25.25). The builder makes no model call (R15.1). The MobileJudgeBench variant takes the goal, actions, agent reasoning and accessibility-tree elements only, with no image path or bytes.

### C14. Static scans and rules (R15, R5.10, R12.27) - `tests/support/study_scans.py`

| Scan | Scope | Fails when | Req. |
|---|---|---|---|
| Network imports | all `src/` and `scripts/` | `urllib.request`, `http.client`, `socket`, `ssl`, `requests`, `httpx`, `urllib3`, `aiohttp` appear outside `scripts/fetch_study.py` and `scripts/download_dices.py` | R15.2, R15.3 |
| AI libraries | all code | an import of `openai`, `anthropic`, `google.generativeai`, `google.genai` or similar | R15.1 |
| `.env` and keys | new modules | reads of `.env`, `dotenv` import, key-like strings | R15.7 |
| Held-out folder | new files | the folder name (built from two parts in the test, as `test_project_hygiene` does) or its path | R15.4, R15.5, R15.10 |
| Research module | `scan_operational_code` (with the one amended constant of C2, waiting for G8) plus a study scan in `tests/support/study_scans.py` over operational source (everything under `src/annotation_autopsy` except `research/`) | any import of `annotation_autopsy.research` (AST: absolute, relative, from-import); the function name `read_study_attributes`; the module name `study_attributes` as an import target; `read_demographics`; the DICES stem `dices350_demographics_research_only`; the study file-name pattern `_attributes_research_only.csv` (that is `<dataset_id>_attributes_research_only.csv`); the text `research_only.csv`. The bare word and the Field_Class literal `"research_only"` are NOT flagged. THIS IS A CODE-REFERENCE SCAN, NOT RUNTIME ACCESS CONTROL: it finds names and imports written in source and cannot stop a person or a script from opening the file or see a path built at run time. The runtime protection is the R5.12 tests (pipeline output identical with the file present or absent, the loader never reading the file) and the rule that the loader receives the file path from a script and only writes | R5.9, R5.10 |
| Image libraries | whole tree: `src/`, `scripts/`, `tests/` | import of `PIL`, `cv2`, `imageio`, `skimage`, `pytesseract`, `wand`, `pyvips`, `easyocr` | R15.8, R15.11, R23.18, R23.29 |
| Archive libraries | modules that read archives | an import other than `tarfile` | R15.9, R23.23 |
| Generation records | all `src/` | the record file names outside `paths.py` and `records.py`; `read_record` imported outside `generation.py` and `splitting_input.py` | R12.24, R12.27 |
| Simulator isolation | `simulation/` | imports of real loaders, a path under `data/raw/` or a study processed folder | R13.14 |
| Core and Video_Test | core modules | any import of `simulation.video` | R19.1 |
| Timing columns | all `src/` | timing column names outside `tables.py`, `loader.py`, `timing.py` | R7, D15 |
| Writers of governed documents | all code | any open for writing of NOTICE, README, steering files, `dataset_record.json`, or `structure.md` | R1.9, R18 |

The scans are syntax-tree and text scans. A path built at run time cannot be found this way, so runtime tests cover that gap (as in the DICES separation tests).

### C15. Parquet reader - proposal only (R24, gate G2)

`parquet.py` is not created until the owner approves a library and an exact version (R24.2). The reader would read the schema first and check field names against the mapping before any table (R24.3), stream batches, and convert every value to text without loss: integers with `str`, floats with `repr` (shortest round-trip text), decimals and timestamps with their exact ISO or decimal text, and refuse bytes or any lossy conversion naming field and value (R24.4). It does not use `pandas.read_parquet`, because that gives no schema-first check or text guarantee. It opens no network connection and never touches the Raw_File (R24.6).

| Option | Trade-offs (to be verified by the owner before approval) |
|---|---|
| A reader library with a batch iterator and a schema API (for example pyarrow) | Mature, streams by batch, exposes the schema without reading data. Large binary dependency. Whether a wheel exists for Python 3.13 and works with the pinned pandas is not verified here. |
| A pure-Python or lighter reader (for example fastparquet) | Smaller, reads by row group. Fewer maintainers, different type handling, and it needs more care for text conversion. Compatibility with Python 3.13 is not verified here. |
| Standard library only | Not realistic. No Parquet decoder exists in the standard library. |

If a library is approved, these existing tests need an amendment (conflict C3): `tests/test_project_hygiene.py::test_no_pyarrow_import` (if the chosen library is pyarrow, allow its import in `ingest/study/parquet.py` and the fixture builder only), and `::test_requirements_pins_are_exact_and_match_imports`, which asserts the exact pin set `{pandas, pytest, hypothesis, pydantic}`. `tests/support/pins.py` `IMPORT_TO_DISTRIBUTION` needs an entry only if the import name differs from the distribution name, because an unknown import keeps its own name. `requirements.txt` gets one exact pin, `.kiro/steering/tech.md` is edited only after an approval message (R24.2), and `scripts/make_lock.py` regenerates and verifies the lock (R14.8). Everything else is built without it and the Measuring Hate Speech loader is blocked.

### C16. Approval-gated documents (R18)

No script writes NOTICE, README, `structure.md`, steering files or a Licence_Entry status. NOTICE drafts for each `confirmed` dataset are shown in chat first (source, Revision, licence, attribution, changes made) and entered only after approval. The existing DICES NOTICE section is kept byte-for-byte; a test compares the DICES section against its committed text (R18.8).

## Data Models

All committed JSON is UTF-8 without BOM, LF, 2-space indent, `sort_keys=True`, trailing newline. All CSV is UTF-8 without BOM, LF row terminators, written with `csv.QUOTE_NOTNULL` (D7). Path placeholders: `<id>` is the Dataset_ID, `<pv>` a Plan_Version (`sampling-v1`, `split-v1`).

### Committed documents (`data/study_datasets/<id>/`)

| File | Key fields (not a full schema; the pydantic models in `docs.py` are the schema) |
|---|---|
| `dataset_record.json` | `dataset_id`, `revision`, `release_date{value,source}`, `collection_period`, `instructions{kind,summary,sources[]}`, `annotators{description,reported_count,source}`, `uncertainties[{id,item,text,acknowledged{on,by}|null}]`, `author_figures[{figure_id,value,unit,version,author_source,definition_status}]`, `licence_entries[LicenceEntry]`, `human_reasons{state,source}`, `worker_id_basis{author_source,location,pseudonymous,licence_entry,route,owner_approval|null}`, `timing[TimingMeaning]`, `missing_reasons[]`, `required_output_labels[]`, `strata_forbidden[]`, dataset sections (`helpsteer3.released_subset`, `privacyalign.gold_definition`, `privacyalign.author_split`, `mobilejudgebench.screenshots`, `measuring_hate_speech.counts`) |
| `scope_decision.json` | `scope_version`, `source_type`, `files[{path,role,group,format,delimiter,licence_entries[],approval_required_for_download,approval|null,reason}]`, `audio_policy` (CrowdSpeech) |
| `pin_file.json` | `pin_version`, `scope_version`, `status`, `revision_kind`, `revision`, `manifest_format`, `revision_note`, `capture{}`, `approval{}`, `entries[]` (full format under "Pin_File format") |
| `field_mapping.md` | one `## Group: <group_id>` section per file group with one table, plus `## Tables` listing linked tables and their grain |
| `plans/<pv>/<pv>.json` | sampling plan or split plan (below) |
| `plans/<pv>/hash_record.json`, `split_generation_record.json`, `sample_generation_record.json` | generation records (below). Fixed names, nothing deeper |

### Pin_File format (R3.4, R3.15 to R3.26)

```json
{
  "pin_version": "pin-v1",
  "scope_version": "scope-v1",
  "status": "proposed",
  "revision_kind": "content_pinned",
  "revision": "content-sha256:<64 lowercase hex>",
  "manifest_format": "snapshot-manifest-v1",
  "revision_note": "Project snapshot captured by this project. Not an official release or a version published by the dataset authors.",
  "capture": {"captured_at_utc": "<UTC time>", "tool_revision": "<git revision>", "captured_by": "<person>"},
  "approval": {"by": null, "date": null, "approved_revision": null, "confirmed_query_urls": []},
  "entries": [
    {"path": "<Canonical_Path>", "url": "<exact source URL>", "size": 0,
     "sha256": "<64 lowercase hex>", "sha256_label": "computed_by_download",
     "identifiers": [{"type": "lfs_sha256", "value": "<hex>"}], "unclassified": [{"kind": "etag", "value": "<text>"}],
     "url_check": "no_query", "revision": "content-sha256:<same value as the top level>"}
  ]
}
```

Rules:

- `revision_kind` is `commit` (full Hugging Face or GitHub commit hash), `doi` (Zenodo version DOI) or `content_pinned`. `revision` is the exact dataset-level Revision string. `manifest_format` appears only for `content_pinned`, with the value `snapshot-manifest-v1`. `revision_note` is required for `content_pinned` and states the snapshot wording of R3.15.
- `capture` is provenance. It is NEVER part of the digest (R3.20): a changed `captured_at_utc`, `tool_revision` or `captured_by` leaves the Revision unchanged.
- `approval.approved_revision` is the Revision string the owner approved. `confirmed_query_urls` lists every URL whose `url_check` is `query_confirmed_by_owner`. While `status` is `proposed`, `by`, `date` and `approved_revision` stay null. An `approved` Pin_File needs all of them.
- Per entry: `path` is the Canonical_Path (R3.9), `url` the exact URL, `size` the observed byte count, `sha256` 64 lowercase hex with `sha256_label` (`computed_by_download` for every entry of a `content_pinned` Pin_File), `identifiers` the typed Pin_Identifiers, `unclassified` host values (ETag, MD5) that are never a SHA-256, and `url_check` one of `no_query`, `query_confirmed_by_owner`, `token_suspected` (a Pin_File with `token_suspected` is never written).

**Rule R3.4 in one paragraph.** R3.4 asks for the Revision of every collected file. Every entry therefore carries the SAME dataset-level Revision, repeated on purpose and forced equal to the top-level `revision` by `check_pin_file`, plus its own path, size and SHA-256. The entry alone says which snapshot it belongs to and what its own bytes must be. The per-entry `revision` is NOT an input of the manifest, so there is no circularity: the manifest is built only from each entry's `path`, `url`, `size` and `sha256`.

**Manifest is a projection, not a second file.** The Snapshot_Manifest is not stored separately. It is rebuilt from the entries every time (single source of truth, no copy that can drift). "The manifest is present" in R3.26 is read as: every Pin_File entry has all four manifest fields (`path`, `url`, `size`, `sha256`), so the manifest can be rebuilt, and each Pin_File entry carries `sha256_label` `computed_by_download` (the label is on the Pin_File entry only; a manifest entry has exactly the four fields, R3.17 and R3.18). This reading (S6) was accepted as designed by the owner.

### Snapshot_Manifest canonical encoding (R3.17 to R3.19, `ingest/study/snapshot.py`)

One exact method, written as code:

```python
def manifest_bytes(entries: Sequence[ManifestEntry]) -> bytes:
    """Canonical bytes of a Snapshot_Manifest; raises ManifestError naming the path on a duplicate or non-canonical path."""
    # validate each path with canonical_path() and each URL for lone surrogates (rule "lone_surrogate", S2), reject duplicates; then:
    ordered = sorted(entries, key=lambda e: e["path"].encode("utf-8"))   # sort_keys does not sort lists
    manifest = {"entries": [{"path": e["path"], "sha256": e["sha256"], "size": e["size"], "url": e["url"]} for e in ordered],
                "format": "snapshot-manifest-v1"}
    return json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
```

- The Revision is `"content-sha256:" + hashlib.sha256(manifest_bytes(entries)).hexdigest()` (`content_revision`). `check_revision(entries, expected) -> str | None` returns a problem text naming expected and recomputed values.
- No Unicode normalisation: paths and URLs are used byte for byte as given. No trailing newline, no BOM. Top-level keys are exactly `entries` and `format`, and each entry has exactly `path`, `sha256`, `size`, `url`. `size` is a plain integer (a `bool` or a negative value is rejected), `sha256` is 64 lowercase hex.
- `canonical_path(path)` rejects (naming the path and the rule) every case of `canonical_path_problems` (see "Path safety" in C2): empty text, a leading `/` or `./`, a backslash, a drive-qualified or UNC path, an empty, `.` or `..` segment, reserved characters and control characters, reserved device names, a segment ending in a space or a dot, and text that cannot be encoded as UTF-8 (a lone surrogate, rule `lone_surrogate`, reported in escaped form, S2). Case is preserved. A duplicate Canonical_Path is rejected by exact string equality, and `check_path_set` additionally rejects case-folded collisions and file/directory conflicts.

**Fixed golden example.** The bytes and hash below must never change. They are tested by `tests/study/test_snapshot_manifest.py::test_golden_manifest`. Input entries (synthetic, host `example.invalid`): path `data/a.csv`, file bytes `abc`, url `https://example.invalid/data/a.csv`; path `data/b.csv`, bytes `def`, url `https://example.invalid/data/b.csv`; path `data/` + U+00E9 + `.csv` (e-acute, precomposed, UTF-8 bytes C3 A9), bytes `ghi`, url `https://example.invalid/data/%C3%A9.csv`. Fed in any order, the canonical manifest text is exactly this single line (the character in the third path is the single precomposed U+00E9, not `e` plus a combining accent):

```text
{"entries":[{"path":"data/a.csv","sha256":"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad","size":3,"url":"https://example.invalid/data/a.csv"},{"path":"data/b.csv","sha256":"cb8379ac2098aa165029e3938a51da0bcecfc008fd6795f401178647f96c5b34","size":3,"url":"https://example.invalid/data/b.csv"},{"path":"data/é.csv","sha256":"50ae61e841fac4e8f9e40baf2ad36ec868922ea48368c18f9535e47db56dd7fb","size":3,"url":"https://example.invalid/data/%C3%A9.csv"}],"format":"snapshot-manifest-v1"}
```

Length: 501 UTF-8 bytes (500 characters).
SHA-256: `d16fee7de12ab803cdcfa0e2865a3e1f19c9ffbd9ff94f5edf979bcc9051819d`
Revision: `content-sha256:d16fee7de12ab803cdcfa0e2865a3e1f19c9ffbd9ff94f5edf979bcc9051819d`

The same golden test also checks: with `ensure_ascii=True` the bytes differ (SHA-256 `cd300e09a1973e89a7e6104835ffec746f0fea1d56422c59e41b33093ecd9a7f`, so the flag is part of the contract); NFD input for the third path (`e` plus U+0301) gives a different manifest (no normalisation); a changed capture date leaves the Revision unchanged; a changed byte, size, path or URL changes it; the Revision string is absent from the manifest bytes.

Change policy: a different output for this example is a change of format. It needs a new `format` value (for example `snapshot-manifest-v2`); the Revision keeps its `content-sha256:` prefix and its hash changes naturally with the new bytes. The golden constants are never edited silently, and they live in the test, not in `src/`.

### Field_Mapping file format

Field_Mapping table columns, in order: `source_column`, `internal_name`, `field_class`, `target`, `derived`, `source_location`, `missing_codes`, `missing_code_source`, `marker`, `note`. `missing_codes` is a JSON array of strings, written with `\u007c` for a pipe character. `target` is one of `shared.<field>`, `linked.<table>`, `model_eval.<field>`, `model_expl.<field>`, `model_input.<field>`, `research`, `dropped`.

### Plans

```json
{"plan_kind": "sampling", "plan_version": "sampling-v1", "dataset_id": "<id>", "method": "sha256-order-v1",
 "task_sample": {"seed": 0, "sample_size": 0, "strata_fields": ["task_type"], "eligible_rule": {"require_fields": []},
                 "allocation": "equal", "development_splits": []},
 "worker_sample": {"seed": 0, "per_group": {"low": 0, "medium": 0, "high": 0}},
 "volume_group_rule": {"kind": "terciles", "low_max": null, "medium_max": null, "tie_rule": "boundary_value_to_lower_group"},
 "final_comparison_sample": {"enabled": false, "final_splits": []}}
```

```json
{"plan_kind": "split", "plan_version": "split-v1", "dataset_id": "<id>", "method": "sha256-order-v1", "seed": 0,
 "sampling_plan_version": "sampling-v1", "volume_group_rule": {"kind": "terciles", "tie_rule": "boundary_value_to_lower_group"},
 "odd_count_rule": "first_odd_group_extra_to_development_then_alternate"}
```

Numbers shown as 0 are placeholders. Every parameter value is an owner decision before generation (gate G13).

### Generated files (version folders, R12.21, R20.25)

| File | Folder | Content |
|---|---|---|
| `task_sample.json` | `data/samples/<id>/<pv>/` (committed, both routes) | `dataset_id`, `plan_version`, `plan_sha256`, `seed`, `method`, `allocation`, `shortfalls`, `tasks[{task_id,stratum,has_human_reason[,author_split]}]` sorted by stratum then id. No text, no label, no time |
| `final_comparison_sample.json` | same | `items[{task_id,author_split,has_human_reason}]` in source order, plus the same header fields and both counts |
| `worker_counts.json` | route folder | header (`dataset_id`, plan version and SHA-256, seed, method) and `rows[[worker_id_text, task_count], ...]` sorted by text. No time |
| `worker_sample.json` | route folder | same header and `rows[[worker_id_text, group, task_count], ...]` |
| `worker_split.json` | route folder of the split plan | header, SHA-256 of the Worker_Count_File, `group_sizes`, the R20.18 row counts, and `groups{development[], evaluation[]}` of exact worker ID texts |
| `counts.json` | `data/samples/<id>/<pv>/` | stratum and group sizes only, no worker ID |

"Route folder" is `data/processed/<id>/<pv>/` (Hash_Only_Route, gitignored) or, on the Committed_ID_Route, `data/samples/<id>/<pv>/` for sample and count files and `data/cohorts/<id>/<pv>/` for the split. All of these are byte-reproducible: they hold no time and no revision (D6).

Generation record shape, identical for the three file names: `{"schema_version":1,"dataset_id","plan_version","plan_sha256","generation_base_revision","generated_at_utc","entries":[{"file","sha256","seed"}]}`. `hash_record.json` covers worker-ID files only. `sample_generation_record.json` covers `task_sample.json` and `final_comparison_sample.json`. These records and the Evidence_Summary are the only files that hold a time or a revision. DICES: `data/cohorts/dices350_worker_split.json` and `dices350_split_generation_record.json` (method, seed, cohort-file SHA-256, revision, time, file SHA-256).

### Processed tables (`data/processed/<id>/`, gitignored, byte-reproducible)

| Table | Columns |
|---|---|
| `shared_table.csv` (R6.1) | `dataset_id`, `dataset_version`, `worker_id`, `task_id`, `task_type`, `instructions_ref`, `human_response`, `label_type`, `label_value`, `reason`, `timing_value`, `timing_unit`, `timing_meaning`, `original_record_id`, `original_field_names` (JSON object text, keys `human_response`, `label_value`, `reason`, `timing_value`, sorted, only the mapped ones) |
| `linked_<table>.csv` | `dataset_id` plus `original_record_id` (record grain) or `task_id` (task grain), then the mapped columns in mapping order. Shared_Record_Key is `(dataset_id, original_record_id)` |
| `model_evaluation.csv` | `dataset_id`, `evaluation_id`, `model_id`, `source_file`, `task_id`, then mapped `model_eval.*` columns |
| `model_explanation.csv` | `dataset_id`, `explanation_id`, `model_id`, `source_file`, `task_id`, `tied_to` (`task` or `response`), `response_ref`, `explanation_text`, `original_field_names` |
| research-only attribute file | `dataset_id`, `worker_id`, then the mapped research columns. File name pattern (design proposal, the owner can change it at G8 approval): `<dataset_id>_attributes_research_only.csv` in `data/processed/<dataset_id>/`. The name is built in the script, not in `src/`, so the scans can check the real name. Read only by `read_study_attributes` (header must equal `dataset_id`, `worker_id` plus the expected columns) |
| `load_checks.json` | `schema_version`, `dataset_id`, `source_files[{path,sha256}]`, `checks[]`, `markers`, `element_counts`, `counts` (R20.18) |
| `validation_report.json` and `.md` | all checks with details and `warnings`, no times |

Missing_Value representation (D7, R6.6, R6.7):

| Stored value | In memory | In CSV |
|---|---|---|
| Missing_Value | `None` | unquoted empty field |
| Empty text | `""` | `""` |
| Number zero as text | `"0"` | `"0"` |
| Text `NA` | `"NA"` | `"NA"` |
| Whitespace-only or `" na "` | exact text | exact text, quoted |

### Byte-reproducible and timed files

| Holds a time or revision | Everything else |
|---|---|
| Evidence_Summary, the three generation records, the DICES Split_Generation_Record, `.provenance.json` files in `data/raw/` (retrieval time) | Shared and Linked tables, model tables, research-only file, load checks, validation report, plan-governed sample, count and split files, simulated output |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Each property is one hypothesis test (profile `dices`, 100 examples, derandomized) tagged `# Feature: study-datasets-collection, Property N: <title>`. Items that are example or integration tests (Dataset_Record contents, structure documents, approval flow, Parquet fixtures, real-data tests) are listed under Testing Strategy.

### Property 1: Licence gate refuses unless every covering entry is a complete confirmed entry
For any Dataset_Record, Scope_Decision and file list (random statuses, missing fields, overlapping entries, uncovered files, missing or unparseable record), `gate_files` returns a refusal for exactly the files with an uncovered, incomplete or non-confirmed covering entry, and the injected fetch is never called on a refused request.
**Validates: Requirements 1.3, 1.4, 1.5, 1.7, 1.8, 1.10, 1.12**

### Property 2: Pin route is decided per file
For any identifier list mixing the four types and unclassified host values, `decide_pin_route` returns `published_sha256` only when a 64-hex `lfs_sha256` or `author_sha256_file` value and a size exist, never puts a `git_blob_id`, `xet_hash` or unclassified value into the SHA-256 field, and `check_pin_file` rejects any non-immutable Revision or entry lacking URL, size or SHA-256.
**Validates: Requirements 3.4, 3.5, 3.6, 3.12, 3.13, 3.14**

### Property 3: Verified storage or no change
For any byte string, chunking and corruption, `download_one` stores the received bytes unchanged exactly when size and SHA-256 match the pin, and otherwise leaves the destination folder as before with no temp file. An existing file is verified, never fetched again and never replaced.
**Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.13, 4.14**

### Property 4: Missing_Value round trip
For any table whose cells are None, empty text, whitespace-only text, `NA`, `0`, `" na "` or arbitrary text including quotes, commas, CR and LF, writing and reading it with the study table writer and reader returns an equal table with None in the same cells.
**Validates: Requirements 6.6, 6.7, 6.10, 9.4**

### Property 5: Missing codes convert exactly
For any cell text and any list of documented codes, `apply_missing_code` returns None if and only if the cell equals a code exactly (case, spaces and all). Every other text, including `NA`, empty and whitespace-only, is returned unchanged, and `is_usable_worker_id` is false only for None, empty and whitespace-only values.
**Validates: Requirements 5.15, 5.16, 9.4, 9.11, 20.19**

### Property 6: Text-only loading preserves cells
For any records with arbitrary text cells (leading zeros, spaces, quotes, embedded CRLF) in CSV with LF or CRLF terminators and in TSV, the loader returns every non-empty cell exactly, preserves row count and order, and never changes the raw bytes.
**Validates: Requirements 6.11, 9.1, 9.4, 9.5, 9.9**

### Property 7: Header and mapping completeness
For any header and mapping, a duplicate, missing or unknown column makes the loader fail naming each column, before any row is loaded and with no table written.
**Validates: Requirements 5.3, 9.1, 9.2, 9.10**

### Property 8: Field_Mapping rules
For any generated mapping, `read_study_mapping` accepts it only if every column has one class and one derived value, derived columns are not `shared` and not label or model-input targets, dropped columns carry a reason, and every column has a Missing_Code_Note. A render-then-parse round trip returns the same mapping.
**Validates: Requirements 5.1, 5.2, 5.5, 5.15, 25.15**

### Property 9: Demographic fields never leave the research-only file
For any fixture with marker values in every research-only column, no marker appears in any shared, linked, model, sample, split, report or evidence output, and two runs on separate output roots, with and without the research-only file, give byte-identical outputs.
**Validates: Requirements 5.6, 5.8, 5.11, 5.12**

### Property 10: Demographic vocabulary is annotator-scoped
For any column name built from a prefix and an attribute word, the vocabulary flags it if and only if the prefix is an annotator-type prefix (`annotator_race` flagged, `target_race` not), and any flagged column must be research-only in the mapping.
**Validates: Requirements 5.4, 5.13**

### Property 11: Worker_Keys never merge across datasets
For any two datasets that share worker ID strings, every output keeps distinct Worker_Keys, no count or join merges them, and IDs are stored exactly as read (no trim, case change or re-encoding).
**Validates: Requirements 6.4, 6.5, 14.11, 14.18**

### Property 12: Model rows are never workers
For any fixture with model evaluation and explanation files (including `corresponding_annotator_id`), no model identifier or annotator reference is a Worker_Key, the shared row count equals the human source rows, and no model text appears in the reason field.
**Validates: Requirements 8.1, 8.2, 8.3, 8.5, 21.4, 21.5, 21.6, 21.8**

### Property 13: Timing is never pooled
For any rows from several datasets or meanings, `timing_series` raises `MixedTimingError`. For any fixture with only submission or content timestamps, no timing value is produced. For any dataset without a declared timing meaning, all three timing fields are Missing_Values.
**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.7, 7.8**

### Property 14: Check status function
For any figure list, observation, definition status and acknowledgement state, `status_for` returns `not_verifiable` without a figure or with `definition_unchecked`, `pass` on equality, `reported_difference` on a difference with a dated and named acknowledgement, and `fail` otherwise. Two differing author values give two results.
**Validates: Requirements 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.19**

### Property 15: Evidence_Summary holds summary values only
For any run on a fixture with sentinel row text, worker IDs, demographic values and row ids, the Evidence_Summary and its Markdown contain none of them, every `expected` and `observed` passes `is_study_summary_value`, a run with any `fail` writes nothing, and the Markdown equals the rendering of the JSON.
**Validates: Requirements 10.12, 10.13, 10.14, 10.15, 10.16**

### Property 16: Task_Sample is eligible, unique, planned and deterministic
For any table and plan, the same inputs give the same Task_Sample, every selected task is eligible and appears once, each stratum has the planned count or a reported shortfall, no stratum borrows from another, and no stratum is defined from a research-only or forbidden field.
**Validates: Requirements 11.2, 11.4, 11.5, 11.6, 11.9, 11.10, 25.9**

### Property 17: Volume groups and Worker_Sample
For any task counts (including all-equal and boundary ties), every Worker_Key is in exactly one Volume_Group, rows without a Usable_Worker_ID are excluded and counted, the Worker_Sample has the planned number per group or a reported shortfall, includes all eligible tasks of each selected worker, and is identical across runs.
**Validates: Requirements 12.3, 12.4, 12.7, 12.11, 12.12, 12.15**

### Property 18: Dataset worker split is a balanced partition
For any counts and seed, every Worker_Key is in exactly one group, the two groups differ by at most one within each Volume_Group, the odd-count rule is applied as written, all rows of a worker follow its group, and the result is identical across runs and equal-count inputs.
**Validates: Requirements 20.4, 20.6, 20.7, 20.16, 20.17, 20.19**

### Property 19: DICES split is a cohort-stratified partition
For any two cohorts and seed, the split is a partition of their union with per-cohort sizes differing by at most one when the development size is the floor half, it is identical across runs, and with the real sizes it gives 52 and 52 for `retained_104` and 9 and 10 for `removed_19`.
**Validates: Requirements 16.3, 16.4, 16.5, 16.9, 16.10**

### Property 20: Generation guard
For any porcelain output with modified, staged, deleted, renamed, untracked and ignored paths, `guarded_changes` returns exactly the paths in the guarded set except records at their exact Generation_Record_Path with status untracked, added or modified. Record-like names at other paths, plan files, deleted records and other datasets' behave as specified, and the DICES guard has no exemption.
**Validates: Requirements 11.12, 11.14, 12.19, 12.20, 12.23, 16.13, 16.14, 20.23, 20.24**

### Property 21: Records never change generated data
For any plan and fixture, generated data files are byte-identical whether the generation records are absent, present or altered (time, SHA-256, extra entries), with only the Worker_Count_File entry kept correct for the splitter. A wrong or missing stored SHA-256 stops the splitter before any write.
**Validates: Requirements 12.24, 12.27, 20.28, 20.30**

### Property 22: Generators are independent and never overwrite
For any plan version and either execution order of the task-sample and worker-file generators, both succeed, a normal rerun of a generator is refused naming only its own existing paths, and neither generator changes, replaces or refuses on the other's files or record (compared byte for byte), under both routes.
**Validates: Requirements 11.13, 12.25, 12.28, 20.24**

### Property 23: Verification rerun is read-only and exact
For any generated plan version, the rerun reports a match for every file, writes only to a temporary folder that is deleted afterwards, leaves every repository file byte-identical, and reports a mismatch naming file, expected and observed SHA-256 when a data file is altered. It reaches this result whether or not the records are committed.
**Validates: Requirements 12.26, 14.13, 14.17, 20.15, 20.22**

### Property 24: Plan versions are retained
For any first and second plan version, every file of the first (plan, data files, records, hash-only files) is byte-identical after the second is generated and stays at its own version path, and no non-governed table is in a version folder.
**Validates: Requirements 12.21, 12.22, 20.12, 20.25, 20.26**

### Property 25: Route and worker-ID files
For any combination of Worker_ID_Basis, licence status, redistribution permission and owner approval, the route is Committed_ID_Route only when all are present, otherwise Hash_Only_Route. Under Hash_Only no worker ID is in any committed file, and every Permitted_Worker_ID_File holds only its defined fields and no email-like text.
**Validates: Requirements 2.17, 2.18, 14.10, 14.12, 14.13, 14.16, 14.19**

### Property 26: Simulated workers satisfy their definitions
For any seed and valid plan parameters, every simulated worker satisfies the numeric or rule definition of its pattern, controls satisfy no pattern except listed hard cases, the two groups share no worker and use different seeds, and the same seed gives byte-identical output in separate output roots.
**Validates: Requirements 13.9, 13.13, 13.16, 13.17, 13.18, 13.19**

### Property 27: Simulated records are separable from real records
For any mixed input of real and simulated records, the real-data reader and the simulated-data reader each reject the other kind, naming the record, and a record with an inconsistent label set is rejected by the simulated reader.
**Validates: Requirements 13.4, 13.6, 13.7, 13.12, 19.10**

### Property 28: Video_Test timing rules
For any seed and valid plan, automation-like workers have playback below video length by a shortfall inside the plan range, controls have playback at least the video length, the three fields stay separate, and no playback time is produced from submission times alone.
**Validates: Requirements 19.5, 19.6, 19.7, 19.8, 19.12, 19.13**

### Property 29: Archive reading uses the permit-list
For any synthetic archive with random members (image and non-image, any extension), the loader reads exactly the permitted members of sampled trajectories, no other member is opened or decoded, and no image bytes or paths appear in any output or model input.
**Validates: Requirements 23.12, 23.16, 23.17, 23.19, 23.22, 23.25, 23.26, 23.27**

### Property 30: PrivacyAlign handling
For any fixture, all six preference values are preserved, leak and omission fields stay separate, `gold` counts are reported separately, test items never enter a development sample, the Final_Comparison_Sample holds exactly the test items, and a built Model_Input contains only task information and the two responses in source order, none of the forbidden fields or values.
**Validates: Requirements 25.4, 25.5, 25.7, 25.8, 25.9, 25.14, 25.16, 25.20, 25.21, 25.22, 25.24**

### Property 31: Human reasons and explanations stay apart
For any fixture with a human reason column and a model explanation column, only the human column fills `reason`, `has_human_reason` equals the presence of a non-missing human reason per task, and no flag or model text enters a model input.
**Validates: Requirements 21.1, 21.2, 21.7, 21.8**

### Property 32: Content-pinned Revision reproduces from the entries and nothing else
For any set of entries (random Canonical_Paths including non-ASCII, sizes, SHA-256 values and URLs) given in any order, `manifest_bytes` returns the same canonical bytes (sorted by UTF-8 bytes of the path, keys sorted, no whitespace, no trailing newline, no BOM, non-ASCII unescaped, exactly the keys `entries` and `format`) and `content_revision` returns the same Revision, which equals `content-sha256:` plus the SHA-256 of those bytes and does not appear inside them. Changing a byte of a file (and so its SHA-256), a size, a path or a URL changes the Revision. Changing any capture-block field or per-entry `revision` leaves it unchanged. A duplicate or non-canonical path is rejected naming the path. For any Pin_File whose entries, top-level `revision` or `approval.approved_revision` were altered after approval, or whose `status` is `proposed`, `check_revision` and `check_pin_file` refuse and name the expected and the recomputed value. For any existing verified snapshot folder and any fetch that returns different bytes, a missing file or an error, the folder and its provenance files stay byte-identical, and a capture with a new Revision uses a `raw_root` distinct from every existing snapshot.
**Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**

### Property 33: Canonical paths are Windows-safe and destinations stay inside their root
For any path text (generated from segments that include reserved characters, control characters, device names in any case and with any extension, superscript forms, trailing spaces and dots, backslashes, drive prefixes, empty, `.` and `..` segments, non-ASCII names and lone surrogates), `canonical_path_problems` returns no problem if and only if the path breaks none of the rules of R3.28 to R3.31, gives the same answer on every operating system, and names the path and the rule. For any list of paths, `check_path_set` returns a problem naming both paths for every pair equal after `str.casefold()` per segment and for every file/directory prefix conflict, and the problems of a list are independent of the order of its items. For any list with at least one bad path, `pin_study.py` and `download_study.py` call no fetch and create no directory or file. Any segment of a path, and any URL, that contains a code point in U+D800 to U+DFFF is rejected with the rule `lone_surrogate` and an error that names the path or the URL host and path in escaped form and is itself encodable as UTF-8, while valid astral characters are accepted. For any anchor, destination root and canonical path, and any injected `Inspector`, `safe_destination` returns a path whose real location is inside the real location of the anchor, and refuses (writing nothing and naming the path) when ANY existing component of the chain is a symbolic link, a junction or a reparse point: `data/raw/<id>/`, `snapshots/`, the destination root itself, or any component below it, including a link that points inside the root. For any inspector or `realpath` that fails with an `OSError` other than "not found" on any component, `safe_destination` and `safe_snapshot_rename` fail closed, write nothing and name the path and the reason, and a component that does not exist yet is accepted as missing. For any pending folder and final snapshot path, `safe_snapshot_rename` refuses (leaving the pending folder untouched and every existing snapshot byte-identical, and naming the path) when the final path is a link (refused as a link before the existence check), when the parent `snapshots/` or any existing component from the anchor is a link, when the resolved final path is outside the anchor, or when the pending folder is a link, and reports an existing snapshot folder as "content equals an existing snapshot"; the same check is repeated immediately before the move and the rename. For any repository root and any injected `Inspector`, `ensure_anchor` returns a resolved `data/raw/` that is an ordinary folder whose real location lies inside the real location of the repository root; it refuses (naming the path) when `data/` or `data/raw/` is a symbolic link, junction or other reparse point, when `data/` is missing (it never creates `data/`), and when `data/raw/` resolves outside the repository, and it fails closed on any inspection or resolve error other than "not found". For any repository root in which `data/raw/` is missing, `ensure_anchor` creates it (one non-recursive directory creation, as an ordinary folder, then inspected again under the same rule) if and only if `whole_list_ok` is true; with `whole_list_ok` false, which is the case for every list with a bad path, it creates nothing. The study scripts offer no option, setting or environment variable that points `data/raw/` outside the repository.
**Validates: Requirements 3.28, 3.29, 3.30, 3.31, 3.32, 3.33, 3.34, 3.35, 3.36, 3.37, 3.38, 3.39, 3.40, 3.41**

## Error Handling

| Condition | Behaviour | Exit |
|---|---|---|
| Licence entry not complete `confirmed`, record or scope missing, file uncovered | Refuse before any network call; name dataset, file and each status; write nothing | 3 |
| Pin_File `proposed`, scope version mismatch, non-immutable Revision, missing size or SHA-256, entry Revision different from the top-level one | Refuse download or use; name the entry | 3 |
| `content_pinned`: recomputed Revision differs from `revision` or from `approval.approved_revision`, or a Pin_File entry lacks `path`, `url`, `size` or a SHA-256 with label `computed_by_download` (R3.22, R3.26) | Refuse before any network call; name the entry or the expected and recomputed values | 3 |
| Duplicate or non-canonical path, or a path or URL that cannot be encoded as UTF-8 (a lone surrogate, rule `lone_surrogate`, S2), when building a manifest | Reject the manifest and name the path, or the URL host and path, in escaped form (`ascii()`); no Pin_File written | 2 |
| Unsafe path (R3.28 to R3.31) or case-folded collision or file/directory conflict (R3.33) anywhere in the Scope_Decision `collect` list, at the start of `pin_study.py` or `download_study.py` (R3.34) | Stop before the URL check, any fetch, any directory creation (including `snapshots/.pending-<pin_version>/`) and any file write; name every offending path (both paths for a collision) and the rule; write nothing | 2 (the existing "documents invalid" code) |
| `data/` or `data/raw/` is a symbolic link, junction or other reparse point, or the real location of `data/raw/` is outside the repository, or `data/` is missing, or `data/raw/` is not an ordinary folder after it was created (`ensure_anchor`, R3.36, R3.40); raised by pin-capture and by the Downloader after the whole-list check has passed | Write nothing more (a missing `data/` is never created; `data/raw/` is created only once the whole list has passed, so a failing list leaves it missing); name the path (`data/` for a missing `data/`) and the reason | 3 |
| An inspection or resolve error other than "not found" on `data/` or `data/raw/` in `ensure_anchor` (R3.36, R3.40) | Fail closed: stop, write nothing, name the path and the reason | 3 |
| Any existing component of the chain (`data/raw/<id>/`, `snapshots/`, the destination root itself, or a component below it) is a symbolic link, junction or other reparse point, or the resolved destination is not inside the resolved anchor `data/raw/` (R3.36, R3.37); raised by pin-capture and by the Downloader | Write nothing; delete the temp file; existing verified files stay byte-identical; name the path | 3 |
| A path cannot be inspected or resolved (`PermissionError`, I/O error, `realpath` failure; any `OSError` other than "not found") in `safe_destination` or `safe_snapshot_rename` (R3.36, R3.39) | Fail closed: stop, write nothing, name the path and the reason. Only a component that does not exist yet is accepted as missing | 3 |
| Before the pending-folder rename (and again immediately before its `os.replace`): the final snapshot path or its parent chain is a link, junction or reparse point, the resolved final path is outside the anchor, or the pending folder is a link (R3.39) | Do not rename; the pending folder is left untouched; existing snapshots stay byte-identical; name the path. A link at the final path is refused as a link first | 3 |
| Pin-time URL check gives `token_suspected` (userinfo, or credential-like parameter names) | `capture` stops; the error names host, path and parameter NAMES only, never values; no proposed Pin_File written | 3 |
| A query or fragment URL not listed in `approval.confirmed_query_urls` in an `approved` Pin_File | Refuse use; name the URL host and path | 3 |
| `content_pinned` file missing at the source (HTTP not found) or size or SHA-256 differs from the approved manifest (R3.23) | Refuse; name file, expected and observed; temp file deleted; existing snapshots and provenance byte-identical (R3.24) | 4 |
| `capture` finds `snapshots/<hex>/` already exists as a folder for the new Revision (checked by `safe_snapshot_rename`; an existing link at that path is refused as a link, see above) | Stop and report that the content equals an existing snapshot; do not rename; the pending folder is left untouched | 3 |
| Approval-required file group without recorded approval | Refuse every file of the group; no byte retrieved | 3 |
| Retrieval failure, size or SHA-256 mismatch | Delete temp file, raw folder unchanged, error names file and values or URL | 4 |
| Existing raw file fails verification | Leave it in place, report expected and observed | 4 |
| Header problem, unknown or absent mapped column, duplicate column, bad mapping | No table written; error names each column | 2 |
| Unreadable, empty or missing source; `LoadError` | No partial table; raw file untouched | 2 |
| Inconsistent attribute per Worker_Key | Report key and field names only; no row for that worker; other rows unchanged | reported in checks |
| A check fails | Complete reports still written; no Evidence_Summary change | 1 |
| Publish gate refused (tree dirty, input not verified, revision unreadable) | Print reasons; write nothing to `results/` | 3 |
| Generation guard finds guarded changes, or git cannot run | Refuse; list every path | 3 |
| Owned output path or record already exists | Refuse the whole run; list each path; write nothing | 3 |
| Worker_Count_File missing, changed, or its stored SHA-256 missing | Splitter stops, writes nothing, names file and both hashes or the missing path | 4 |
| Verification rerun mismatch | Report file, expected and observed SHA-256; delete temp folder | 4 |
| Tar format differs from the pinned kind, or a permitted member is unreadable | Stop with archive name, or report a shortfall for that trajectory; never substitute another | 2 |
| Test item would enter a development sample | `SplitLeakError` naming the task | 3 |
| Real record has a simulated label, or simulated record lacks a label | Reader rejects, naming the record | 2 |
| Any failure while writing | Temp files removed, destination unchanged (`write_atomic`); files written earlier in the same generator run are removed | same as cause |

## Testing Strategy

Dual approach: example tests for documents, scripts, gates and fixtures; property tests (hypothesis, already pinned) for the 33 properties above. Property tests use the existing `dices` profile (100 examples) and the `hook` profile (25) from `tests/conftest.py`, with `derandomize=True`. New tests live in `tests/study/` (with `__init__.py` and a `conftest.py` that skips `study_dataset("<id>")` tests when `data/raw/<id>/` is missing, with a visible reason, R14.5), helpers in `tests/support/study_*.py`, fixtures in `tests/fixtures/study_synthetic.py` (R14.3, no copied real strings). Real-data tests carry both the existing `real_data` marker and the dataset marker, so the save hook (`-m "not real_data"`) still excludes them. No test uses the network or a real git command except one marked `git_repo` test, which runs the guard against a temporary repository created with real git to confirm the porcelain assumptions (A4). Every other guard test serves canned porcelain text through the injected `GitRunner`, as `tests/support/pipeline.fake_git` does.

### Rule for "identical output" tests

A normal second run on the same plan version is refused by the no-overwrite rule (R12.25), so a test that expects identical output never performs one. It uses one of three mechanisms:

| Mechanism | What it does |
|---|---|
| A. Pure function twice | Call the pure generator (`draw_task_sample`, `draw_worker_sample`, `split_workers`, `generate_group`) twice in one process on equal inputs and compare the values |
| B. Separate output roots | Run the generator into two `StudyPaths` roots in two temporary folders and compare the files byte for byte |
| C. Verification rerun | Run `verify_generation` against an existing plan version (temp folder, compare with on-disk files and records) |

| Property or requirement | Mechanisms |
|---|---|
| R11.4, R11.9 (Task_Sample) | A for values, B for files |
| R12.11 (Worker_Sample) | A |
| R14.2 (processed tables, all seeded output) | B |
| R16.9, R16.11 (DICES split) | A for values, B for the file, and the idempotent rewrite check on one root |
| R20.16, R20.15 (dataset split) | A for values, C for files |
| R12.18, R14.13, R14.17 (record-backed reproduction) | C |
| R13.9, R19.4 (simulator, Video_Test) | A and B |
| R5.12 (with and without research-only file) | B |
| R12.22, R20.26 (version retention) | one root, version 1 then version 2 (different versions, no same-version rerun) |

### Test groups

| Group | Files (under `tests/study/`) | Kind |
|---|---|---|
| Gate, documents, pins | `test_licence_gate.py`, `test_dataset_records.py`, `test_pinning.py`, `test_scope_pin_files.py` | P1, P2, examples. Includes the real committed `agentrewardbench` record (R1.11) |
| Download | `test_download_study.py` | P3, injected fetch, never the network |
| Snapshot manifest and content-pinned Revision | `test_snapshot_manifest.py` (`test_golden_manifest` plus the property tests and examples below), `test_content_pinned_download.py` (verification and no-overwrite), `test_pin_url_check.py` | P32 and examples, no network, injected fetch, Synthetic_Fixture only (R3.27). `test_golden_manifest` pins the bytes, the SHA-256 and the Revision of the golden example, the `ensure_ascii=True` difference, the NFD difference, and the unchanged Revision for a changed capture date. Property and example cases: input order does not matter; changed byte, size, path or URL changes the Revision; the Revision string is absent from the manifest bytes; duplicate and non-canonical paths and a lone surrogate are rejected naming the path; a manifest entry has exactly the keys `path`, `sha256`, `size` and `url` (no source label), and the label `computed_by_download` is checked on the Pin_File entry only. `test_content_pinned_download.py`: an unapproved Pin_File, a tampered entry, a tampered top-level `revision` and a tampered `approved_revision` are each refused naming expected and recomputed values (R3.22, R3.26); a missing remote file and a content or size mismatch are each refused naming the file (R3.23); a fetch that returns different bytes or fails leaves existing verified files and `.provenance.json` byte-identical (R3.24, R4.3, R4.4, R4.6); a second capture with a new `pin_version` writes a new proposed Pin_File and a snapshot folder distinct from the existing one, and the old folder stays byte-identical (R3.25); a duplicate-content capture stops. `test_pin_url_check.py`: userinfo and credential-like parameter names give `token_suspected` and the error names host, path and parameter names but no value; other queries need `confirmed_query_urls`; a URL is never changed by the check |
| Path safety | `test_canonical_path.py`, `test_path_set.py`, `test_path_containment_fs.py`, `test_anchor.py` | P33, examples, Synthetic_Fixture only, no network, no dataset data (R3.38). `test_canonical_path.py`: pure-function test that runs on every operating system with explicit cases for backslash, drive-qualified, absolute, UNC, empty, `.` and `..` segments, each reserved character, control characters (U+0000, U+001F, U+007F, and U+0080 to U+009F), every reserved device name in upper, lower and mixed case with and without an extension as a file name and as a directory name (including `COM¹.txt`, `COM².txt`, `COM³.txt`, `LPT¹`, `LPT²`, `lpt³`, `CONIN$`, `CONOUT$` and `data/CON/file.csv`), a device name followed by a space before the extension (`CON .txt` and `con .tar.gz`, rejected through the trailing-space strip of R3.30), a trailing space and a trailing dot in a file name and in a directory name, and accepted cases (ordinary names, dots and spaces inside names, `é.csv`). The test imports no `os.path`, `pathlib` or `ntpath` for the checks. `test_canonical_path.py::test_lone_surrogate_rejected` (cross-OS, pure, design rule S2): `"data/\ud800.csv"`, `"data/\udfff"` and a lone surrogate inside a URL are each rejected with the rule `lone_surrogate`; a valid astral character (for example U+1F600) and a valid surrogate pair written as one code point are accepted; the error message names the path or the URL host and path in escaped form and is itself encodable as UTF-8. `test_path_set.py`: case collisions and file/directory conflicts are rejected with both paths named; a whole-list test with a fetch that fails the test when called and spies on `os.makedirs`, `Path.mkdir` and file writes shows that nothing was fetched, created or written when any path in the list is bad, for `pin_study.py` (`list` and `capture`) and `download_study.py` and for every revision kind. `test_path_containment_fs.py`: under `tmp_path`, a symbolic link inside the root that points outside it, a symbolic link used as a directory component, a symbolic link at the final file destination, a link that points to another place inside the root, and, on Windows only, a junction used as a directory component (created for example with `_winapi.CreateJunction`, falling back to a skip), each refused with nothing written outside the root and existing files byte-identical; a link planted before the second check (before `os.replace`) is refused with the temp file deleted. Further cases of R3.38(c), each refused with nothing written outside the trusted anchor, existing files byte-identical and the pending folder untouched: a link at the destination ROOT itself (the snapshot folder is a symbolic link or, on Windows, a junction); a link in the PARENT path of the destination root (`data/raw/<id>/` or `snapshots/` is a link); a link at the FINAL snapshot destination of the pending rename (`snapshots/<revision-hex>` exists as a link, refused as a link before the existence check, and a real existing folder reported as "content equals an existing snapshot"); a link planted at the pending folder. Each of these runs for pin-capture and for the Downloader where both apply. All filesystem tests run only where the operating system supports them and otherwise skip with a visible reason where `os.symlink` or junction creation is unsupported or not permitted (R14.5, R3.38(c)). Cross-OS tests with an injected `Inspector` (R3.38(d), no link creation needed, never skipped): an inspector that raises `PermissionError` for one chain component makes `safe_destination` and `safe_snapshot_rename` refuse, write nothing and name the path and the reason; a patched `_realpath` that raises a generic `OSError` does the same; an inspector that raises `FileNotFoundError` for a component (and everything below it) is accepted as a missing component; an inspector that reports a link at the destination root, at `snapshots/` or at the final snapshot path is refused naming that path. Anchor tests (R3.41). In `test_path_containment_fs.py` (filesystem tests, run only where the operating system supports them, otherwise skipped with a visible reason): `data/` as a symbolic link, and `data/raw/` as a symbolic link or, on Windows, a junction, are each refused by `ensure_anchor` with the path named and nothing written. `test_anchor.py` (cross-OS, with an injected `Inspector` and a spy `make_dir` that records calls, no link creation needed, never skipped): a missing `data/raw/` is created as an ordinary folder with exactly one `make_dir` call only when `whole_list_ok` is true, and is then inspected again under the same rule (a second inspection that reports a link or a non-folder stops the run); with a bad path list (`whole_list_ok=False`) the spy shows no call and `data/raw/` stays missing; a missing `data/` stops the run and names `data/`, and `make_dir` is never called for it; an inspector that raises `PermissionError` (and a patched `_realpath` that raises a generic `OSError`) on `data/` or `data/raw/` fails closed, names the path and the reason, and `make_dir` is not called; a `data/raw/` whose real location is outside the repository root is refused. A scan test (`test_static_scans.py`, or `test_anchor.py`) that reads the study scripts and fails IF one has a `--raw-dir`-style option or an environment variable naming `data/raw/`; a unit test that `ensure_anchor` refuses an external path; a test that the scripts call `check_path_set` first, then `ensure_anchor`, then the URL check and downloads, with a bad list creating nothing |
| Mapping, loading, tables | `test_field_mapping.py`, `test_tabular_loader.py`, `test_tables_missing_values.py`, `test_crlf_and_tsv.py`, `test_archives.py` | P4 to P8, P29. CRLF fixture with an embedded CRLF in a quoted cell is mandatory |
| Separation | `test_study_separation.py` (new file, not an existing one), `test_demographic_vocab.py` | P9, P10, static scans. Vocabulary regression: `annotator_race` flagged, `target_race` not. Scan regression cases (C2): a planted operational module whose only content is `FIELD_CLASSES = ("shared", "linked", "research_only", "dropped")` is NOT flagged by the narrowed DICES scan or by the study scan; a planted module containing `"x_attributes_research_only.csv"` or `"data/processed/dices350_demographics_research_only.csv"` IS flagged; planted modules that name `read_study_attributes`, import `study_attributes`, or name `read_demographics` ARE flagged; an import of the research package is flagged in all import forms (absolute, relative, from-import). These are code-reference scans, not runtime access control; the runtime protection is the R5.12 tests (output identical with the attribute file present or absent, loader never reads it). A unit test of `read_study_attributes` checks the header rule (`dataset_id`, `worker_id`, expected columns) |
| Identity, models, timing | `test_worker_keys.py`, `test_model_rows.py`, `test_timing.py` | P11, P12, P13 (fails if any code path joins or aggregates timing across datasets) |
| Validation | `test_checks_status.py`, `test_study_evidence.py` | P14, P15 plus `test_catalogue_names.py` |
| Samples and splits | `test_sampling.py`, `test_splitting.py`, `test_dices_split.py` | P16 to P19, example for equal counts and odd groups |
| Generation control | `test_guard.py`, `test_records.py`, `test_generation_independence.py`, `test_rerun.py`, `test_version_retention.py`, `test_routes.py` | P20 to P25, run under both routes |
| Simulation | `test_simulator.py`, `test_video_test.py` | P26 to P28 |
| Special sources | `test_privacyalign.py`, `test_human_reasons.py`, `test_helpsteer3_label.py`, `test_goemotions_author_dropped.py` | P30, P31 and examples |
| Project rules | `test_static_scans.py`, `test_notice_and_docs_unchanged.py` | static scans of C14, plus the hashes of `data/demo_guideline/demo_safety_guideline_v1.md` and `dices_field_mapping.md` (R17.4), the DICES NOTICE text (R18.8) and the DICES cohort and evidence files (R17.3) |
| Real data | `test_real_<dataset_id>.py` | `real_data` plus `study_dataset("<id>")`; raw files before and after the pipeline have equal SHA-256 (R4.12) |

The existing DICES suite must pass unchanged (R17.3). After a task, the full suite runs. `scripts/make_lock.py` is run only if gate G2 adds a dependency.

### Existing-test conflicts (R17.3, not decided here)

| ID | Existing test or helper | Conflict | Options |
|---|---|---|---|
| C1 | `tests/test_project_hygiene.py::test_no_network_client_outside_the_downloader` | Allows only `scripts/download_dices.py` to import a network module. New download and pin-capture code needs one. | (a) Amend the allow-list to `{download_dices.py, fetch_study.py}`; only `fetch_study.py` imports `urllib.request`, and `download_study.py` and `pin_study.py` import its fetch function (recommended, one module). (b) Add a separate study hygiene test and leave the DICES test as is; the old test then fails on `fetch_study.py`, so this is not possible. (c) Put study retrieval into `download_dices.py`; this edits a DICES script (not allowed). |
| C2 | `tests/support/separation.py` `FORBIDDEN_TEXT` contains `research_only` | The Field_Class value required by R5 contains that substring, so any operational module that writes the plain literal fails `test_operational_code_never_references_the_research_module_or_file`. | OWNER'S CHOICE, waiting for approval (gate G8): (b) narrow the DICES scan. Exact amendment, one constant in one test-support module. BEFORE: `FORBIDDEN_TEXT = ("dices350_demographics_research_only", "research_only", "annotation_autopsy.research", "read_demographics")`. AFTER: `FORBIDDEN_TEXT = ("dices350_demographics_research_only", "research_only.csv", "annotation_autopsy.research", "read_demographics")`. The AST import scan for `annotation_autopsy.research` is unchanged. No existing test FILE is edited and every existing assertion stays valid: the planted path string `data/processed/dices350_demographics_research_only.csv` still contains the stem and `research_only.csv`; the relative, absolute and from-import cases are still caught by the unchanged AST scan; the `research/` exemption is unchanged. The real file names are checked: DICES `dices350_demographics_research_only.csv`, study `<dataset_id>_attributes_research_only.csv`. The study reader is `read_study_attributes` in `research/study_attributes.py`; the new study scan (`tests/support/study_scans.py`, a new file) checks its name, the module name `study_attributes` as an import target and the study file-name pattern in operational source, and the narrowed DICES constant keeps `read_demographics`. This is a code-reference scan, not runtime access control (D8, C14). Rejected: (a) build the literal from two parts (old D8): keeps the tests unchanged but makes the code hard to read and hides the word from reviewers. (c) Rename the Field_Class value: not allowed by R5. |
| C3 | `test_no_pyarrow_import` and `test_requirements_pins_are_exact_and_match_imports` | The second asserts the exact pin set; a Parquet library breaks both if approved. | Amend only if G2 is approved, as listed in C15. Nothing to amend otherwise. |
| C4 | `tests/support/pins.py` `IMPORT_TO_DISTRIBUTION` | Needs an entry only when an import name differs from its distribution name. | Add the entry if the approved library needs it. |
| C5 | `ingest/evidence.py` and `ingest/publish.py` | DICES-hard-wired (fixed file names, `COMMIT`, `CSV_SOURCE`, two statuses). | No conflict. New `ingest/study/evidence.py` and `publish.py` reuse `is_summary_value`, `dirty_paths`, `write_atomic_pair` and add the four statuses and per-dataset identity. DICES behaviour is unchanged. |

## Scripts

All new scripts add `src/` to `sys.path` as the DICES scripts do and take `--root` (default: repository root; it names the repository root itself, and `data/raw/` is always `<root>/data/raw/`, so it is not a way to point `data/raw/` elsewhere) and `--dataset`. The study scripts have no `--raw-dir`-style option and read no environment variable for `data/raw/`. Exit codes: 0 ok; 1 a validation check failed; 2 input missing or invalid; 3 refused by a gate; 4 verification mismatch.

| Script | Reads | Writes | Exit codes used |
|---|---|---|---|
| `fetch_study.py` | none (library: `default_fetch`, `fetch_text`) | none | no CLI |
| `pin_study.py` (modes `list`, `capture`; first runs `check_path_set` on the complete `collect` list, then `ensure_anchor` (which may create `data/raw/` only after the list has passed), then `check_url_has_no_token` on every selected URL before any capture; no `--raw-dir` option) | documents, listings through gated fetch | proposed `pin_file.json`, `.captured/` files (for `commit` and `doi` datasets in `data/raw/<id>/.captured/`; for `content_pinned` first in `data/raw/<id>/snapshots/.pending-<pin_version>/.captured/`, then renamed with one `os.replace` to `snapshots/<hex>/`, keeping `.captured/` inside it, after `safe_snapshot_rename` has passed twice; `safe_destination` runs for every captured file, R3.36, R3.39) | 0, 2 (invalid or unsafe path or collision in the list, invalid manifest path), 3 (gate refusal, `token_suspected` URL, duplicate snapshot, link or escaping destination), 4 (identifier conflict) |
| `download_study.py` (first runs `check_path_set` on the complete `collect` list, then `ensure_anchor`, then the URL check and downloads; no `--raw-dir` option; `safe_destination(anchor, root, path)` per file before directory creation, before the temporary file is written and again before `os.replace`; fails closed on any inspection error) | documents, approved pin | `raw_root(pin)` (`data/raw/<id>/` or `data/raw/<id>/snapshots/<hex>/`), provenance | 0, 2 (including an unsafe path or collision in the list), 3 (includes a Revision that does not reproduce, a link or an escaping destination), 4 (missing remote file, size or SHA-256 mismatch) |
| `load_study.py` | raw files, mapping | processed tables, research-only file, `load_checks.json` | 0, 2, 3, 4 (raw differs from pin) |
| `validate_study.py` | processed tables, load checks, raw files | validation report; Evidence_Summary on a clean full pass | 0, 1, 2, 3, 4 (as `validate_dices.py`) |
| `sample_study.py` | processed tables, sampling plan | Task_Sample, Final_Comparison_Sample, sample record | 0, 2, 3 |
| `sample_study_workers.py` | processed tables, sampling plan | Worker_Sample, Worker_Count_File, route record | 0, 2, 3 |
| `split_study.py` | Worker_Count_File and its stored SHA-256, split plan | split file, route record | 0, 2, 3, 4 |
| `build_dices_split.py` | `dices350_cohorts.json`, DICES evidence report | DICES split and record | 0, 2, 3 |
| `verify_study_generation.py` | existing outputs and records | nothing (temp folder only) | 0, 3, 4 |
| `simulate_workers.py` | simulation plan | `data/simulated/generated/` | 0, 2 |
| `simulate_video_test.py` (after-core) | video test plan | `data/simulated/generated/` | 0, 2 |

## Dependency and lock notes

- No new dependency for the core work. `pydantic` (already pinned) validates the committed documents. `tarfile`, `csv`, `hashlib`, `json`, `urllib.request`, `subprocess` are standard library.
- `requirements.txt` and `requirements-lock.txt` change only if gate G2 is approved. Then: one exact pin, `scripts/make_lock.py both` in clean environments, and the amendments of conflicts C3 and C4 (R14.7, R14.8, R24.2).
- `pytest.ini` gets one new marker line, `study_dataset(id): needs data/raw/<id>/`. It is not a DICES test file.

## Proposed change to structure.md

PROPOSAL ONLY. `.kiro/steering/structure.md` is not edited by this design. The change needs the owner's explicit approval (R18.5, gate G9). The BEFORE text below is copied from the current file.

Block 1, `ingest/`. BEFORE:
```
│   ├── ingest/          CSV, Label Studio JSON and QC sidecar import; missing-field report;
│   │                    DICES loading and evidence report publishing; study-dataset loading,
│   │                    pins, checks and evidence summary publishing
│   │   └── checks/      data-validation checks and the check catalogue
```
AFTER:
```
│   ├── ingest/          CSV, Label Studio JSON and QC sidecar import; missing-field report;
│   │                    DICES loading and evidence report publishing; study-dataset loading,
│   │                    pins, checks and evidence summary publishing
│   │   ├── checks/      data-validation checks and the check catalogue
│   │   └── study/       study-dataset code: licence gate, pins, downloader, field mapping,
│   │                    loader, samplers, splitter, generation guard and records, with its own
│   │                    checks/ sub-package holding one check catalogue per dataset
```

Block 2, `reference/`. BEFORE:
```
│   ├── reference/       peer and expert statistics (DICES mapping), reason-code parser,
│   │                    aggregation, cohorts
```
AFTER:
```
│   ├── reference/       peer and expert statistics (DICES mapping), reason-code parser,
│   │                    aggregation, cohorts, DICES worker split builder
```

Block 3, `processed/`. BEFORE:
```
│   ├── processed/       working outputs: operational CSV, research-only demographics files,
│   │                    processed/<dataset_id>/ tables, full validation reports, and split and
│   │                    sample files of a dataset whose worker IDs may not be committed (gitignored)
```
AFTER:
```
│   ├── processed/       working outputs: operational CSV, research-only demographics files,
│   │                    processed/<dataset_id>/ tables and full validation reports, and, in
│   │                    processed/<dataset_id>/<plan_version>/, the split, worker sample and
│   │                    worker count files of a dataset whose worker IDs may not be committed
│   │                    (gitignored)
```

Block 4, `cohorts/`. BEFORE:
```
│   ├── cohorts/         committed cohort file dices350_cohorts.json and the worker split files
│   │                    (the DICES split and one split per study dataset)
```
AFTER:
```
│   ├── cohorts/         committed cohort file dices350_cohorts.json, the DICES worker split
│   │                    dices350_worker_split.json and its Split_Generation_Record
│   │                    dices350_split_generation_record.json, all directly in this folder;
│   │                    a study dataset on the Committed_ID_Route has its split in
│   │                    <dataset_id>/<plan_version>/
```

Block 5, `study_datasets/`. BEFORE:
```
│   ├── study_datasets/  committed, one folder per dataset (<dataset_id>/): dataset record, scope
│   │                    decision, pin file, field mapping, sampling plan and split plan
```
AFTER:
```
│   ├── study_datasets/  committed, one folder per dataset (<dataset_id>/): dataset record, scope
│   │                    decision, pin file, field mapping, and plans/<plan_version>/ holding the
│   │                    sampling plan or split plan of that version with its generation records
│   │                    (hash_record.json, split_generation_record.json, sample_generation_record.json)
```

Block 6, `samples/`. BEFORE:
```
│   ├── samples/         committed, one folder per dataset (<dataset_id>/): task sample, worker
│   │                    sample, counts files and the final comparison sample
```
AFTER:
```
│   ├── samples/         committed, one folder per dataset and plan version
│   │                    (<dataset_id>/<plan_version>/): task sample, counts file and the final
│   │                    comparison sample; worker sample and worker counts only on the
│   │                    Committed_ID_Route
```

Block 7, `raw/` (snapshot sub-path, D16). BEFORE:
```
│   ├── raw/             downloaded DICES and study-dataset files (raw/<dataset_id>/) and
│   │                    provenance records (gitignored)
```
AFTER:
```
│   ├── raw/             downloaded DICES and study-dataset files (raw/<dataset_id>/) and
│   │                    provenance records (gitignored); a dataset whose Revision is a
│   │                    content-pinned snapshot keeps each snapshot in
│   │                    raw/<dataset_id>/snapshots/<revision>/
```

Footer. BEFORE:
```
`data/raw/`, `data/processed/` and `data/simulated/generated/` are listed in `.gitignore`. `data/study_datasets/`, `data/samples/` and `data/simulated/plans/` are committed. `results/dices_validation/` and `results/study_datasets_validation/` are committed and must not be listed in `.gitignore`.
```
AFTER (one sentence appended after the existing paragraph):
```
`data/raw/`, `data/processed/` and `data/simulated/generated/` are listed in `.gitignore`. `data/study_datasets/`, `data/samples/` and `data/simulated/plans/` are committed. `results/dices_validation/` and `results/study_datasets_validation/` are committed and must not be listed in `.gitignore`. Generated sample, count and split files of a study dataset live in version folders named after their governing plan version: `data/samples/<dataset_id>/<plan_version>/`, `data/cohorts/<dataset_id>/<plan_version>/` and `data/processed/<dataset_id>/<plan_version>/`. Tables, validation reports and research-only files stay directly in `data/processed/<dataset_id>/`. The DICES split and its record stay directly in `data/cohorts/`.
```

Unchanged: the `scripts/`, `research/` and `simulation/` lines (they already cover the new items), the `data/simulated/` lines and the `tests/` lines. The existing `src/annotation_autopsy/benchmark/` package is not in `structure.md`; it is outside this proposal.

## Gate register

No gate is decided here. For each gate: everything except the gated item is built, and the default applies until the owner decides.

| ID | Decision | Blocks | Default until decided | From |
|---|---|---|---|---|
| G1 | Measuring Hate Speech file: the 2022 root Parquet file or the December 2025 `data/train` file | MHS Scope_Decision file entry, pin, download, mapping and loading | Nothing is chosen or downloaded. Generic reader, checks and synthetic fixtures are built | R3.1, R10.7 |
| G2 | Parquet reader library and exact version (options in C15), with the test amendments C3 and C4 | `parquet.py`, any Parquet loading (MHS), `requirements.txt`, `tech.md`, lock regeneration | No Parquet code and no dependency | R24.1, R24.2, R14.7, R14.8 |
| G3 | JudgmentBench PDF documents: collect them for Stage 4 or not | Collecting the PDFs | Listed as excluded with reason "use in Stage 4 not decided". Adding them later is a new Scope_Decision and Pin_File version | R3.1 |
| G4 | Committed_ID_Route per dataset | Committing any worker ID file of that dataset | Hash_Only_Route. Needs Worker_ID_Basis, a confirmed redistribution licence, owner approval with the R18.9 acknowledgement | R14.13, R18.9, R2.17 |
| G5 | Licence confirmation per Licence_Entry and NOTICE drafts | Every pin read, download and load of that dataset; NOTICE entry | `unconfirmed` (`blocked` for AgentRewardBench) | R1.9, R18.1 to R18.4 |
| G6 | Pin approval per dataset. For a `content_pinned` dataset the approval covers the Content_Pinned_Revision, the `approved_revision` value and the `confirmed_query_urls` (every query or fragment URL confirmed by the owner, and the owner's source check, not verified by the design, that no URL carries a query string or token; the `check_url_has_no_token` gate still runs first, S5). Also: the type for host MD5 or ETag values; whether a size-only HTTP HEAD counts as "file listing" | Use of a pin by the downloader | Pin stays `proposed`; unclassified identifiers kept apart; no HEAD request | R3.7, R3.12, R3.13 |
| G7 | MobileJudgeBench archive total size and sample approval; CrowdSpeech audio | Screenshot archive downloads; audio files | No archive bytes retrieved; audio not collected | R23.8 to R23.10, R3.2, R3.3 |
| G8 | PENDING, WAITING FOR THE OWNER'S APPROVAL: amendments to existing `tests/support` and tests: C1 (network allow-list, `scripts/fetch_study.py`), C2 (one constant in `tests/support/separation.py`: remove `research_only`, add `research_only.csv`), and C3/C4 only with G2. Also the study research-only file name pattern `<dataset_id>_attributes_research_only.csv` and the reader `read_study_attributes` in `research/study_attributes.py`. The new study scan is a code-reference scan, not runtime access control (D8, C14). Nothing here is approved | Committing `scripts/fetch_study.py` (C1); committing `src/annotation_autopsy/ingest/study/classes.py` and any other module that spells the plain literal `"research_only"` (C2); C3 and C4 only with G2 | C2: with the plain literal in `classes.py`, the existing DICES scan test `test_operational_code_never_references_the_research_module_or_file` would FAIL until the C2 amendment is approved and applied. So `classes.py` (and any other module spelling the literal) is written but NOT committed until G8 (C2) is approved, as `scripts/fetch_study.py` waits for C1. Everything that does not spell the literal is built as before. C1: library code and tests with injected fetch are built, the network script waits | R17.3, R15.2 |
| G9 | `structure.md` change as proposed above | Nothing in code; the steering file stays out of date until approved | `structure.md` not edited | R18.5 |
| G10 | PrivacyAlign Freeze_Record (prompt version, rules, model versions, settings) | The final comparison run (a later stage) | Final_Comparison_Sample can be generated; no comparison runs | R25.18 |
| G11 | Documented missing codes per dataset (and the null form for JSON and Parquet, conflict C7) | Finalising each Field_Mapping, so loading that dataset | No code is documented, so no cell is converted to a Missing_Value | R5.15, R9.4 |
| G12 | CLOSED by the owner's decisions. Closed earlier by the amended requirements: the Revision kind of a blob-hosted source, the Content_Pinned_Revision (R3.15 to R3.27), with the encoding of R3.18 fixed by the golden example, and case and Windows-invalid paths (S4, R3.28 to R3.41). SETTLED by the owner: the `format` change policy (S7). RETAINED AS A PIN-TIME GATE, not an open gap: URL tokens and query strings (S5, G6). Owner decisions on the last six items: S1 control-character escaping, S2 non-encodable code points (the requirements state no lone-surrogate rule, so it remains a design rule), S3 NFC/NFD names, S6 the reading of "manifest is present" and S8 the raw snapshot layout are ACCEPTED AS DESIGNED; S9, the check-then-use limitation of the containment checks, is ACCEPTED AS A DOCUMENTED LIMITATION (the guarantees hold in normal use, not during a filesystem race). The `structure.md` change for the S8 layout (block 7 of the proposal) is NOT part of this closure: it stays under G9 as a separate, still pending approval | nothing | n/a | R3.15 to R3.41, R3.5 |
| G13 | Plan parameters per dataset: sample sizes, strata, eligibility rule, per-group worker counts, seeds, volume-group bounds | Any sample or split generation | None generated; plans are not committed | R11.1, R12.1, R20.1 |

## Conflicts and gaps found

| ID | Finding | Where |
|---|---|---|
| C1 to C4 | Existing tests and helpers listed under "Existing-test conflicts" | tests |
| C6 | `Pin_Identifier_Type` allows four values, so a host MD5 or ETag has no type. Design stores it as `unclassified`, never as a pin identifier | R3.4, R3.12 |
| C7 | R6.6 says a Missing_Value arises only from an absent column or a documented code, while R24.4 says a Parquet null stays distinct. Design adds a `SourceNull` documented-code form (JSON `null` is the text `null` unless documented) | R6.6, R24.4, R9.4 |
| C8 | R12.2 says Task_Count is the number of eligible tasks per worker; whether this counts rows or distinct tasks is not stated. Design counts distinct eligible tasks | R12.2 |
| C9 | A blob-hosted source has no Hugging Face, GitHub or Zenodo Revision. The amended requirements add the Content_Pinned_Revision (R3.15 to R3.27) and the design implements it (D16). The conflict is closed for the Revision kind itself. The six remaining items (gaps S1, S2, S3, S6, S8 and S9 below) were decided by the owner (S9 as a documented limitation); S4 is closed, S5 is a pin-time gate, S7 is settled, and gate G12 is closed | R3.5, R3.15 to R3.27 |
| C10 | R16.7 refers to a "recorded hash" of the DICES cohort file without naming where. Design uses `dataset.cohort_file_sha256` in the committed DICES evidence report | R16.7 |
| C11 | R20.3 needs a naming rule so a results file for a Dataset_ID can be found under `experiments/`. Design looks for the Dataset_ID anywhere in a path under `experiments/*/results/`; later experiments must follow it | R20.3 |
| C12 | R12.27 asks a static scan to find any module that "reads the contents" of a record; this cannot be decided for dynamic paths. Design restricts record names and the reader function to whitelisted modules and adds the runtime test of Property 21 | R12.27 |
| C13 | The Field_Mapping needs two columns beyond R5.1 (`target`, `marker`) and the `model_input` target to implement R7.3, R25.15 and R25.20 | R5.1 |
| C14 | R4.10 says the downloader uses only the standard library; document parsing needs pydantic. Design limits the standard-library rule to `fetch_study.py` and `download.py` and passes plain dataclasses to them | R4.10 |
| C15 | R23.29 scopes the image-library scan to the "whole MobileJudgeBench pipeline"; design scans the whole tree, which is stricter | R15.8, R23.29 |
| C16 | R3.4 asks for the Revision "for every collected file" while the Snapshot_Manifest (R3.17, R3.19) has no Revision. Design repeats the dataset-level Revision in every Pin_File entry, forces it equal to the top-level value, and keeps it out of the manifest | R3.4, R3.17, R3.19 |
| C17 | The raw folder for a snapshot, `data/raw/<id>/snapshots/<revision hex>/`, is not named by R3.25 (it says only "a path distinct from the existing snapshot") and R3.9 keeps the original relative path. Design keeps the Canonical_Path inside the snapshot folder. It touches `structure.md` (block 7 of the proposal) | R3.9, R3.25 |

### Open gaps in R3.18 and the content-pinned rules

S4 is closed, S5 is a retained pin-time gate and S7 is settled by the owner. The owner has decided the rest (gate G12 is closed): S1, S2, S3, S6 and S8 are accepted as designed, and S9 is accepted as a documented limitation. No design rule below adds a rejection that a requirement does not state, except where marked.

| ID | Gap | What the design does | Owner decision |
|---|---|---|---|
| S1 | R3.18 does not say how control characters, quotes, backslash, DEL (U+007F) and U+2028/U+2029 are escaped | The exact method fixes it: `json.dumps(..., ensure_ascii=False)` escapes quotes, backslash and control characters below U+0020 as JSON requires, and writes DEL, U+2028 and U+2029 as raw UTF-8. The golden example does not cover these characters | ACCEPTED AS DESIGNED BY THE OWNER: the exact method is the definition |
| S2 | R3.18 does not say what happens with a code point that cannot be encoded as UTF-8 (a lone surrogate) in a path or URL. The requirements do not state this rule, so it remains a design rule, accepted by the owner (G12) | DESIGN RULE `lone_surrogate`: any segment of a path, and any URL, that contains a code point in U+D800 to U+DFFF is rejected by `canonical_path_problems` and by `manifest_bytes` and the URL check, with an error that names the path, or the URL host and path, in ESCAPED form (`ascii()` or `unicode_escape`), because such text cannot be printed or encoded as UTF-8. The error message itself is always UTF-8-encodable. A valid astral character (for example U+1F600) is accepted. Test: `test_canonical_path.py::test_lone_surrogate_rejected` (cross-OS, pure; see "Path safety" in the Testing Strategy) | ACCEPTED AS DESIGNED BY THE OWNER: the rejection stays. The requirements state no lone-surrogate rule, so it remains a design rule |
| S3 | No Unicode normalisation (paths and URLs are used byte for byte), so NFC and NFD spellings of one name are two entries and the duplicate check of R3.18 does not catch them | Two entries are kept as written. The golden test shows that NFD gives a different manifest | ACCEPTED AS DESIGNED BY THE OWNER: no normalisation |
| S4 | CLOSED by the amended requirements R3.28 to R3.38 (Windows path safety, whole-list pre-check, case-folded collisions, containment of the destination, tests). Before: a Canonical_Path could collide by case or be a name Windows cannot create | Implemented as `canonical_path_problems`, `canonical_path`, `check_path_set`, `safe_destination` and `safe_snapshot_rename` (C2, "Path safety"), Property 33 and the tests of "Path safety". The one residual limitation is S9 | Nothing |
| S5 | RETAINED PIN-TIME GATE (not an open gap about missing rules). R3 does not mention URL tokens or query strings. A signed URL would put a secret into a committed Pin_File and into the digest. According to the source check made by the owner, the current source URLs carry no query strings or tokens. The design does not verify this statement: no URL was read | DESIGN RULE, not in the requirements: `check_url_has_no_token` still runs at pin time, BEFORE the Pin_File is approved and before any capture (C2). `token_suspected` stops the capture and no proposed Pin_File is written. Any other URL with a query string or a fragment needs the owner's confirmation recorded in the approval block (`approval.confirmed_query_urls`). A URL with no query and no fragment passes as `no_query`. The URL is never changed | Confirm the parameter-name list of the check, or replace the rule with a requirement. The gate stays in place either way |
| S6 | R3.26 says the manifest must be "present". It does not say whether that means a stored file or the manifest rebuilt from the entries | The design reads it as the rebuilt projection: every Pin_File entry has `path`, `url`, `size` and `sha256`, so the manifest (four fields per entry, no label) can be rebuilt, and the Pin_File entry carries the label `computed_by_download` (R3.17). No second file is stored | ACCEPTED AS DESIGNED BY THE OWNER: the manifest is the projection rebuilt from the entries |
| S7 | SETTLED BY THE OWNER. The Revision keeps its `content-sha256:` prefix. A new manifest format needs only a new `format` value (for example `snapshot-manifest-v2`); the hash then changes naturally | A different output for the golden example is a change of format. The golden constants are never edited silently | Nothing |
| S8 | The raw folder layout for snapshots (`data/raw/<id>/snapshots/<revision hex>/`, one folder for every snapshot including the first, and `raw_root(pin)` for every reader) is a design choice (C17). The quarantine for a new capture sits in `snapshots/.pending-<pin_version>/` until the Revision is known, then moves to `snapshots/<hex>/.captured/` | Layout as described | ACCEPTED AS DESIGNED BY THE OWNER (the layout). The `structure.md` change for it (block 7 of the proposal) stays under G9 as a separate, still pending approval; nothing about `structure.md` is approved |
| S9 | Check-then-use limitation of the containment checks (R3.36, R3.37, R3.39, R3.42). R3.42 is the requirement that states this limitation. All checks (`safe_destination`, `safe_snapshot_rename`) are path-based, and every later operation (directory creation, temporary-file write, file move, pending-folder rename) is path-based too, so each operation has a window between its check and its use. A symbolic link, junction or reparse point can appear (a) after the first check and before directory creation, (b) after directory creation and before the temporary file is written, (c) between the second check and the file move, (d) between the check before the pending-folder rename and the rename itself, and (e) during any intermediate step. The standard library on Windows offers no directory-handle-relative, no-follow operations, and there is no portable `O_NOFOLLOW` or `openat` equivalent for every step, so these windows cannot be closed with the standard library. A single-user machine does not remove the risk: another process of the same user, a synchronisation or backup client, a security tool, an earlier script or an accidental junction can create a link at any time. The risk is smaller there only because no other user can plant one | The design reduces the windows: a check before each of the operations above (directory creation, temporary-file write, move, rename), never a text comparison alone, and fail closed on any inspection error. GUARANTEED, but only WHILE no other process changes a relevant filesystem path during the run: the preservation outcomes of R3.24, R3.37, R3.39, R4.3, R4.4 and R4.6 (an existing verified Raw_File is never replaced, a failure leaves the temporary file deleted, the pending folder untouched and existing snapshots byte-identical). R4.5 is the verify-before-skip rule and is unchanged. NOT GUARANTEED, WHEN another process changes a relevant filesystem path during the run, including between a path check and the filesystem operation that follows it: those same outcomes of R3.24, R3.37, R3.39, R4.3, R4.4 and R4.6, and that bytes written during a race window stay inside the trusted anchor. A relevant filesystem path is any file or folder the run checks, reads, creates, writes, moves, replaces or deletes: the trusted anchor and every component of the destination chain, the destination root, the temporary files, the pending snapshot folder, the final snapshot destination, and the existing Raw_Files and their Provenance_Records (R3.42). R3.42 does not make any check optional: the design still performs `check_path_set`, `ensure_anchor`, `safe_destination` and `safe_snapshot_rename` before and immediately before each operation and still fails closed when a check detects a problem; the limitation concerns only the outcome guarantees in a race with another process, and no other process is described as expected or permitted. This is acceptable for a locally run project; a shared or production setup would need platform-specific no-follow handling (handle-based operations) | ACCEPTED BY THE OWNER AS A DOCUMENTED LIMITATION. A later design with handle-based no-follow operations stays possible, at the cost of platform-specific code |

## Open decisions and assumptions

These rest on knowledge I could not verify from the repository. Each is covered by a test or a gate.

| ID | Assumption or decision | Check |
|---|---|---|
| A1 | `csv.QUOTE_NOTNULL` behaves as documented for Python 3.12 and later on the pinned 3.13 | Property 4 |
| A2 | `tarfile` on a plain `.tar` seeks past unopened member data, and stream mode on `.tar.gz` keeps no other member | Property 29 with a counting file wrapper |
| A3 | The `pydantic` version pinned in `requirements.txt` supports frozen models with `extra="forbid"` | Document tests |
| A4 | `git status --porcelain=v1 -z --untracked-files=all` omits ignored files and lists each untracked file | One `git_repo` test on a temporary repository |
| A5 | The source-type identifier table in C2 is an expectation. No listing or page was read | Per-file pin procedure |
| A6 | A later experiment puts the Dataset_ID in the path of its results (C11) | Documented in the protocol of each experiment |
| A7 | All processed text of a dataset can be streamed; checks load only the columns they need. No dataset is assumed to fit in memory | Streaming loader design |
| A8 | `random.Random(int)` is used only by the simulator; selection and splitting use SHA-256 ordering (D5). The method name is recorded so a later change is a new version | Property 26, 16, 18 |
| A9 | JudgmentBench `corresponding_annotator_id` is stored, if at all, in the Model_Evaluation_Table under a name that is never a worker key; whether to keep it or drop it is a mapping decision at mapping time | Property 12 |
| A11 | The two blob-hosted sources (Summarize from Feedback, GoEmotions) have no immutable Revision of the allowed kinds, and carry no token in their URLs. Neither is verified here: no listing or URL was read. Gate G12 is closed (owner decisions on S1, S2, S3, S6, S8 and S9); the pin-time URL check and the owner's confirmation at pin time (G6) cover the token point | Per-file pin procedure, `check_url_has_no_token`, G6 |
| A12 | `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False)` followed by UTF-8 encoding gives the bytes of the golden example on the pinned Python 3.13 (computed by the orchestrator with Python 3.13.9) | `test_golden_manifest` |
| A10 | The seed values and plan parameters are chosen by the owner and committed before generation (G13); this design fixes no value | Guard refuses uncommitted plans |
