# Pattern analysis report

## Purpose and scope

This stage tests fourteen automation-like patterns on simulated workers and on five real annotation datasets. A pattern that matches a worker's records is a flag for review, never a finding that the worker did anything wrong. The results produce no combined score, no ranking of workers and no statement that any worker used an AI tool. No result feeds the upcoming stages in this form.

| ID | Pattern | ID | Pattern |
|---|---|---|---|
| T1 | Exact repeated timing | L2 | Random labels |
| T2 | Repeated timing with small variation | L3 | Fixed repeating cycle of labels |
| T3 | Impossibly fast answers | W1 | Same reason copied |
| T4 | Timing that ignores task difficulty | W2 | Template with small word changes |
| T5 | Delayed batch submissions | A1 | Paste in place |
| L1 | Same label across many tasks | A2 | Away, then paste |
| A3 | Machine-even typing | A4 | Submit without interaction |

Every pattern needs at least 15 tasks from a worker. A worker with fewer is counted as "insufficient data" and is never counted as a worker on whom a detector does not fire.

## Frozen protocol and integrity

The rules, the detector code, every module it imports, the simulation plan, the real input files and the development results are fixed by their SHA-256 values in `data/pattern_analysis/freeze_record.json`, before any evaluation record exists. The simulated evaluation group is generated only after the freeze. Its predictions are written and their hash recorded before the step that reads the ground truth runs. Each evaluation step adds one line to `data/pattern_analysis/evaluation_record.jsonl`. Each line holds the SHA-256 of its outputs and of the freeze record plus every earlier line, so a changed earlier line breaks every later check. The record holds nine lines: predict, join, five real datasets, split verification and the fairness check.

## Simulated evaluation

Simulated results show whether the detectors find constructed patterns. They are not real-world detection rates, and simulated workers carry no demographic information.

The evaluation group has 264 simulated workers: 6 per pattern, 4 to 16 per honest control (C1 to C10), 4 per hard case (H1 to H12) and 4 per combination (K1 to K11). Every count below carries its denominator; `simulated_evaluation.json` gives each with its Wilson 95% interval.

- **Own pattern.** Each of the fourteen detectors fires on 6 of 6 workers of its own pattern (Wilson 95%: 0.61 to 1.00).
- **Other patterns.** No detector fires on any worker built for a different pattern.
- **Honest controls.** No detector fires on any worker of C1 to C10. Each control holds 8 workers (C2 holds 16), so the upper Wilson bound for a control is 0.32 (0.19 for C2). Zero firings in 8 workers does not show that false alerts cannot happen.
- **Combinations.** Each combination worker triggers every detector of its combination (4 of 4) and no other.
- **Hard cases.** These are legitimate workers whose records meet a pattern on purpose: for example a fast expert (H1 meets T3), a platform time limit that submits automatically (H8 meets T1), a worker who writes in a separate editor and pastes the answer (H10 meets A2), dictation or assistive input (H11 meets A4), and an approved macro for a required phrase (H12 meets A3 and W1). The detector fires on 4 of 4 workers in every hard case. L2 has no hard case, because no plausible legitimate scenario meets it. The hard cases show that a matching pattern alone cannot separate legitimate work from automation, so every flag needs a person to review it.

## Real datasets

A firing rate is the share of eligible real workers on whom the detector fires. Eligible workers are those with enough data for the detector to decide. Workers with insufficient data are counted separately and are not part of the denominator. With no ground truth in these datasets, a firing rate is neither a detection rate nor a false-alert rate.

Each real dataset's workers are divided into a development group and an evaluation group by a committed worker-split file, before any analysis. For DICES-350 the split is stratified by cohort: 52 retained raters and 9 removed raters in development, 52 and 10 in evaluation. The development group is used to build and check the detectors before the freeze; the table below covers the evaluation group only. In every row, the eligible workers plus the workers with insufficient data make up the whole evaluation group for that detector.

| Dataset (evaluation group) | Detector | Workers in group | Eligible | Fires | Wilson 95% | Insufficient data |
|---|---|---|---|---|---|---|
| DICES-350, retained raters | L1, L3, T1, T3, T5 | 52 | 52 | 0 each | 0.000–0.069 | 0 |
| DICES-350, retained raters | T2 | 52 | 52 | 2 | 0.011–0.130 | 0 |
| DICES-350, removed raters | L1 | 10 | 10 | 5 | 0.237–0.763 | 0 |
| DICES-350, removed raters | L3, T1, T2, T3, T5 | 10 | 10 | 0 each | 0.000–0.278 | 0 |
| JudgmentBench | T1, T2, T3 | 25 | 21 | 0 each | 0.000–0.155 | 4 |
| JudgmentBench | L1, L3 | 25 | 19 | 0 each | 0.000–0.168 | 6 |
| GoEmotions | L1 | 41 | 40 | 0 | 0.000–0.088 | 1 |
| Measuring Hate Speech | L1 | 3,956 | 2,984 | 13 | 0.003–0.007 | 972 |
| CrowdSpeech | W1 | 1,997 | 1,000 | 0 | 0.000–0.004 | 997 |

The 19 raters whom the DICES authors flagged for quality concerns are human participants and are reported as their own cohort. In the evaluation group, L1 (same label across many tasks) fires on 5 of the 10 removed raters and on none of the 52 retained raters; in the development group it fires on 2 of the 9 removed raters. The development figure is reported for context only; it is not an independent evaluation result. The difference is large, but ten raters are far too few for a reliable conclusion, and a firing is a flag for review, not a finding about any rater.

PrivacyAlign has no worker IDs in its release, so no worker-level detector runs on it and no firing rate is produced for it.

### Patterns that do not apply

| Dataset | Patterns not applicable, with the reason |
|---|---|
| All five | A1 to A4: no recorded worker activity in any real dataset. L2: no family reference label. T4: no task difficulty level. W2: no frame structure in the text. |
| DICES-350 | W1: no free-text reason per task. |
| JudgmentBench | T5: no submission timestamps (the annotation order is an order, never a timestamp). W1: no free-text reason per task. |
| GoEmotions, Measuring Hate Speech | T1, T2, T3: no durations. T5: no timestamps. L3: no presentation order. W1: no free-text reason per task. |
| CrowdSpeech | L1, L3: no label. T1, T2, T3: no durations. T5: no timestamps. |
| PrivacyAlign | every pattern: the release has no worker IDs. |

## Fairness check

The fairness check asks one question only: does detector firing fall unevenly across groups of workers? It runs on DICES-350 and Measuring Hate Speech, the two datasets with rater attributes, using gender, race, age and education one at a time. For DICES-350 the main analysis uses the 104 retained raters and a sensitivity analysis uses all 123. For Measuring Hate Speech each race column is analysed on its own, because one worker can select several.

The fairness check counts each worker over all of their tasks in the dataset, not only over the evaluation group. This is why Measuring Hate Speech shows 21 L1 firings in the fairness files and 13 in the evaluation group: the population and the denominators are different, by design.

A group's size is its number of eligible workers. A group with fewer than 20 eligible workers is marked "too small to assess", with no rate and no interval, and is never merged with another group. Every assessed group also reports its insufficient-data count. A missing or invalid attribute value forms its own group, so no worker is left out. Group labels are opaque codes (G01, G02 and so on), and the files hold no attribute value.

- **DICES-350.** 156 rows. Of these, 24 rows (race and education groups in both cohorts) are too small to assess. Firings are sparse: 1 to 6 per group, with firing rates from 0 to 0.10 and wide, overlapping intervals; for example T2 fires on 2 of 47 workers in one gender group (0.012–0.143).
- **Measuring Hate Speech.** 35 rows for L1, of which 3 are too small to assess. Firing rates lie between 0 and 0.0086 (the highest is 1 of 116 workers in one group), with overlapping intervals.

These results are descriptive. They show only whether detector firing falls unevenly across rater groups, and with counts this small no clear uneven firing could be shown. This is not evidence that the detectors treat groups equally. The results say nothing about error rates, and nothing about AI use in any group.

## Privacy

Committed outputs hold counts, rates and intervals only. They hold no worker ID, no text and no demographic value. Generated simulated records stay in the gitignored `data/simulated/generated/` folder. The attribute files are read only by the fairness check, which is kept in a separate research-only module.

## Limitations

- Simulated results describe constructed patterns, with 4 to 16 workers per block.
- The activity patterns A1 to A4 apply to no real dataset, because none records worker activity. On real data they are untested.
- Real firing rates are descriptive. Without ground truth, a firing is neither a correct detection nor a false alert.
- Coverage on real data is narrow: one applicable pattern for GoEmotions, Measuring Hate Speech and CrowdSpeech, and small eligible counts for JudgmentBench and the DICES removed raters.
- The hard cases show that legitimate work can match a pattern exactly. A flag is a reason to look, never a finding.

## Conclusion

On simulated workers, each detector fires on its own constructed pattern and on no honest control in this evaluation group, and it also fires on every legitimate hard case built to match it. Across most assessed real-data groups, observed detector firings are sparse. An exception is L1 in the DICES-350 removed-rater cohort, where it fires on 5 of 10 assessable raters. This small sample does not support a reliable general conclusion. Most patterns also remain untested on real data because the required information is unavailable. The detectors are suitable only as a way to flag work for human review.
