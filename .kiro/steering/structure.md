# Project structure

```
annotation-autopsy/
├── .kiro/
│   ├── steering/        product, tech and structure rules
│   ├── specs/           one folder per feature: requirements, design, tasks
│   │   ├── annotator-watch-report/  Stage 6 spec: annotator watch report
│   │   ├── app-results/  Stage 11 spec: results pages, theme and feedback in the investigation app
│   │   ├── investigation-engine/  Stage 9 spec: investigation engine
│   │   └── rubric-evaluation/  Stage 8B spec: rubric evaluation
│   └── hooks/           test-on-save hooks
├── scripts/             pipeline scripts: download_dices.py, build_operational.py,
│                        build_cohorts.py, validate_dices.py, and make_lock.py, plus the
│                        study-dataset download, pin-capture, load, validate, sample, split
│                        and simulate scripts, and the Stage 4 scripts
│                        run_model_answers.py, compare_model_answers.py and model_transport.py,
│                        and the Stage 8B scripts rubric_make_sheet.py, rubric_run_models.py and rubric_compare.py,
│                        and the Stage 9 scripts run_engine.py and score_engine.py
│                        and scripts/watch_report.py, the Stage 6 offline report generator
├── src/annotation_autopsy/
│   ├── ingest/          CSV, Label Studio JSON and QC sidecar import; missing-field report;
│   │                    DICES loading and evidence report publishing; study-dataset loading,
│   │                    pins, checks and evidence summary publishing
│   │   ├── checks/      data-validation checks and the check catalogue
│   │   └── study/       study-dataset code: licence gate, pins, downloader, field mapping,
│   │                    loader, samplers, splitter, generation guard and records, with its own
│   │                    checks/ sub-package holding one check catalogue per dataset
│   ├── guideline/       guideline parsing into numbered clauses; clause search
│   ├── evidence/        reviewer-reason check and citation guard
│   ├── reference/       peer and expert statistics (DICES mapping), reason-code parser,
│   │                    aggregation, cohorts, DICES worker split builder
│   ├── research/        research-only code; the only reader of the demographics file and of
│   │                    the study-dataset research-only files; holds the Stage 5 fairness check
│   ├── simulation/      simulated-worker generator (timing, labelling, writing and video-test
│   │                    patterns); reads no real data
│   ├── activity/        work-activity event format and capture status, shared by the
│   │                    simulator, the dossier card and the browser demonstration
│   ├── patterns/        Stage 5: pattern rules, detectors, real-data adapters, evaluation and
│   │                    freeze; reads no ground truth
│   ├── model_answers/   Stage 4: case selection, allowlists, prompt building, provider adapters,
│   │                    budget ledger, run records and comparison with human evidence; makes no
│   │                    network call itself
│   ├── rubric_eval/     Stage 8B: rubric items, answer sheet, commitment, model runs and
│   │                    comparison; reads no benchmark, engine or held-out file
│   ├── engine/          Stage 9: investigation engine (guideline clauses, rule candidates, checks,
│   │                    judgement, dossier assembly); imports no gold key or evaluation code
│   ├── evaluation/      Stage 9 scorer; the only engine-side code that reads a gold key, after the runs
│   ├── watch/           Stage 6: watch report formats, input checks, pattern flags,
│   │                    coverage, outcomes, feedback and rule records (no web, no network)
│   ├── timing/          timing anomaly analysis
│   ├── report/          dossier format, format validator and dossier assembly
│   └── app/             investigation app: dossier provider, decision file, message catalogue, view model, web layer
├── data/
│   ├── raw/             downloaded DICES and study-dataset files (raw/<dataset_id>/) and
│   │                    provenance records (gitignored); a dataset whose Revision is a
│   │                    content-pinned snapshot keeps each snapshot in
│   │                    raw/<dataset_id>/snapshots/<revision>/
│   ├── processed/       working outputs: operational CSV, research-only demographics files,
│   │                    processed/<dataset_id>/ tables and full validation reports, and, in
│   │                    processed/<dataset_id>/<plan_version>/, the split, worker sample and
│   │                    worker count files of a dataset whose worker IDs may not be committed;
│   │                    model_runs/<run_id>/ Stage 4 prompts, responses and run records, and
│   │                    model_capability_runs/<run_id>/ the same for Capability_Check runs, kept
│   │                    apart from the dataset runs; fairness_check/ the fairness group keys
│   │                    (all gitignored)
│   │   └── decisions/   human decision files written by the app (gitignored)
│   ├── cohorts/         committed cohort file dices350_cohorts.json, the DICES worker split
│   │                    dices350_worker_split.json and its Split_Generation_Record
│   │                    dices350_split_generation_record.json, all directly in this folder;
│   │                    a study dataset on the Committed_ID_Route has its split in
│   │                    <dataset_id>/<plan_version>/
│   ├── study_datasets/  committed, one folder per dataset (<dataset_id>/): dataset record, scope
│   │                    decision, pin file, field mapping, and plans/<plan_version>/ holding the
│   │                    sampling plan or split plan of that version with its generation records
│   │                    (hash_record.json, split_generation_record.json, sample_generation_record.json)
│   ├── samples/         committed, one folder per dataset and plan version
│   │                    (<dataset_id>/<plan_version>/): task sample, counts file and the final
│   │                    comparison sample; worker sample and worker counts only on the
│   │                    Committed_ID_Route
│   ├── model_answers/   committed Stage 4 files: scope note, plan, prompts, schemas, allowlists,
│   │                    manifests (IDs only), prices, provider terms, dataset-use decisions,
│   │                    approvals and the budget ledger; capability/ holds the committed
│   │                    Capability_Check items (items.json) and capability/summaries/ the
│   │                    run summaries of that check (no model text)
│   ├── simulated/
│   │   ├── plans/       committed simulation plans and the video test plan
│   │   └── generated/   generated simulated records and ground-truth tables (gitignored)
│   ├── pattern_analysis/ committed Stage 5 files: rules_v1.json, the freeze record, the
│   │                    evaluation record, the T3 reference files and the evaluation
│   │                    predictions (simulated worker IDs only)
│   ├── rubric_eval/     committed Stage 8B files: the frozen rubric guideline copy, plan, items,
│   │                    blank answer sheet, commitment record, model protocol and run summaries
│   ├── engine/          committed Stage 9 files: guideline manifest, Guideline_Relations, configurations
│   │                    and engine price records
│   ├── demo_guideline/  the frozen demonstration guideline (fictional) and the DICES field mapping
│   └── demo_samples/    committed constructed demonstration bundle (fictional): sample dossiers, decision files and import inputs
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
│   ├── dices_validation/  committed evidence report: dices350_validation_evidence.json and .md
│   ├── engine/         committed Stage 9 metrics per split, counts and figures only; per-case tables stay
│   │                    in the record or held-out folder
│   ├── model_answers/  committed Stage 4 metric tables and report, counts and summary values only
│   ├── pattern_analysis/  committed Stage 5 results: counts, firing rates and intervals,
│                          applicability record and report, no worker IDs
│   ├── rubric_eval/    committed Stage 8B comparison tables and report, labels and counts only
│   ├── watch_report/   committed Stage 6 report, readable summary, manifest and
│   │                    constructed observations; aggregate and pseudonymous only
│   └── study_datasets_validation/  committed evidence summary per study dataset (.json and .md),
│                          counts and summary values only
├── docs/                notes on how Unsure answers and ties are handled
├── tests/
│   ├── app/             investigation app tests
│   ├── dossier/         dossier format and decision file tests
│   ├── fixtures/        synthetic DICES-shaped fixture and synthetic study-dataset fixtures
│   │   ├── watch_*.py   Stage 6 synthetic fixtures
│   │   └── dossiers/    valid and invalid constructed dossiers and decision files
│   ├── model_answers/   Stage 4 tests (fake providers only)
│   ├── rubric_eval/     Stage 8B tests (synthetic items, fake providers only)
│   ├── engine/          Stage 9 tests (synthetic fixtures, fake provider only)
│   ├── watch/           Stage 6 tests (synthetic and constructed fixtures only)
│   ├── activity/        event format and capture-status tests
│   ├── patterns/        Stage 5 rules, detector, evaluation and freeze tests
│   └── support/         test helpers
├── requirements.txt     pinned dependency versions
├── requirements-lock.txt  exact versions of the tested environment, including transitive packages
├── pytest.ini           test paths, import paths and markers
├── NOTICE               credits for papers and datasets
├── LICENSE              Apache-2.0
└── README.md            project overview
```

Download and pipeline scripts live in the single top-level `scripts/` folder. The former `data/scripts/` folder is removed from the structure.

`data/raw/`, `data/processed/` and `data/simulated/generated/` are listed in `.gitignore`. `data/study_datasets/`, `data/samples/`, `data/simulated/plans/`, `data/model_answers/`, `data/pattern_analysis/` and `data/rubric_eval/` are committed. `results/dices_validation/`, `results/study_datasets_validation/`, `results/model_answers/`, `results/pattern_analysis/`, `results/rubric_eval/`, `results/engine/`, `results/watch_report/` and `experiments/fairness_check/` are committed and must not be listed in `.gitignore`. Generated sample, count and split files of a study dataset live in version folders named after their governing plan version: `data/samples/<dataset_id>/<plan_version>/`, `data/cohorts/<dataset_id>/<plan_version>/` and `data/processed/<dataset_id>/<plan_version>/`. Tables, validation reports and research-only files stay directly in `data/processed/<dataset_id>/`. The DICES split and its record stay directly in `data/cohorts/`.

The held-out test set is not part of this structure. It stays outside the repository and outside
the development workspace.
