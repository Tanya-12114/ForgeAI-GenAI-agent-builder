# Iteration log

## Iteration 0 - baseline (no changes)
- overall 92%, dev 88%, holdout 100%
- failures by category: {'retrieval_miss': 0, 'prompt_defect': 2, 'hallucination': 0, 'wrong_refusal': 0}

## Iteration 1
- score before -> after (dev / holdout / overall): 0.882 / 1.0 / 0.917  ->  0.882 / 1.0 / 0.917
- dev failures diagnosed: MUL-01=prompt_defect/multi_source_missing, MUL-02=prompt_defect/facts_omitted
- cases fixed: -; regressed: -

| change | old -> new | category | why | addresses |
|---|---|---|---|---|
| `runtime.multi_source` | False -> True | prompt_defect | multi-document answers cited/used only one source | MUL-01 |
| `prompt_sections.rules[multi_source]` | None -> When a question concerns several documents, answer from EACH relevant document and cite... | prompt_defect | multi-document answers used one source | MUL-01 |
| `runtime.max_sentences` | 2 -> 3 | prompt_defect | retrieved passage had the facts but the answer dropped them | MUL-02 |
| `prompt_sections.rules[complete_answer]` | None -> Give a complete answer: include every figure, limit and condition from the context that... | prompt_defect | answers omitted facts present in context | MUL-02 |

**Stopped because:** iteration 1 fixed no case - further identical fixes would not help; stopping early
