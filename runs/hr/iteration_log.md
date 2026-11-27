# Iteration log

## Iteration 0 - baseline (no changes)
- overall 96%, dev 94%, holdout 100%
- failures by category: {'retrieval_miss': 0, 'prompt_defect': 1, 'hallucination': 0, 'wrong_refusal': 0}

## Iteration 1
- score before -> after (dev / holdout / overall): 0.941 / 1.0 / 0.958  ->  0.941 / 1.0 / 0.958
- dev failures diagnosed: MUL-02=prompt_defect/multi_source_missing
- cases fixed: -; regressed: -

| change | old -> new | category | why | addresses |
|---|---|---|---|---|
| `runtime.multi_source` | False -> True | prompt_defect | multi-document answers cited/used only one source | MUL-02 |
| `prompt_sections.rules[multi_source]` | None -> When a question concerns several documents, answer from EACH relevant document and cite... | prompt_defect | multi-document answers used one source | MUL-02 |

**Stopped because:** iteration 1 fixed no case - further identical fixes would not help; stopping early
