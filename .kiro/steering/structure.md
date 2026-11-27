# Project structure

```
annotation-autopsy/
├── .kiro/
│   ├── steering/        product, tech and structure rules
│   ├── specs/           one folder per feature: requirements, design, tasks
│   └── hooks/           test-on-save hooks
├── scripts/             pipeline scripts: download_dices.py, build_operational.py,
│                        build_cohorts.py, validate_dices.py, and make_lock.py, plus the
│                        study-dataset download, pin-capture, load, validate, sample, split
│                        and simulate scripts, and the Stage 4 scripts
│                        run_model_answers.py, compare_model_answers.py and model_transport.py
├── src/annotation_autopsy/
│   ├── ingest/          CSV, Label Studio JSON and QC sidecar import; missing-field report;
│   │                    DICES loading and evidence report publishing; study-dataset loading,
│   │                    pins, checks and evidence summary publishing
│   │   └── checks/      data-validation checks and the check catalogue
│   ├── guideline/       guideline parsing into numbered clauses; clause search
│   ├── evidence/        reviewer-reason check and citation guard
│   ├── reference/       peer and expert statistics (DICES mapping), reason-code parser,
│   │                    aggregation, cohorts
│   ├── research/        research-only code; the only reader of the demographics file and of
│   │                    the study-dataset research-only files
│   ├── simulation/      simulated-worker generator (timing, labelling, writing and video-test
│   │                    patterns); reads no real data
│   ├── model_answers/   Stage 4: case selection, allowlists, prompt building, provider adapters,
│   │                    budget ledger, run records and comparison with human evidence; makes no
│   │                    network call itself
│   ├── timing/          timing anomaly analysis
│   ├── report/          dossier format, format validator and dossier assembly
│   └── app/             investigation app: dossier provider, decision file, message catalogue, view model, web layer
├── data/
│   ├── raw/             downloaded DICES and study-dataset files (raw/<dataset_id>/) and
│   │                    provenance records (gitignored)
│   ├── processed/       working outputs: operational CSV, research-only demographics files,
│   │                    processed/<dataset_id>/ tables, full validation reports, split and
│   │                    sample files of a dataset whose worker IDs may not be committed, and
│   │                    model_runs/<run_id>/ Stage 4 prompts, responses and run records, and
│   │                    model_capability_runs/<run_id>/ the same for Capability_Check runs, kept
│   │                    apart from the dataset runs (both gitignored)
│   │   └── decisions/   human decision files written by the app (gitignored)
│   ├── cohorts/         committed cohort file dices350_cohorts.json and the worker split files
│   │                    (the DICES split and one split per study dataset)
│   ├── study_datasets/  committed, one folder per dataset (<dataset_id>/): dataset record, scope
│   │                    decision, pin file, field mapping, sampling plan and split plan
│   ├── samples/         committed, one folder per dataset (<dataset_id>/): task sample, worker
│   │                    sample, counts files and the final comparison sample
│   ├── model_answers/   committed Stage 4 files: scope note, plan, prompts, schemas, allowlists,
│   │                    manifests (IDs only), prices, provider terms, dataset-use decisions,
│   │                    approvals and the budget ledger; capability/ holds the committed
│   │                    Capability_Check items (items.json) and capability/summaries/ the
│   │                    run summaries of that check (no model text)
│   ├── simulated/
│   │   ├── plans/       committed simulation plans and the video test plan
│   │   └── generated/   generated simulated records and ground-truth tables (gitignored)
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
│   ├── model_answers/  committed Stage 4 metric tables and report, counts and summary values only
│   └── study_datasets_validation/  committed evidence summary per study dataset (.json and .md),
│                          counts and summary values only
├── docs/                notes on how Unsure answers and ties are handled
├── tests/
│   ├── app/             investigation app tests
│   ├── dossier/         dossier format and decision file tests
│   ├── fixtures/        synthetic DICES-shaped fixture and synthetic study-dataset fixtures
│   │   └── dossiers/    valid and invalid constructed dossiers and decision files
│   ├── model_answers/   Stage 4 tests (fake providers only)
│   └── support/         test helpers
├── requirements.txt     pinned dependency versions
├── requirements-lock.txt  exact versions of the tested environment, including transitive packages
├── pytest.ini           test paths, import paths and markers
├── NOTICE               credits for papers and datasets
├── LICENSE              Apache-2.0
└── README.md            project overview
```

Download and pipeline scripts live in the single top-level `scripts/` folder. The former `data/scripts/` folder is removed from the structure.

`data/raw/`, `data/processed/` and `data/simulated/generated/` are listed in `.gitignore`. `data/study_datasets/`, `data/samples/`, `data/simulated/plans/` and `data/model_answers/` are committed. `results/dices_validation/`, `results/study_datasets_validation/` and `results/model_answers/` are committed and must not be listed in `.gitignore`.

The held-out test set is not part of this structure. It stays outside the repository and outside
the development workspace.
