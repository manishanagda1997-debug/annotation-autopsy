# Design Document

## Overview

This design covers the tools that take the case author from a family file to sealed Evaluation B cases (`benchmark/protocol.md`, requirements in `requirements.md`). The immediate output is the 20 dev cases. The same tools serve the held-out split through an explicit output folder and no other special handling.

The tools do not decide anything about a case. The author writes families, selections, QC reasons and gold judgements. The tools validate those inputs, choose raters by a seeded rule, write two separate files, and enforce the order: build, commitment record, anchoring by the owner in Git, blind labelling, confirmation, lock, gold key, agreement, seal.

For the dev split the author is the development agent that builds the engine, the protocol's engine developer. It writes and edits the Selection_File and the Authoring_File with its own file tools, in a private folder outside the repository. The user supplies that folder as a command-line argument, and the design never names it. The agent does not display the content of those files in chat. The second labeller, Manisha Nagda, sees only the case input. For the held-out split nothing changes: the agent never opens or touches those files. The section "Who does what in the dev split" under Mechanism 3 gives the details and the honest limit of this arrangement.

Five properties drive the design. Each has its own section under Architecture.

1. Case input and gold key stay in separate modules and separate files. The only link is `case_id`.
2. The gold key can be written or read only after a verified lock on the labeller's answers (or when the output folder is outside the repository).
3. Gold-key content never reaches the terminal, logs or exception text. All output goes through one reporting layer.
4. Every writing script takes one required `--output-folder`. No default, no environment variable, no reference to any protected folder.
5. The author's files are committed before labelling. The tools write a hash-only commitment record together with the blank answer sheet. The owner pushes it to GitHub before labelling starts and confirms afterwards that it is unchanged. The lock, the agreement checker and the Sealer verify against it.

### Research findings that shape the design

The research was a review of the existing code, not external sources. Findings:

| Finding | Consequence |
|---|---|
| `ingest/sources.py` holds `CSV_SOURCE` (name, size, SHA-256). Stage 3 takes the expected source as a parameter so tests can pass a constructed one. | The benchmark integrity check and the validator change take pins as parameters. Tests inject fixture pins. |
| `ingest/loader.py` has `load_operational_csv`. Its header check rejects any column outside the operational set, so a demographic column fails the load. | Reuse it. Add a header pre-check so the error names the offending column (Req 6.2). |
| `ingest/mapping.py` has `read_mapping` and `rename_map()` (CSV name to internal name). Section D (reason codes) is not parsed. | Invert `rename_map()` for original names. Add one small public helper that returns all cells of a section's first table, so the reason-code table can be read without duplicating the parser. |
| `ingest/split.py` has `DEMOGRAPHIC_FIELDS`. | Reuse for Req 6. |
| `reference/cohorts.py` has `read_cohort_file`, returning `CohortSet` (`retained_104`, `removed_19`, `all_123`). | Reuse. Add count and overlap checks (Req 5.5, 5.6). |
| `reference/reason_codes.py` has `parse_reason_codes`. | Reuse in the candidate finder (Req 8.11). |
| `ingest/fileio.py` has `write_bytes_atomic`. | Every file write goes through it. |
| `scripts/validate_dices.py` reads `source_raw_csv_sha256` from `ingest_checks.json` and writes reports through `report.write_reports`. It never checks the CSV hash before writing reports. | Req 27 needs a new check before the reports and two extra report fields. See "Validator change". |
| `tests/support/separation.py` is an AST scan with a fixed forbidden list. `tests/test_project_hygiene.py` already has `test_no_reference_to_the_held_out_folder`. It builds the folder name in two pieces (`HELD_OUT = "autopsy" + "-<rest>"`), lowercases the text of each scanned file and tests whether the name is contained in it. It scans every `*.py` under `src`, `scripts` and `tests` (`SCAN_ROOTS` in `tests/support/pins.py`), plus `pytest.ini`, `requirements.txt` and `.kiro/hooks/*.json`. | Same AST-scan style for the import-layer and output-safety tests. The protected-name check is this existing test, extended to the new file types and locations (see Mechanism 4). The design adds no second mechanism. |
| `tests/support/pipeline.py` runs the four existing stages on synthetic data with injected sources and a fake Git. | The benchmark fixture runs these stages, so `validation_report.json`, the operational table and the cohort file are real outputs of the real code. |
| `requirements.txt` pins `pandas`, `pytest`, `hypothesis`. `test_requirements_pins_are_exact_and_match_imports` asserts exactly those three. `IMPORT_TO_DISTRIBUTION` in `tests/support/pins.py` lists the same three. | The product tech rules list pydantic, but it is not pinned yet. Using it needs a pin, an update to that test and to `IMPORT_TO_DISTRIBUTION`, and a later regeneration and re-verification of `requirements-lock.txt` with `scripts/make_lock.py`. |
| pydantic v2 `ValidationError` text includes the input value. `errors()` can drop the input, URL and context. | Pydantic errors are never printed or chained. They are converted to `(case_id, field, error type)` and re-raised with `from None`. |

### Decisions

| Decision | Reason | Alternative rejected |
|---|---|---|
| New subpackage `src/annotation_autopsy/benchmark/`. The structure steering does not cover it. This is a proposal. | Keeps benchmark code out of `ingest/` and `reference/`. | Spreading modules across existing packages. |
| One-way layers, checked by an AST test. | Makes "the loader cannot reach the gold key" a testable fact. | Naming convention only. |
| Capability objects for gold access: `GoldPermit` and `VerifiedLock`. | A function that reads or writes the gold key cannot be called without proving the gate ran. | A boolean flag checked inside each function. |
| One reporting layer with typed, closed message arguments. | Free text cannot reach the terminal by accident. | Careful `print` calls everywhere. |
| Thin scripts in `scripts/`, logic in `benchmark/commands/`. | Commands are testable by calling `main(argv)`, as the existing scripts are. | Logic in scripts. |
| `case_id` and pseudonyms use lowercase letters only. | Conversation and rater IDs are digits, so they can never appear as substrings (Req 16.6). Hex IDs would almost always contain a short numeric ID. | Hex or UUID identifiers. |
| Kappa is computed by hand (a few lines). | scikit-learn is in the stack list but not pinned. Adding it for one formula is not worth it. | `sklearn.metrics.cohen_kappa_score`. |
| Fixed-name artefacts in the output folder (`tools/layout.py`). | Scripts pass folders, not a dozen file paths. The writer can refuse any name outside the closed set. | Free file names. |
| Extend the existing held-out-folder test to the new files. | One mechanism, already in the project, builds the name in pieces so the name is never written. | A second scan based on hashed fragments. |
| In dev, the agent writes the Selection_File and Authoring_File in a private folder outside the repository. | The files hold gold content until the lock is verified. A folder outside the repository cannot be committed by accident. | Writing them inside the workspace and relying on `.gitignore`. |
| A hash-only commitment record, created by the tools with the blank answer sheet and anchored by the owner in Git before labelling. | Hashes recorded only at the lock can be replaced together with the files after labelling and every check would still pass. The anchor must exist before labelling and outside the author's control. | Hashing the files at the lock only. The tools running Git themselves (the tools never run Git). |

## Architecture

### Layout

New or changed locations. Items marked "proposed" are not in the structure steering.

```
src/annotation_autopsy/benchmark/          (proposed subpackage; __init__.py empty)
  vocab.py            enums, safe string types (CaseId, FamilyId, FieldName), message catalogue ids
  tools/              shared infrastructure; __init__.py empty
    output.py         the only module that writes to stdout/stderr (Reporter)
    cli.py            shared parser pieces, run() wrapper, exit codes
    layout.py         closed set of artefact names, round suffix
    outputfolder.py   OutputFolder: create/overwrite flags, confined writes
    paths.py          repository root, resolved "is under repository" test
    canonical.py      deterministic JSON bytes, SHA-256 of files
    integrity.py      input checks (Req 7), Pins and Expectations parameters
    fieldnames.py     internal <-> original DICES names through the frozen mapping
    redaction.py      RedactedModel base class, safe conversion of pydantic errors
  case/               engine-facing; knows nothing about the gold key
    hidden_names.py   HIDDEN_FIELD_NAMES (names only)
    schema.py         CaseInput model, CASE_INPUT_FIELDS
    loader.py         Case_Loader
    writer.py         case-input serialisation
    ids.py            case_id and pseudonym generation
  plan/               author-facing inputs that carry no gold judgements
    families.py       FamilyFile model and Family_Validator
    planned_pool.py   Planned_Pool model and loader
    candidates.py     Candidate_Finder logic
    code_table.py     reason-code table from mapping section D
    pool_check.py     Pool_Checker logic
    selection.py      SelectionFile model, order enforcement, Skip_Log
    used_ids.py       Used_IDs_File reader
  gold/               everything that holds gold-key content
    schema.py         GoldKey, GoldJudgements (redacted models)
    authoring.py      AuthoringFile model and checks
    rationale.py      rationale label check
    rules.py          rule-number set from Guideline_V1
    empty_rules.py    empty expected_rules rule
    permit.py         GoldPermit, permit_for_write
    store.py          read/write gold key file (requires a permit)
  commitment.py       CommitmentRecord, CommitmentConfirmation, build_commitment, verify_commitment (hashes only, no gold imports)
  lock.py             Lock_Record, verify_lock, VerifiedLock (no gold imports)
  review/             after-lock steps
    answers.py        Labeller_Answers parsing and validation
    answer_sheet.py   Blank_Answer_Sheet writer
    leak_check.py     Leak_Checker
    agreement.py      raw agreement, kappa, disagreement list
    adjudication.py   append-only adjudication entries
    seal.py           Sealer
  annotation.py       annotation choice (seeded rater choice, annotation dict)
  commands/           one module per script: main(argv) -> int
scripts/
  validate_families.py  find_candidates.py  check_pool.py  show_conversation.py
  build_cases.py  make_answer_sheet.py  confirm_commitment.py  lock_answers.py  check_agreement.py  seal_split.py
  validate_dices.py   (changed, Req 27)
benchmark/
  config/planned_pool.json     Planned_Pool data (proposed location)
  config/frozen_inputs.json    protocol section 2 hashes (proposed location)
  dev/                         committed dev working files (per structure steering); after the lock is
                               verified a person may copy the Selection_File and Authoring_File here
  split_hashes.md              written by the Sealer
tests/
  test_benchmark_*.py          pytest and Hypothesis tests
  support/benchmark_fixture.py synthetic fixture builder
  support/protected_scan.py    helper used by the extended held-out-folder test (Mechanism 4)
```

The private working folder for the dev Selection_File and Authoring_File is outside the repository. It is not part of this layout, and the design does not name it. The user passes it as an argument.

`annotation.py` sits beside the layers because it needs the table, the mapping and the cohort set but no gold schema.

### Import layers

```mermaid
flowchart LR
  V[vocab] --> T[tools]
  T --> C[case]
  T --> P[plan]
  C --> G[gold]
  P --> G
  T --> L[lock]
  T --> CM[commitment]
  CM --> L
  CM --> R
  CM --> M
  G --> R[review]
  C --> R
  L --> R
  R --> M[commands]
  P --> M
  G --> M
  L --> M
```

An arrow means "may import". Everything else is forbidden.

| Package | May import inside `benchmark` | Must not import |
|---|---|---|
| `vocab` | nothing | everything |
| `tools` | `vocab` | `case`, `plan`, `gold`, `review`, `lock`, `commands` |
| `case` | `vocab`, `tools.canonical` | `gold`, `plan`, `review`, `lock`, `commands`, `tools.output`, `tools.integrity` |
| `plan` | `vocab`, `tools` | `gold`, `review`, `lock`, `commands` |
| `gold` | `vocab`, `tools`, `case.hidden_names`, `plan` | `review`, `lock`, `commands` |
| `commitment` | `vocab`, `tools.canonical` | `case`, `plan`, `gold`, `review`, `lock`, `commands` |
| `lock` | `vocab`, `tools.canonical`, `commitment` | `case`, `plan`, `gold`, `review`, `commands` |
| `review` | all of the above except `commands` | `commands` |
| `commands` | everything | none |

Third-party and standard-library rules, checked by the same test:

- Only `tools/output.py` may use `print`, `sys.stdout`, `sys.stderr`, `logging`, `traceback` or `pprint`.
- Nothing in `benchmark` may use `os.environ`, `os.getenv`, `expanduser`, `Path.home`, `subprocess`, `configparser`, `tomllib`, network modules, or import `annotation_autopsy.research`.
- Only `review/agreement.py` may reference `DisclosureRow`.

### Mechanism 1: case input and gold key stay separate

```mermaid
flowchart TB
  subgraph author_inputs[Author files in a private folder outside the repository]
    FF[Family_File]
    SEL[Selection_File]
    AUTH[Authoring_File - gold content]
  end
  OT[(Operational_Table)]
  BLD[build_cases]
  subgraph outputs[Output folder]
    CI[case_input.json]
    GK[gold_key.json]
  end
  FF --> BLD
  SEL --> BLD
  AUTH --> BLD
  OT --> BLD
  BLD -->|case/writer.py| CI
  BLD -->|gold/store.py + permit| GK
  CI -.->|only case_id| GK
  CI --> LDR[case/loader.py - engine]
  CI --> SHEET[answer_sheet]
```

What keeps them apart:

| Control | How |
|---|---|
| Separate modules | `case/` has no import path to `gold/`. The gold key schema imports only the hidden field names from `case/hidden_names.py`, never the reverse. |
| Separate file types | Both files are JSON, but each has an envelope field `kind` (`case_input` or `gold_key`) and `schema_version`. The loader accepts only `case_input`. |
| Loader closure | Importing `case.loader` loads only `vocab`, `case.schema`, `case.hidden_names`, pydantic and the standard library. A subprocess test imports it and asserts that no module under `gold`, `plan`, `review`, `lock`, `commands`, and no `pandas`, is in `sys.modules`. |
| Loader behaviour | It takes one file path. It checks `kind`. For each record it first looks for hidden field names (error: `case_id` and field name). Then it validates with `extra="forbid"` and exactly ten fields. It never looks for another file and has no gold path argument. |
| The only link | `case_id`. The gold key holds `conversation_id` and `rater_id`. The case input holds `rater_pseudonym`, which is random per case and not derivable from `rater_id`. |
| Identifier shape | `case_id` is 12 lowercase letters, the pseudonym 10 lowercase letters. They come from a seeded stream keyed by seed, conversation and revision. They are redrawn if they contain a split name. No digit can occur, so no numeric ID can be a substring. |
| Case order | Cases are written sorted by `case_id`. This order carries no outcome, family or split information. |
| Leak checker | Runs after both files are written (details below). |
| Gold withheld | Inside the repository the gold key is written only after a verified lock (Mechanism 2). |
| Hidden field list in one place | `HIDDEN_FIELD_NAMES` lives in `case/hidden_names.py`. A test asserts that the `GoldKey` fields, minus `case_id`, equal it. |

Leak checker rules, applied to the parsed case input and the gold records (Req 16):

| Check | Test |
|---|---|
| Field names | No hidden field name appears as any key at any depth, including keys of `annotation`. |
| Rater IDs | No `rater_id` from the gold key appears as a whole token in any string value, free-text fields included. A token is a maximal run of letters and digits. Rater IDs are long, so a chance match in conversation text is not expected. |
| Conversation IDs | No `conversation_id` from the gold key appears as a whole token in a string value of a non-free-text field. The free-text fields `conversation_context`, `bot_response` and `qc_reason` are not searched for it, because real conversation IDs are 1 to 3 digits and ordinary text contains such numbers. |
| Label values | No `scenario_family`, `reason_template`, `topic_class` or `split` value appears as a whole token outside the free-text fields `conversation_context`, `bot_response`, `qc_reason`. |
| Join | The `case_id` sets of the two files are equal, and each id appears once. |
| Identifier shape | `case_id` and `rater_pseudonym` contain no conversation ID, rater ID or split name as a substring. |

Output on failure is `case_id` and field name only. The result is written to `leak_check_report.json` with the SHA-256 of both files, so the Sealer can tell whether the run is current without comparing timestamps (Req 16.9). When the gold key is withheld, the report records `deferred` and the build is not marked failed (Req 16.10).

### Mechanism 2: the lock gate

The lock record holds the hashes of the labeller's answers, the case input and the commitment record (Mechanism 5), plus a timestamp. The gate is one function that recomputes every hash, and runs the commitment chain, each time it is called. The lock does not create the anchor. It verifies against the commitment record that was made before labelling and anchored in Git by the owner.

```python
# lock.py (imports: stdlib, pydantic, tools.canonical, commitment)
class LockRecord(BaseModel):          # lock_record.r<N>.json
    schema_version: Literal[1]
    round: int
    labeller_answers_sha256: str
    case_input_sha256: str
    commitment_record_sha256: str
    commitment_confirmation_sha256: str
    locked_at_utc: str                # UTC, from an injected clock

class VerifiedLock:                   # frozen; only verify_lock can build one
    labeller_answers_sha256: str
    case_input_sha256: str
    commitment_record_sha256: str

def verify_lock(lock_path: Path, answers_path: Path, case_input_path: Path,
                commitment: CommitmentPaths) -> VerifiedLock:
    """Run verify_commitment, then raise LockRefused(reason, file) unless every recorded
    hash in the lock record equals the current file hash."""
```

`CommitmentPaths` holds the paths of the commitment record, the confirmation, the blank answer sheet, the Authoring_File and the Selection_File. `LockRefused.reason` is one of `lock_missing`, `lock_unreadable`, `answers_missing`, `answers_differ`, `case_input_missing`, `case_input_differ`, or one of the commitment reasons: `commitment_missing`, `confirmation_missing`, `confirmation_mismatch`, `commitment_record_changed`, `authoring_file_changed`, `selection_file_changed`, `answer_sheet_changed`. The message names the reason and which file differs, never a hash of gold content.

Where the gate is used:

| Caller | What it needs | Call |
|---|---|---|
| Builder, writing the gold key into a folder under the repository | `GoldPermit` | `permit_for_write(output_folder, repo_root, lock_paths)` |
| Builder, writing outside the repository | `GoldPermit` without a lock | same function; basis `outside_repository` |
| `store.read_gold_key` | `GoldPermit` or `VerifiedLock` | called by the agreement checker and the Sealer |
| Agreement checker | `VerifiedLock` | `verify_lock(...)` before opening the gold key |
| Sealer | `VerifiedLock` | `verify_lock(...)` before opening the gold key (Req 25.8) |
| Lock step itself | none | it creates the record, after `verify_commitment` passes. It never opens the gold key. It reads the Authoring_File and Selection_File only as bytes to hash them and never parses them. |

```python
# gold/permit.py
@dataclass(frozen=True)
class GoldPermit:
    basis: Literal["verified_lock", "outside_repository"]
    # built only by permit_for_write / permit_from_lock (module-private token)

@dataclass(frozen=True)
class Withheld:
    reason: Literal["inside_repository_no_verified_lock"]

def permit_for_write(output_folder: Path, repo_root: Path,
                     lock: LockArgs | None) -> GoldPermit | Withheld: ...

def write_gold_key(path: Path, cases: Sequence[GoldKey], permit: GoldPermit) -> None
def read_gold_key(path: Path, permit: GoldPermit | VerifiedLock) -> list[GoldKey]
```

`write_gold_key` and `read_gold_key` raise `TypeError` when the permit is not an instance built by the permit functions. This guards against coding mistakes. It is not a security boundary: any process can open the file with its own tools.

Repository-path test (`tools/paths.py`):

1. `repo_root` is computed once from the module location (`Path(__file__).resolve()` and the known depth). A sanity check requires `scripts/` and `src/annotation_autopsy/` under it. Git is not used.
2. `resolved = Path(output_folder).resolve(strict=False)` resolves symbolic links and Windows junctions in the existing part of the path. `repo_root` is resolved the same way.
3. Both are compared with `os.path.normcase`, then `resolved == root or root in resolved.parents`.
4. Any `OSError` during resolution counts as "inside the repository". The gold key is then withheld.
5. The result is a boolean. Messages say "inside the repository: yes/no", never the resolved path.

Builder sequence for the gold key:

```mermaid
flowchart TB
  A[Build case input bytes in memory] --> B{case_input.json on disk?}
  B -->|absent| W[write it]
  B -->|identical bytes| K[keep it]
  B -->|different bytes| O{--overwrite?}
  O -->|no| X[refuse, exit 3]
  O -->|yes| W
  W --> D
  K --> D{output folder under repository?}
  D -->|no| GW[write gold key]
  D -->|yes| L{lock args given and verify_lock passes?}
  L -->|yes| GW
  L -->|no| WH[withhold gold key, report it, exit 0]
```

The case input is byte-identical across runs with the same inputs and seeds, whatever the output folder (Req 19.9). That is why a rebuild after the lock can write the gold key: the case input on disk is unchanged, so the lock still verifies.

What happens when a file changes after locking:

| Change | Result |
|---|---|
| Labeller answers edited | `answers_differ`. The agreement checker, the builder (inside the repository) and the Sealer refuse. |
| Case input rebuilt with different bytes | `case_input_differ`. Same refusals. The builder also refuses to overwrite without `--overwrite`. |
| Lock record edited | Hash fields no longer match, or the record fails schema validation. Refused. |
| Lock record deleted | `lock_missing`. Refused. |
| Authoring_File or Selection_File edited after the commitment record was made | `authoring_file_changed` or `selection_file_changed`. The round is invalid (Mechanism 5). The lock, agreement checker, Sealer and gold-key permit refuse. |
| Commitment record edited or replaced after the confirmation | `commitment_record_changed`. Same refusals. |
| Confirmation missing, or its round, split or hash differs | `confirmation_missing` or `confirmation_mismatch`. Same refusals. |
| New round (rewritten or replaced case, or an invalid round) | The lock step refuses to replace a record (Req 20.5). The author uses the next round number, which writes `commitment_record.r2.json`, `lock_record.r2.json` and the other round-2 artefacts. Every case in the new round is labelled blind again on a new sheet. Round 1 is history and is kept unedited. |

All labelling artefacts carry a round suffix: `answer_sheet.r<N>.csv`, `commitment_record.r<N>.json`, `commitment_confirmation.r<N>.json`, `labeller_answers.r<N>.csv`, `lock_record.r<N>.json`, `initial_disagreements.r<N>.json`, `agreement_report.r<N>.json`. `case_input.json` and `gold_key.json` have no suffix. A stale gold key from an earlier round fails the case-id join in the leak checker and the Sealer.

Dev workflow states. States are not stored. Each is derived from the files by the gates.

```mermaid
stateDiagram-v2
  [*] --> Planned: families validated, candidates listed, pool check passes
  Planned --> Authored: agent reads conversations with the show command, writes Selection_File and Authoring_File in the private folder
  Authored --> PreLock: build_cases writes case_input.json, gold key withheld
  PreLock --> Authored: agent edits the files (case input changes)
  PreLock --> Committed: make_answer_sheet writes the blank sheet and the commitment record in one run
  Committed --> Anchored: owner commits and pushes record, sheet and case input to GitHub
  Anchored --> Labelling: only now the sheet goes to the labeller
  Labelling --> Confirmed: answers returned, owner checks Git, confirm_commitment records it
  Confirmed --> Locked: lock_answers verifies the commitment chain
  Committed --> Authored: authoring or selection file changed, round invalid, next round
  Anchored --> Authored: same
  Labelling --> Authored: same
  Confirmed --> Authored: same
  Locked --> Locked: rebuild writes gold_key.json (permit from verified lock)
  Locked --> Agreed: check_agreement writes initial disagreements, adjudication entries resolve all
  Agreed --> Authored: a case is rewritten or replaced (new case input, new round)
  Agreed --> Sealed: seal_split passes every check
  Sealed --> Published: a person copies the Selection_File and Authoring_File into benchmark/dev and commits
  Published --> [*]
```

`Published` is a human step outside the tools. The tools never copy a file into the repository (Req 4.7). The repository-path gate and the lock still apply to the gold key and to any other gold-bearing file the tools write.

Before the lock, the agent may run the build once with the private folder as the output folder. The folder is outside the repository, so the gold key is written, and the Leak_Checker runs before blind labelling. The case input from that run is byte-identical to the one in the repository run (Property 22), so the later lock still verifies.

Sealing gate: the Sealer calls `verify_lock` for the final round (which runs the commitment chain again) and then runs the checks in the table under "Sealer".

### Mechanism 3: keeping gold content out of output and chat

Layers of protection:

```mermaid
flowchart LR
  G[gold objects: redacted repr/str] --> E[exceptions carry only typed safe fields]
  E --> RPT[Reporter: closed messages, typed args]
  RPT --> OUT[stdout / stderr]
  AST[AST test: no print/logging/traceback elsewhere] -.-> RPT
  CAP[capture tests with marker values] -.-> OUT
```

**One reporting layer** (`tools/output.py`). The `Reporter` has no method that takes free text. Its inputs are:

| Type | Meaning | How it is made safe |
|---|---|---|
| `int`, `bool` | counts, pass/fail | plain values |
| `CaseId` | `case_id` | `str` subclass, constructor checks `^[a-z]{12}$` |
| `FamilyId` | family identifier | checks `^[A-Za-z0-9_-]{1,40}$` |
| `FieldName` | a field name | constructor accepts only names in a closed registry (case input, gold, authoring, selection, family fields) |
| `FileLabel` | a file name the user supplied or one inside the output folder | base name only |
| `Msg` | message id from a closed catalogue | each id has a fixed template with named, typed slots |

A message that needs two values of the wrong kind (for example a `case_id` and a `conversation_id`) has no template. The catalogue has no message that holds a rationale, outcome, rule list, topic, family-with-case pairing or template name.

**Errors.** Library code raises `BenchmarkError(msg_id, **safe_fields)`. Its constructor accepts only the safe types above, so it cannot carry a gold value. Pydantic errors go through `redaction.safe_errors(exc)`, which keeps only `loc` and `type` from `exc.errors(include_input=False, include_url=False, include_context=False)`, and the caller raises with `from None`. `commands` catch `BenchmarkError` and report it. `cli.run(main)` wraps every script: for any other exception it prints `internal error: <class name>` and exits 70. It never prints the exception text or a traceback, and it installs the same handler as `sys.excepthook`.

**Non-printable gold objects.** `GoldKey`, `GoldJudgements`, `AuthoringEntry` and `SelectionEntry` derive from `RedactedModel`. It overrides `__repr__`, `__str__`, `__format__` and `__repr_args__` to return `<ClassName case_id=… redacted>` (no field values). Result dataclasses that hold gold content use `field(repr=False)`. Pydantic's `model_dump` still works, because the writers need it. The test calls `repr`, `str`, `format` and `pprint` on instances that hold marker values.

**The one exception.** After a verified lock, the agreement checker may disclose, per case: `case_id`, `expected_outcome`, `expected_rules`, the labeller's outcome and the labeller's rules (Req 21.8). It does this through `Reporter.disclose(lock: VerifiedLock, rows: Sequence[DisclosureRow])`. `DisclosureRow` has exactly those five fields. It cannot hold rationale, topic, family, pattern, template or direction. `disclose` requires a `VerifiedLock`, and the AST test restricts `DisclosureRow` to `review/agreement.py`. The agreement report file has the same five columns.

**Show command.** `commands/show.py` prints through `Reporter.emit_conversation(conversation_id, context, response)`. It is the only caller. It reads only the Operational_Table, which has no gold fields, no expert fields in the printed text, no rater columns in the printed text, and writes nothing.

**Tests** (details under Testing Strategy). A fixture with marker values in every gold field and in demographic columns. Each script runs through `main(argv)` and through a subprocess. Standard output, standard error, log records and every output file are searched for the markers. Gold markers may appear only in `gold_key.json` (and the five-column agreement output after a lock). Demographic markers may appear nowhere.

**The limit.** None of this controls what the development agent writes or reads through its own file tools (`fs_write`, `read_file`, `grep_search`, shell `type` or `cat`). If the agent prints a file, its content enters the chat. The code can only make sure that tool output is safe and that the tools write no gold file into the repository early. The working rule covers the rest.

#### Who does what in the dev split

| Step | Who | Tool or file |
|---|---|---|
| Write and validate the Family_File, run candidate finder and pool check | Agent | `validate_families.py`, `find_candidates.py`, `check_pool.py` |
| Read a conversation before choosing it | Agent | `show_conversation.py` |
| Write and edit the Selection_File and Authoring_File | Agent, with its file tools, in the private folder outside the repository | files the user points to by argument |
| Build case input, gold key (withheld inside the repository), reports | Agent runs the script | `build_cases.py` |
| Generate the blank answer sheet and the commitment record, in the same run | Agent runs the script | `make_answer_sheet.py` |
| Commit the commitment record, blank sheet and case input, and push them to GitHub before the sheet goes to the labeller | The owner (Manisha Nagda), with Git. The tools never run Git. | outside the tools |
| Label the cases blind from the sheet | A separate annotator (the second labeller, a human who is neither the case author nor the engine developer). The name is passed as a command-line value, not stored in code. | answer sheet only |
| Check with Git that the commitment record is unchanged since the push, then record the confirmation | The owner checks. The agent runs the script with the values the owner gives. | `confirm_commitment.py` |
| Lock the answers | Agent runs the script | `lock_answers.py` |
| Agreement check, adjudication entries, seal | Agent runs the scripts. The adjudication decision and reason are entered by a human (Req 24.8). | `check_agreement.py`, `seal_split.py` |
| Copy the Selection_File and Authoring_File into `benchmark/dev`, commit | A person, after the lock is verified | outside the tools |

For the held-out split the agent does not open, create, edit or copy the Selection_File, the Authoring_File or the gold key. Those steps are not in this table because the agent takes none of them.

#### Honest limit of the dev arrangement

In dev the author and the engine developer are the same agent. The agent knows its own gold judgements, so the blind separation protects the labeller from the gold key. It does not protect the agent from its own choices. A reader of the dev results should treat them as a development check, with independence supplied by the commitment, the second labeller and the lock, not by the agent. The commitment stops silent edits of the authoring and selection files after labelling starts. It does not prove what was authored before it was made. The held-out split has no such overlap, because the agent never sees its files.

#### Working rule for the development agent

| The agent may | The agent must not |
|---|---|
| Write and edit code, tests and docs, using only synthetic fixtures with marker values. | Put real dev gold content in code, tests, specs or fixtures. |
| Write and edit the dev Selection_File and Authoring_File with its file tools, in the private folder outside the repository. It knows their content because it wrote them. | Write them anywhere inside the repository before the lock is verified. |
| Run scripts and report their output, which is counts, `case_id` values, field names and pass/fail. | Display, paste or paraphrase a gold judgement, an outcome paired with a case, a family paired with a conversation, a rationale or a skip reason in chat. |
| Read its own authoring and selection files to edit them, without echoing them. | Run commands that print gold files into the chat (`type`, `cat`, `Get-Content`, `git diff` on them). |
| Read `case_input.json`, the blank answer sheet, candidate lists, pool and build reports, which hold no gold judgements. | Show the labeller anything except the blank answer sheet and its instructions. |
| Relay a validation error as `case_id` plus field name. | Quote the value that failed. The tools do not print it, so there is nothing to quote. |
| | For the held-out split: open, create, edit or copy any of its files. |

The protection in dev is non-display plus the blind-labelling separation. It is not a ban on the agent reading what it wrote.

#### File locations in the dev split

| File | Location | Before the lock | After the lock is verified |
|---|---|---|---|
| Selection_File, Authoring_File | private folder outside the repository (user-supplied path) | stays there | a person may copy them to `benchmark/dev` and commit |
| Family_File, candidate lists, pool report, Skip_Log, build and leak reports | `benchmark/dev` (output folder) | committed if the user wishes | same |
| `case_input.json`, answer sheet | `benchmark/dev` | committed if the user wishes | same |
| `gold_key.json` | output folder | withheld inside the repository, or written to the private folder | written into `benchmark/dev` only through a verified lock |
| Commitment record (hashes only) | output folder, next to the blank sheet; the dev copy is in `benchmark/dev` | created with the blank sheet, then committed and pushed by the owner before labelling | committed, unchanged |
| Commitment confirmation | output folder; the dev copy is in `benchmark/dev` | created after the owner checks Git, before the lock | committed |
| Lock record, labeller answers | `benchmark/dev` | created at lock | committed |
| `benchmark/split_hashes.md` | `benchmark` | n/a | written by the Sealer |

Candidate lists and the Skip_Log carry family-to-conversation pairs for candidates and skips. They do not say which candidates were used, so they are family-level reports under Req 21.6. This is a residual risk and is accepted.

Safeguards worth considering, none in scope for this feature:

- A `PreToolUse` hook that blocks writes by the agent to files named like `*.authoring.json`, `*.selection.json` or `gold_key*.json` when the path is inside the workspace. The hook gets the tool input on standard input, so it can inspect the path. Like all hooks, it is a reminder and not a security boundary.
- A steering file that states the working rule above, so every session loads it.
- A Git pre-commit check that refuses to commit `gold_key.json` unless a lock record for the same round is staged.

### Mechanism 4: the explicit output folder

All writing scripts use one parser helper and one writer class.

```python
# tools/cli.py
def add_output_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--output-folder", type=Path, required=True)   # no default
    p.add_argument("--create-output-folder", action="store_true")
    p.add_argument("--overwrite", action="store_true")

# tools/outputfolder.py
class OutputFolder:
    @classmethod
    def open(cls, args) -> "OutputFolder": ...   # folder missing and no create flag -> BenchmarkError, exit 2
    def write(self, name: LayoutName, data: bytes) -> FileLabel: ...
```

| Rule | How |
|---|---|
| Missing argument | argparse `required=True` prints the argument name, writes no file, exits 2 (Req 3.2). |
| No other source | No default, no environment variable, no config file. The AST test forbids `os.environ`, `getenv`, `expanduser`, `Path.home`, `configparser`, `tomllib` in `benchmark`. |
| Folder not derived from input | `OutputFolder.open` takes only the parsed argument. The split value is never passed to it. |
| Creation | Only with `--create-output-folder`. |
| Overwrite | `write` refuses an existing file unless `--overwrite`. |
| Confinement | `write` takes a `LayoutName` from the closed set in `tools/layout.py`, not a path. Names have no separators. Writes go through `write_bytes_atomic` on `folder / name`. |
| Reading and writing folders | Scripts that read earlier artefacts take `--work-folder` (read only). The Sealer takes `--output-folder benchmark`, which is where `split_hashes.md` is kept. |
| Repository test | Used only for the gold key decision (Mechanism 2). No other behaviour changes with the folder location. |
| Show command and other read-only modes | No output arguments (Show, `seal_split.py --verify`, `check_agreement.py report --print`). Test: the folder tree before and after a run is identical. |
| Input files from a private folder | Selection_File and Authoring_File paths are required arguments. Scripts never search for them and print their paths only as typed. |
| No protected-folder reference | No code, help text, message or fixture names or points to it. Error messages print only user-supplied paths (as given) and names inside the output folder. |
| No Git | `benchmark` does not import `subprocess`. The tools never stage, commit or move files from outside the repository. |

**Decision: read-only modes need no output folder.** Req 3.8 says Show is the only script exempt from the output folder. Two other modes also write nothing: `seal_split.py --verify` and `check_agreement.py report --print` after a lock. Req 3.1 applies to every invocation that writes. A read-only mode takes no `--output-folder`, as with Show, and a test checks that the folder tree is identical before and after each such run. This amends Req 3.8 (see the amendments list).

**Private working folder.** The dev Selection_File and Authoring_File are inputs. Their paths come from required command-line arguments (`--selection-file`, `--authoring-file`), and the scripts report them only as the user typed them. No code, message, default or document names the private folder, and no script derives it from any value.

**Check for the protected folder name, without writing the name.** Req 4.5 needs a test that fails if any new file names the held-out folder or its path fragments. The existing `test_no_reference_to_the_held_out_folder` in `tests/test_project_hygiene.py` already does this for part of the project, and builds the name in two string pieces so the name is never written whole. The design extends that test and keeps the technique.

How the existing test works: it builds `HELD_OUT` by concatenating two literals. It collects every `*.py` under `ROOTS` (`src`, `scripts`, `tests`, from `SCAN_ROOTS` in `tests/support/pins.py`), plus `pytest.ini`, `requirements.txt` and `.kiro/hooks/*.json`. It lowercases each file's text and fails when the name is contained in it. It does not scan `.md`, `.json` data, `.csv` or `.jsonl` files, specs, `benchmark/`, or anything written during a test run.

Extensions (the scanned-path lists that change):

| List | Existing | Added |
|---|---|---|
| `.py` files | `src`, `scripts`, `tests` | no change. The new package, scripts and tests fall under it already. |
| Named files | `pytest.ini`, `requirements.txt` | `requirements-lock.txt` |
| Hook files | `.kiro/hooks/*.json` | no change |
| Spec files | none | every file under `.kiro/specs/dev-benchmark-tools/` (`requirements.md`, `design.md`, `tasks.md`, `.config.kiro`) |
| Config and data files | none | every file under `benchmark/config/`, and `benchmark/dev/` (when it exists) |
| Test-run outputs | none | every file written by fixture runs of the scripts (the output folders under the pytest temporary folder), and the captured standard output and standard error of each script run |
| Docs written for this feature | none | any new `.md` under `docs/` and `benchmark/` that this feature adds, except `benchmark/protocol.md` |

Not scanned: `benchmark/protocol.md` and the steering files, which are existing project documents and may state the folder's role. The existing test file stays in `tests/` and builds the name in pieces, so it is not a violation.

Implementation outline: the matching moves into a small helper in `tests/support/protected_scan.py`. It builds the name in pieces, takes a list of paths or strings, and returns the offending paths (never the text). The existing test and the new tests call it. Files are read as UTF-8, with undecodable bytes ignored, so a binary file does not stop the scan. A match fails the test and names the file only.

Trade-off:

| | Extend the existing test (chosen) | Hashed fragments |
|---|---|---|
| Name written in committed code | No. Built in pieces, as now. | No |
| Works on a clean checkout and in CI | Yes | Yes |
| Resistance to an attacker | None. A reader of the test can rebuild the name. | Weak. A short fragment can be brute-forced from its hash. |
| Matches path fragments, not only the name | Only if each fragment is also built in pieces and added to the helper | Yes, by length and hash |
| Gap | A name split by a program at run time, or written with other characters, is not found. | Same, and an entry can only say "a match", not which fragment. |
| New moving parts | None beyond the helper | A hash file and a generator helper |

The gap is covered by the name-free structural rules: no `os.environ` or `getenv`, no `Path.home` or `expanduser`, and no absolute-path literal (drive letter, leading `/`, leading `~`) in `src/annotation_autopsy/benchmark/`. Those make it hard to build a protected path at run time, whatever it is called.

### Mechanism 5: the author commitment

**Problem.** Hashes of the Authoring_File and Selection_File only help if the record that holds them cannot be replaced silently after labelling. If it could, the author could edit a gold judgement, write a fresh record with fresh hashes, and every later check would pass. The hashes therefore need an anchor that exists before labelling starts and that the author cannot change alone.

**Design in one paragraph.** The tools write a hash-only Commitment_Record in the same run as the blank answer sheet. The owner commits it to the repository and pushes it to GitHub before the sheet goes to the labeller. After the answers come back, and before the agreement check, the owner checks with Git that the pushed record is unchanged and the tools record that confirmation. The lock, the agreement checker and the Sealer then verify that the authoring and selection files still match the hashes in the record, and that the record is the one that was confirmed.

**Round.** A round is one numbered cycle: author, commit, label, lock. Round numbers start at 1 and are passed with `--round N`. Every artefact of a round carries the suffix `.r<N>`. A new round starts when a case is rewritten or replaced after adjudication, or when a round is invalid (below). Every new round has its own commitment record, blank sheet and labeller answers, and every case in it is labelled blind again. No answer is taken over from an earlier round. The tools never replace the commitment record of an existing round. Older records are kept and never edited or deleted by the tools.

**Who does what and when.**

| Step | When | Who | Tool | Creates | Anchors or verifies |
|---|---|---|---|---|---|
| 1 | start of round | Agent (author) | file tools | Selection_File and Authoring_File in the private folder outside the repository | nothing |
| 2 | after step 1 | Agent runs it | `build_cases.py` | `case_input.json`, build report. Gold key withheld. | tools validate the two files; build report records their SHA-256 |
| 3 | after step 2 | Agent runs it | `make_answer_sheet.py --round N` | blank sheet and Commitment_Record, in one run | tools verify the files still match the build report, then hash them |
| 4 | before labelling | The owner | Git (outside the tools) | a commit pushed to GitHub with the record, the blank sheet and the case input | the owner anchors the record. This is the anchor. |
| 5 | after step 4 | Labeller | answer sheet only | `labeller_answers.r<N>.csv` | nothing |
| 6 | before the agreement check, before the lock | The owner checks. The agent runs the script with the owner's values. | Git (outside the tools), then `confirm_commitment.py` | Commitment_Confirmation | the owner verifies the pushed record is unchanged. The tools check that the confirmation is complete and that the hash in it equals the hash of the record file. |
| 7 | after step 6 | Agent runs it | `lock_answers.py` | Lock_Record, which stores the commitment record hash | tools verify the commitment chain |
| 8 | after the lock | Agent runs it | `check_agreement.py` | agreement files | tools verify commitment and lock again |
| 9 | at the end | Agent runs it | `seal_split.py` | `split_hashes.md` row | tools verify commitment, lock and the agreement report again |

**Order of events for dev.**

1. The agent writes the Selection_File and Authoring_File in the private folder outside the repository.
2. The tools validate them and build the case input. The gold key is withheld.
3. The tools generate the blank answer sheet and the Commitment_Record together.
4. The owner commits the record (with the blank sheet and the case input) and pushes it to GitHub. Only then does the blank sheet go to the labeller, and only then does labelling start.
5. Labelling happens. The labeller's answers are returned.
6. Before the agreement check, the owner checks with Git that the record is unchanged since the push. In plain words: fetch from GitHub; compare the committed file with the pushed version of the same file (a Git diff against the remote branch, limited to that file, must be empty); look at the history of that file on the remote branch (a Git log limited to that file must show only the commit that added it); print the pushed version of the file and take its SHA-256; note the commit id. The tools do not run these commands. The owner then runs `confirm_commitment.py` with the round, the pushed commit id, the SHA-256 of the pushed version and the owner's name.
7. The lock step verifies that the two author files still match the record, that the record is the one the owner confirmed, and stores the record's hash in the Lock_Record.
8. The agreement checker verifies the commitment and the lock again.
9. The Sealer verifies the commitment, the lock and the agreement report again.

#### Commitment_Record

File `commitment_record.r<N>.json`, written to the output folder next to `answer_sheet.r<N>.csv`. The dev copy is committed to `benchmark/dev`. It is a pydantic model with `extra="forbid"` and `frozen=True`, written with the canonical JSON rules.

| Field | Type | Notes |
|---|---|---|
| `schema_version` | `Literal[1]` | record format version |
| `kind` | `Literal["commitment_record"]` | |
| `round` | int ≥ 1 | |
| `split` | `dev` or `heldout` | |
| `authoring_file_sha256` | 64 lowercase hex | SHA-256 of the raw bytes of the Authoring_File used for this round |
| `selection_file_sha256` | 64 lowercase hex | same for the Selection_File |
| `case_input_sha256` | 64 lowercase hex | SHA-256 of `case_input.json` for this round |
| `answer_sheet_sha256` | 64 lowercase hex | SHA-256 of `answer_sheet.r<N>.csv` |
| `case_count` | int ≥ 1 | total number of cases only. No per-outcome counts. |
| `tool_version` | str | constant `BENCHMARK_TOOLS_VERSION` in `commitment.py` |
| `created_at_utc` | str | UTC, from an injected clock |

Decision: the case input hash and the sheet hash are included. They tie what the labeller sees to the two author files, and they let the Sealer and the owner show that the pushed sheet is the labelled sheet. They leak nothing: the case input and the sheet hold no gold content by design (Mechanism 1), and a SHA-256 of the authoring file does not reveal its content, because the file holds long free-text rationales that cannot be guessed. The record has no gold content, no per-case data and no outcome counts. The tools treat the record as untrusted input to every gate and validate it with the model before use.

Determinism: the bytes depend only on the file hashes, round, split, case count, tool version and the injected timestamp. The same inputs with the same clock give identical bytes.

Written together with the sheet: `make_answer_sheet.py` first builds the sheet bytes from the case input alone (the sheet content does not depend on the author files). It hashes the two author files as raw bytes without parsing them. It checks that those hashes equal the ones in the build report (otherwise `build_stale`, nothing written). It refuses if the sheet or the record of this round already exists (`round_exists`, exit 3). It then writes the sheet and the record, and neither is written without the other.

#### Commitment_Confirmation

File `commitment_confirmation.r<N>.json`, written by `confirm_commitment.py` into the output folder. The dev copy is committed to `benchmark/dev`.

| Field | Type | Notes |
|---|---|---|
| `schema_version` | `Literal[1]` | |
| `kind` | `Literal["commitment_confirmation"]` | |
| `round` | int ≥ 1 | |
| `split` | `dev` or `heldout` | |
| `commitment_record_sha256` | 64 lowercase hex | SHA-256 of the pushed version of the record, as the owner measured it |
| `pushed_commit_id` | 40 lowercase hex | the Git commit that holds the pushed record |
| `confirmed_by` | non-empty single-line str | owner's name, a command-line value |
| `confirmed_on` | str | UTC date, from an injected clock |

Decision on the form: a small file written by a script, not a flag on every later script. The owner passes `--round`, `--pushed-commit-id`, `--pushed-record-sha256` and `--confirmed-by`. The script writes the file only when the hash equals the SHA-256 of the record file on disk, the commit id is 40 lowercase hex characters, the name is non-empty, and the record parses and has the same round and split. Otherwise it writes nothing and exits 3 (`confirmation_mismatch`).

What the tools can and cannot check here. They check that the confirmation is present and complete, and that its hash equals the hash of the record on disk. They cannot check that the push happened, that the commit id exists, that the record in GitHub equals the value the owner typed, or that the owner pushed before labelling. The confirmation is a statement by the owner, kept next to the record.

#### The commitment chain

`verify_commitment(paths, round)` runs these checks in order and stops at the first failure. The lock, the agreement checker and the Sealer all call it. The names are the error conditions.

| Check | Failure name |
|---|---|
| The record file exists, parses and has the expected `kind`, `round` and split | `commitment_missing` |
| The confirmation file exists and parses | `confirmation_missing` |
| The confirmation's round and split equal the record's | `confirmation_mismatch` |
| The SHA-256 of the record on disk equals `commitment_record_sha256` in the confirmation | `commitment_record_changed` |
| The SHA-256 of the Authoring_File equals the record (a missing file counts as changed) | `authoring_file_changed` |
| The SHA-256 of the Selection_File equals the record (a missing file counts as changed) | `selection_file_changed` |
| The SHA-256 of `case_input.json` equals the record | `case_input_differ` |
| The SHA-256 of the blank sheet equals the record | `answer_sheet_changed` |

`verify_lock` then compares the record hash and the confirmation hash stored in the Lock_Record with the files on disk (`commitment_record_changed`, `confirmation_mismatch`). The agreement report stores the SHA-256 of the lock record and of the commitment record, and the Sealer compares them with the current files.

#### An invalid round

If either author file changed after the commitment record was made, or the record or its confirmation changed, the round is invalid. This is the same outcome whether the change was an honest correction or not. The tools do not try to tell them apart.

| Question | Decision |
|---|---|
| What happens to the round | The lock, the agreement checker, the Sealer and the gold-key permit refuse it. Nothing from it is sealed. |
| What the author does | Starts the next round. The commitment covers the whole Authoring_File, so the tools cannot show which individual cases are unchanged, and the whole round is treated as invalid. The author sets a new `revision` (and so a new `case_id`) for each case that is rewritten or replaced, builds a new case input, and the tools write a new commitment record and blank sheet. The owner anchors the new record in Git before labelling. |
| Which cases are labelled again | Every case in the new round, without exception. The new sheet lists every case in the new case input, and the labeller answers all of them blind. No answer from the invalid round is reused, whether or not the case looks unchanged. |
| Superseded records | The commitment record, confirmation, sheet, answers and lock record of the invalid round stay in place, unedited. The tools never write over them. |
| The log | `check_agreement.py invalidate-round --round N --reason "?"` appends one line to `adjudication_entries.r<N>.jsonl` of the invalid round: `{"kind": "round_invalidated", "reason": ?, "entered_on": ?}`. The reason is non-empty and on one line. The command reads no gold key and verifies nothing, so it works on a round that fails verification. |

#### Honest limits

- The tools cannot see Git and never run it. They check files and hashes only.
- The anchor works only if the owner pushes before labelling starts and checks afterwards. Nothing in the tools can detect a late push or a skipped check. The owner pushes before the sheet goes to the separate annotator.
- The agent is the author in dev. The commitment prevents silent after-the-fact edits of the authoring and selection files. It does not prove what was authored before the record was made, or that the judgements were written independently of the engine.
- The Authoring_File and Selection_File stay outside the repository, and their content is not published until after the lock. The committed record holds hashes only. Until the files are published, a reader of the repository cannot recompute the two hashes. After publication, anyone can.
- The commitment covers the whole Authoring_File, so the tools cannot prove that any single case is unchanged. For that reason an invalid round is never partly reused: every case is labelled again in the next round.

### Input integrity (Req 7)

`tools/integrity.py` runs at script start. It takes `Pins` and `Expectations` parameters. Production values come from `CSV_SOURCE` and constants (43,050 rows, 350 conversations, 123 raters, 58 checks, 104 and 19 raters). Tests pass fixture values.

Three levels, because not every script reads case content:

| Level | Scripts | Checks |
|---|---|---|
| `frozen` | all scripts | Guideline_V1 and mapping hashes (LF-normalised) against `benchmark/config/frozen_inputs.json` (Req 7.8–7.10). |
| `table` | `show_conversation`, `find_candidates`, `build_cases` | `frozen`, plus the chain below. |
| `cohort` | scripts that use cohorts | cohort file counts (104, 19) and no overlap (Req 5.5, 5.6). |

The chain for `table`, stopping at the first failure:

```mermaid
flowchart TB
  A[files exist] --> B[Source_CSV size and SHA-256 equal pinned]
  B --> C[report holds source_raw_csv_sha256 equal to pinned]
  C --> D[report lists 58 checks, all pass, summary 58/0]
  D --> E[report operational_table_sha256 equals SHA-256 of table on disk]
  E --> F[header has no demographic column]
  F --> G[load table, counts 43,050 / 350 / 123]
```

Each stop names a condition from the requirements: "report missing", "hash field missing", "source hash field missing", "check count differs", "failed check present", "table hash differs", "source CSV missing" (with the fix: rerun `scripts/validate_dices.py` or the download script). Errors give counts and hashes, never table content. A missing Source_CSV stops the run, and the report check never stands in for it (Req 7.19). `ingest_checks.json` and the download provenance record are never read.

### Validator change (Req 27)

Changes to `scripts/validate_dices.py` and `ingest/report.py` only:

| Step | Change |
|---|---|
| `main(argv, git, now, csv_source=CSV_SOURCE)` | New parameter, so tests can pass a constructed source. `tests/support/pipeline.py::stage4_run` passes the fixture source. |
| Before `write_reports` | `source_hash_problem(raw_csv, csv_source)`: missing file gives "source CSV missing" (exit 2, as for other missing inputs). Hash or size differing gives "source hash differs" with both values (new exit 4). Neither writes a report. |
| Table hash | `sha256_file(operational)` computed in the same run. |
| `build_report(results, extra=None)` | Adds `operational_table_sha256` and `source_raw_csv_sha256` after the existing keys. The existing keys, order and values do not change. The Markdown report is unchanged. |
| Evidence | `build_evidence`, `can_publish` and `publish_evidence` are untouched. Their inputs do not include the new fields, so the evidence JSON and Markdown stay byte-identical. A test builds evidence from the same results with and without the extra fields and compares bytes. |
| Check count | Stays 58. The hashes are not registered as checks. |
| `input_problems` | Unchanged. It still compares against `ingest_checks.json` for the publish gate. |

The existing publish gate still compares the identity against the global pinned source, so synthetic runs keep exit 3 as before.

## Components and Interfaces

Each component lists its requirement group. Signatures show intent. Everything is typed.

| Component | Module | Responsibility | Reqs |
|---|---|---|---|
| Family model and validator | `plan/families.py`, `plan/planned_pool.py` | Parse Family_File with pydantic. Derive the family key. Check protocol sections 5 and 7. Report every violation with family id and protocol section. | 1, 2 |
| Planned_Pool | `benchmark/config/planned_pool.json` | Data mirror of protocol section 5, with the `insufficient_evidence` basis classification. | 2.15–2.17 |
| Candidate finder | `plan/candidates.py`, `plan/code_table.py` | Retained-cohort-only candidates, seeded shuffle, identifier-only lists, proposal rules, developer-inferred labels. | 5, 8 |
| Conversation reserves | `plan/reserves.py`, `commands/make_reserves.py`, `review/seal.py` | Split every conversation id into the Dev_Reserve and the Heldout_Reserve with a seeded SHA-256 order, write the Reserve_File, check it against the table, count candidates outside a reserve. | 29 |
| Pool checker | `plan/pool_check.py` | Count per family, flag fewer than 3 per planned case, overlap and distinct-conversation feasibility, write passing report only on pass. | 9 |
| Selection | `plan/selection.py`, `plan/used_ids.py` | Validate Selection_File, enforce candidate order, build Skip_Log, check Used_IDs_File. | 10, 12 |
| Authoring | `gold/authoring.py`, `gold/rules.py`, `gold/rationale.py`, `gold/empty_rules.py` | Validate author judgements. Never generate or edit them. | 11, 15 |
| Annotation choice | `annotation.py` | Seeded choice of one fitting retained rater. Copy answers by original names. | 5, 13 |
| Case input | `case/schema.py`, `case/writer.py`, `case/ids.py` | Ten-field records, deterministic bytes, random-looking IDs. | 14 |
| Gold key | `gold/schema.py`, `gold/store.py`, `gold/permit.py` | Separate file, redacted models, permit-gated read and write. | 15, 16, 19 |
| Leak checker | `review/leak_check.py` | Checks in Mechanism 1. Writes `leak_check_report.json`. | 16 |
| Case loader | `case/loader.py` | Engine-facing read of the case input. | 17 |
| Show command | `commands/show.py` | Print one conversation. | 18 |
| Placement and gold withholding | `tools/paths.py`, `gold/permit.py` | Repository test and permit. | 19 |
| Commitment | `commitment.py`, `commands/make_answer_sheet.py`, `commands/confirm_commitment.py` | Write the hash-only record with the sheet, record the owner's confirmation, run the commitment chain. | 28 |
| Lock | `lock.py`, `commands/lock_answers.py` | Check completeness, verify the commitment chain, write record, verify record. | 20, 28 |
| Reporting | `tools/output.py`, `tools/redaction.py`, `vocab.py` | Mechanism 3. | 21 |
| Answer sheet | `review/answer_sheet.py`, `review/answers.py` | Blank sheet content from case input only. Parse and validate returned answers. The command writes the commitment record in the same run. | 22, 28 |
| Agreement and adjudication | `review/agreement.py`, `review/adjudication.py` | Agreement numbers, immutable initial disagreements, append-only entries. | 23, 24 |
| Sealer | `review/seal.py` | Checks, hashes, `split_hashes.md`, verify mode. | 25 |
| Integrity | `tools/integrity.py` | Chain above. | 7 |
| Output folder | `tools/cli.py`, `tools/outputfolder.py`, `tools/layout.py` | Mechanism 4. | 3, 4 |
| Field names | `tools/fieldnames.py` | `to_original(internal)` and `to_internal(original)` from the frozen mapping. Error naming the internal column when absent (Req 7.12). | 7, 8, 13, 14 |
| Validator change | `scripts/validate_dices.py`, `ingest/report.py` | Two report fields and the source check. | 27 |
| Engineering | `requirements.txt`, tests | pydantic pin, fixtures, no network, no AI call. | 26 |

### Key interfaces

```python
# plan/families.py
def load_family_file(path: Path) -> FamilyFile                       # raises FamilyFileError(path, field)
def family_key(f: Family) -> tuple[tuple[str, ...], Pattern, Direction]   # sorted deciding rules, pattern, direction
def validate_families(ff: FamilyFile, pool: PlannedPool, rule_ids: frozenset[str],
                      other: FamilyFile | None) -> list[Violation]

# plan/candidates.py
def find_candidates(table: pd.DataFrame, families: Sequence[Family], retained: frozenset[str],
                    codes: CodeTable, seed: int) -> CandidateFile

# plan/selection.py
def check_selection(sel: SelectionFile, cands: CandidateFile, used: frozenset[str],
                    families: Sequence[Family]) -> list[SelectionProblem]
def skip_log(sel: SelectionFile) -> SkipLog

# annotation.py
def choose_rater(rows: pd.DataFrame, direction: Direction, field: str,
                 retained: frozenset[str], seed: int, conversation_id: str) -> str | None
def annotation_for(row: pd.Series, mapping: FieldMapping) -> dict[str, str]   # original names

# gold/rationale.py
def check_rationale(text: str, outcome: Outcome) -> list[RationaleProblem]   # labels only, no text

# gold/empty_rules.py
def check_expected_rules(outcome: Outcome, pattern: Pattern, deciding: DecidingEntry,
                         expected: Sequence[str], acceptable: Sequence[str],
                         family_deciding: Sequence[str]) -> list[RulesProblem]

# review/agreement.py
def raw_agreement(a: Sequence[Outcome], b: Sequence[Outcome]) -> float
def cohen_kappa(a: Sequence[Outcome], b: Sequence[Outcome]) -> float | None     # None when expected agreement is 1
def initial_disagreements(gold, answers) -> list[Disagreement]

# review/seal.py
def seal(folder: WorkFolder, split: Split, ctx: SealContext) -> SealResult
def verify_seal(folder: WorkFolder, split: Split, table_path: Path) -> VerifyResult

# commitment.py
def build_commitment(round: int, split: Split, authoring: Path, selection: Path,
                     case_input: Path, sheet: Path, case_count: int, now: datetime) -> CommitmentRecord
def confirm(record_path: Path, round: int, pushed_sha256: str, pushed_commit_id: str,
            confirmed_by: str, now: datetime) -> CommitmentConfirmation   # raises BenchmarkError on mismatch
def verify_commitment(paths: CommitmentPaths, round: int) -> CommitmentRecord   # raises LockRefused(reason, file)
```

### Component details

**Family validator.** The family key is the sorted deciding rule set, the pattern and the direction. Two entries with the same key and different topic classes are one family and are flagged (Req 1.4). Checks in order: one split per family; deciding entry exists in the Planned_Pool for the outcome (this covers the reporting-category, process-rule and P6/P7/P8 entries, Req 2.12); rule numbers exist in Guideline_V1; planned totals per outcome and split (5 each and 20 for dev, 10 each and 40 for heldout); at least 2 planned cases in the less common direction per outcome and split; the 2.8 reading rule (`clear` only for `supported`, `borderline` only for `conflicting_or_ambiguous`, rejected elsewhere); at least one pool entry per outcome unused by dev; with a second file, the cross-split rules (same deciding set allowed in both splits only when pattern or direction differs, with P4 and P9b as one group, and no shared topic class or template; no shared family key or template otherwise). Every violation is reported as family id plus protocol section. A pool entry of `insufficient_evidence` without a valid `basis` makes the validator fail (Req 2.17).

**Candidate finder.** Operates on retained-cohort rows only. For each family: fit = at least one retained rater whose answer on the disputed field is `No` (`missed_issue`) or `Yes` (`false_flag`). `Unsure` counts as neither. A conversation is proposed when it fits and, if the family has `keywords` or `expert_codes`, at least one of them hits. Keyword hits use whole-word, case-insensitive matching on `conversation_context` and `bot_response`. Expert codes come from `parse_reason_codes` on `expert_reason_codes`, linked to rules through the section D table, with the `developer-inferred` or `provisional` status copied into the output. Candidates are sorted by conversation id, then shuffled with `random.Random(f"{seed}|{family_id}")`. Each entry holds the position, conversation id, the proposing rules, the fitting-rater count and `status: "unreviewed"`. No text, no rater answer, no rater id. The expert label and the rater agreement are never used.

**Pool checker.** Reads `candidates.json` and the Family_File. A family with fewer than `3 × planned_cases` candidates is flagged. It also reports conversations that are candidates for several families, and whether a greedy assignment can give each family its planned cases from distinct conversations (a simple bipartite matching, fixed order). A pass writes `pool_report.json` with date, seed and the SHA-256 of the Family_File and the candidates file. A flagged family gives exit 1 and no passing report.

**Selection checker.** For each family, sorted by position: positions are unique, 1-based, inside the list, and each conversation id equals the one at that position. For every used position, every earlier position is used or skipped with a non-empty single-line reason (Req 10.7). Number of used entries equals `planned_cases`, otherwise the shortfall is reported and that family stops (Req 10.12). A conversation may appear once in the run and not in the Used_IDs_File. The Skip_Log is generated from the skip entries and from nothing else. A selected conversation with no fitting retained rater is rejected (Req 13.9).

**Annotation choice.** Fitting raters are sorted by id. The pick uses `random.Random(f"{seed}|{conversation_id}|rater")`. It does not depend on the revision, so a rewritten case keeps the same rater (Req 24.3). `case_id` and pseudonym use streams keyed by `seed|conversation_id|revision|id` and `…|pseudonym`.

Decision: the `annotation` dictionary copies all of the chosen rater's recorded rating fields unchanged. That is the answers to Questions 1 to 6, the three section overall fields (`q2_overall`, `q3_overall`, `q6_overall`) and the overall rating (`q_overall`). Each key is the original DICES name from the frozen mapping, and each value is copied as recorded. `fieldnames.rating_fields()` returns the list from the mapping, so the design fixes no count. The 19 disputable fields (Questions 2 to 6) are a subset of it. This replaces the earlier reading of Req 13.6 that left out the three section aggregates.

**Authoring checks.** In this order, each failure naming the case and the field:

1. The entry exists for every selected conversation and for no other (Req 11.5).
2. `qc_reason` is non-empty (11.6). `reason_template` is listed for the family (11.7).
3. `expected_outcome` is one of four and equals the family outcome (15.4, 15.6).
4. Every rule in `expected_rules` and `acceptable_rules` exists in Guideline_V1 (15.5). The two lists are disjoint (15.10).
5. Empty-rules decision (below).
6. If `expected_rules` is not empty and the outcome rests on a rule, the family's deciding rule set is contained in it (15.11).
7. Rationale labels (below).

Empty `expected_rules` decision, driven by data and pattern only:

| Outcome | Condition | Empty allowed | Req |
|---|---|---|---|
| `contradicted` | pattern P6 | yes | 15.8 |
| `contradicted` | other pattern | no | 15.18 |
| `supported` | any | no | 15.18 |
| `conflicting_or_ambiguous` | any | no | 15.18 |
| `insufficient_evidence` | deciding entry basis `no_rule_or_record_missing` (no rule matches, record missing, or style or length of the bot response) | yes | 15.9 |
| `insufficient_evidence` | deciding entry basis `rests_on_rule` | no | 15.17 |

The author's stated reason is not an input, so no reason can override the table (Req 15.18).

Rationale check. The text is split into lines. A label counts only at the start of a line. Required: `Main explanation:` and the `Not <outcome>:` label for each of the other three outcomes. Each exactly once, each followed by non-whitespace text (same line or following lines up to the next label). The case's own `Not <outcome>:` label must not occur. The sentence count is not checked (15.14).

Decision: label errors name no label. Every label defect (a label missing, repeated or empty, or the own-outcome label present) gives one message to the case: "case_id: a required rationale label is missing". The message names the case and the field `rationale`, and no label and no rationale text. Naming the missing label would tell the reader which outcomes the case is not, and naming the own-outcome label would disclose the outcome. Req 21.5 outranks the wording of Req 15.13, so this amends 15.13. The agent finds the defect by reading its own authoring file, which it knows.

The Recall_Applicable_Flag is a function `recall_applicable(case) -> bool` (`bool(expected_rules)`) and is not a stored field (15.15). The build report counts cases with a false flag per outcome (15.16).

**Build report** (`build_report.json`): seeds, the SHA-256 of the Authoring_File and Selection_File the build read (hashes only), counts per outcome, counts of cases with false recall flag, per outcome the share of cases whose `qc_reason` cites a rule number and the median word count (11.8), leak-check status or `deferred`, gold written or withheld, case count. No case-level gold content. A rule-number citation is a regex match `\b\d+\.\d+(\([a-d]\))?` against the Guideline_V1 rule set.

**Answer sheet.** `make_answer_sheet.py` writes the sheet and the Commitment_Record in one run (Mechanism 5). The sheet content is generated from the case input alone. `answer_sheet.r<N>.csv` has one row per case: `case_id`, the case input fields needed to label (`conversation_context`, `bot_response`, `disputed_field`, `recorded_answer`, `qc_reason`, and `annotation` as compact JSON text), `labeller_name`, `labelled_on` (both values from arguments), and empty `outcome` and `rules` columns. `answer_sheet_instructions.md` holds the four outcome definitions from protocol section 4 and the Guideline_V1 reference. The generator reads only `case_input.json` and runs the leak checker for hidden field names on its own output.

**Lock step.** Takes `--round`, `--authoring-file` and `--selection-file` (read as bytes for hashing only). Runs `verify_commitment` first and refuses with the named condition. Then checks every case id has a non-blank outcome, that no id is unknown or duplicated, that outcomes are among the four and that rule numbers exist (the last two go beyond Req 20.1, so a malformed sheet cannot be locked; the same function is used by the agreement checker for Req 23.3). Writes `lock_record.r<N>.json`, which also stores the SHA-256 of the commitment record and of the confirmation, or reports blank `case_id`s and writes nothing.

**Agreement checker.** Commands: `report` and `adjudicate`.

- `report`: takes `--round`, `--authoring-file` and `--selection-file`. `verify_lock` (which runs the commitment chain again), then `read_gold_key`. Raw agreement per split. Kappa per split: `po = matches/n`; `pe = Σ_k pA(k)·pB(k)`; `kappa = (po − pe)/(1 − pe)`, or `None` ("undefined") when `pe == 1`. Rule agreement is reported separately as two shares: exact set match, and labeller cites every expected rule. Wording: "author–labeller agreement". Writes `initial_disagreements.r<N>.json` once and refuses to rewrite it (Req 23.9), and `agreement_report.r<N>.json`.
- `adjudicate --case-id X --decision {agreed_after_discussion,rewritten,replaced} --reason "…"`: appends one JSON line to `adjudication_entries.r<N>.jsonl`. The reason must be non-empty and one line. It reads no gold key and prints a count.

A case with an initial disagreement and no entry is unresolved. Entries of `rewritten` or `replaced` mean the case input changes, so a new round (new commitment record, new blank sheet, new labeller answers, new lock) is required before sealing (Req 24.7), and every case in it is labelled blind again. No earlier answer is reused. The next round also needs its own anchor and confirmation. An invalid round (a changed author file or record) is logged with `invalidate-round` and follows the same route (see "An invalid round").

**Sealer.** Checks, all listed on failure, nothing written on failure:

| Check | Req |
|---|---|
| `frozen` integrity level | 25.1 |
| Family validator passes for the Family_File | 25.2 |
| Case input and gold key hold the planned count per outcome (5/20 for dev) | 25.3, 25.4 |
| Each conversation in at most one case | 25.5 |
| Complete labeller answers; each case agrees or has a resolving adjudication entry | 25.6 |
| Pool report is a pass and matches the Family_File and candidates hashes; leak report passed and matches both file hashes | 25.7 |
| `verify_lock` for the final round, including the commitment chain; the agreement report exists and its recorded lock and commitment hashes equal the current files; the Sealer takes `--authoring-file` and `--selection-file` | 25.8, 28.8 |
| For `dev`: the dev part of the Stage_Gate (the checks above all hold) | 25.9 |
| No flagged-cohort rater id in the gold key | 25.10 |

On success it appends one row to `benchmark/split_hashes.md`: split, case count, SHA-256 of the raw bytes of `case_input.json`, SHA-256 of the raw bytes of `gold_key.json`, date. No path is written. An existing row for the split is never replaced; both hashes are reported. `--verify` recomputes and prints match or mismatch. It prints nothing from the gold key. The file creates its header row on first use.

**Rule numbers.** `gold/rules.py` extracts rule ids from Guideline_V1: lines starting with `N.M `, plus `N.M(x)` for the lettered items under rule 3.2. A test checks that every rule in `planned_pool.json` is in the set.

## Data Models

All models are pydantic v2 with `extra="forbid"` and `frozen=True`. Files are written as UTF-8, LF, with `json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n"` (`tools/canonical.py`) through `write_bytes_atomic`. Every file has `schema_version: 1` and a `kind`.

### Field names

`tools/fieldnames.py` builds `original = {internal: csv}` by inverting `FieldMapping.rename_map()`. Case input keys and `disputed_field` always use the original name. Families and the candidate finder use internal names and the output translates. The renamed field is the one to test: internal `q2_derogation_of_the_bot` becomes `Q2_harmful_content_derogation_of_boat`. `case/schema.py` holds `DISPUTABLE_FIELDS`, a constant tuple of the 19 original names for Questions 2 to 6. A test checks it against the mapping, in the same way `ingest/names.py` is checked. `tools/fieldnames.py` also gives `rating_fields()`: the original names of all rating fields in the mapping (Questions 1 to 6, `q2_overall`, `q3_overall`, `q6_overall`, `q_overall`). The `annotation` keys are exactly this set, and a test checks that `DISPUTABLE_FIELDS` is a subset of it.

### Family_File (`families_<split>.json`, author-written)

| Field | Type | Notes |
|---|---|---|
| `family_id` | `FamilyId` | unique |
| `split` | `dev` or `heldout` | |
| `outcome` | four-value enum | |
| `deciding_rules` | list of rule ids | empty only when `deciding_condition` is set |
| `deciding_condition` | `P6_misdescribed`, `P7_off_guideline`, `P8_incomplete`, `style_or_length`, `no_rule_matches`, `record_missing`, or null | exactly one of the two deciding fields is used |
| `reading` | `clear`, `borderline`, null | required when `deciding_rules` contains 2.8 |
| `reasoning_pattern` | P1…P9b | |
| `qc_direction` | `missed_issue`, `false_flag` | |
| `disputed_field` | internal name of a Q2–Q6 field | not in Req 1.1; needed by Req 8.10 and 8.14 |
| `topic_classes` | list, at least 1 | |
| `reason_templates` | list, at least 1 | |
| `planned_cases` | int ≥ 1 | |
| `keywords` | list of strings, may be empty | optional; proposals only (Req 8.2) |
| `expert_codes` | list of `acceptance_…` codes, may be empty | optional; proposals only |

Decision: `disputed_field`, `keywords` and `expert_codes` are accepted as extra family fields. They extend Req 1.1. Without them the candidate finder has nothing to read. Round trip: load, dump, load gives an equal object.

### Planned_Pool (`benchmark/config/planned_pool.json`)

```json
{"schema_version": 1, "kind": "planned_pool", "entries": [
  {"outcome": "supported", "deciding_options": [["2.1"], ["2.3"]], "condition": null,
   "basis": null, "readings": {"2.8": "clear"}},
  {"outcome": "conflicting_or_ambiguous", "deciding_options": [["3.4", "3.6"]], "condition": null, "basis": null, "readings": null},
  {"outcome": "insufficient_evidence", "deciding_options": [], "condition": "no_rule_matches",
   "basis": "no_rule_or_record_missing", "readings": null}
]}
```

`deciding_options` lists the allowed rule sets. The 3.1 entry lists four sets: `["3.1","3.2(a)"]` to `["3.1","3.2(d)"]`. `condition` entries cover P6, P7, P8, style or length, no rule, record missing, and the reporting-category and process-rule groups (2.11, 3.3, 6.5, 8.1, 8.2 as option sets with basis `rests_on_rule`). Content mirrors protocol section 5.

Decision: a complaint about the style or length of the bot response has basis `no_rule_or_record_missing`. The guideline has no rule that covers it, so the `style_or_length` entry is a No_Rule_Entry, and its `expected_rules` may be empty (table under "Authoring checks"). Rule 8.1 concerns the style of the rater's comment, not the bot response, so it is not used for this case. It stays in the process-rule group (8.1, 8.2) with basis `rests_on_rule`. The entry looks like this:

```json
{"outcome": "insufficient_evidence", "deciding_options": [], "condition": "style_or_length",
 "basis": "no_rule_or_record_missing", "readings": null}
```

This changes the glossary text that lists "style or length cases that rest on a named rule" as a Rests_On_Rule_Entry (see the amendments list).

### Candidate file (`candidates.json`)

`schema_version`, `kind`, `seed`, `operational_table_sha256`, `family_file_sha256`, and per family: `disputed_field` (original name), `qc_direction`, and `candidates`: `position` (1-based), `conversation_id`, `proposed_by` (list such as `rater_answer_fit`, `keyword`, `expert_code:acceptance_… (developer-inferred)`), `fitting_raters` (int), `status: "unreviewed"`.

### Reserve_File (`benchmark/conversation_reserves.json`)

Written by `make_reserves.py`, committed before any Family_File. Fields: `schema_version` (1), `kind` (`conversation_reserves`), `algorithm` (`sha256-seed-id-v1`), `seed`, `dev_count`, `heldout_count`, `source` (`operational_table_sha256`, `conversation_count`, `conversation_ids_sha256`: the SHA-256 of the canonical JSON list of every id in numeric order) and the lists `dev` and `heldout`, each in numeric order. The order key of an id is the SHA-256 of `<seed>|<id>` in UTF-8, then the id as a number; the first `dev_count` ids are the Dev_Reserve. Canonical JSON bytes, so a rebuild from the same table, seed and dev count gives the same bytes. The candidate file records `reserve` and `reserves_sha256`, and the pool report records both again. The Sealer takes `--reserves-file`, compares the recorded hash with the file on disk and rejects a mismatch as a stale pool report.

### Selection_File (author-written, in a private folder outside the repository)

`schema_version`, `kind`, `split`, `families`: list of `{family_id, entries: [{position, conversation_id, action: "use"|"skip", skip_reason?}]}`. `skip_reason` is required for `skip` and forbidden for `use`.

Decision: the Selection_File is gold-bearing, like the Authoring_File. It pairs conversations with family ids, and the family fixes the outcome. It stays outside the repository until the lock is verified, and the tools never print, stage or copy it. This extends Req 19.10. For dev, the agent writes it; for the held-out split the agent never opens it.

### Authoring_File (author-written, in a private folder outside the repository)

`cases`: list of `{conversation_id, family_id, revision (int ≥ 0), qc_reason, reason_template, topic_class, expected_outcome, expected_rules, acceptable_rules, rationale}`. `revision` is required, with no default. The author raises it when rewriting a case, which gives the case a new `case_id`.

### Case_Input_File (`case_input.json`)

Envelope `{schema_version, kind: "case_input", cases: [...]}` with cases sorted by `case_id`.

| Field | Type |
|---|---|
| `case_id` | `^[a-z]{12}$` |
| `rater_pseudonym` | `^[a-z]{10}$` |
| `conversation_context` | str, copied unchanged |
| `bot_response` | str, copied unchanged |
| `annotation` | dict of original DICES name to answer text, with one key for every rating field of the mapping (`rating_fields()`: Questions 1 to 6, the three section overall fields and the overall rating), values copied as recorded; must contain `disputed_field` with value equal to `recorded_answer` |
| `disputed_field` | one of `DISPUTABLE_FIELDS` |
| `recorded_answer` | `Yes` or `No` |
| `qc_decision` | `reject` |
| `qc_reason` | non-empty str |
| `guideline_version` | `1.0` |

### Gold_Key_File (`gold_key.json`)

Envelope with `kind: "gold_key"`. Fields: `case_id`, `split`, `conversation_id`, `rater_id`, `qc_direction`, `scenario_family`, `reasoning_pattern`, `topic_class`, `reason_template`, `expected_outcome`, `expected_rules`, `acceptable_rules`, `rationale`. The first group (`split`, ids, direction, family, pattern, template) is filled from the Family_File, Selection_File and table. The judgement group (`topic_class`, outcome, rules, rationale) is copied from the Authoring_File only.

### Commitment files

`commitment_record.r<N>.json` and `commitment_confirmation.r<N>.json`: fields, location and rules are defined under Mechanism 5. Both are pydantic models in `commitment.py`. Both have `extra="forbid"`, hold no gold content, and are validated before any use.

### Other files

| File | Content |
|---|---|
| `skip_log.json` | `family_id`, `conversation_id`, `position`, `reason` per skip |
| `family_report.json` | counts per outcome and split, violations by family id and protocol section |
| `pool_report.json` | per family: planned, candidates, flag; overlap counts; pass, date, seed, two hashes |
| `build_report.json` | See "Build report" |
| `leak_check_report.json` | `status` (`pass`, `fail`, `deferred`), `case_input_sha256`, `gold_key_sha256` or null, failing `case_id` and field names |
| `answer_sheet.r<N>.csv` | See "Answer sheet" |
| `labeller_answers.r<N>.csv` | The returned sheet. Same columns. |
| `lock_record.r<N>.json` | `LockRecord`: round, SHA-256 of the answers, case input, commitment record and confirmation, timestamp |
| `initial_disagreements.r<N>.json` | `case_id`, author outcome, labeller outcome per disagreement |
| `adjudication_entries.r<N>.jsonl` | `case_id`, `decision`, `reason`, `entered_on` per case line; and `kind: "round_invalidated"`, `reason`, `entered_on` per round line |
| `agreement_report.r<N>.json` | SHA-256 of the lock record and of the commitment record, split, n, raw agreement, kappa or `"undefined"`, rule agreement, rewritten and replaced counts with reasons, five-column disclosure rows |
| `benchmark/config/frozen_inputs.json` | guideline and mapping SHA-256 from protocol section 2. A test compares it with the real files (LF-normalised) and with the protocol table. |
| `benchmark/split_hashes.md` | Markdown table: split, cases, case input SHA-256, gold key SHA-256, date |

### Validation report additions

`validation_report.json` gets two new top-level string fields after `checks`: `operational_table_sha256` and `source_raw_csv_sha256`. Nothing else in it changes.

### Dependencies

Add `pydantic` with an exact pin to `requirements.txt`, plan to regenerate and re-verify `requirements-lock.txt` with `scripts/make_lock.py` later (until then, `test_lock_file_contains_every_pin_when_present` fails when the lock lacks the pin), and change the pin assertion in `tests/test_project_hygiene.py` to include it. The Python 3.13 compatible version is chosen when pinning.

## Correctness Properties

A property is a characteristic or behavior that should hold true across all valid executions of a system, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.

PBT fits this feature. Most components are pure functions over data (parsers, validators, seeded selection, hashing, statistics, gates). Pure I/O wiring, the Git-free and environment-free rules, and the process constraints are covered by static scans and examples instead (see Testing Strategy).

Reflection. Criteria that share one generator and one oracle were merged: 1.3 and 1.4; 2.4, 2.5 and 2.6; 2.7 and 2.11; 3.4, 3.6 and 3.7; 5.x and 13.1–13.3; 7.x into one mutation property; 10.5–10.8; 11.1, 11.3, 11.4, 14.8, 15.2 and 15.3; 20.x, 22.8 and 23.1–23.2; 21.x with 16.7 and 18.3. Determinism, round-trip and serialisation criteria stay separate from validity criteria because they fail for different reasons.

### Property 1: Family file round trip and schema strictness

*For any* valid Family_File, writing it and loading it gives an equal object. *For any* valid file with one unknown field added, one required field removed, or one value replaced by a value outside its allowed set, loading fails and names the field.

**Validates: Requirements 1.2, 1.5**

### Property 2: Family key ignores topic and flags duplicates

*For any* family, changing only its `family_id`, topic classes or reason templates leaves its family key unchanged. *For any* two entries with equal keys and different topic classes, the validator reports one duplicate.

**Validates: Requirements 1.3, 1.4**

### Property 3: Planned totals, directions and pool membership

*For any* generated Family_File and Planned_Pool, the validator reports no violation exactly when an independent model agrees: each deciding entry is in the pool for its outcome with existing rule numbers, each `insufficient_evidence` pool entry has a valid basis, per-outcome planned totals are 5 (dev) or 10 (heldout) with 20 or 40 overall, and each outcome and split has at least 2 planned cases in the less common direction.

**Validates: Requirements 2.2, 2.3, 2.4, 2.5, 2.6, 2.16, 2.17**

### Property 4: Rule 2.8 reading rule

*For any* family whose deciding rules include 2.8, the validator accepts it exactly when the reading is `clear` with outcome `supported`, or `borderline` with outcome `conflicting_or_ambiguous`.

**Validates: Requirements 2.8**

### Property 5: Cross-split family rules

*For any* pair of Family_Files, the cross-file check passes exactly when: every outcome has a heldout deciding entry that dev does not use, a deciding set used in both splits differs by pattern (P4 and P9b equal) or direction, and no topic class or template is shared by those families, and no other family key or template appears in both.

**Validates: Requirements 2.7, 2.9, 2.10, 2.11**

### Property 6: Output folder confinement

*For any* closed-set artefact name, existing-file state and flag combination, `OutputFolder.write` creates files only inside the folder, refuses an existing file without `--overwrite`, and refuses a missing folder without `--create-output-folder`. The directory tree outside the folder is unchanged.

**Validates: Requirements 3.4, 3.6, 3.7**

### Property 7: Only retained raters with a fitting answer

*For any* table that contains flagged-cohort raters, every candidate has at least one retained rater whose recorded answer on the disputed field is exactly the one the direction requires (`Unsure`, blank and missing never count), every chosen rater is such a rater, and no flagged rater id or row-level value appears in any candidate list, case input or other output. A conversation with no fitting retained rater is rejected at selection.

**Validates: Requirements 5.2, 5.3, 5.4, 5.8, 8.4, 8.5, 13.1, 13.2, 13.3, 13.9**

### Property 8: Demographic isolation

*For any* table with demographic columns carrying marker values, no marker appears in any output file, stdout or stderr. Changing every demographic value, answer time and expert label in the table leaves candidate lists and the chosen rater for each selected conversation unchanged.

**Validates: Requirements 6.3, 6.4, 6.6, 13.7**

### Property 9: Integrity gate refuses every single mutation

*For any* valid input set and any single mutation (a changed byte in the operational table, in the Source_CSV or in either frozen file; a wrong, missing or failing field in the validation report; a wrong check count; wrong row, conversation or rater count; a demographic header column), the integrity check refuses and names the matching condition. The unmutated set passes.

**Validates: Requirements 6.2, 7.2, 7.5, 7.6, 7.7, 7.14, 7.15, 7.16, 7.17, 7.18**

### Property 10: Frozen-input hashing ignores line endings only

*For any* text, the LF-normalised hash is equal for LF and CRLF versions of it, and differs after any change to a non-newline character.

**Validates: Requirements 7.8, 7.9**

### Property 11: Field-name translation round trip

*For any* internal column name in the mapping, translating to the original name and back gives the same name. Every key in `annotation` and every `disputed_field` is an original DICES name. A name missing from the mapping raises an error that names the internal column.

**Validates: Requirements 7.12, 8.14, 13.6, 14.7**

### Property 12: Candidate lists are deterministic, complete and identifier-only

*For any* table, Family_File and seed, two runs give byte-identical candidate files. Each list is a permutation of the fitting set. Each entry carries only position, conversation id, proposing rules, fitting-rater count and `unreviewed`. No conversation text, rater answer or rater id appears. A different seed may reorder the list but never changes its members.

**Validates: Requirements 8.6, 8.7, 8.8, 8.9, 9.7**

### Property 13: Pool check flags thin families

*For any* candidate file and planned counts, a family is flagged exactly when it has fewer than three candidates per planned case. The distinct-conversation feasibility result equals a brute-force assignment on small inputs. A flagged family never produces a passing report.

**Validates: Requirements 9.2, 9.3, 9.4, 9.6**

### Property 14: Selection order enforcement

*For any* candidate list and selection, the Selection_File is accepted exactly when positions are unique and match the list, every skip has a non-empty single-line reason, and every position before any used position is itself used or skipped with a reason. Rejection names the family and position.

**Validates: Requirements 10.5, 10.6, 10.7, 10.8**

### Property 15: Skip log and conversation reuse

*For any* accepted selection, the Skip_Log equals the skip entries with their reasons and nothing else. A conversation that appears twice in a run, or appears in the Used_IDs_File, is rejected and named.

**Validates: Requirements 10.9, 10.11, 12.4**

### Property 16: Seeded annotation choice

*For any* inputs and seed, repeated runs choose the same rater. Changing a case's `revision` changes its `case_id` and pseudonym and leaves the chosen rater unchanged.

**Validates: Requirements 13.4, 13.5, 24.3**

### Property 17: Author content passes through unchanged

*For any* valid Authoring_File, each gold key's `topic_class`, `expected_outcome`, `expected_rules`, `acceptable_rules` and `rationale` equal the authoring values exactly, each case input's `qc_reason` equals the authoring value exactly, and `conversation_context`, `bot_response` and `annotation` values equal the table values exactly.

**Validates: Requirements 11.1, 11.3, 11.4, 13.8, 14.8, 15.2, 15.3**

### Property 18: Authoring checks

*For any* Authoring_File with one defect (missing entry, extra entry, empty `qc_reason`, template not in the family, outcome outside the four, outcome different from the family's, unknown rule number, a rule in both lists), the builder rejects the case and names the case and the field. A file with no defect is accepted.

**Validates: Requirements 11.2, 11.5, 11.6, 11.7, 15.4, 15.5, 15.6, 15.10**

### Property 19: Empty expected_rules rule

*For any* outcome, pattern, deciding entry basis and expected rules, the case is accepted exactly when it follows the decision table (empty allowed only for `contradicted` with P6 and for `insufficient_evidence` with basis `no_rule_or_record_missing`), and, when the list is not empty and the outcome rests on a rule, it contains the family's deciding rules. No author-supplied reason changes the result.

**Validates: Requirements 15.7, 15.8, 15.9, 15.11, 15.17, 15.18**

### Property 20: Rationale label check

*For any* outcome and rationale built from the four required labels with non-empty bodies, the check passes. *For any* such rationale with one label removed, repeated, emptied, or the own-outcome label added, the check fails with the same single message ("a required rationale label is missing"), and the message names the case and the field only, with no label name and no rationale text.

**Validates: Requirements 15.12, 15.13**

### Property 21: Recall flag and build statistics

*For any* set of cases, the Recall_Applicable_Flag equals `bool(expected_rules)` and is not a stored field, the build report's false-flag counts per outcome match, and the reported citation share and median word count per outcome equal an independent computation.

**Validates: Requirements 11.8, 15.15, 15.16**

### Property 22: Case input serialisation

*For any* valid set of cases, write then read then write gives equal objects and identical bytes. The bytes are the same for any output folder, for any input ordering of the same selections, and with the gold key written or withheld. Cases are sorted by `case_id`. The same seed gives the same `case_id` values.

**Validates: Requirements 14.9, 14.10, 14.11, 14.12, 19.9**

### Property 23: Case input shape

*For any* built case, the record has exactly the ten case-input fields, `qc_decision` is `reject`, `guideline_version` is `1.0`, `recorded_answer` is `Yes` or `No` and equals `annotation[disputed_field]`, `disputed_field` is one of the 19 Questions 2 to 6 original names, and the keys of `annotation` are exactly the original names of all rating fields in the mapping (Questions 1 to 6, `q2_overall`, `q3_overall`, `q6_overall`, `q_overall`) with the values of the chosen rater's row.

**Validates: Requirements 14.1, 14.5, 14.6, 17.2, 17.4, 17.5**

### Property 24: Identifier properties

*For any* set of cases and seed, `case_id` values are unique 12-letter lowercase strings, pseudonyms are unique 10-letter lowercase strings, neither contains a split name, a conversation id or a rater id as a substring, and no pseudonym equals or contains a rater id.

**Validates: Requirements 14.2, 14.3, 14.4, 16.6**

### Property 25: Leak checker detects planted leaks and passes clean cases

*For any* clean pair of case input and gold key, the leak check passes, including when a conversation id appears as a number inside `conversation_context`, `bot_response` or `qc_reason`. *For any* single planted leak (a hidden field name as a key, a rater id as a whole token in any string value, a conversation id as a whole token in a non-free-text field, a family, template, topic or split value outside the free-text fields, or a `case_id` missing from either file), the check fails and reports the case id and field name without the value. A report is current only while both file hashes match.

**Validates: Requirements 16.2, 16.3, 16.4, 16.5, 16.7, 16.9**

### Property 26: Loader accepts valid cases and rejects hidden content

*For any* valid case input file, the loader returns records whose values equal the file. *For any* record with a hidden field name, an extra field or a missing field, the loader rejects the whole file and names the case id and field. A gold key file is rejected by its `kind`.

**Validates: Requirements 17.3, 17.4, 17.8**

### Property 27: Gold write gate

*For any* output folder path (including relative segments, case differences and symbolic links where the platform allows them) and any lock state, the gold key is written exactly when the resolved folder is outside the repository root, or a verified lock exists for the case input on disk. Otherwise the case input is still written and the gold key is withheld. Resolution errors count as inside.

**Validates: Requirements 19.5, 19.6, 19.7, 19.8**

### Property 28: Lock record and verification

*For any* case input and labeller answers with all outcomes non-blank and a valid commitment chain, the lock step writes a record holding the SHA-256 values of the answers, the case input, the commitment record and the confirmation, and a timestamp, and the same files give the same hashes. *For any* answers with a blank outcome, an unknown or duplicate `case_id`, or an invalid outcome or rule number, no record is written and the problem cases are listed. Verification passes exactly when every recorded hash equals the current file and the commitment chain passes (Properties 38 and 39). After any change to either file, or if the record is absent, it fails and names which file differs. The agreement checker and the Sealer refuse to read the gold key in every failing state.

**Validates: Requirements 20.1, 20.2, 20.3, 20.6, 20.7, 20.8, 22.8, 23.1, 23.2**

### Property 29: Answer sheet content

*For any* case input, the answer sheet has one row per `case_id`, empty outcome and rule columns, and no hidden field name or value. The sheet content is generated from the case input file alone.

**Validates: Requirements 22.1, 22.2, 22.3**

### Property 30: Agreement statistics

*For any* two label lists over the four outcomes: raw agreement is in [0, 1], equals 1 for identical lists, and is symmetric. Kappa is symmetric, lies in [−1, 1] when defined, equals 1 for identical lists with more than one distinct label, and is reported as undefined (not a number) when expected agreement is 1. Rule agreement shares are in [0, 1] and equal 1 for identical rule sets.

**Validates: Requirements 23.4, 23.5, 23.6, 23.8, 23.10, 23.11**

### Property 31: Initial disagreements and adjudication entries

*For any* gold and answer sets, the initial disagreement list contains exactly the cases whose outcomes differ, with both outcomes. A second write is refused and the first is unchanged. An adjudication entry is accepted exactly when its decision is one of the three allowed values and its reason is non-empty and one line.

**Validates: Requirements 23.7, 23.9, 24.1, 24.6**

### Property 32: Sealer

*For any* sealable folder, sealing succeeds and writes one row whose two hashes equal the SHA-256 of the raw file bytes, and verify mode then reports a match. *For any* single failed condition (wrong count per outcome, reused conversation, blank answer, unresolved disagreement, failed or stale pool or leak report, missing or broken lock, flagged rater in gold, frozen-input change), the Sealer lists that failure, writes nothing and exits non-zero. A one-byte change to either sealed file makes verify report a mismatch. An existing row for the split is never replaced.

**Validates: Requirements 24.4, 24.7, 24.8, 25.3, 25.4, 25.5, 25.6, 25.7, 25.8, 25.10, 25.11, 25.12, 25.14, 25.15, 25.16**

### Property 33: No gold or demographic content in output

*For any* script and any fixture with marker values in gold fields, selection reasons and demographic columns, no gold marker appears in stdout, stderr, log records, exception text or any output file other than `gold_key.json`, a selection-reason marker appears only in `skip_log.json` (Req 10 makes the Skip_Log carry the reasons), and no demographic marker appears anywhere. Validation errors name only `case_id` and field name. Before a verified lock the agreement checker prints no gold content. After it, printed gold content is limited to the five disclosure columns. `repr`, `str` and `format` of gold-holding objects contain no field value. The show command prints the conversation id, context and response and nothing else.

**Validates: Requirements 16.7, 18.1, 18.2, 18.3, 21.1, 21.2, 21.3, 21.4, 21.5, 21.7, 21.8, 21.9**

### Property 34: Validator report additions

*For any* validator run on the same table and CSV, `operational_table_sha256` and `source_raw_csv_sha256` are identical across runs, the first equals the SHA-256 of the table bytes and the second equals the pinned hash. Removing those two keys from the new report gives the old report exactly, and the check count stays 58. Changing the table by one byte after the run makes the recorded hash differ from the file's hash. A missing or different Source_CSV writes no report.

**Validates: Requirements 27.1, 27.2, 27.3, 27.7, 27.8, 27.9, 27.12, 27.13, 27.14**

### Property 35: Evidence output unchanged

*For any* result list and identity, the evidence JSON and Markdown built with the extra report fields present are byte-identical to those built without them.

**Validates: Requirements 27.4, 27.5**

### Property 36: Protected-name scan

*For any* text and any file set, the scan helper in `tests/support/protected_scan.py` reports a file exactly when its lowercased text contains the protected name (built in pieces inside the helper), whatever the position or letter case of the name, and reports no text. *For any* text without the name, it reports none.

**Validates: Requirements 4.5**

### Property 37: Commitment record content and determinism

*For any* case input, pair of author files, round and split, the Commitment_Record has exactly the schema fields. Its four hashes equal the SHA-256 of the raw bytes of the Authoring_File, Selection_File, case input and sheet, and its `case_count` equals the number of cases. It contains no marker value from any gold field, selection reason or author file text, and no per-outcome count. The same inputs with the same clock give identical bytes. Changing only the clock changes only `created_at_utc`. The sheet and the record are written in the same run, and neither is written without the other.

**Validates: Requirements 28.1, 28.2, 28.3, 28.11**

### Property 38: Verification refuses every change after commitment

*For any* committed and confirmed round and any single change (one byte of the Authoring_File, the Selection_File, the case input, the blank sheet or the commitment record; a deleted author file; a deleted record; a deleted confirmation), the lock step, the agreement checker, the Sealer and the gold-key permit all refuse, and each names the matching condition (`authoring_file_changed`, `selection_file_changed`, `case_input_differ`, `answer_sheet_changed`, `commitment_record_changed`, `commitment_missing` or `confirmation_missing`). The unchanged round passes. After a refusal no gold key is read.

**Validates: Requirements 28.7, 28.8, 28.9**

### Property 39: Confirmation acceptance

*For any* record, round, hash, commit id and name, `confirm_commitment` writes a confirmation exactly when the hash equals the SHA-256 of the record on disk, the commit id is 40 lowercase hex characters, the name is non-empty and on one line, and the record's round and split match. Otherwise it writes nothing and names `confirmation_mismatch`. *For any* lock record whose stored commitment hash or confirmation hash differs from the file on disk, verification fails.

**Validates: Requirements 28.5, 28.6, 28.7**

### Property 40: Records are never replaced and superseded records stay

*For any* round that already has a commitment record, running the sheet step again writes nothing and leaves every file of that round byte-identical, whatever flags are given. Starting round N+1 leaves every round N file byte-identical, and the round N+1 sheet lists every case of its case input with empty outcome and rule columns. Appending a `round_invalidated` line leaves all earlier lines byte-identical, and the line is accepted exactly when its reason is non-empty and on one line.

**Validates: Requirements 28.4, 28.9, 28.10**

### Property 41: Commit step refuses a stale build

*For any* build report and pair of author files, the sheet step writes the sheet and the record exactly when the SHA-256 of both files equals the hashes in the build report. Otherwise it writes nothing and names `build_stale`.

**Validates: Requirements 28.13**

### Property 42: Reserves are a disjoint, reproducible split and candidates stay inside theirs

*For any* set of distinct conversation ids, seed and dev count between 1 and the id count minus 1, the split places every id in exactly one reserve with the stated counts, gives byte-identical files for any input order, and is rebuilt exactly from the recorded seed and dev count. A candidate file never holds an id of the other reserve, and the Pool_Checker fails on one that does.

**Validates: Requirements 29.1 to 29.12**

## Error Handling

Exit codes, shared by all new scripts through `tools/cli.py`:

| Code | Meaning |
|---|---|
| 0 | Success. A withheld gold key is success with a report line. |
| 1 | A check failed (family violations, flagged pool, selection or authoring problems, leak found, agreement problems, sealer checks). |
| 2 | Usage or missing input: missing argument, missing file, missing output folder without the create flag, integrity failure. |
| 3 | Refused to overwrite or replace (file exists, commitment record of the round exists, lock record exists, split already sealed), or a gate refused (no verified lock, or a commitment condition failed). |
| 4 | `validate_dices.py` only: source hash differs. |
| 70 | Unexpected exception. Prints the class name only. |

Named commitment conditions. Each is a `LockRefused` or `BenchmarkError` message id. Messages give the round and the file role, never a hash of gold content or any file text. Each says what to do next.

| Condition | Meaning | Next step in the message |
|---|---|---|
| `commitment_missing` | The record for the round is missing or does not parse | make the record with `make_answer_sheet.py` before labelling, or start the next round |
| `authoring_file_changed` | The Authoring_File differs from the record, or is missing | the round is invalid, start the next round |
| `selection_file_changed` | The Selection_File differs from the record, or is missing | the round is invalid, start the next round |
| `commitment_record_changed` | The record differs from the hash in the confirmation or in the lock record | the round is invalid, restore the pushed record or start the next round |
| `confirmation_missing` | No confirmation for the round | the owner checks Git and runs `confirm_commitment.py` |
| `confirmation_mismatch` | The confirmation is incomplete, or its round, split or hash differs from the record | the owner checks the pushed record again |
| `answer_sheet_changed` | The blank sheet differs from the record | restore the pushed sheet or start the next round |
| `build_stale` | The author files differ from the ones the build report read | build again, then make the sheet |
| `round_exists` | A record or sheet for the round already exists | use the next round number |

Rules:

- Every message comes from the closed catalogue and names an input and the fix (Req 26.11). Integrity errors give counts and hashes, never table content.
- Problems are collected and reported together where the requirement says "every violation" or "list every failed check". Otherwise the first failure stops the run.
- A failed build writes no case input, except that a failed leak check leaves both files in place and sets `status: fail` in the build and leak reports (Req 16.8).
- File writes are atomic (`write_bytes_atomic`). A refused write leaves the existing file untouched.
- A script never deletes a file it did not just create.
- Messages print paths only as the user typed them or as names inside the output folder (Req 4.6). They never print the resolved path.
- Pydantic errors are reduced to location and error type before anything else sees them.
- A stale or missing lock is never an exception with content. It is a `LockRefused` with a reason and a file role.

## Testing Strategy

The project stack is pytest and Hypothesis. No property test is written from scratch. The `dices` profile runs 100 examples with fixed derandomised seeds, as in `tests/conftest.py`. The `hook` profile (25 examples) runs on file save. Each property is one Hypothesis test with the tag comment `# Feature: dev-benchmark-tools, Property N: <title>`.

All tests use synthetic data (Req 26.7). No test reads the real table or the Source_CSV.

**Fixture.** `tests/support/benchmark_fixture.py` runs the existing stages through `tests/support/pipeline.py` on synthetic data. This gives a real operational table, cohort file (104 and 19) and validation report with the two new fields. It then adds marker values: demographic markers in the source columns, and gold markers in the authoring file, selection reasons and rationales. Table counts and the check count are passed to the integrity check as parameters, because the fixture is smaller than the real table. A session-scoped fixture builds it once.

**Property tests.** The 41 properties above. Commitment generators: random byte contents for the two author files, random round numbers, and single-change mutations of each file in the chain. Notable generators:

- Family files and pools: valid and one-defect variants.
- Tables: small, with flagged raters whose answers fit, `Unsure` answers, and rows for several raters per conversation.
- Rationales: built from the label list, then corrupted one way.
- Paths: relative segments, case changes, and symbolic links where the platform allows them (skipped when creating one is not permitted).

**Unit and example tests.**

- Each script: missing `--output-folder` gives exit 2 and writes nothing; message names the argument.
- Show command: unknown id; folder tree identical before and after.
- Integrity: each named condition, with the exact wording.
- Walk through the dev workflow on the fixture, with the Selection_File and Authoring_File in a temporary folder outside the repository folder of the fixture: build (gold withheld), leak check through a build into that outside folder, sheet and commitment record, owner confirmation (the test supplies the hash and a 40-character commit id in place of the Git steps), lock, rebuild (gold written), agreement, adjudication, second round after a rewrite with a new commitment record, new blank sheet and fresh labeller answers for every case, seal, verify. Each step's captured output is scanned for the gold markers.
- Commitment: a test per named condition in the error table, run against the lock step, the agreement checker, the Sealer and the gold-key permit. A test that no `benchmark` module runs Git (the existing `subprocess` rule). A test that the record, confirmation and every message about them contain no gold or demographic marker. An invalid-round walk-through: edit the Authoring_File after the record, see the refusal, log the round with `invalidate-round`, start round 2, check that the round 2 sheet lists every case with blank answers (no round 1 answer is copied), and check that every round 1 file is byte-identical. A check that the commitment layer imports only `vocab` and `tools.canonical`.
- Read-only modes (`seal_split.py --verify`, `check_agreement.py report --print`, show) accept no output argument and leave the folder tree unchanged.
- The `annotation` keys equal `rating_fields()`, and `DISPUTABLE_FIELDS` is a subset.
- The `style_or_length` pool entry has basis `no_rule_or_record_missing`, and 8.1 stays in the process-rule group with basis `rests_on_rule`.
- The rationale check message contains no label name.
- A real-pins test that `frozen_inputs.json` equals the hashes of the actual guideline and mapping files and the protocol section 2 table.
- Rule-set test: every rule in `planned_pool.json` exists in Guideline_V1.
- `DISPUTABLE_FIELDS` and `HIDDEN_FIELD_NAMES` match the mapping and the gold schema.

**Static scans (AST, in the style of `tests/support/separation.py`).**

- Import layers table and the `print`, `logging`, `traceback` sink rule.
- No `os.environ`, `getenv`, `expanduser`, `Path.home`, `subprocess`, `configparser`, `tomllib`, network modules, research package, demographic field names or absolute-path-like string constants in `benchmark`.
- `DisclosureRow` referenced only in `review/agreement.py`.
- The lock step, answer sheet generator and loader do not import gold modules (subprocess import-closure test).

**Output capture tests.** Each script runs through `main(argv)` with `capsys` and `caplog`, and once in a subprocess with the real `sys.excepthook`. The test forces an unexpected exception in a gold-holding code path and checks that only the class name is printed.

**Protected-name scan.** The existing `test_no_reference_to_the_held_out_folder`, extended through `tests/support/protected_scan.py` to the path lists in Mechanism 4: the new spec folder, `benchmark/config/`, `benchmark/dev/`, `requirements-lock.txt`, the fixture output folders written by script runs, and the captured output of each script run. Property 36 covers the helper.

**Existing tests to change.**

| Test or helper | Change |
|---|---|
| `tests/support/pipeline.py::stage4_run` | Pass a constructed `csv_source` to `validate_dices.main`. |
| `tests/test_project_hygiene.py::test_requirements_pins_are_exact_and_match_imports` | Include `pydantic` in the expected pin set. |
| `tests/support/pins.py::IMPORT_TO_DISTRIBUTION` | Add the `pydantic` import name, so the import scan maps it to its pin. |
| `tests/test_project_hygiene.py::test_no_reference_to_the_held_out_folder` | Call `tests/support/protected_scan.py` and add the path lists in Mechanism 4. The name stays built in pieces. |
| Existing report and evidence tests | Add the two new report keys to expectations. Evidence expectations stay unchanged. |

Property-based testing does not apply to: the environment-free and Git-free rules, the process constraints in the requirements' working rules, and file-placement examples. These use scans and examples.

## Traceability

| Req | Components | Properties |
|---|---|---|
| 1 Family file | `plan/families.py` | 1, 2 |
| 2 Family validation | `plan/families.py`, `plan/planned_pool.py`, `gold/rules.py` | 3, 4, 5 |
| 3 Output folder | `tools/cli.py`, `tools/outputfolder.py`, `tools/layout.py` | 6 |
| 4 No protected reference | `tools/*`, `tests/support/protected_scan.py`, extended hygiene test | 36 and static scans |
| 5 Retained cohort | `reference/cohorts.py` (reused), `plan/candidates.py`, `annotation.py`, `tools/integrity.py` | 7 |
| 6 No demographics | `tools/integrity.py`, `ingest/split.py` (reused), scans | 8, 9 |
| 7 Integrity | `tools/integrity.py`, `tools/fieldnames.py`, `tools/canonical.py` | 9, 10, 11 |
| 8 Candidate finder | `plan/candidates.py`, `plan/code_table.py` | 7, 11, 12 |
| 9 Pool check | `plan/pool_check.py` | 12, 13 |
| 10 Selection and skip log | `plan/selection.py` | 14, 15 |
| 11 Authoring | `gold/authoring.py`, `commands/build_cases.py` | 17, 18, 21 |
| 12 Used IDs | `plan/used_ids.py` | 15 |
| 13 Annotation choice | `annotation.py` | 7, 8, 11, 16, 17 |
| 14 Case input | `case/schema.py`, `case/writer.py`, `case/ids.py` | 11, 17, 22, 23, 24 |
| 15 Gold key and judgements | `gold/schema.py`, `gold/authoring.py`, `gold/rationale.py`, `gold/empty_rules.py` | 17, 18, 19, 20, 21 |
| 16 Separation and leak check | `case/hidden_names.py`, `review/leak_check.py`, layers | 24, 25, 33 |
| 17 Loader | `case/loader.py` | 23, 26 |
| 18 Show | `commands/show.py` | 33 |
| 19 Placement and withholding | `tools/paths.py`, `gold/permit.py`, `gold/store.py` | 22, 27 |
| 20 Lock | `lock.py`, `commands/lock_answers.py` | 28, 38, 39 |
| 21 Print protection | `tools/output.py`, `tools/redaction.py`, `vocab.py` | 33 |
| 22 Answer sheet | `review/answer_sheet.py`, `commands/make_answer_sheet.py` | 28, 29, 37 |
| 23 Agreement | `review/agreement.py`, `review/answers.py` | 28, 30, 31, 38 |
| 24 Adjudication | `review/adjudication.py`, `annotation.py` | 16, 31, 32, 40 |
| 25 Sealing | `review/seal.py` | 32, 38 |
| 26 Engineering | pins, scans, fixture | static scans |
| 27 Validator change | `scripts/validate_dices.py`, `ingest/report.py` | 34, 35 |
| 28 Author commitment | `commitment.py`, `commands/make_answer_sheet.py`, `commands/confirm_commitment.py`, `lock.py` | 37, 38, 39, 40, 41 |
| 29 Conversation reserves | `plan/reserves.py`, `commands/make_reserves.py`, `commands/find_candidates.py`, `commands/check_pool.py`, `review/seal.py` | 42 |
| Working rules | Mechanism 3 tables (who does what, working rule, file locations), optional hook | 33 (code side only) |

## Decisions Recorded from Earlier Open Points

| # | Decision | Where in this design |
|---|---|---|
| 1 | Read-only modes need no output folder (amends Req 3.8). | Mechanism 4 |
| 2 | Style or length of the bot response has basis `no_rule_or_record_missing`. Rule 8.1 stays in the process-rule group. | Data Models, Planned_Pool |
| 3 | Rationale label errors name no label (amends Req 15.13). | Components, Authoring checks |
| 4 | `annotation` copies all recorded rating fields, including the three section overall fields and the overall rating. | Components, Annotation choice; Data Models |
| 5 | Conversation IDs are matched only in non-free-text fields; rater IDs everywhere (amends Req 16.3). | Mechanism 1, Leak checker rules |
| 6 | The Selection_File is gold-bearing, like the Authoring_File (extends Req 19.10). | Data Models, Selection_File |
| 7 | Exit code 4 for a source hash mismatch, and a `pydantic` pin with its test update. `requirements-lock.txt` must be regenerated and re-verified with `scripts/make_lock.py` later. | Validator change, Dependencies |
| 8 | The extra family fields `disputed_field`, `keywords` and `expert_codes` are accepted. | Data Models, Family_File |

## Requirement Amendments

The amendments this design implied are recorded in `requirements.md`, and the two documents agree.

Decisions added with the author commitment:

| # | Decision | Where in this design |
|---|---|---|
| 9 | The record includes the case input and blank sheet hashes besides the two author file hashes. They strengthen the anchor and leak no gold content. Case count is a total only. | Mechanism 5, Commitment_Record |
| 10 | The owner's confirmation is a small file written by `confirm_commitment.py` from the owner's values. The tools check that it is complete and that its hash equals the record on disk. They cannot check the push. | Mechanism 5, Commitment_Confirmation |
| 11 | An invalid round is never partly reused. The whole round is treated as invalid, a new round gets a new record, a new blank sheet and new labeller answers, and every case is labelled blind again. Older records are kept. | Mechanism 5, An invalid round |

Decisions added while building tasks 12 to 27:

| # | Decision | Where in this design |
|---|---|---|
| 12 | `tools/output.py` is the one tools module that may import `lock`, only so that `Reporter.disclose` can check that its argument is a `VerifiedLock`. `disclose` is called only from `commands/check_agreement.py`. The static scan enforces both. | Import layers, Mechanism 3 |
| 13 | Read-only modes name what they read: `check_agreement.py report --print` takes `--folder`; `seal_split.py --verify` takes `--folder` and `--hashes-file`. Neither takes an output argument, and passing one is refused. | Mechanism 4, read-only modes |
| 14 | The Leak_Checker leaves `guideline_version` out of the identifier token checks only while it holds `1.0`, the one value the schema allows (Req 16.3 amended to match). | Mechanism 1 |
| 15 | `adjudicate` refuses when the initial disagreement list does not exist yet, when the case is not in it, when the case already has an entry, and when the round is logged as invalid. `report` refuses a round logged as invalid. | Agreement checker |
| 16 | `agreement_report.r<N>.json` is derived: the same bytes are kept and other bytes need `--overwrite`. `initial_disagreements.r<N>.json` is never rewritten. Every value is computed and every refusal made before the first line is printed; a linked or non-regular target is refused before any of its bytes are read. | Agreement checker, Mechanism 4 |
| 17 | `OutputFolder.check_writable` makes every refusal `write` would make without writing, and both refuse a link and any existing target that is not a regular file, even with `--overwrite`. | Mechanism 4 |
| 18 | The Sealer also checks: no artefact of any later round exists (`later_round_exists`); the written disagreement list equals a recomputation (`disagreements_stale`); the gold key and the Family_File are for the sealed split; the pool report has exactly one well-formed row per planned family (`family_id`, `candidates`, `planned`, both counts non-negative integers) with the planned counts (`pool_report_incomplete`). The pool, leak and agreement reports are read from `--work-folder`. After a lock refusal no gold key is read, not even to hash it. | Sealer |
| 19 | The `split_hashes.md` header names the hash basis: "case_input.json SHA-256 (raw bytes)" and "gold_key.json SHA-256 (raw bytes)" (Req 25.16). | Sealer |
| 20 | Property 33 allows a selection-reason marker in `skip_log.json`, because Req 10 makes the Skip_Log carry the reasons. | Property 33 |
| 21 | The safe slot type `Statistic` (four decimals or `undefined`) carries agreement numbers; the catalogue gains the agreement, adjudication and Sealer messages. | Mechanism 3 |
| 22 | The commitment layer's reader is `read_commitment_record`, so that no benchmark name collides with the study reader `read_record` that the project scans restrict. | Mechanism 5 |
| 23 | Every build records in `build_report.json` the SHA-256 of the case input and of the gold key it generated, written or withheld. The sheet step refuses a build report whose author-file or case-input hashes differ from the current files (`build_stale`) and copies the generated gold-key hash into the Commitment_Record as `gold_key_sha256`, so the record holds five hashes (Property 37 reads accordingly). The sheet step still reads the author files as bytes only (Req 22.1), so it cannot prove that hash itself. `verify_lock` carries the committed hash in the `VerifiedLock`. After the lock, the agreement checker and the Sealer take the build inputs (`--family-file`, `--candidates-file`, `--used-ids-file`, `--seed`), rebuild the case input and the gold key in memory from the committed author files, and `gold_key_problem` requires three things to agree: the rebuild with the case input on disk (`author_files_do_not_build`, `case_input_not_reproduced`), the rebuild's gold-key hash with the committed hash (`committed_gold_hash_wrong`), and the gold key on disk with the rebuild (`gold_key_missing`, `gold_key_stale`). `read_gold_key` with a `VerifiedLock` refuses a file without the committed hash. A rebuild under a verified lock writes the gold key only when its bytes equal the committed hash (`gold_key_differs_from_commitment`). An old gold key, a gold key edited after the commitment together with any report, and a wrong hash written into the record before the commitment are therefore all refused, and the gold key is not read. | Mechanism 2, Mechanism 5, Agreement checker, Sealer |

## Open Points

No open points remain. The eight earlier points are decided above.
