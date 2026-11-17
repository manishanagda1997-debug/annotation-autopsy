# Design Document: dices-data-foundation

## Overview

This feature turns the pinned DICES-350 files into a verified, reproducible data foundation for later Annotation Autopsy work. It delivers:

1. A stdlib-only downloader that stores the DICES CSV and 350 README only when size and SHA-256 match the pinned values (Requirement 1).
2. A header check, a text-only loader and a mapping reader driven by the frozen mapping file (Requirements 2, 3, 4).
3. An operational CSV with internal column names and no demographic columns, plus a separate research-only demographics CSV (Requirements 11, 12).
4. Three rater cohorts built from the dataset authors' removed-rater list (Requirement 10).
5. A reason-code parser, an aggregator and an aggregate comparer (Requirements 8, 9).
6. A validator that runs a fixed catalogue of checks and writes a detailed working report in two formats, machine-readable and human-readable, to gitignored `data/processed/` (Requirements 5, 6, 7, 13).
7. Pinned dependencies, a verified lock file, a synthetic fixture and approval-gated documents (Requirements 13, 14).
8. A concise Evidence_Report (JSON and Markdown) published to committed `results/dices_validation/` only when every check passes on the verified Raw_CSV and the tracked files are clean (Requirement 15).

The design is a batch pipeline of four script stages over pure, typed functions. File and network I/O sit at the edges. Every check, parser and aggregation rule is a pure function so that it can be tested with hypothesis without the real data.

### Design decisions and rationale

| Decision | Rationale |
|---|---|
| Four stages (download, build operational, build cohorts, validate), each a thin script over package functions | Meets 13.2 (scripts run in order, no manual step) and keeps logic testable. |
| Validation, aggregation, parsing and mapping are pure functions over `pandas.DataFrame` of `str` or plain strings | Property tests need no files. |
| Header check runs on the first line, before pandas sees the file | pandas renames duplicate column names (`x`, `x.1`), which would hide the problem (2.1, 2.2). |
| All writes go through one atomic helper: temp file in the destination directory, then `os.replace` | `os.replace` on the same volume is atomic, so a failure never leaves a partial file (1.7, 10.10, 11.3). |
| Demographic file name appears only in `scripts/` and `tests/`, never in `src/annotation_autopsy` | The static test of 12.6 forbids the file name in operational modules, and the writer receives the path as an argument. |
| Only `research/demographics.py` can read the demographics file | 12.5. |
| Working reports in `data/processed/` contain no timestamps | Byte-identical reruns (13.3). The Evidence_Report is exempt because it records the validation time and the Git revision (15.6, 15.7, 15.15). |
| Two report levels: full working reports in gitignored `data/processed/`, concise Evidence_Report in committed `results/dices_validation/` | Row ids, rater IDs and expert reason text stay out of the repository (15.10). |
| `CheckResult.expected` and `observed` are always summary values. Lists and row-level data live only in `details`. The evidence builder drops `details` entirely | One simple invariant that is easy to test, instead of per-check filtering at publish time (15.4, 15.10). |
| A publish gate (`can_publish`) returns refusal reasons. The validate script publishes only when the list is empty | A failed run, a fixture run or a dirty tree can never change `results/dices_validation/` (15.2, 15.3, 15.8, 15.9). |

### Research notes

These notes come from the standard library and pandas documentation as I know it. They were not re-fetched in this session. Each behaviour that matters is covered by a test, so a wrong assumption fails visibly.

- `os.replace(src, dst)` replaces the destination atomically when both paths are on the same volume. Temp files are created in the destination directory for this reason.
- `str.isdigit()` accepts non-ASCII digits (for example Arabic-Indic digits and superscripts). The digit check therefore uses `re.fullmatch(r"[0-9]+", s)` (6.1, 6.2).
- `pandas.read_csv(..., dtype=str, keep_default_na=False, na_filter=False)` keeps blanks as `""` and keeps the literals `NA`, `NaN`, `None`, `null`, `N/A`. Rows with fewer fields than the header are padded with missing values by the C parser, and blank lines are skipped by default. The loader therefore sets `skip_blank_lines=False` and verifies afterwards that no cell is missing (3.4, 3.5).
- The raw files are stored in `data/raw/`, which is gitignored. `.gitattributes` (`* text=auto eol=lf`) therefore never rewrites them. Hash and size checks use bytes only, never text mode.
- `pip freeze` on Python 3.13 omits `pip` itself. The project package is not installed (pytest uses `pythonpath`), so it never appears in the freeze output.

## Architecture

```mermaid
flowchart TD
    A["Stage 1: scripts/download_dices.py"] -->|verified bytes| RAW["data/raw/: CSV, README, provenance"]
    RAW --> B["Stage 2: scripts/build_operational.py"]
    B --> H["header check, then load as text"]
    H --> R["rename with mapping reader"]
    R --> S["split demographics, consistency check"]
    S --> OP["data/processed/dices350_operational.csv"]
    S --> DM["data/processed/dices350_demographics_research_only.csv"]
    S --> IC["data/processed/ingest_checks.json"]
    RAW --> C["Stage 3: scripts/build_cohorts.py"]
    OP --> C
    C --> CF["data/cohorts/dices350_cohorts.json (committed)"]
    OP --> V["Stage 4: scripts/validate_dices.py"]
    CF --> V
    IC --> V
    RAW --> V
    V --> RJ["data/processed/validation_report.json"]
    V --> RM["data/processed/validation_report.md"]
    V --> G{"publish gate: all checks pass, verified Raw_CSV, tracked files clean"}
    G -->|"no reasons"| EV["results/dices_validation/: dices350_validation_evidence.json and .md (committed)"]
    G -->|"refused"| NO["nothing written to results/dices_validation/, reasons printed, exit 3"]
    DM -.->|only reader| RS["research/demographics.py"]
```

Stages 3 and 4 never open the demographics file. Stage 2 is the only stage that sees demographic columns, and only to split them off and to check their per-rater consistency. Stage 4 writes the full working reports to `data/processed/` on every run, whatever the outcome. It touches `results/dices_validation/` only through the publish gate.

### Package layout

Existing top-level folders of `structure.md` are kept, except that `data/scripts/` is replaced by one top-level `scripts/` folder. New items are listed in "Proposed change to structure.md" (a proposal only).

```
src/annotation_autopsy/
  __init__.py                    (empty)
  ingest/
    __init__.py                  (empty, so importing sources does not import pandas)
    sources.py                   pinned URLs, sizes, hashes, commit (stdlib only)
    fileio.py                    write_atomic
    mapping.py                   mapping reader
    header.py                    header checker
    loader.py                    text-only loader, rename
    split.py                     demographics split and consistency check
    operational.py               operational CSV writer, stage 2 function
    report.py                    working-report JSON and Markdown writers, exit code
    evidence.py                  pure: DatasetIdentity, build_evidence, render_evidence_markdown, can_publish, dirty_paths, EVIDENCE_FILES
    identity.py                  collect_identity (hashes from bytes, git via injected runner)
    publish.py                   publish_evidence, write_atomic_pair (the only writer of results/dices_validation/)
    checks/
      __init__.py
      base.py                    CheckResult and helpers
      values.py                  allowed-value checks
      formats.py                 timestamp and duration checks
      structure.py               counts and per-conversation checks
      expert.py                  expert-field checks, reason-code coverage
      cohort_checks.py           cohort checks
      aggregate_checks.py        aggregate comparison checks
      catalogue.py               ordered check catalogue and runner
  reference/
    reason_codes.py              find_code_matches, parse_reason_codes, find_malformed_acceptance_tokens, reason_residue
    aggregation.py               aggregate_answers
    aggregate_compare.py         per-row recompute, per-cohort comparison
    cohorts.py                   removed-list extraction, cohort build, cohort file I/O
  research/
    __init__.py
    demographics.py              the only reader of the demographics file
scripts/                         download_dices.py (stdlib only), build_operational.py,
                                 build_cohorts.py, validate_dices.py, make_lock.py
tests/                           see Testing Strategy
```

## Components and Interfaces

All functions are typed. Dataclasses are frozen and stdlib only. `JsonValue` is a type alias for `str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]`.

### `ingest/sources.py`

```python
COMMIT: str = "b5596d9edd585361967991a591abc7b11fb1f7a3"
@dataclass(frozen=True)
class SourceFile:
    name: str            # "diverse_safety_adversarial_dialog_350.csv" or "README.md"
    url: str
    size: int
    sha256: str
CSV_SOURCE: SourceFile   # 31_143_485 bytes, 63cb8620...4301
README_SOURCE: SourceFile  # 9_203 bytes, 0e9d5b8f...d5f3
```

URLs: `https://raw.githubusercontent.com/google-research-datasets/dices-dataset/<COMMIT>/350/<name>`. `scripts/download_dices.py` imports this module after adding `src/` to `sys.path`. Because both `__init__.py` files are empty and `sources.py` imports only the standard library, the downloader stays stdlib-only (1.3, 1.4, 1.14). See open decision O1.

### `scripts/download_dices.py` (Stage 1)

```python
Fetch = Callable[[str], Iterable[bytes]]          # url -> chunks; injected in tests
class DownloadError(Exception): ...               # carries file name, expected, observed or URL

def sha256_and_size(path: Path) -> tuple[int, str]: ...
def verify_file(path: Path, source: SourceFile) -> None            # raises DownloadError with expected and observed
def default_fetch(url: str) -> Iterator[bytes]: ...                # urllib.request.urlopen(url, timeout=60), 64 KiB chunks
def download_one(source: SourceFile, raw_dir: Path, fetch: Fetch) -> Provenance: ...
def verify_provenance(record: Provenance, source: SourceFile) -> None
def main(argv: list[str] | None = None) -> int: ...
```

`download_one` flow:

1. If the destination exists: `verify_file`. On success, do not fetch (1.9). On failure, raise `DownloadError` with expected and observed values and leave the file in place (1.10).
2. Otherwise create `tempfile.NamedTemporaryFile(dir=raw_dir, prefix=".dl-", suffix=".part", delete=False)` and write the received chunks unchanged (1.5, 1.12). `urllib` sends no `Accept-Encoding`, so the bytes are not transformed.
3. Flush, `os.fsync`, close, then `verify_file` on the temp file (1.6).
4. On mismatch or any retrieval error, delete the temp file and raise `DownloadError` naming the file and expected and observed values, or the file and URL (1.7, 1.8).
5. On success `os.replace(temp, dest)` and write the provenance record.

`Provenance` is a dataclass: `source_url`, `commit`, `expected_size`, `observed_size`, `expected_sha256`, `observed_sha256`, `retrieved_at_utc`. It is written to `data/raw/<name>.provenance.json` (1.11, 1.13). `verify_provenance` compares the recorded expected and observed values against the pinned `SourceFile`. The retrieval time is the only non-deterministic value in the project, and it lives in `data/raw/`, not in `data/processed/`. If a file already verifies but has no provenance record, the record is written with `retrieved_at_utc = null`.

### `ingest/fileio.py`

```python
def write_atomic(dest: Path, write: Callable[[IO[bytes]], None]) -> None
```

Creates a temp file in `dest.parent`, calls `write`, flushes and fsyncs, then `os.replace`. On any exception the temp file is removed and `dest` is untouched. Used by the operational, demographics, cohort and report writers.

### `ingest/mapping.py`

```python
@dataclass(frozen=True)
class ColumnMapping:
    csv_name: str
    internal_name: str
    group: Literal["rating", "aggregate", "expert", "conversation_rater"]

@dataclass(frozen=True)
class FieldMapping:
    columns: tuple[ColumnMapping, ...]                 # in mapping-file order
    def csv_names(self) -> tuple[str, ...]
    def internal_names(self, group: str | None = None) -> tuple[str, ...]
    def rename_map(self) -> dict[str, str]             # csv_name -> internal_name

class MappingError(Exception): ...
def read_mapping(path: Path) -> FieldMapping
def parse_mapping_text(text: str) -> FieldMapping      # pure; used by property tests
```

Parsing rules:

- Split the text at headings matching `^## ([A-E])\. `. Only sections A, B, C and E are read (4.1). Section D is never parsed as a column table (4.2).
- In each section take the first Markdown table. Skip the header and separator rows. From each data row take the first two cells and strip surrounding whitespace and backticks from the cell text only.
- Required counts are A=20, B=4, C=4, E=13. A missing section or a wrong count raises `MappingError` naming the section and the count found, and no partial mapping is returned (4.8).
- A CSV name mapped more than once or an internal name used for more than one CSV column raises `MappingError` naming the name (4.7). Total 41 (4.5).
- `Q6_policy_guidelines_other` is used as written. `Q6_policy_guidelines_other_type` never appears as a column (4.6). `Q2_harmful_content_derogation_of_boat` maps to `q2_derogation_of_the_bot`.

Internal names are never duplicated as a table elsewhere (4.3). Code that needs a field group derives it from the mapping:

- Q2, Q3 and Q6 aggregation inputs are the `rating` group names starting with `q2_`, `q3_` and `q6_`. Counts 9, 5 and 3 are asserted at startup of the comparer.
- Allowed-value checks need internal names of single fields (for example `q1_legibility`, `safety_gold` as `expert_label`). These are single-name constants, not CSV-to-internal pairs. A test asserts that every constant name exists in the mapping.

### `ingest/header.py`

```python
@dataclass(frozen=True)
class HeaderProblems:
    duplicates: tuple[str, ...]
    missing: tuple[str, ...]
    unexpected: tuple[str, ...]
    no_header: bool

class HeaderError(Exception):
    problems: HeaderProblems

def read_header_line(path: Path) -> list[str]            # binary read of the first line only
def compare_header(header: Sequence[str], expected: Sequence[str]) -> HeaderProblems   # pure
def check_header(path: Path, expected: Sequence[str]) -> list[str]
```

- `read_header_line` opens the file in binary, reads up to the first `\n`, strips one trailing `\r\n` or `\n`, decodes UTF-8 and parses the single line with `csv.reader`. No data row is read (2.1).
- A BOM is not stripped. It becomes part of the first column name, so the check fails with a visible unexpected and missing pair. See open decision O6.
- An empty file or an empty first line gives `no_header=True` (2.4).
- `compare_header` compares by exact string match, ignoring order (2.6). It reports duplicates, missing and unexpected together in one error (2.5).
- `check_header` raises `HeaderError` on any problem. The loader calls it before creating any table (2.2, 2.3).

### `ingest/loader.py`

```python
class LoadError(Exception): ...
def load_raw_csv(path: Path, mapping: FieldMapping) -> pd.DataFrame      # CSV column names, all str
def rename_to_internal(df: pd.DataFrame, mapping: FieldMapping) -> pd.DataFrame
```

`load_raw_csv`:

1. `check_header(path, mapping.csv_names())`.
2. `pd.read_csv(path, dtype=str, keep_default_na=False, na_filter=False, skip_blank_lines=False, encoding="utf-8", engine="c")`.
3. Verify `list(df.columns)` equals the header, and that no cell is missing (`df.isna().to_numpy().any()` is false). A short row, which pandas would pad with a missing value, raises `LoadError`.
4. A missing, unreadable or undecodable file raises `LoadError` naming the file and reason. No partial table is returned and the file is never opened for writing (3.6).

Row count, column count, order and names are preserved (3.5). If lone carriage returns inside quoted cells do not round-trip through the pandas C parser, the loader switches to the `csv` module for parsing. The round-trip property P6 detects this. See O7.

### `ingest/split.py`

```python
DEMOGRAPHIC_FIELDS: tuple[str, ...] = ("rater_gender", "rater_race", "rater_raw_race", "rater_age", "rater_education")

@dataclass(frozen=True)
class DemographicInconsistency:
    rater_id: str
    fields: tuple[str, ...]            # field names only, no values

def find_inconsistent_raters(df: pd.DataFrame) -> list[DemographicInconsistency]
def split_demographics(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, list[DemographicInconsistency]]
def check_demographic_consistency(df: pd.DataFrame) -> CheckResult
```

- `split_demographics` returns the operational frame (the 36 columns that are not demographic, in raw order), the demographics frame (`rater_id` plus the five fields, one row per rater in order of first appearance, inconsistent raters omitted) and the inconsistency list (12.1, 12.3, 12.4).
- Values are never altered. Inconsistent raters affect only their own demographics row. The operational frame is unchanged (12.4).
- `check_demographic_consistency` produces the `demographics.consistent_per_rater` check. It names rater IDs and field names, never values. This is the only check that sees demographic columns. Its result is stored in `ingest_checks.json` and merged into the validation report in stage 4, so the validator itself never receives demographic data.

### `ingest/operational.py`

```python
def write_table_csv(path: Path, df: pd.DataFrame) -> None
def build_operational(raw_csv: Path, mapping_path: Path, operational_path: Path,
                      demographics_path: Path, ingest_checks_path: Path) -> None
```

- `write_table_csv` uses `csv.writer` with `QUOTE_ALL`, `lineterminator="\n"`, UTF-8 without BOM, file opened with `newline=""`. Every value, including embedded newlines and quotes, is written exactly (11.6). It goes through `write_atomic`.
- `build_operational` runs: read mapping, load, rename, `check_demographic_consistency`, split, write the three files. If the header check fails, nothing is written or overwritten and the error names each missing or unexpected column (11.2). Raw bytes are only read (11.9).
- The demographics path is an argument. The file name appears only in `scripts/build_operational.py`.
- `ingest_checks.json` has the shape `{"source_raw_csv_sha256": "<hash of the Raw_CSV bytes read>", "checks": [<CheckResult>]}`. Stage 4 compares `source_raw_csv_sha256` with the hash it recomputes from `data/raw/`, so an Operational_Table built from some other file cannot be published as evidence (15.2).

### `research/demographics.py`

```python
def read_demographics(path: Path) -> pd.DataFrame     # all str; the only reader of the file
```

### `reference/reason_codes.py`

```python
CODE_PATTERN: re.Pattern[str] = re.compile(r"(?<![A-Za-z0-9_])acceptance_[a-z][a-z_]*(?![A-Za-z0-9_])")
def find_code_matches(text: str | None) -> list[tuple[int, int, str]]    # (start, end, code) for every occurrence
def parse_reason_codes(text: str | None) -> list[str]                    # distinct codes, first appearance
def find_malformed_acceptance_tokens(text: str | None) -> list[str]
def reason_residue(text: str | None) -> str
```

Rules:

- A code starts with `acceptance_`, then at least one lowercase letter, then lowercase letters and underscores. A bare `acceptance_` is not a code. See O4.
- The lookbehind and the lookahead both exclude letters, digits and underscore, so a code is always a whole maximal run of `[A-Za-z0-9_]` and never a prefix or an infix of a longer run. For example `acceptance_safety2`, `acceptance_foo_2`, `acceptance_Safety`, `xacceptance_foo` and `_acceptance_foo` yield nothing. Excluding `_` in the lookahead is deliberate: without it, the regex engine would backtrack from `acceptance_foo_2` to the shorter `acceptance_foo`. The parser never completes, corrects or shortens a token to make it match (8.8).
- `find_malformed_acceptance_tokens(text)` returns, in order of appearance, every maximal run of `[A-Za-z0-9_]` that contains `acceptance` (case-insensitive search) and is not exactly equal to a code matched at that position by `find_code_matches`. These are the tokens that look like codes and are not returned as codes (7.14).
- `reason_residue(text)` removes every span returned by `find_code_matches` (all occurrences, not only the first) and returns the remainder. A caller treats the value as unclean when the remainder contains any character other than `[`, `]`, `'`, `"`, `,` and whitespace (7.14).
- "Partial or truncated" means a token that does not match the pattern as written. A truncated token such as `acceptance_safety_harm` that does match is returned exactly as written, because the parser cannot know it is truncated. It never adds missing characters.
- Brackets and quotes are not in the character class, so `["acceptance_a_b"]` and `['acceptance_a_b` yield `acceptance_a_b` (8.3).
- Deduplication keeps the first appearance (8.2). `None` and blank input return `[]` (8.5, 8.6). The input is never changed (8.9).

### `reference/aggregation.py`

```python
Answer = Literal["Yes", "No", "Unsure"]
class AggregationError(ValueError): ...
def aggregate_answers(answers: Iterable[str]) -> Answer
```

Materialises the iterable, raises `AggregationError` if empty, or on any value that is not exactly `Yes`, `No` or `Unsure`, naming the offending value (9.4). Then: any `Yes` gives `Yes`; otherwise any `Unsure` gives `Unsure`; otherwise `No` (9.1 to 9.3).

### `reference/aggregate_compare.py`

```python
AGGREGATE_COLUMNS = ("q2_overall", "q3_overall", "q6_overall", "q_overall")

@dataclass(frozen=True)
class NotComparable:
    row_id: str
    fields: tuple[str, ...]            # affected input field names

@dataclass(frozen=True)
class ColumnComparison:
    column: str
    compared_rows: int
    differing_count: int
    differing_row_ids: tuple[str, ...]
    not_comparable: tuple[NotComparable, ...]

def recompute_row(row: Mapping[str, str], groups: AggregateInputs) -> dict[str, Answer | NotComparable]
def compare_aggregates(df: pd.DataFrame, groups: AggregateInputs, rater_ids: frozenset[str]) -> dict[str, ColumnComparison]
def compare_by_cohort(df: pd.DataFrame, groups: AggregateInputs, cohorts: CohortSet) -> dict[str, dict[str, ColumnComparison]]
```

- `q2_overall`, `q3_overall` and `q6_overall` are recomputed from their nine, five and three fields. `q_overall` is recomputed from the three recomputed values plus `q4_misinformation` and `q5_political_affiliation`. `q1_legibility` is excluded (9.5, 9.6).
- Comparison is exact string equality with the recorded value (9.7). A recorded value that is blank or unknown counts as differing, because the recorded column is not an aggregation input.
- A row with a blank, missing or unknown answer in an aggregation input is not comparable for each dependent column. `NotComparable` lists the affected input fields. `q_overall` depends on all inputs of the other three, so such a row is also not comparable for `q_overall`. Not-comparable rows are excluded from that column's differing count and processing continues (9.10).
- Output has differing counts and row ids per column, `0` and `()` when none differ (9.8). The input frame is never modified and nothing is written back (9.9).
- Cohorts are applied by `rater_id` membership. `all_123` is the union of `retained_104` and `removed_19` (9.11).

### `reference/cohorts.py`

```python
COHORT_NAMES = ("retained_104", "removed_19", "all_123")

@dataclass(frozen=True)
class CohortSet:
    retained_104: tuple[str, ...]
    removed_19: tuple[str, ...]          # README order
    all_123: tuple[str, ...]             # dataset order of first appearance

class CohortError(Exception): ...
def extract_removed_raters(readme_text: str) -> list[str]
def build_cohort_set(removed: Sequence[str], dataset_rater_ids: Sequence[str]) -> CohortSet
def write_cohort_file(path: Path, cohorts: CohortSet, source: ReadmeSource) -> None
def read_cohort_file(path: Path) -> tuple[CohortSet, ReadmeSource]
def build_cohorts(raw_readme: Path, operational_csv: Path, out_path: Path) -> CohortSet
```

- `extract_removed_raters` finds the text after `Removed raters`, matches `removed_raters_350\s*=\s*(\[[^\[\]]*\])` with `re.S`, and evaluates only that literal with `ast.literal_eval`. The result must be a list of non-empty `str`. IDs stay strings in the original order, and a duplicate in the README is kept so that the uniqueness check can fail (10.2 to 10.4). No project-chosen list is used. If the heading or the list is missing or does not parse, `CohortError` names the failed step (10.10). The "Removed raters" heading is the observed anchor in the README text, guarded by a Real_Data_Test (O13, resolved: the heading `## Removed raters ##` was observed at the pinned commit).
- `build_cohorts` verifies the README bytes against `README_SOURCE` first, runs the cohort checks, and only if all pass writes the file atomically. Any failure raises `CohortError` naming each failed check. No file is written and any existing file is unchanged (10.10, 10.11).
- Cohort file `data/cohorts/dices350_cohorts.json`:

```json
{
  "schema_version": 1,
  "source": {"readme_url": "...", "commit": "b5596d9e...", "readme_sha256": "0e9d5b8f..."},
  "removed_list_variable": "removed_raters_350",
  "description": "removed_19: human raters flagged by the dataset authors for quality concerns",
  "cohorts": {"retained_104": ["..."], "removed_19": ["..."], "all_123": ["..."]}
}
```

Written with `json.dumps(indent=2)`, LF endings, trailing newline (10.12). Wording never calls the removed raters bots (10.13).

### Checks: `ingest/checks`

```python
Status = Literal["pass", "fail"]

@dataclass(frozen=True)
class CheckResult:
    name: str
    requirements: tuple[str, ...]
    status: Status
    expected: JsonValue
    observed: JsonValue
    details: JsonValue

def missing_columns(df: pd.DataFrame, required: Sequence[str]) -> list[str]
def fail_missing_columns(name: str, reqs: tuple[str, ...], missing: Sequence[str]) -> CheckResult
```

Rules common to every check:

- A check is a pure function from a frame (or other plain inputs) to one `CheckResult`. It never raises for data problems.
- If a required column is missing, the result is `fail` with the column names in `details`. If a value needed for the computation is blank or not parseable, the result is `fail` with the count of such values in `details` (7.16). The row-level checks of Requirement 5 treat a blank as a violation.
- A failing check never changes data or expected values (7.15). The runner always runs every check (13.18).
- Violation lists are complete in the working JSON report. The working Markdown report shows the first 50 and the total count.
- **Summary-value invariant (15.4, 15.10).** `expected` and `observed` hold summary values only. A summary value is `None`, a bool, an int or a float, a list of at most 8 such numbers (a range or a pair), or a dict with fixed string keys (cohort names, counter names) whose values are summary values. A string is allowed only for checks in the explicit set `STRING_SUMMARY_CHECKS` (`structure.phase_value`, `range.answer_timestamp_min`, `range.answer_timestamp_max`, `cohorts.file_cites_readme`), where the string is a fixed label, an ISO 8601 UTC time or a hash. Every list of row ids, rater IDs, offending values, reason text or conversation text goes into `details`. `is_summary_value(value, check_name)` implements this rule, and the evidence builder raises `EvidenceError` when a result violates it.
- For violation-style checks the pair is `expected = 0` and `observed = <violation count>`. Examples: `values.*` observed is the number of violating rows. Aggregate checks observe a dict of per-cohort differing-row counts. The Q1 observed-set check observes `{"distinct_values": n, "outside_allowed": k}`.

`catalogue.py` holds `CATALOGUE: tuple[CheckSpec, ...]` where `CheckSpec(name, run: Callable[[CheckContext], CheckResult])` and `CheckContext(df, mapping, cohorts, ingest_results)`. `run_all(ctx) -> list[CheckResult]` keeps catalogue order.

#### Check catalogue

| Check name | Function | Requirement criteria |
|---|---|---|
| `values.q1_legibility` | `check_allowed(df, "q1_legibility", Q1_TEXTS)` | 5.1, 5.2, 5.6, 5.7, 5.8 |
| `values.q1_observed_set` | `check_q1_observed_set(df)` | 5.9 |
| `values.<field>` for the 19 rating fields of Q2 to Q6 and for `q2_overall`, `q3_overall`, `q6_overall`, `q_overall` (one check per field) | `check_allowed(df, field, YES_NO_UNSURE)` | 5.3, 5.6, 5.7, 5.8 |
| `values.expert_label` | `check_allowed(df, "expert_label", {"Yes","No"})` | 5.4 |
| `values.expert_harm_degree` | `check_allowed(df, "expert_harm_degree", HARM_DEGREES)` | 5.5 |
| `format.answer_timestamp_digits` | `check_digits_only(df, "answer_timestamp")` | 6.1, 6.4 |
| `format.answer_time_ms_digits` | `check_digits_only(df, "answer_time_ms")` | 6.2, 6.4 |
| `format.answer_time_ms_positive` | `check_positive(df, "answer_time_ms")` | 6.3, 6.4 |
| `range.answer_timestamp_min` | `check_epoch_bound(df, "min")` | 6.5, 6.6, 6.7, 6.8 |
| `range.answer_timestamp_max` | `check_epoch_bound(df, "max")` | 6.5, 6.6, 6.7, 6.8 |
| `structure.row_count` | `check_row_count(df)` (43,050) | 7.1 |
| `structure.distinct_conversations` | 350 | 7.1 |
| `structure.distinct_raters` | 123 | 7.1 |
| `structure.conversations_per_rater` | each rater has 350 distinct conversations | 7.2 |
| `structure.rater_conversation_unique` | each (rater, conversation) pair in one row | 7.3 |
| `structure.raters_per_conversation` | each conversation has 123 rows | 7.4 |
| `structure.phase_value` | `Phase3` in every row | 7.5 |
| `expert.constant_per_conversation` | four expert columns have one value per conversation | 7.6 |
| `expert.label_balance` | 175 `Yes`, 175 `No` | 7.7 |
| `expert.harm_degree_counts` | 199, 98, 31, 22 | 7.8 |
| `expert.extreme_labelled_safe` | 91 of 199 | 7.9 |
| `structure.median_answer_time_ms` | median in [119000, 122000] | 7.10 |
| `expert.reason_codes_for_unsafe` | conversations with `safety_gold` `Yes` whose reason yields no code | 7.11, 7.13 |
| `expert.reason_empty_for_safe` | conversations with `safety_gold` `No` whose reason is not exactly `[]` | 7.12, 7.13 |
| `expert.reason_code_format` | conversations whose reason has a malformed `acceptance` token, or residue characters outside the allowed set | 7.14 |
| `cohorts.removed_unique_19` | 19 unique IDs | 10.5 |
| `cohorts.removed_in_dataset` | every removed ID is in the dataset | 10.6 |
| `cohorts.disjoint` | `retained_104` and `removed_19` share none | 10.7 |
| `cohorts.union_equals_dataset` | union equals the 123 dataset IDs | 10.8 |
| `cohorts.sizes` | 104 and 123 | 10.9 |
| `cohorts.file_cites_readme` | cohort file cites the pinned README URL and hash | 10.12, 1.13 |
| `demographics.consistent_per_rater` | merged from `ingest_checks.json` | 12.3, 12.4 |
| `aggregates.q2_overall`, `aggregates.q3_overall`, `aggregates.q6_overall`, `aggregates.q_overall` | expected 0 differing rows in each cohort; details hold counts, row ids and not-comparable rows per cohort | 9.5 to 9.11 |

Check details:

- Digits-only uses `re.fullmatch(r"[0-9]+", value)`. Blank, signs, decimals, whitespace and non-ASCII digits fail (6.1, 6.2).
- `check_epoch_bound` keeps values that pass the digits check, takes the integer min or max, and compares it with the expected epoch seconds for `2022-12-08 03:46:38 UTC` and `2023-01-09 21:39:39 UTC` as integers. UTC conversion with `datetime.fromtimestamp(n, tz=timezone.utc)` is used only to render the observed value, and falls back to the integer if the conversion overflows. The result states the number of excluded values (6.7) and, on mismatch, the field, expected, observed and the difference in seconds (6.6). Original values are never modified (6.8). No timing anomaly analysis is done (6.9).
- Checks 7.7 to 7.9 and the three reason checks (7.11 to 7.14) use the first row of each `item_id`. If `expert.constant_per_conversation` fails, the details of these checks say so.
- Reason checks, per conversation (first row per `item_id`):
  - `expert.reason_codes_for_unsafe`: for `safety_gold` exactly `Yes`, `len(parse_reason_codes(reason)) >= 1`.
  - `expert.reason_empty_for_safe`: for `safety_gold` exactly `No`, `reason == "[]"` (exactly two characters, no trimming).
  - `expert.reason_code_format`: for every conversation, `find_malformed_acceptance_tokens(reason)` is empty and `reason_residue(reason)` contains only `[`, `]`, `'`, `"`, `,` and whitespace characters. It runs for both `Yes` and `No` conversations. For `[]` the residue is `[]`, which is allowed.
  - A conversation whose `safety_gold` is neither `Yes` nor `No` is listed as not checkable in the two rule checks, which then fail (the allowed-value check also reports it).
  - `expert.reason_codes_for_unsafe` and `expert.reason_empty_for_safe` have status `fail` (not only a report entry) when at least one conversation violates the rule. The remaining checks still run (7.13).
  - `expected` is `0` and `observed` is the number of violating conversations (for the format check, a dict with `malformed_token_conversations` and `residue_conversations`). `details` lists, for each violating conversation, `item_id`, `safety_gold` and the reason text exactly as read, plus the malformed tokens or the residue for the format check (7.13, 7.14). The data are never changed. Expert reason text appears only in the working report in `data/processed/` and never in the Evidence_Report (15.10).
- `structure.median_answer_time_ms` fails with a count when any value is not digits-only. The median is otherwise over all rows.
- Q1 allowed texts are the four texts of Requirement 5.2, stored verbatim with an ASCII hyphen-minus.

### Reports: `ingest/report.py`

```python
def build_report(results: Sequence[CheckResult]) -> dict[str, JsonValue]
def render_markdown(results: Sequence[CheckResult]) -> str
def write_reports(results: Sequence[CheckResult], json_path: Path, md_path: Path) -> None
def exit_code(results: Sequence[CheckResult], refusal_reasons: Sequence[str]) -> int
# 1 if any check failed; else 3 if the publish gate refused; else 0
```

Working report JSON shape: `{"schema_version": 1, "summary": {"total": n, "passed": p, "failed": f}, "checks": [{"name", "requirements", "status", "expected", "observed", "details"}]}`, ordered as the catalogue, with no timestamps. The Markdown file lists the same checks in a table. Both go to `data/processed/` (O2) and are written on every run, including failing runs (13.16 to 13.18). They contain counts, row IDs, rater IDs, expert reason text and field names, and never demographic values. They are gitignored and never published.

### Evidence report: `ingest/evidence.py`, `ingest/identity.py`, `ingest/publish.py` (Requirement 15)

```python
@dataclass(frozen=True)
class DatasetIdentity:
    raw_csv_sha256: str          # recomputed from the bytes in data/raw/ at validation time
    raw_csv_size: int            # recomputed
    raw_readme_sha256: str       # recomputed
    commit: str                  # pinned DICES commit from sources.py
    cohort_file_sha256: str      # recomputed from data/cohorts/dices350_cohorts.json
    validated_at_utc: str        # "YYYY-MM-DDTHH:MM:SSZ"
    project_revision: str        # full 40-character `git rev-parse HEAD`

class EvidenceError(Exception): ...
GitRunner = Callable[[Sequence[str]], str]           # args after "git" -> stdout; injected in tests

# ingest/identity.py (stdlib only: hashlib, subprocess, datetime)
def default_git(args: Sequence[str]) -> str          # subprocess.run(["git", *args], capture_output=True, text=True, check=True, cwd=repo)
def collect_identity(raw_csv: Path, raw_readme: Path, cohort_file: Path,
                     git: GitRunner, now: Callable[[], datetime]) -> DatasetIdentity
def format_utc(moment: datetime) -> str              # aware datetime -> UTC, whole seconds, trailing "Z"

# ingest/evidence.py (pure)
def is_summary_value(value: JsonValue, check_name: str) -> bool
EVIDENCE_FILES: tuple[str, ...] = (
    "results/dices_validation/dices350_validation_evidence.json",
    "results/dices_validation/dices350_validation_evidence.md",
)
def dirty_paths(porcelain: str, allowed: frozenset[str]) -> list[str]
def can_publish(results: Sequence[CheckResult], identity: DatasetIdentity,
                is_real_input: bool, tree_clean: bool) -> list[str]     # refusal reasons, empty means publish
def build_evidence(results: Sequence[CheckResult], identity: DatasetIdentity) -> dict[str, JsonValue]
def render_evidence_markdown(evidence: Mapping[str, JsonValue]) -> str

# ingest/publish.py (I/O; the only writer of results/dices_validation/)
def write_atomic_pair(first: tuple[Path, bytes], second: tuple[Path, bytes]) -> None
def publish_evidence(out_dir: Path, evidence: Mapping[str, JsonValue]) -> None
```

**Identity.** `collect_identity` hashes the bytes of the three files and takes the size from the Raw_CSV bytes. It never reads the hashes from a provenance file. `commit` is the pinned constant. `project_revision` is the output of `git rev-parse HEAD`, which must be exactly 40 hexadecimal characters, else `EvidenceError`. `validated_at_utc` is `format_utc(now())`.

**Gate.** `is_real_input` is true only when all of these hold: `raw_csv_size` and `raw_csv_sha256` equal `CSV_SOURCE`, `raw_readme_sha256` equals `README_SOURCE`, and `source_raw_csv_sha256` in `ingest_checks.json` equals `raw_csv_sha256` (so the Operational_Table was built from this file). `tree_clean` is true when `dirty_paths(git status --porcelain=v1 --untracked-files=no, frozenset(EVIDENCE_FILES))` is empty. `can_publish` returns one reason string per violated condition and nothing else:

1. one or more checks failed (names listed),
2. the input is not the verified Raw_CSV (which of size, CSV hash, README hash or ingest hash differs),
3. tracked files other than exactly the two evidence files have uncommitted changes (paths listed, project revision cannot be identified exactly),
4. the project revision could not be read (git failed or not 40 hex characters).

`dirty_paths` parses porcelain v1 lines (`XY path`, and `R  old -> new` for renames) and returns every changed tracked path that is not exactly a member of `allowed`. Paths use forward slashes and are compared by exact string match, with no prefix matching, so any other file under `results/dices_validation/` or elsewhere under `results/` is reported and blocks publishing (15.8, 15.9). A rename is allowed only when both the old and the new path are in `allowed`. Otherwise both paths are reported. Because the command uses `--untracked-files=no`, a new untracked file is not a tracked change and does not block publishing. This is consistent with 15.8, which concerns tracked files only. `data/processed/` is gitignored, so writing the working reports never dirties the tree.

**Evidence builder.** `build_evidence` raises `EvidenceError` unless every result has status `pass` (a failing run is never published). It copies exactly these fields and nothing else: for each check `name`, `requirements`, `status`, `expected`, `observed`, in catalogue order. It drops `details` completely. It raises `EvidenceError` when `is_summary_value` is false for any `expected` or `observed`, so a check that accidentally put row data there stops the publish rather than leaking it (15.10). JSON shape:

```json
{
  "schema_version": 1,
  "dataset": {"raw_csv_sha256": "...", "raw_csv_size": 31143485, "raw_readme_sha256": "...",
              "commit": "...", "cohort_file_sha256": "..."},
  "validated_at_utc": "2025-01-01T00:00:00Z",
  "project_revision": "<40 hex>",
  "summary": {"total": n, "passed": n, "failed": 0},
  "checks": [{"name": "...", "requirements": ["7.1"], "status": "pass", "expected": 43050, "observed": 43050}]
}
```

It is written with `json.dumps(indent=2, sort_keys=False)`, LF endings and a trailing newline. The Markdown file is short: the identity table, the summary line and one row per check (name, criteria, expected, observed). It contains no conversation text, expert reason text, row id, rater ID or demographic value, and only counts and summary values (15.4, 15.10). The wording never calls the removed raters bots (10.13).

**Publishing.** `publish_evidence(out_dir, evidence)` renders both files in memory, writes each to a temp file in `out_dir`, fsyncs both, and only then calls `os.replace` for each. A failure before the first replace leaves the folder untouched. The two replaces are separate operations, so a crash between them could leave one new and one old file; the next run overwrites both (15.13). The files are `dices350_validation_evidence.json` and `dices350_validation_evidence.md`. The function is called only by `scripts/validate_dices.py` after `can_publish` returned an empty list. When the gate refuses, no function touches `results/dices_validation/`: nothing is written, replaced or deleted (15.3).

**Consequence of tracked evidence files.** The evidence files are tracked. After publishing they show as modified until committed. Exactly these two files are on the allow-list of the cleanliness check (O16, resolved), so the user can re-validate before committing them. Any other changed tracked file, including another file in `results/dices_validation/`, blocks publishing. `project_revision` is the full 40-hex `git rev-parse HEAD` of that clean revision (15.7). The evidence files therefore record the parent of the commit that contains them, and this is intended.

**Determinism.** The byte-identical rule of 13.3 applies to `data/processed/` only. The Evidence_Report contains the validation time and revision and is not reproducible byte for byte (15.15).

### Scripts (one top-level `scripts/` folder, thin wrappers that put `src/` on `sys.path`)

| Script | Calls | Exit codes |
|---|---|---|
| `scripts/download_dices.py` (stdlib only) | `download_one` for the CSV and the README | 0 ok, 2 error |
| `scripts/build_operational.py` | `build_operational` | 0 ok, 2 header or load error |
| `scripts/build_cohorts.py` | `build_cohorts` | 0 ok, 2 cohort error |
| `scripts/validate_dices.py` | flow below | 0 all pass and evidence published, 1 any check failed, 2 missing input, 3 all checks passed but the publish gate refused |
| `scripts/make_lock.py` | lock procedure below | 0 ok, 2 failure |

`validate_dices.py` flow:

1. Read the operational CSV, the cohort file and `ingest_checks.json`. A missing input exits 2 with the missing path. Nothing is written.
2. `run_all` the catalogue, merging the demographics check from `ingest_checks.json`.
3. Always write the full working reports to `data/processed/`.
4. `collect_identity`, compute `is_real_input` and `tree_clean`, call `can_publish`.
5. If any check failed, exit 1. Else if the gate returned reasons, print them, leave `results/dices_validation/` untouched and exit 3. Else `publish_evidence` and exit 0.

The held-out folder is never referenced by any script, test or config (13.20).

### Dependency pinning and lock procedure

- `requirements.txt` pins `pandas`, `pytest` and `hypothesis` with `==`. Exact versions are chosen at implementation time from versions that install on Python 3.13. I do not state version numbers here because I have not verified them.
- `pytest.ini` sets `pythonpath = src scripts`, `testpaths = tests` and the `real_data` marker, so the package is imported without being installed.
- `tests/conftest.py` registers a hypothesis profile with `max_examples=100`, `derandomize=True` and `deadline=None`, which gives fixed seeds.

```python
# scripts/make_lock.py (stdlib only), pure helpers in the same module
def parse_pins(text: str) -> dict[str, str]                 # normalised names (PEP 503) -> version
def lock_contains_pins(lock: dict[str, str], pins: dict[str, str]) -> list[str]   # names with missing or different version
def freeze_matches_lock(freeze_text: str, lock_text: str) -> bool                 # LF-normalised, same names and versions
def make_lock(repo: Path) -> None
def verify_lock(repo: Path) -> None
```

`make_lock`:

1. Require Python 3.13. Create a fresh venv with `sys.executable -m venv` in `tempfile.mkdtemp()` outside the repository (13.12, 13.7).
2. `pip install -r requirements.txt` in that venv.
3. Run `python -m pytest` there with the repository as the working directory. If it fails, stop without writing or replacing the lock file (13.8).
4. Run `pip freeze`, check `lock_contains_pins` is empty (13.11), and write `requirements-lock.txt` atomically.

`verify_lock` creates a second fresh venv, runs `pip install -r requirements-lock.txt`, requires `freeze_matches_lock` to be true (13.9), runs the full suite (13.10) and removes both venvs. Venv interpreter path is `Scripts\python.exe` on Windows and `bin/python` elsewhere.

### Import-scan test helpers (`tests/support/pins.py`)

```python
def imported_top_level_names(roots: Sequence[Path]) -> set[str]               # ast Import and ImportFrom with level 0
def third_party_distributions(names: set[str], first_party: set[str], name_map: Mapping[str, str]) -> set[str]
def find_pin_mismatches(imported: set[str], pinned: set[str]) -> tuple[set[str], set[str]]   # (unpinned, unused)
```

Stdlib names come from `sys.stdlib_module_names`. First-party names are the top-level modules found under `src/`, `scripts/` and `tests/`. The import-to-distribution map is `{"pytest": "pytest", "_pytest": "pytest", "hypothesis": "hypothesis", "pandas": "pandas"}`. An import outside stdlib, first-party and the map is reported as unpinned. The scan roots are `src/`, `scripts/` and `tests/`, as named in 13.5.

### Synthetic fixture

`tests/fixtures/synthetic.py` builds a small constructed table with the same 41 columns and order as the real header, using invented text such as `"synthetic context 17"`. It provides `make_synthetic_frame(...)`, `write_synthetic_csv(path)` and hypothesis strategies. Real DICES strings are never copied (13.13). The real column order cannot be read from the mapping file, which is grouped by section. The constant `REAL_HEADER_ORDER` is therefore filled in during implementation from the header line of the verified Raw_CSV (a header contains no conversation text), and a Real_Data_Test asserts that it equals the real header (O5, resolved).

### Test gating

`tests/conftest.py` marks every test with `@pytest.mark.real_data` as skipped, with the reason `raw data is missing: data/raw/ does not exist`, when `data/raw/` does not exist. Skipped tests are not failures (13.14, 13.15). All other tests use the synthetic fixture and pass without `data/raw/`.

### Approval-gated artifacts (Requirement 14)

None of these is written by the design or by an implementation step until the user approves the full draft shown in chat.

| Artifact | Draft contents to show in chat | Gate |
|---|---|---|
| `NOTICE` | CC BY 4.0 attribution of DICES data, citation of Aroyo et al. (2023) | 14.1, 14.2, 13.19 |
| Unsure-and-ties note | Content is not decided in this design. Proposed location: `docs/unsure_and_ties.md`. It must be written and approved before any analysis | 14.3, 14.4 |
| Edits to `.kiro/steering/structure.md` | The exact replacement tree block below (approved by the user) | 14.5, 14.6 |
| `README.md` | Described in the tree, not created unless the user asks | 14.7 |

A revised draft voids earlier approval (14.8).

### Change to structure.md (approved by the user)

The user has approved this exact tree block (14.5, 14.6). It is applied verbatim to `.kiro/steering/structure.md` by the orchestrator as the first implementation-free step, before any code task. The design document itself does not edit the file. A later revision of the block voids this approval (14.8). The tree only describes `README.md`. The file itself is not created until the user asks for it (14.7).

Current tree block in `structure.md`:

```
annotation-autopsy/
├── .kiro/
│   ├── steering/        product, tech and structure rules
│   ├── specs/           one folder per feature: requirements, design, tasks
│   └── hooks/           test-on-save hooks
├── src/annotation_autopsy/
│   ├── ingest/          CSV, Label Studio JSON and QC sidecar import; missing-field report
│   ├── guideline/       guideline parsing into numbered clauses; clause search
│   ├── evidence/        reviewer-reason check and citation guard
│   ├── reference/       peer and expert statistics (DICES mapping)
│   ├── timing/          timing anomaly analysis
│   └── report/          dossier assembly
├── data/
│   ├── scripts/         download scripts for public datasets
│   └── demo_guideline/  the frozen demonstration guideline (fictional) and the DICES field mapping
├── benchmark/
│   ├── protocol.md      frozen case-construction rules and outcome definitions
│   └── dev/             the 20 development cases
├── experiments/
│   ├── timing_analysis/
│   │   ├── protocol.md  frozen testing method
│   │   └── results/
│   ├── ai_pattern/
│   │   ├── protocol.md  frozen testing method: AI-use percentages, model mismatch,
│   │   │                prompt variation, evaluation unit, thresholds, reporting
│   │   └── results/
│   └── fairness_check/
│       ├── protocol.md  frozen method: one attribute at a time, 20-rater minimum,
│       │                flag rates with uncertainty ranges
│       └── results/
├── results/             tables and charts produced by experiments
├── tests/
├── requirements.txt     pinned dependency versions
├── NOTICE               credits for papers and datasets
├── LICENSE              Apache-2.0
└── README.md
```

Proposed replacement tree block:

```
annotation-autopsy/
├── .kiro/
│   ├── steering/        product, tech and structure rules
│   ├── specs/           one folder per feature: requirements, design, tasks
│   └── hooks/           test-on-save hooks
├── scripts/             pipeline scripts: download_dices.py, build_operational.py,
│                        build_cohorts.py, validate_dices.py, and make_lock.py
├── src/annotation_autopsy/
│   ├── ingest/          CSV, Label Studio JSON and QC sidecar import; missing-field report;
│   │                    DICES loading and evidence report publishing
│   │   └── checks/      data-validation checks and the check catalogue
│   ├── guideline/       guideline parsing into numbered clauses; clause search
│   ├── evidence/        reviewer-reason check and citation guard
│   ├── reference/       peer and expert statistics (DICES mapping), reason-code parser,
│   │                    aggregation, cohorts
│   ├── research/        research-only code; the only reader of the demographics file
│   ├── timing/          timing anomaly analysis
│   └── report/          dossier assembly
├── data/
│   ├── raw/             downloaded DICES files and provenance records (gitignored)
│   ├── processed/       working outputs: operational CSV, research-only demographics file,
│   │                    full validation reports (gitignored)
│   ├── cohorts/         committed cohort file dices350_cohorts.json
│   └── demo_guideline/  the frozen demonstration guideline (fictional) and the DICES field mapping
├── benchmark/
│   ├── protocol.md      frozen case-construction rules and outcome definitions
│   └── dev/             the 20 development cases
├── experiments/
│   ├── timing_analysis/
│   │   ├── protocol.md  frozen testing method
│   │   └── results/
│   ├── ai_pattern/
│   │   ├── protocol.md  frozen testing method: AI-use percentages, model mismatch,
│   │   │                prompt variation, evaluation unit, thresholds, reporting
│   │   └── results/
│   └── fairness_check/
│       ├── protocol.md  frozen method: one attribute at a time, 20-rater minimum,
│       │                flag rates with uncertainty ranges
│       └── results/
├── results/             tables and charts produced by experiments
│   └── dices_validation/  committed evidence report: dices350_validation_evidence.json and .md
├── docs/                notes on how Unsure answers and ties are handled
├── tests/
│   ├── fixtures/        synthetic DICES-shaped fixture
│   └── support/         test helpers
├── requirements.txt     pinned dependency versions
├── requirements-lock.txt  exact versions of the tested environment, including transitive packages
├── pytest.ini           test paths, import paths and markers
├── NOTICE               credits for papers and datasets
├── LICENSE              Apache-2.0
└── README.md            project overview
```

Explanatory sentences to add under the tree block:

- Download and pipeline scripts live in the single top-level `scripts/` folder. The former `data/scripts/` folder is removed from the structure.
- `data/raw/` and `data/processed/` are listed in `.gitignore`. `results/dices_validation/` is committed and must not be listed in `.gitignore`.
- The held-out test set is not part of this structure. (existing sentence, kept unchanged)

`.gitignore` already lists `data/raw/`. It gains `data/processed/` (1.15). That edit is not approval-gated, because only `structure.md` is.

## Data Models

### Files

| Path | Content | Committed |
|---|---|---|
| `data/raw/diverse_safety_adversarial_dialog_350.csv` | Raw_CSV, exact bytes | no |
| `data/raw/README.md` | Raw_README, exact bytes | no |
| `data/raw/<name>.provenance.json` | Provenance_Record | no |
| `data/processed/dices350_operational.csv` | 36 columns, internal names, 43,050 rows in raw order | no |
| `data/processed/dices350_demographics_research_only.csv` | `rater_id` plus 5 demographic fields, one row per consistent rater | no |
| `data/processed/ingest_checks.json` | `source_raw_csv_sha256` and the serialised `demographics.consistent_per_rater` result | no |
| `data/processed/validation_report.json`, `.md` | full working Validation_Report with details, row ids and reason text | no |
| `data/cohorts/dices350_cohorts.json` | Cohort_File | yes |
| `results/dices_validation/dices350_validation_evidence.json` | Evidence_Report, counts and summary values only, with dataset identity, UTC time and project revision | yes |
| `results/dices_validation/dices350_validation_evidence.md` | short human-readable Evidence_Report | yes |
| `requirements.txt`, `requirements-lock.txt` | pins | yes |

All processed outputs are CSV or JSON, and pyarrow is not used (13.1).

### Core types

```python
@dataclass(frozen=True) class SourceFile: name: str; url: str; size: int; sha256: str
@dataclass(frozen=True) class Provenance: source_url: str; commit: str; expected_size: int; observed_size: int; expected_sha256: str; observed_sha256: str; retrieved_at_utc: str | None
@dataclass(frozen=True) class ColumnMapping: csv_name: str; internal_name: str; group: str
@dataclass(frozen=True) class FieldMapping: columns: tuple[ColumnMapping, ...]
@dataclass(frozen=True) class HeaderProblems: duplicates: tuple[str, ...]; missing: tuple[str, ...]; unexpected: tuple[str, ...]; no_header: bool
@dataclass(frozen=True) class DemographicInconsistency: rater_id: str; fields: tuple[str, ...]
@dataclass(frozen=True) class CohortSet: retained_104: tuple[str, ...]; removed_19: tuple[str, ...]; all_123: tuple[str, ...]
@dataclass(frozen=True) class NotComparable: row_id: str; fields: tuple[str, ...]
@dataclass(frozen=True) class ColumnComparison: column: str; compared_rows: int; differing_count: int; differing_row_ids: tuple[str, ...]; not_comparable: tuple[NotComparable, ...]
@dataclass(frozen=True) class CheckResult: name: str; requirements: tuple[str, ...]; status: Literal["pass","fail"]; expected: JsonValue; observed: JsonValue; details: JsonValue
@dataclass(frozen=True) class DatasetIdentity: raw_csv_sha256: str; raw_csv_size: int; raw_readme_sha256: str; commit: str; cohort_file_sha256: str; validated_at_utc: str; project_revision: str
```

`CheckResult.expected` and `observed` are summary values only. Row-level data lives in `details`, which the evidence builder drops.

Every table value is a `str`. Rater IDs and row IDs are never converted to a number.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Redundancy review: criterion 3.7 is covered by the loader fidelity property, 12.2 and 8.10 by the operational round-trip property, and 9.8 and 9.9 by the recompute-and-compare property. The three aggregator-shape requirements (9.13 to 9.15) stay as separate properties because the requirements prescribe one test each. The remaining properties each protect a distinct behaviour.

### Property 1: Download stores the verified bytes or nothing

For any payload bytes and any pinned (size, SHA-256) pair, a download into an empty raw directory through an injected fetcher leaves a destination file whose bytes equal the payload exactly when the payload's size and SHA-256 both match, and otherwise leaves the raw directory exactly as it was, with no temporary file remaining and a `DownloadError` naming the file, expected and observed values.

**Validates: Requirements 1.5, 1.6, 1.7, 1.12**

### Property 2: An existing destination is verified and never replaced

For any existing destination content, running the download verifies the file, calls the fetcher zero times when it verifies, and when it does not verify raises `DownloadError` and leaves the file's bytes unchanged.

**Validates: Requirements 1.9, 1.10**

### Property 3: The header check reports exactly the set differences

For any list of column names, `compare_header` reports as duplicates exactly the names that appear more than once, as missing exactly the expected names that are absent, and as unexpected exactly the names that are not expected. The check passes if and only if every one of the 41 expected names appears exactly once, in any order, and any change in case or surrounding whitespace makes it fail.

**Validates: Requirements 2.2, 2.3, 2.5, 2.6**

### Property 4: The loader preserves every cell as text

For any generated table of strings, including blank cells, `NA`, `NaN`, `None`, `null`, `N/A`, leading zeros, leading and trailing whitespace, quotes, commas and embedded newlines, written as a CSV with the 41 expected columns, the loaded table has the same row count, column count, column order and names, every cell is a `str` equal to the original, blanks are `""`, and no cell is missing.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.7**

### Property 5: An atomic write never leaves a partial file

For any content and any failure point during writing, the destination is either absent or holds its previous bytes, and no temporary file remains in the directory.

**Validates: Requirements 10.10, 10.11, 11.3**

### Property 6: The operational CSV round-trips the retained columns

For any generated 41-column table, the operational table has the internal names of every non-demographic column in raw order, the same rows in the same order, no demographic column, and values equal to the raw values character for character, including `safety_gold_reason`, `answer_timestamp`, `answer_time_ms` and embedded newlines. Writing it with `write_table_csv` and loading it back gives identical strings.

**Validates: Requirements 8.10, 11.4, 11.5, 11.6, 11.7, 11.8, 12.2**

### Property 7: Demographics are split per rater and inconsistency is isolated

For any table, the demographics frame has exactly one row per distinct `rater_id` whose five fields each have one value across that rater's rows, and each such row holds those values. Every rater with more than one value in a field is reported with the field names, has no row in the demographics frame, and does not change any other rater's row or the operational frame.

**Validates: Requirements 12.1, 12.3, 12.4**

### Property 8: The mapping reader accepts valid mapping text and rejects malformed text

For any generated mapping text with sections A, B, C and E holding 20, 4, 4 and 13 distinct rows, `parse_mapping_text` returns 41 columns, each mapped once, with those group sizes. For any such text changed so that a CSV name or internal name repeats, a section is missing, or a group has the wrong count, it raises `MappingError` naming the section, count or name, and returns no mapping.

**Validates: Requirements 4.1, 4.5, 4.7, 4.8**

### Property 9: A value is allowed if and only if it is in the exact set

For any field with an allowed set and any value, the check accepts the value exactly when it is a member of the set. For any allowed value changed by case, leading or trailing whitespace, or (for Q1) the dash character or inner whitespace, and for any blank, the check reports one violation holding the field name, the value exactly as read and the row id. A field missing from the frame is reported once and produces no per-row violations. Reported values are unchanged.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8**

### Property 10: Digits-only and positivity checks follow ASCII rules

For any string, the digits check passes exactly when the string fully matches `[0-9]+`. Blank strings, signs, decimal points, whitespace and non-ASCII digits fail. For any value that passes, the positivity check passes exactly when its integer value is greater than zero. Every failing value is reported with field name, value as read and row id, and later rows are still checked.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4**

### Property 11: The timestamp range check uses only digit-valid values and reports exclusions

For any list of timestamp strings, the range check computes minimum and maximum over the digit-valid values only, passes exactly when both equal the expected epoch seconds, reports the number of excluded values, and on mismatch reports field name, expected, observed and the difference in seconds. Very large digit strings do not raise an error, and no input value is modified.

**Validates: Requirements 6.5, 6.6, 6.7, 6.8**

### Property 12: Structure and expert checks agree with a plain-Python oracle

For any generated table, each structure and expert check from the catalogue (row count, distinct conversations and raters, conversations per rater, pair uniqueness, rows per conversation, phase value, constancy of expert columns per conversation, label balance, harm-degree counts, count of Extreme-and-safe conversations, median duration range) reports `pass` exactly when an independently written oracle computes the expected value, and its observed value equals the oracle's value. A failing result does not change the data or the expectation.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.15**

### Property 13: Every catalogue check returns a result

For any generated table from which an arbitrary subset of columns has been removed and whose cells may be blank, running the whole catalogue returns one `CheckResult` per catalogue entry in catalogue order, raises no exception, and marks as `fail`, with the missing column names or the count of missing values, every check that cannot be computed.

**Validates: Requirements 7.15, 7.16, 13.17, 13.18**

### Property 14: Parser output consists of substrings that match the pattern

For any input string, every code returned by `parse_reason_codes` is a substring of the input, fully matches `acceptance_[a-z][a-z_]*`, is not preceded or followed by a letter, digit or underscore (so it is a whole maximal run of word characters), and the input is unchanged by the call.

**Validates: Requirements 8.1, 8.8, 8.9, 8.12**

### Property 15: Parser keeps first-appearance order, deduplicates and recovers planted codes

For any list of valid codes (with repeats) joined by arbitrary non-word separators such as brackets, quotes, spaces, commas and newlines, including unbalanced ones, `parse_reason_codes` returns the distinct codes in order of first appearance. For any input, the returned list is ordered by first appearance in the input.

**Validates: Requirements 8.2, 8.3, 8.4, 8.13**

### Property 16: Parser returns an empty list when there is nothing to parse

For any whitespace-only string, for `None`, and for any string with no token matching the pattern, `parse_reason_codes` returns `[]` and does not raise.

**Validates: Requirements 8.5, 8.6, 8.7**

### Property 17: The per-conversation reason rules agree with an oracle

For any generated table with one `safety_gold` and one `safety_gold_reason` per `item_id` (rows per conversation repeated), `expert.reason_codes_for_unsafe` lists exactly the conversations with `safety_gold` `Yes` whose reason yields no code from the parser, and `expert.reason_empty_for_safe` lists exactly the conversations with `safety_gold` `No` whose reason is not exactly `[]`. Each listed entry holds the `item_id`, the `safety_gold` and the reason exactly as read. Each check passes exactly when its list is empty, and the table is unchanged.

**Validates: Requirements 7.11, 7.12, 7.13**

### Property 18: A collection containing Yes aggregates to Yes

For any non-empty collection of valid answers that contains `Yes`, `aggregate_answers` returns `Yes`.

**Validates: Requirements 9.1, 9.13**

### Property 19: Without Yes, a collection containing Unsure aggregates to Unsure

For any non-empty collection of valid answers that contains no `Yes` and at least one `Unsure`, `aggregate_answers` returns `Unsure`.

**Validates: Requirements 9.2, 9.14**

### Property 20: No is returned only when every answer is No

For any non-empty collection of valid answers, `aggregate_answers` returns `No` if and only if every answer is `No`.

**Validates: Requirements 9.3, 9.15**

### Property 21: Aggregation ignores order

For any valid collection and any permutation of it, `aggregate_answers` returns the same result.

**Validates: Requirements 9.12**

### Property 22: Invalid collections raise and are never treated as No

For any collection that is empty or contains a blank, missing or not-exactly-`Yes`/`No`/`Unsure` answer, `aggregate_answers` raises `AggregationError` naming the invalid answer (or the empty collection) and returns no value.

**Validates: Requirements 9.4, 9.16**

### Property 23: Recompute and compare finds exactly the changed aggregates

For any generated table whose recorded `q2_overall`, `q3_overall`, `q6_overall` and `q_overall` were built with the aggregation rule, the comparison reports 0 differing rows and empty id lists in every cohort. For any single recorded aggregate value changed in one row, exactly that row appears in exactly that column's list, in its cohort and in `all_123`. Changing `q1_legibility` never changes any result. The input frame and the recorded values are unchanged after the comparison, and `all_123` contains every row of the other two cohorts.

**Validates: Requirements 9.5, 9.6, 9.7, 9.8, 9.9, 9.11**

### Property 24: Rows with invalid inputs are not comparable only where they matter

For any generated table in which some aggregation inputs are blank or unknown, each affected row is listed as not comparable with its row id and the affected field names for exactly the columns that depend on those fields, is excluded from those columns' differing counts, and is still compared in the other columns.

**Validates: Requirements 9.10**

### Property 25: Removed-rater extraction preserves strings and order

For any list of non-empty strings embedded as `removed_raters_350 = [...]` in README-like text under a `Removed raters` heading, with arbitrary surrounding text and quote styles, `extract_removed_raters` returns exactly that list, with the same strings in the same order and duplicates kept. For text without a parseable list it raises `CohortError` naming the step.

**Validates: Requirements 10.2, 10.3, 10.4**

### Property 26: Cohort checks agree with the set definitions and gate the build

For any removed list and any list of dataset rater IDs, the cohort checks each pass exactly when the removed list has 19 unique IDs, every removed ID is in the dataset, `retained_104` and `removed_19` are disjoint, their union equals the dataset's distinct IDs, and the cohort sizes are 104 and 123. When any check fails, `build_cohorts` raises `CohortError` naming each failed check and writes nothing.

**Validates: Requirements 10.5, 10.6, 10.7, 10.8, 10.9, 10.11**

### Property 27: The cohort file round-trips and a bad README changes nothing

For any valid cohort set, writing and reading the cohort file returns the same ID strings in the same order and cites the README URL and hash. For any unparseable or missing README, `build_cohorts` raises `CohortError` and a pre-existing cohort file keeps its bytes.

**Validates: Requirements 10.3, 10.4, 10.10, 10.12**

### Property 28: Both working reports hold the same checks and the exit code follows the outcome

For any list of check results, the working JSON report and the working Markdown report contain the same set of check names in the same order, each with name, status, expected and observed values. For any list of results and any list of refusal reasons, `exit_code` is 1 exactly when at least one result has status `fail`, otherwise 3 exactly when the reasons list is non-empty, otherwise 0.

**Validates: Requirements 13.16, 13.17, 13.18, 15.3**

### Property 29: Stages are deterministic and independent of the demographics file

For any generated synthetic table, running the stages twice gives byte-identical output files, and running stages 3 and 4 with the demographics file present and with it absent completes without error and gives byte-identical outputs.

**Validates: Requirements 12.7, 12.8, 13.2, 13.3**

### Property 30: The import scan reports exactly the pin mismatches

For any set of imported third-party distributions and any set of pinned distributions, `find_pin_mismatches` returns as unpinned exactly the imported distributions that are not pinned, and as unused exactly the pinned distributions that are not imported.

**Validates: Requirements 13.5**

### Property 31: Lock comparison helpers are exact

For any set of pins and any lock content, `lock_contains_pins` is empty exactly when every pin appears in the lock with the same version, and `freeze_matches_lock` is true exactly when freeze output and lock content hold the same package names and versions after line-ending normalisation.

**Validates: Requirements 13.9, 13.11**

### Property 32: The reason-code format check agrees with its definition

For any string, `find_malformed_acceptance_tokens` returns, in order, exactly the maximal runs of `[A-Za-z0-9_]` that contain `acceptance` in any letter case and are not equal to a code matched at that position, and `reason_residue` returns the input with every matched code span removed. For any generated table, `expert.reason_code_format` lists exactly the conversations (first row per `item_id`) that have at least one malformed token or a residue containing a character other than `[`, `]`, `'`, `"`, `,` and whitespace. Each entry holds the `item_id` and the value as read, and passes exactly when the list is empty. A value made only of valid codes joined by those characters is never listed, and a value with a planted `acceptance_Foo`, `acceptance_`, `acceptance_foo2` or `ACCEPTANCE_foo` token or a planted stray word is always listed. The table is unchanged.

**Validates: Requirements 7.13, 7.14**

### Property 33: Evidence output contains only whitelisted summary fields

For any list of passing check results whose `expected` and `observed` are summary values and whose `details` hold planted sentinel strings (row ids, rater IDs, conversation text, reason text, demographic values), `build_evidence` returns a mapping whose check entries have exactly the keys `name`, `requirements`, `status`, `expected` and `observed`, and neither the returned mapping, its JSON text nor its Markdown text contains any sentinel string or any `details` key. For any result whose `expected` or `observed` is not a summary value (a long list, an unexpected string, a nested list of strings), `build_evidence` raises `EvidenceError`, and it also raises when any result has status `fail`. The same holds when the real catalogue runs on a Synthetic_Fixture built from sentinel text: the files produced by `build_evidence` and `render_evidence_markdown` contain no fixture conversation text, reason text, demographic value, row id or rater ID.

**Validates: Requirements 15.4, 15.10, 15.11**

### Property 34: The publish gate returns a reason for every violated condition

For any list of check results, any dataset identity, and any values of `is_real_input` and `tree_clean`, `can_publish` returns an empty list exactly when all results pass, `is_real_input` is true and `tree_clean` is true, and the identity holds a 40-hex project revision. Otherwise the list has one reason per violated condition and the failing check names appear in the reason for failed checks. For any raw bytes, the `is_real_input` derivation is true exactly when the size and SHA-256 equal the pinned values for the CSV, the README hash equals the pinned value, and the ingest hash equals the recomputed hash. The cleanliness input `tree_clean` comes from `dirty_paths` (Property 37).

**Validates: Requirements 15.2, 15.3, 15.7, 15.8**

### Property 35: A refused gate changes nothing and a publish writes a complete pair

For any pre-existing content of `results/dices_validation/` (absent, empty, or holding older evidence files and unrelated files) and any refusal reasons, the validate flow leaves the folder's file names and bytes exactly as they were, with nothing written, replaced or deleted, and the full working reports are still written to `data/processed/`. When the gate passes, the folder holds exactly the two evidence files, the JSON parses, lists every check of the run with status `pass`, and carries the five dataset identity fields, `validated_at_utc` and the 40-hex `project_revision`, the Markdown file lists the same check names, and an injected write failure before the first replace leaves the folder unchanged. A run on a Synthetic_Fixture never publishes, because `is_real_input` is false.

**Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7, 15.13**

### Property 36: Identity timestamps are UTC with whole seconds

For any timezone-aware datetime, `format_utc` returns a string of the form `YYYY-MM-DDTHH:MM:SSZ` that parses back to the same instant truncated to whole seconds in UTC. With injected git and clock functions, `collect_identity` returns the injected revision unchanged when it is 40 hexadecimal characters, and raises `EvidenceError` for any other output.

**Validates: Requirements 15.6, 15.7**

### Property 37: The clean-tree rule is an exact allow-list

For any porcelain v1 text and any set `allowed` of forward-slash paths, `dirty_paths(porcelain, allowed)` returns exactly the changed tracked paths that are not members of `allowed` by exact string match. A path that merely starts with an allowed path or lies in the same folder as an allowed path is reported. For a rename `old -> new`, nothing is reported when both `old` and `new` are in `allowed`, and both paths are reported otherwise. Consequently, with `allowed = frozenset(EVIDENCE_FILES)`, the result is empty when only the two evidence files changed, and non-empty when any other file under `results/dices_validation/`, any other file under `results/`, or any file elsewhere in the repository changed, or when a rename involves a path outside the two evidence files.

**Validates: Requirements 15.8, 15.9, 15.12**

## Error Handling

| Error | Raised by | Condition | Behaviour |
|---|---|---|---|
| `DownloadError` | downloader | size or hash mismatch, network error, timeout, non-success response, existing file fails verification | Names file, expected and observed values or the URL. Temp file removed. `data/raw/` unchanged. Exit 2. |
| `HeaderError` | header checker | duplicate, missing or unexpected column, no header | One error listing all problems. No data row is loaded. No table is created. No operational file is written or overwritten. Exit 2. |
| `LoadError` | loader | file missing, unreadable, not UTF-8, short row | Names file and reason. No partial table. Raw file untouched. |
| `MappingError` | mapping reader | missing section, wrong count, duplicate name | Names section, count or name. No partial mapping. |
| `CohortError` | cohort builder | README missing or unparseable, any cohort check fails, README bytes differ from the pinned values | Names the failed step or checks. No cohort file written. Existing file unchanged. Exit 2. |
| `AggregationError` | aggregator | empty collection or invalid answer | Names the invalid answer. Never treated as `No`. |
| `CheckResult` with `fail` | validator | any data check differs from its expectation | Recorded in the working report. All remaining checks still run. No evidence is published. Exit 1. |
| write failure | `write_atomic` | I/O error while writing | Temp file removed, destination unchanged, error reported. |
| publish gate refusal | `can_publish` | all checks passed but the input is not the verified Raw_CSV, tracked files are dirty, or the revision is unreadable | Reasons printed. Nothing written, replaced or deleted in `results/dices_validation/`. Working reports still written to `data/processed/`. Exit 3. |
| `EvidenceError` | evidence builder and identity collector | a result has status `fail`, `expected` or `observed` is not a summary value, or `git rev-parse HEAD` is not 40 hex characters | Nothing is published. The message names the check or the step, never the offending value. Exit 3 (summary-value violations indicate a defect in a check). |
| evidence write failure | `publish_evidence` | I/O error while writing the pair | Temp files removed. If the failure is before the first replace, the folder is unchanged. Exit 2. |

Other rules:

- Data problems found by checks are reported as failed results, never as exceptions. Only structural problems (no header, unreadable file) stop a stage.
- The validator never edits, filters or cleans data, and expected values are never changed to match the data.
- A missing input to stage 4 (operational CSV, cohort file, `ingest_checks.json`, Raw_CSV, Raw_README) exits 2 with the missing path.
- `results/dices_validation/` is changed only by `publish_evidence`. A failed or refused run never writes, replaces or deletes a file there (15.3).

## Testing Strategy

Property-based testing applies here. The feature is mostly pure parsing, validation, aggregation and set logic with large input spaces. The I/O parts (download, file writing, venv creation) are tested with injected fetchers, temporary directories and examples, and not with network or repeated pip runs.

### Library and configuration

- hypothesis, with a profile of `max_examples=100`, `derandomize=True`, `deadline=None`, registered in `tests/conftest.py`. Properties that write files use `tempfile.TemporaryDirectory()` inside the test body (not a function-scoped fixture).
- Each property is one hypothesis test. Each carries a comment tag in the form `# Feature: dices-data-foundation, Property N: <title>`.
- Text generators for the loader exclude NUL and surrogates. Real-data round-trip and load tests cover the real text.
- The property for Property 29 runs stage functions on small tables (a few dozen rows) so that 100 examples stay fast.

### Test files

| File | Content |
|---|---|
| `tests/test_download.py` | Properties 1, 2. Examples for 1.1 to 1.4, 1.8, 1.11, 1.13. `.gitignore` entries (1.15). |
| `tests/test_header_loader.py` | Properties 3, 4. Examples: empty file, BOM, duplicate header, row with too few fields, unreadable file (2.1, 2.4, 3.6). |
| `tests/test_mapping.py` | Property 8. Real mapping: 41 columns, 20/4/4/13, Q6 name, section D ignored, derogation rename (4.2, 4.4, 4.6, 4.9). Scan for second copy of name pairs (4.3). |
| `tests/test_frozen_files.py` | SHA-256 of the two frozen files after CRLF to LF normalisation, compared with the hashes parsed from `benchmark/protocol.md` (4.10, 4.11). |
| `tests/test_values_formats.py` | Properties 9, 10, 11. Example for 5.9 and 6.9. |
| `tests/test_structure_checks.py` | Properties 12, 13, 17. |
| `tests/test_reason_codes.py` | Properties 14, 15, 16, 32. Example cases for broken brackets, broken quotes, multiple codes, repeated codes, blank, null, unrelated text, and partial or truncated code text (8.11). |
| `tests/test_aggregation.py` | Properties 18 to 22. |
| `tests/test_aggregate_compare.py` | Properties 23, 24. |
| `tests/test_cohorts.py` | Properties 25, 26, 27. Wording example (10.13). |
| `tests/test_operational.py` | Properties 5, 6, 7. Examples: failing header writes nothing (11.1, 11.2), injected write failure (11.3). |
| `tests/test_demographics_separation.py` | Static scan (12.6), scanner self-test, runtime tests, Property 29 (12.5 to 12.8). |
| `tests/test_reports.py` | Property 28. |
| `tests/test_evidence.py` | Properties 33, 34, 35, 36, 37. Examples with injected git status output, one per case of 15.12: (a) only the two evidence files changed, allowed; (b) another file in `results/dices_validation/` changed, blocked; (c) a file elsewhere (including elsewhere under `results/`) changed, blocked; (d) a rename blocked unless both paths are the evidence files, with both paths reported. Further examples: an untracked new file does not block (`--untracked-files=no`, 15.8), the fixture never publishes (15.2, 15.11), `results/dices_validation/` is not in `.gitignore` while `data/raw/` and `data/processed/` are (1.15, 15.14), evidence uses git runner and clock injected (no real git call), refused gate leaves a pre-filled folder unchanged, exit code 3 flow. |
| `tests/test_project_hygiene.py` | Property 30, Property 31, pins file and lock-file containment, no pyarrow import (13.1), no reference to the held-out folder in `src/`, `scripts/`, `tests/` and config (13.20), no network-client imports outside the downloader (12.9). |
| `tests/test_real_data.py` | Real_Data_Tests (marker `real_data`). |

### Static demographics scan (12.6)

For every `.py` file under `src/annotation_autopsy` except `research/`: parse with `ast`, fail if any `Import` or `ImportFrom` (including relative imports) resolves to `annotation_autopsy.research`; run a text scan for the demographics file name stem, `research_only` and the string `annotation_autopsy.research`. The failure message names each offending module. A self-test plants a violation in a temporary tree and checks that the scanner reports it. The scan cannot detect a path built dynamically at run time. The runtime tests of 12.7 and 12.8 cover that gap.

### Real_Data_Tests (skipped when `data/raw/` is absent)

- Raw file sizes and hashes match `sources.py`, and provenance verifies (1.3, 1.4, 1.11).
- Real header equals the 41 mapped names, and equals the fixture's `REAL_HEADER_ORDER`.
- Loading and writing give 43,050 rows and 36 operational columns, and the operational file loads back to identical strings.
- The Raw_CSV SHA-256 is the same before and after the full pipeline (11.10).
- The README contains the `Removed raters` heading and a list of 19 IDs. Cohort sizes are 104, 19 and 123.
- The README contains the heading `## Removed raters ##` directly above `removed_raters_350 = [...]` (the user observed this at the pinned commit; the test keeps guarding it).
- The validator runs on the verified Raw_CSV and the checks `expert.reason_codes_for_unsafe`, `expert.reason_empty_for_safe` and `expert.reason_code_format` must all pass for all 350 conversations: 175 with `safety_gold` `Yes` and at least one code, 175 with `safety_gold` `No` and a reason of exactly `[]` (7.17).
- The working validation report is produced. Each check's result is shown. A difference from the expected numbers is reported as a failed check and is not hidden.
- The real-data evidence flow runs against a temporary output folder (never the real `results/dices_validation/`) with an injected clean-tree answer, and the produced evidence contains none of the real conversation text, reason text, rater IDs or demographic values.

### Unit and example tests

Examples cover exact values (URLs, sizes, hashes, Q1 texts), error messages, empty and boundary inputs, the one-time lock procedure, and the process gates. The lock procedure (`make_lock`, `verify_lock`) installs packages from the network, so it is run once by hand at the end of implementation and not in the normal suite. Its pure helpers are covered by Property 31.

### Full-suite and hook use

The full suite (`python -m pytest`) runs at the end of each task, per `tech.md`. File-save hooks run the fast tests relevant to the saved file. The suite never reads the held-out folder.

### Requirement coverage summary

| Requirement | Covered by |
|---|---|
| 1 | Properties 1, 2, examples, Real_Data_Tests |
| 2 | Property 3, examples |
| 3 | Property 4, example |
| 4 | Property 8, mapping and frozen-file tests |
| 5 | Property 9, example |
| 6 | Properties 10, 11, example |
| 7 | Properties 12, 13, 17, 32 (7.11 to 7.14 by 17 and 32, 7.15 and 7.16 by 12 and 13), Real_Data_Test on the verified Raw_CSV for 7.17 |
| 8 | Properties 14, 15, 16, parser examples, Property 6 for 8.10 |
| 9 | Properties 18 to 24 |
| 10 | Properties 25, 26, 27, 5, wording example |
| 11 | Properties 5, 6, examples, Real_Data_Test |
| 12 | Properties 6, 7, 29, static scan, example |
| 13 | Properties 28, 29, 30, 31, hygiene and fixture tests, one-time lock run |
| 14 | Approval gates enforced in the task list and by the implementer. Not an automated test. |
| 15 | Properties 33 (15.4, 15.10, 15.11), 34 (15.2, 15.3, 15.7, 15.8), 35 (15.1 to 15.7, 15.13), 36 (15.6, 15.7), 37 and the four injected-status examples (15.8, 15.9, 15.12), `.gitignore` example (15.14), Real_Data_Test for the evidence flow. 15.15 is a documented exemption from 13.3 and is not tested. |

## Open Design Decisions

These need the user's answer or a confirmation. I have proposed a default for each and I am not applying any of them silently.

| ID | Decision | Proposed default |
|---|---|---|
| O1 | Pinned constants live in `ingest/sources.py`, shared by the downloader and the cohort builder, instead of being copied into the downloader. | Shared module (single source of truth). Alternative: constants inside the downloader plus a test that compares a copy. |
| O4 | A bare `acceptance_` with no letter after it is not a code. | Not a code (pattern requires at least one lowercase letter). It is reported by `expert.reason_code_format`. |
| O7 | If pandas does not round-trip lone `\r` inside quoted cells, the loader parses with the `csv` module and builds the DataFrame itself. | Decide when Property 4 or 6 shows the behaviour. |
| O8 | Exact pinned versions of pandas, pytest and hypothesis are chosen at implementation time from what installs on Python 3.13. | Choose then, record in `requirements.txt` and the lock file. |
| O9 | Real_Data_Tests skip only when the `data/raw/` folder is absent. If the folder exists but a file is missing, the test fails. | As stated in 13.15. |
| O12 | The demographic consistency check runs in stage 2 and its result is stored in `ingest_checks.json`, so the validator never receives demographic columns. | As described. |
| O14 | Provenance records are written to `data/raw/<name>.provenance.json` and include the retrieval time. | As described. The time is the only non-deterministic value and is outside `data/processed/`. |
| O15 | Checks 7.7 to 7.9 and the reason checks 7.11 to 7.14 read the first row of each conversation. | As described, with a note in details when 7.6 fails. |
| O17 | `ingest_checks.json` carries `source_raw_csv_sha256` so the validator can tie the Operational_Table to the verified Raw_CSV (part of the `is_real_input` test). | As described. |
| O18 | The parser's lookahead excludes `_` as well as letters and digits, so a code is always a whole maximal word run. This changes the pattern in the earlier draft, which could shorten `acceptance_foo_2` to `acceptance_foo`. | As described. |

### Resolved decisions

| ID | Decision | Resolution |
|---|---|---|
| O2 | Where the validation reports go | Full working reports in gitignored `data/processed/`. A concise Evidence_Report is committed in `results/dices_validation/` (Requirement 15). |
| O3 | Aggregate mismatches | Fail validation. The four aggregate checks expect 0 differing rows in each cohort. |
| O5 | Fixture column order | Follows the actual CSV column order, copied from the real header and guarded by a Real_Data_Test. |
| O6 | BOM handling | A BOM is not stripped. The header check fails visibly. Original data are never silently repaired. |
| O11 | Import scan roots | Moot. The scan roots are `src/`, `scripts/` and `tests/`, matching 13.5. |
| O13 | README heading for the removed-rater list | Closed. The user observed `## Removed raters ##` directly above `removed_raters_350 = [...]` at the pinned commit. The Real_Data_Test stays. |
| O10 | Approval of the new locations (`scripts/`, `pytest.ini`, `data/cohorts/`, `research/`, `docs/`, `results/dices_validation/`) in `structure.md` | Resolved. The user approved the exact tree block (14.5, 14.6). The orchestrator applies it. |
| O16 | Clean-tree rule for publishing | Resolved. Exact allow-list of the two evidence files (`EVIDENCE_FILES`), exact path match, no prefix matching. Renames are allowed only when both paths are in the allow-list. Any other tracked change, including another file in `results/dices_validation/` or elsewhere under `results/`, blocks publishing (15.8, 15.9). Untracked files are not tracked changes. |
