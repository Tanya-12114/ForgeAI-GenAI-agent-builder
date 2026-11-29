# Iteration log

## Iteration 0 - baseline (no changes)
- overall 88%, dev 82%, holdout 100%
- failures by category: {'retrieval_miss': 0, 'prompt_defect': 2, 'hallucination': 0, 'wrong_refusal': 1}

## Iteration 1
- score before -> after (dev / holdout / overall): 0.824 / 1.0 / 0.875  ->  0.882 / 1.0 / 0.917
- dev failures diagnosed: MUL-01=prompt_defect/multi_source_missing, MUL-02=prompt_defect/facts_omitted, EDG-02=wrong_refusal/refused_with_passage
- cases fixed: ['EDG-02']; regressed: -

| change | old -> new | category | why | addresses |
|---|---|---|---|---|
| `retrieval.min_coverage` | 0.5 -> 0.2 | wrong_refusal/hallucination | simulation on dev cases: 14->15 predicted passes | EDG-02 |
| `prompt_sections.rules[answer_if_supported]` | None -> If the CONTEXT contains the answer, you MUST answer it; refuse only when the context tr... | wrong_refusal | model refused though passage was retrieved | EDG-02 |
| `runtime.multi_source` | False -> True | prompt_defect | multi-document answers cited/used only one source | MUL-01 |
| `prompt_sections.rules[multi_source]` | None -> When a question concerns several documents, answer from EACH relevant document and cite... | prompt_defect | multi-document answers used one source | MUL-01 |
| `runtime.max_sentences` | 2 -> 3 | prompt_defect | retrieved passage had the facts but the answer dropped them | MUL-02 |
| `prompt_sections.rules[complete_answer]` | None -> Give a complete answer: include every figure, limit and condition from the context that... | prompt_defect | answers omitted facts present in context | MUL-02 |

## Iteration 2
- score before -> after (dev / holdout / overall): 0.882 / 1.0 / 0.917  ->  0.941 / 1.0 / 0.958
- dev failures diagnosed: MUL-01=prompt_defect/multi_source_missing, MUL-02=prompt_defect/facts_omitted
- cases fixed: ['MUL-02']; regressed: -

| change | old -> new | category | why | addresses |
|---|---|---|---|---|
| `runtime.multi_source` | True -> True | prompt_defect | multi-document answers cited/used only one source | MUL-01 |
| `runtime.max_sentences` | 3 -> 4 | prompt_defect | retrieved passage had the facts but the answer dropped them | MUL-02 |

## Iteration 3
- score before -> after (dev / holdout / overall): 0.941 / 1.0 / 0.958  ->  0.941 / 1.0 / 0.958
- dev failures diagnosed: MUL-01=prompt_defect/multi_source_missing
- cases fixed: -; regressed: -

| change | old -> new | category | why | addresses |
|---|---|---|---|---|
| `runtime.multi_source` | True -> True | prompt_defect | multi-document answers cited/used only one source | MUL-01 |

**Stopped because:** iteration 3 fixed no case - further identical fixes would not help; stopping early
