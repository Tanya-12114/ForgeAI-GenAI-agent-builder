# Scorecard

| iter | overall (95% CI) | dev | holdout | refusal correct | answer pass | mean fact recall | grounded | failures (retr/prompt/halluc/refusal) | reverted |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 88% (69%-96%) | 14/17 | 7/7 | 100% | 81% | 0.812 | 100% | 0/2/0/1 |  |
| 1 | 92% (74%-98%) | 15/17 | 7/7 | 100% | 88% | 0.906 | 100% | 0/2/0/0 | False |
| 2 | 96% (80%-99%) | 16/17 | 7/7 | 100% | 94% | 0.969 | 100% | 0/1/0/0 | False |
| 3 | 96% (80%-99%) | 16/17 | 7/7 | 100% | 94% | 0.969 | 100% | 0/1/0/0 | False |

## Final pass rate by case type

| type | pass | n |
|---|---|---|
| answerable | 9 | 9 |
| edge | 6 | 6 |
| multi_doc | 1 | 2 |
| out_of_scope | 6 | 6 |
| tool | 1 | 1 |
