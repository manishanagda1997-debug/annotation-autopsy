# Project structure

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

Download and pipeline scripts live in the single top-level `scripts/` folder. The former `data/scripts/` folder is removed from the structure.

`data/raw/` and `data/processed/` are listed in `.gitignore`. `results/dices_validation/` is committed and must not be listed in `.gitignore`.

The held-out test set is not part of this structure. It stays outside the repository and outside
the development workspace.