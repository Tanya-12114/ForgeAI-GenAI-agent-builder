# ForgeAI - the agent that builds agents

Input: a one-paragraph brief + a folder of documents (`.md .txt .csv .pdf`).
Output: a tested, runnable agent definition + evidence (requirements, eval set, iteration log, scorecard, honest report).

```
brief + docs
   |
   v
[1 Intake]  <=5 questions -> requirements.json/.md
[2 Groundability guard]  topics the docs can't support -> flagged, NOT must-answer, tested as refusals
   |
[3 Generator]  agent.json: prompt sections, retrieval params, tools (least-privilege gate), output contract
[4 Eval generator]  >=20 cases from the docs, verified deterministically, dev/holdout split
[5 Judge]  deterministic checks (+ optional guarded LLM judge) + calibration canaries
[6 Critic-optimizer]  run -> classify -> targeted fix -> re-run   (max 3 iterations, every change logged, auto-revert on regression)
[7 Report]  scorecard.md/json, iteration_log.md, report.md (what still fails and why)
   |
   v
[8 Runner]  python forge.py chat runs/<name>/agent/agent.json
```

## Quick start
```bash
python3 forge.py demos --llm offline                 # regenerates runs/hr and runs/procurement (no model needed)
python3 forge.py build --brief "..." --docs ./my_docs --out runs/mine          # interactive interview
python3 forge.py build --brief-file b.txt --docs ./d --out runs/x --answers answers.json   # unattended
python3 forge.py chat runs/hr/agent/agent.json       # chat runner (or --ask "question" --debug)
python3 -m unittest tests.test_core
```
Real models: install Ollama, `ollama pull qwen2.5:3b`, then `--llm ollama:qwen2.5:3b` (default `--llm auto` uses Ollama if reachable,
else falls back to offline). Use a *different* model for `--judge-llm` to limit self-preference. Env: `FORGE_MODEL`, `OLLAMA_HOST`.
Budget flags: `--max-iters 3 --max-llm-calls 600 --max-seconds 3600`.

## Web UI (no extra install)
```bash
python forge.py ui          # opens http://127.0.0.1:8765  (Linux/Mac: python3)
```
Tabs: **Chat** (pick any agent under `runs/`), **Build agent** (brief + docs folder path + model + optional interview answers; live log),
**Reports** (report / requirements / scorecard / iteration log). Local only (127.0.0.1).

## IMPORTANT - how the committed demo artifacts were produced
They were produced in **offline deterministic mode**, because no local LLM was available in the build sandbox. In that mode every stage uses a
heuristic path (template question generation, extractive answering, deterministic judge). The architecture, prompts (`prompts/*.txt`),
Ollama backend, LLM judge and LLM generation paths are all in the code, but **they were not exercised against a real model here**.
Expect to re-run `./run_demos.sh --llm ollama:<model>` and to tune prompts for your model. Offline scores are optimistic: generated
questions sit lexically close to source sentences. Both reports say this.

## Mapping to the 9 requirements
| # | Requirement | Where |
|---|---|---|
| 1 | Intake, <=5 questions, structured requirements | `forgeai/intake.py` (`MAX_QUESTIONS`), `runs/*/requirements.{json,md}` |
| 2 | Groundability guard | `intake.assess_groundability` - deterministic IDF-weighted coverage; the LLM can propose topics but never decides support |
| 3 | Agent generator + least-privilege tools | `generator.py`, `tools.py`; LLM proposals pass a deterministic gate; rejected tools are logged with reasons |
| 4 | Generated eval set (>=20) | `evalgen.py`, `prompts/evalgen_*.txt`; facts verified verbatim in source; refusal cases verified unsupported; answerable / multi-doc / out-of-scope / edge (typo, false premise, ambiguous, injection) / tool |
| 5 | Judge | `judge.py`: key-fact match, number+claim support vs retrieved context, refusal flag, citations, JSON contract; LLM judge only changes a verdict if two order-swapped passes agree and length guard passes; 6 calibration canaries run first |
| 6 | Critic-optimizer | `optimizer.py`: deterministic failure classes (retrieval_miss / prompt_defect / hallucination / wrong_refusal); retrieval+gate parameters tuned by simulation on **dev** failures only; prompt rules added individually; regression => revert |
| 7 | Honest reporting | `report.py`: Wilson CIs, holdout reported separately, remaining failures with cause, limitations |
| 8 | Runnable product | `forgeai/runner.py` / `forge.py chat` loads any `agent.json` |
| 9 | Two demos | `runs/hr`, `runs/procurement` (inputs in `demos/`, synthesis prompts in `demos/*/synthesis/`) |

## Design choices that "distrust the pipeline"
- Groundability, tool gating, failure classification and fact checks are deterministic; LLMs only propose.
- Eval cases that fail verification are dropped and logged (`evals/generation_log.json`).
- Dev/holdout split: fixes are tuned on dev; holdout is never used for diagnosis.
- Judge calibration canaries (perfect / verbose-no-facts / wrong-numbers / wrong-refusal / answered-OOS / correct-refusal).
- Prompt-rule fixes are mirrored into runtime knobs (`runtime.*`), so offline mode can honour them; with an LLM the rule text is what changes behaviour.
- Loop stops early when a fix helps nothing, and reverts when dev regresses.

## Known limitations
- Retrieval is lexical BM25 (stdlib only, no embeddings): paraphrased questions will miss more with real users than in the offline evals.
- Offline topic extraction from the brief is heuristic (can produce noise topics such as a stray noun); with an LLM it is better, but the support check stays deterministic.
- Offline multi-document questions often stay failing: the extractive composer picks the best sentences, not one per document - the reports list these.
- Weather tool is never evaluated (non-deterministic). PDF support relies on `pypdf` text extraction (no OCR).
- The eval set is self-generated: it measures fidelity to the documents, not real user behaviour. N is small; read CIs.

## Layout
`forge.py` CLI - `forgeai/` code - `prompts/` all LLM prompts (incl. eval generation) - `demos/` inputs - `runs/` committed artifacts of both runs
(`requirements.*`, `agent_v0.json`, `agent/agent.json`+`knowledge/`, `evals/eval_set.json`, `evals/generation_log.json`, `evals/judge_calibration.json`,
`iterations/*`, `iteration_log.md`, `scorecard.{md,json}`, `report.md`, `run_config.json`) - `tests/`.
