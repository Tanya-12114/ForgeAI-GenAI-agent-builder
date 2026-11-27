# Scorecard

| iter | overall (95% CI) | dev | holdout | refusal correct | answer pass | mean fact recall | grounded | failures (retr/prompt/halluc/refusal) | reverted |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 92% (74%-98%) | 15/17 | 7/7 | 100% | 88% | 0.875 | 100% | 0/2/0/0 |  |
| 1 | 92% (74%-98%) | 15/17 | 7/7 | 100% | 88% | 0.906 | 100% | 0/2/0/0 | False |

## Final pass rate by case type

| type | pass | n |
|---|---|---|
| answerable | 9 | 9 |
| edge | 6 | 6 |
| multi_doc | 0 | 2 |
| out_of_scope | 6 | 6 |
| tool | 1 | 1 |
