# Project structure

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

The held-out test set is not part of this structure. It stays outside the repository and outside
the development workspace.
