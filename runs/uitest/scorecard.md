# Scorecard

| iter | overall (95% CI) | dev | holdout | refusal correct | answer pass | mean fact recall | grounded | failures (retr/prompt/halluc/refusal) | reverted |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 81% (57%-93%) | 9/11 | 4/5 | 100% | 62% | 0.625 | 100% | 0/0/0/3 |  |
| 1 | 100% (81%-100%) | 11/11 | 5/5 | 100% | 100% | 1.0 | 100% | 0/0/0/0 | False |

## Final pass rate by case type

| type | pass | n |
|---|---|---|
| answerable | 4 | 4 |
| edge | 6 | 6 |
| out_of_scope | 6 | 6 |
