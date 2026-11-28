# Iteration log

## Iteration 0 - baseline (no changes)
- overall 81%, dev 82%, holdout 80%
- failures by category: {'retrieval_miss': 0, 'prompt_defect': 0, 'hallucination': 0, 'wrong_refusal': 3}

## Iteration 1
- score before -> after (dev / holdout / overall): 0.818 / 0.8 / 0.812  ->  1.0 / 1.0 / 1.0
- dev failures diagnosed: EDG-01=wrong_refusal/refused_with_passage, EDG-02=wrong_refusal/refused_with_passage
- cases fixed: ['EDG-01', 'EDG-02', 'EDG-03']; regressed: -

| change | old -> new | category | why | addresses |
|---|---|---|---|---|
| `retrieval.min_coverage` | 0.5 -> 0.2 | wrong_refusal/hallucination | simulation on dev cases: 8->10 predicted passes | EDG-01, EDG-02 |
| `prompt_sections.rules[answer_if_supported]` | None -> If the CONTEXT contains the answer, you MUST answer it; refuse only when the context tr... | wrong_refusal | model refused though passage was retrieved | EDG-01, EDG-02 |

**Stopped because:** all dev cases pass - nothing left to fix
