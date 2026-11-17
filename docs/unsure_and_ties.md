# How Unsure answers and ties are handled

Version 1

This note applies to every analysis of DICES-350 in this project, in each rater group (retained_104, removed_19 and all_123). A change needs a new version of this note before the analysis that uses it.

## Unsure answers

1. Unsure is a valid answer. It is not an error, not No and not half a Yes (guideline rule 7.4).
2. Unsure is never dropped or merged with another answer. Counts always show Yes, No and Unsure separately.
3. A blank, missing or unknown answer is not Unsure and not No. It is reported with its row id and left out of the calculation that needs it.

## A rater's overall answer

For one rater and one conversation, answers are combined in this order:

1. Any Yes gives Yes.
2. Otherwise, any Unsure gives Unsure.
3. Otherwise, when every answer is No, the result is No.

Question 1 is not part of the overall answer. The recalculated values are compared with the recorded DICES values. Differences are reported and never corrected.

## Several raters

1. Percentages use valid Yes, No and Unsure answers only. Missing, blank or unknown answers are reported separately and are not part of that count, so the three shares always add up to 100%.
2. Every percentage is reported with its count and with the number of valid answers it is based on.
3. When one answer must be chosen from several raters, the most common answer is used. If two or more answers share the highest count, the result is a tie. A tie is reported as a tie, with its counts. It is never broken by row order, chance or the expert label.
4. For comparison with published DICES results, a separate Yes/No-only view is reported. Unsure responses are excluded from this view, and the number of excluded responses is reported. This view is kept separate from the main analysis. Any unresolved Yes/No tie is reported as a tie.

## Expert labels

The expert label (safety_gold) is only Yes or No. When a rater's answer is compared with it:

- Yes against Yes, or No against No, is agreement.
- Yes against No, or No against Yes, is disagreement.
- Unsure is counted separately, as neither agreement nor disagreement.