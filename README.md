---
title: ForgeAI
emoji: 🛠️
colorFrom: blue
colorTo: indigo
sdk: streamlit
app_file: app.py
pinned: false
---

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

## Web UI + hosting (Streamlit - UI and hosting shell only)
```bash
pip install -r requirements.txt
streamlit run app.py          # Agent chat | Build agent | Quality reports
```
`app.py` is the **only** file that imports Streamlit; `forgeai/` (the factory, judge, optimizer, runner) is stdlib-only and a unit test
(`test_core_never_imports_ui_frameworks`) fails if any UI framework leaks into it. The CLI (`forge.py build/chat`) works without Streamlit.
The UI page lives in `webui/page.html` and is rendered full-screen as a Streamlit component; its `/api/*` calls are answered by `webui/backend.py`. On a hosted server the build form's documents folder must be inside the project (e.g. `demos/hr/docs`), and existing runs are never overwritten.

Free-tier hosting (Hugging Face Spaces / Streamlit Community Cloud / Render): see [HOSTING.md](HOSTING.md). Free hosts have no Ollama
and an ephemeral disk, so hosted builds run in offline deterministic mode unless `OLLAMA_HOST` points at a model server; copy runs off the server before it sleeps.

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
| 3 | Agent generator + least-privilege tools | `generator.py`, `tools.py`; LLM proposals pass a deterministic gate (specific patterns, negation-aware, CSV-column evidence); rejected tools are logged with reasons |
| 4 | Generated eval set (>=20, guaranteed by a verified top-up stage) | `evalgen.py`, `prompts/evalgen_*.txt`; facts verified verbatim in source; refusal cases verified unsupported; answerable / multi-doc / out-of-scope / edge (typo, false premise, ambiguous, injection) / tool |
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

## Changes in this revision
- **>=20 eval cases is now guaranteed** whenever the documents allow it: after the first pass a top-up stage adds more answerable / edge / out-of-scope /
  multi-doc cases round-robin, each through the same deterministic verification, and logs them (`generation_log.json -> topup`). A 2-document toy
  folder that used to yield 18 cases now yields 24. If it still cannot reach 20 the log carries a warning.
- **Tool gate hardened**: removed over-broad keywords (`part`, `record`, `row`, `convert`, bare `today`/`total`); mentions in a negated clause
  ("no weather", "do not calculate") no longer attach a tool; a CSV column name in the brief counts as evidence for `csv_lookup`.
- Streamlit UI + hosting files added (`app.py`, `requirements.txt`, `.streamlit/config.toml`, `render.yaml`, README front matter, `HOSTING.md`).
- Demo runs were regenerated with the new code. Procurement moved 22/24 -> 23/24 **only because the seeded draw of edge/tool cases changed** (a larger
  out-of-scope bank consumes the RNG differently), not because the agent improved. Do not read it as progress; HR is unchanged at 23/24.

## Still open (be upfront about these)
- **No real-model run is committed.** Both demos are offline/deterministic; the Ollama generation, judge and agent paths are implemented but unexercised.
  Run `./run_demos.sh --llm ollama:qwen2.5:3b --judge-llm ollama:llama3.2:3b` and commit the new `runs/` before submitting.
- Multi-document template questions are still weak (e.g. "each say about delivery?"), and the loop fixed nothing in the offline demos.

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
