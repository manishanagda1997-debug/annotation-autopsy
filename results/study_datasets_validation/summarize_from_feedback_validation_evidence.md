# summarize_from_feedback validation evidence

No check failed. Counts and summary values only.

| Item | Value |
|---|---|
| Dataset revision | `content-sha256:7e0546bbc059fd9a8f7cd2017be1e578187db762f2f34431c81ec6f24d82756e` |
| Validated at (UTC) | 2026-12-02T11:25:19Z |
| Project revision | `4abe0ef77e4c7115f7fcbce5dcf31428cee41a48` |

## Raw files

| Name | Size (bytes) | SHA-256 |
|---|---|---|
| comparisons/batch3.json | 29725945 | `026a2eb50d5a63bd5cd4ed4c4699751161df85d671473ea9cee01b63f8e2123e` |
| comparisons/batch4.json | 9114911 | `8a6eaba1d7f89bce6a52b79f85a9d74651010f4886782c6d8f9d8b993a1a32a3` |
| comparisons/batch5.json | 55169897 | `18868dd04a7438d8a386019cdbac4ca03c89cb71492664376e18e73e496865d2` |
| comparisons/batch6.json | 28623557 | `28b161c932c7785837d47e9f6d09b7fa9ccd8dd2bbcfe904034886707a4a3521` |
| comparisons/batch7.json | 15405620 | `1209afda39236afcdd64de312073a96e54ce03f936b546f587853ae3c70ab93e` |
| comparisons/batch8.json | 18063998 | `1e74a5c339ea0623b72e6cfda6fea57e078c67531f2388fa0590d1a6825869d6` |
| comparisons/batch9.json | 9640336 | `f576bc609943eb0e7935327990c1ffafeb461e9dc0068788a793846d104fe48a` |
| comparisons/batch10.json | 46033821 | `0c7f3c0e23ff2593a403702f7ab575b39f9686dfc56b9b75f16b0f5c528b28de` |
| comparisons/batch11.json | 25212463 | `abb5bc53fa2f389b87fa3c1cc613b7d2faff324c4e17d135a3cb7d9e643be2a0` |
| comparisons/batch12.json | 18885789 | `d7968f231e50e5137854b57ca6d5c917cfafa0f4fb157081acc7264855224e82` |
| comparisons/batch13.json | 2321186 | `e4f4de3ad8763b801c4b45ff277e1ead75e9c4105f1b0837793c4b51477ec122` |
| comparisons/batch14.json | 8721735 | `23757c7f4560464ab17146d8f4395313d0e972f5e8aec7ead6e823cb7e11112f` |
| comparisons/batch15.json | 15293904 | `f9ca2a2ddb0fb47eae6b17241bb2ebf6f073c827f2c964a829d81478c45fde8d` |
| comparisons/batch16.json | 10376231 | `af934928d42c7c4415565823cd457e0a0367455aa645b8fbb3cd7f361ba196da` |
| comparisons/batch17.json | 5555168 | `c36e859fb8674448d3e0d3971085f8478936d76351ba10e93fab07d229154b12` |
| comparisons/batch18.json | 1360457 | `5008e223e287b4c38e434e270cf77301993adba70e1f87362f35fb928f83863a` |
| comparisons/batch19.json | 6694079 | `cc636b37029412915382943cefc1c79b60e487fbcc4207e46d7428ae5167fa52` |
| comparisons/batch20.json | 29893071 | `4111bea4a09067f74fb86fd876e90162e9203c9dec181f15992be9c770d59f5c` |
| comparisons/batch22.json | 27918782 | `59882397866b853cbad48365146ae37e60857fbe686296b04240e48a547d9781` |

## Labels

- comparison choices as made by individual labelers, not verified ground truth
- note texts are labelers' naive interpretations of summaries, not reasons for the choice

13 checks: 12 pass, 0 reported difference, 1 not verifiable, 0 fail.

Reported differences: []

Not verifiable:

- rows.source_count: No author-published total of all source rows is recorded in the Dataset_Record, so the observed count has no published total to compare against.

| Check | Status | Requirements | Expected | Observed | Author sources |
|---|---|---|---|---|---|
| files.present | pass | 10.1, 10.2 | 19 | 19 | [] |
| files.pins_match | pass | 10.1, 10.2 | 19 | 19 | [] |
| mapping.complete | pass | 5.1, 10.11 | 8 | 8 | [] |
| header.matches_mapping | pass | 5.3, 10.11 | 0 | 0 | [] |
| rows.source_count | not_verifiable | 10.1, 10.2, 10.3 | null | 176655 | [] |
| tables.row_counts | pass | 10.1, 10.11 | 706620 | 706620 | [] |
| missing.counts_by_field | pass | 6.9, 10.11 | null | {} | [] |
| missing.reason_recorded | pass | 6.8, 10.11 | 8 | 8 | [] |
| timing.rules | pass | 7.1, 7.3, 7.4, 10.11 | 0 | 0 | [] |
| research.consistent_per_worker | pass | 5.7, 10.11 | 0 | 0 | [] |
| worker_ids.counts | pass | 10.11, 20.18 | null | {"total_rows": 176655, "usable_rows": 176655, "missing_rows": 0, "unique_usable_workers": 76, "included_rows": 176655, "excluded_rows": 0} | [] |
| quality.model_rows_not_workers | pass | 8.1, 10.11 | 0 | 0 | [] |
| summarize_from_feedback.two_licences_recorded | pass | 2.13, 10.1 | 0 | 0 | [] |
