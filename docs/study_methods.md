# Study methods

This document describes the methods behind the study samples, the worker splits, the simulated workers and the reason similarity measure. A method that comes from published work names its source. A method that is this project's own design says so and has no citation.

## Sampling by SHA-256 ordering

Every sample orders its candidates by the SHA-256 hash of the UTF-8 text `seed|label|id`. The label is the stratum name for a task sample and the volume-group name for a worker sample. Candidates are sorted by the hexadecimal digest in ascending order, with ties broken by the ID text, and the first planned number is taken. The same seed and the same input always give the same selection. A stratum with too few eligible items reports the shortfall and never borrows from another stratum.

Source: project design.

## Volume groups

Workers are grouped by how many distinct tasks each one completed. The counts of the n workers are sorted in ascending order and numbered from 1. The low boundary is the count at position ⌈n/3⌉, and the medium boundary is the count at position ⌈2n/3⌉ (a nearest-rank rule). A worker goes to low when its count is at most the low boundary, to medium when it is above the low boundary and at most the medium boundary, and to high otherwise, so a count equal to a boundary goes to the lower group. When all counts are equal, every worker is in low. A plan can set explicit bounds instead. Rows without a usable worker ID are left out of every count and are reported.

Source: project design.

## Split balancing

Each dataset's workers are divided into a development group and an evaluation group, and all rows of a worker follow that worker's group.

For every dataset except DICES-350, the split is made inside each volume group. The workers of a group are ordered by the SHA-256 rule above, with the volume-group name as the label, and development takes the first workers in that order. In an even-sized group, development takes exactly half. In an odd-sized group, one side takes one worker more than the other. Taking the groups in the order low, medium, high, development takes the extra worker in the first odd-sized group, evaluation takes it in the second odd-sized group, development in the third, and so on. Even-sized groups do not change this turn. The two sides of a group differ by at most one worker.

DICES-350 is split by cohort instead of by volume group. The retained cohort (104 raters) and the removed cohort (19 raters) are each ordered by the SHA-256 rule, with the cohort name as the label, and development takes the first half, rounded down: 52 and 52, and 9 and 10.

The development group is used to build the detectors. The evaluation group is used only after the rules are frozen.

Source: project design.

## Timing registry

A timing value means only what its source says it means, so every timing column is registered with its meaning, its unit and the passage of the dataset's own documentation that defines it. Two meanings exist and are never treated as the same measure. DICES-350 `answer_time_ms` is the total time per rater and conversation record. JudgmentBench `time_spent_seconds` is the time spent on an evaluation, which can include time away from the keyboard. No function accepts two meanings at once. A content timestamp, such as the GoEmotions comment time, is never used as a timing value.

Source: the documentation of each dataset, as recorded in its Dataset_Record (for JudgmentBench: the README, Table Schema). The registry design itself is project design.

## Missing-code handling

A cell counts as missing only when it matches a code that the dataset's documentation names, exactly, including case and spaces. Every other text, including `NA`, empty cells and spaces, is kept as it is. A worker ID counts as unusable only when it is missing, empty or only spaces. Stored values that look like missing codes but are not documented are counted in a warning and never changed.

Source: the missing codes named in each dataset's field mapping, taken from that dataset's documentation. The handling rule is project design.

## Simulated worker patterns

The simulated workers follow fourteen automation-like patterns, ten honest controls, twelve hard cases and eleven combinations, all described in the simulation plan. Some of the ideas behind them come from published work:

- Very fast answers as a possible sign of low effort in computer-based tests: Wise & Kong (2005). The normative threshold method for computer-adaptive tests, whose 10% form (NT10) sets each item's rapid-guessing threshold at 10% of the item's mean response time, with a maximum of 10 seconds: Wise & Ma (2012). These works give background for pattern T3. T3 takes only the 10% idea, and its threshold is not a validated threshold for annotation reviews.
- Human answer times that follow a lognormal model, with each task having its own typical time: van der Linden (2006). Used for the timing of honest workers.
- Human activity that comes in bursts separated by long inactive periods: Barabási (2005). Used for the pause and break model; pattern T5 is contrasted with it.
- A "spammer" annotator as one whose labels do not depend on the true answer: Raykar & Yu (2012). Per-annotator error rates estimated without a known answer: Dawid & Skene (1979). Used for the idea behind patterns L1 and L2 and for the honest label noise.
- Worker types such as random and uniform spammers in crowdsourced judgements: Vuurens, de Vries & Eickhoff (2011). Spammers found by comparing judgements between workers: Vuurens & de Vries (2012). Fast deceivers who copy the same answer, and shorter task times among less trustworthy workers: Gadiraju et al. (2015). Behavioural traces as predictors of work quality: Rzeszotarski & Kittur (2011). Used as background for the timing and copied-text patterns.

T3 compares each answer with a reference time for its task. For simulated workers, the reference is the plan's typical time for the task's difficulty level. For real data, it is the median duration of that task across the development group, rounded to a whole millisecond, and a task with fewer than three durations has no reference and is not counted. An answer counts as fast when ten times its duration is less than the reference. T3 fires when at least 90% of a worker's counted answers are fast. T3 differs from NT10 in three ways: its reference is the project's own (a level value for simulated workers, a task median for real data) rather than an item's mean response time; it has no 10-second cap and no other cap; and the 90% share rule, which turns answer-level results into a worker-level result, is the project's own.

Most numerical parameters in the simulation plan are the project's own choices, including the timing values and ranges, pause and break sizes, batch gaps, activity values and group sizes. The 10% value used for T3 is informed by the published NT10 method for computer-adaptive tests, but its use here is an adaptation rather than a validated threshold for annotation reviews.

The cited research provides background for some of the ideas behind the patterns. It does not validate the project's specific detector definitions, numerical parameters or application to annotation reviews. No cited source establishes that these patterns identify automation, prove a worker's behaviour or establish wrongdoing. Most of the cited work concerns computer-based testing, crowd surveys or relevance judging rather than annotation reviews.

Source: the works listed in this section, for the ideas named. Project design for everything else.

## Reason similarity

The reason similarity measure is a descriptive comparison of the word sets of simulated reason texts. A word is a maximal run of the characters `a` to `z` and `0` to `9` in the lower-cased reason. The resemblance of two reasons is the size of the intersection of their word sets divided by the size of their union, a value between 0 and 1. For each simulated worker, every unordered pair of its reasons (one reason per task) is scored and the scores are averaged. For each pattern, the worker values are averaged, so each worker counts equally. Reasons with no word, and workers with fewer than two usable reasons, are counted apart.

The measure is computed once on the simulated evaluation group. The Evaluation_Record holds the SHA-256 of its result and of the code that computes it, and the result holds the SHA-256 of its two input files. It has no threshold, gives no verdict about any worker, and no detector reads it. A high value shows only that the word sets of the reasons overlap. It does not show that a worker copied text, and it is not a measure of honesty, independence or automation.

Source: Broder (1997), for the resemblance of two sets as the size of their intersection divided by the size of their union. Broder defines it on sets of shingles, contiguous runs of w words; the project's word sets are close to shingles with w = 1, but use the project's own word rule. The word rule, the averaging over pairs and workers, and the application to simulated reasons are project design. The reference supports the resemblance measure only and does not validate any interpretation of the results.

## Source checks

Every credited source was checked before it was credited. The table shows, for each one, what was read and the passage the credit rests on. A credit rests on the source's own text, at least its abstract; a source whose own text could not be reached is not credited.

| Source | What was read | Passage the credit rests on |
|---|---|---|
| Wise & Kong (2005) | Abstract, authors' copy | A measure of examinee test-taking effort on computer-based test items, based on item response time (response time effort). |
| Wise & Ma (2012) | Paper text, authors' copy (method section) | Each item's threshold at 10% of the item's mean response time (NT10), up to a maximum threshold of 10 seconds. |
| van der Linden (2006) | Abstract | A lognormal model for response times, with a speed parameter for each person and a time-intensity parameter for each item. |
| Barabási (2005) | Abstract, author's preprint | Human activity timing that is not Poisson: bursts of rapidly occurring events separated by long periods of inactivity, explained by priority-based queuing. |
| Raykar & Yu (2012) | Full text, sections 2–3 | A spammer's labels do not depend on the true class; for categorical labels, all rows of the confusion matrix are equal. |
| Dawid & Skene (1979) | Full text, sections 1–3 | Per-observer error rates, estimated with the EM algorithm when true answers are unknown. |
| Vuurens, de Vries & Eickhoff (2011) | Full text, section 2.2, Table 1 | Proper workers, random spammers, semi-random spammers, uniform spammers and sloppy workers. |
| Vuurens & de Vries (2012) | Abstract | Spammers detected by comparing judgements between workers. |
| Gadiraju et al. (2015) | Full text | Worker types, including fast deceivers who copy the same answer; task completion time falls as maliciousness rises. |
| Rzeszotarski & Kittur (2011) | Abstract, authors' copy | Behavioural traces of crowd workers used to predict quality, errors and the likelihood of cheating. |
| Broder (1997) | Full text, section 2 | Resemblance r_w(A, B) = \|S(A, w) ∩ S(B, w)\| / \|S(A, w) ∪ S(B, w)\|, where S(D, w) is the set of shingles of size w of document D. |

Two works named in the simulation plan are not credited, because their own text could not be reached: Kittur, Chi & Suh (2008), for which only the authors' blog post and slides were found, and Schnipke & Scrams (1997), for which only other authors' descriptions were found.
