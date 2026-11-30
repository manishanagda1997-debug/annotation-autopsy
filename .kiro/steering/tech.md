# Technology

## Stack
- Python 3.13 in a project virtual environment (.venv)
- pandas, numpy, scipy, scikit-learn for data and statistics
- pydantic for input schema validation
- rank-bm25 for guideline search
- pytest and hypothesis for unit and property-based tests
- Dependency versions are pinned in requirements.txt and tested in a clean environment.
- The user interface uses Flask with Jinja2 templates and a hand-written stylesheet. Versions are pinned in requirements.txt.
- pyarrow, pinned in requirements.txt, only to read Parquet raw files of the Measuring Hate Speech study dataset in `ingest/study/parquet.py`; processed tables stay CSV and no other module imports it.

## External AI use
- The application works without an external AI provider.
- Stage 4 uses OpenAI and Anthropic (paid APIs), Google (unpaid tier), Groq (free plan) and a local model through Ollama. Later experiments use these providers only where the dataset-use decision, provider conditions and required approvals permit them. Some datasets remain local-only.
- The application itself never requires an external AI provider.
- Total project spending on external AI services must not exceed 10 US dollars.
- Private company data is never sent to an external provider without explicit authorisation.
- API keys are loaded only into the owner's own terminal from a private file outside the project folder and outside any synced folder. No key or key file is ever in the project.
- Each AI call stores the exact request and response, provider, model identifier, available model
  version, prompt version, parameters and timestamp.
- Cached responses are reused without a new API call. A repeated model call is not assumed to give an
  identical answer.
- Every rule citation from the AI is checked in code against the real guideline text.
  A citation to a rule that does not exist counts as a failure.

## Work-activity demonstration
- The hackathon demonstration records only browser-observable events from the owner's own session:
  tab visibility, window focus, paste events inside the page, typing intervals without key content,
  and submission events.
- Application switching and system-wide clipboard activity need a separate browser extension or
  desktop collector, which stays in the product direction.

## Data and reproducibility
- All random processes use fixed seeds.
- Data download steps are scripts. Raw data files are not committed.
- DICES-350 groups are analysed separately: 104 retained raters (main reference cohort),
  19 raters flagged by the dataset authors for quality concerns, and all 123 raters (sensitivity analysis).
  The 19 flagged raters are human participants, never described as bots.
- The treatment of ties and "Unsure" ratings is written down before any analysis.
- DICES timestamps are retained in their original form. Their interpretation as Unix epoch seconds
  is validated against the raw values and plausible collection dates before conversion to UTC.
  The conversion method and any remaining uncertainty are documented.
- The DICES README describes answer_time_ms as time per safety question, while the paper describes
  total time per conversation. The CSV holds one value per rater-conversation record, and its median
  matches the paper's 120 seconds, so it is treated as total time per conversation. This interpretation
  and its basis are documented.
- Development and test cases are split by conversation ID and template family.

## Held-out test set
- The held-out set is stored outside the Kiro workspace and is not made available to the development agent.
- The final evaluation runs separately after the code, prompts and thresholds are frozen.
- Kiro hooks provide additional safeguards but are not treated as a security boundary.

## Testing
- Fast relevant tests run through Kiro file-save hooks.
- The full test suite runs at the end of each development task.
- Git pre-commit checks use a separate Git hook or pre-commit configuration.
- `coverage` is used only by the test suite for the function execution-coverage check of R17.5, and the application never imports it.

## Code rules
- No code is copied from repositories without an open-source licence.
- Research methods are written from the published papers and credited in NOTICE.
- Functions are small, typed and covered by tests.

## Licences
- Project code: Apache-2.0.
- DICES data: CC BY 4.0, with attribution in NOTICE.
