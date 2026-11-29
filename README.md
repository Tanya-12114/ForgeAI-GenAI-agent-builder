# ForgeAI - the agent that builds agents

**Live app:** https://forgeai-genai-agent-builder-f4kcpodbomovtaavttiqyq.streamlit.app/
 
**Demo video:** https://drive.google.com/file/d/1xpEqWXfQrJMRqo5cw7U5cH3vUrd2G97d/view?usp=drive_link

Give ForgeAI a short description of the assistant you want and a few documents. It builds the agent, tests it on questions it
writes itself, fixes what fails, and hands you the agent together with an honest quality report.

## What it provides

- **A grounded agent.** It answers only from your documents, cites the file each answer came from, and politely declines
  questions the documents can't support instead of guessing.
- **A tested agent.** ForgeAI generates 20+ test questions, runs them, and reports a pass rate with a confidence range.
  Part of the tests (the "holdout") is never used for tuning, so that score is the honest one.
- **Automatic improvement.** Failures are diagnosed and fixed in up to 3 rounds. Every change is logged, and a fix that makes things worse is undone.
- **Honest reports.** What passed, what still fails and why, and what to do next.
- **A web app** with three screens: **Agent chat**, **Build agent** and **Quality reports**.

## How it works

```
brief + documents
   |
   1. Intake            asks up to 5 questions -> requirements
   2. Groundability     topics the documents can't support are flagged and tested as refusals
   3. Generate          writes the agent definition (prompt, retrieval settings, tools)
   4. Eval set          creates 20+ test questions from the documents, each verified against the source
   5. Judge             scores answers with deterministic checks (+ optional LLM judge, calibrated first)
   6. Improve           run -> find why it failed -> targeted fix -> re-run (max 3 rounds)
   7. Report            scorecard, iteration log, plain-English summary
   |
   v
a ready agent you can chat with
```

Design rule: LLMs may *propose* (topics, tools, questions), but support checks, tool permissions, fact checks and failure
diagnosis are deterministic code, so the pipeline doesn't just trust the model.

## Tech stack

| Part | Technology |
|---|---|
| Web UI | Streamlit as the hosting shell, with the interface in plain HTML/CSS/JS (`webui/page.html`) shown as a Streamlit component |
| UI backend | Python (`webui/backend.py`) answers the page's requests |
| Agent factory | Pure Python standard library, no third-party packages (`forgeai/`) |
| Retrieval | BM25 keyword search written in the standard library (no embeddings) |
| Models | Open models through [Groq](https://console.groq.com) (free tier; the client picks a small Llama/Qwen/GPT-OSS model your key can use) or a local [Ollama](https://ollama.com) model; with neither, everything runs in offline deterministic mode |
| PDF reading | `pypdf` (optional) |
| Hosting | Streamlit Community Cloud (also works on Hugging Face Spaces and Render) |

## Run it locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

Command line (no Streamlit needed):

```bash
python3 forge.py demos --llm offline                                   # rebuild the two demo agents
python3 forge.py build --brief "..." --docs ./my_docs --out runs/mine  # build your own
python3 forge.py chat runs/hr/agent/agent.json                         # chat with an agent
python3 -m pytest tests                                                # tests
```

To use a real model (recommended; offline scores are optimistic):

```bash
export GROQ_API_KEY=...                 # free key from https://console.groq.com
python3 forge.py build ... --llm groq   # picks a small open model your key can use; or --llm groq:<model-id>
./run_demos.sh --llm groq --judge-llm groq:llama-3.3-70b-versatile   # rebuild both demos with a real model
```

Use a *different* model as `--judge-llm` to limit self-preference bias. Local alternative: install Ollama, `ollama pull qwen2.5:3b`, use `--llm ollama:qwen2.5:3b`.
`--llm auto` (the default) uses Ollama if it is running, else Groq if `GROQ_API_KEY` is set, else offline. In the web app, pick the model in the
**Model** dropdown on the Build screen.

## Deploy

See [HOSTING.md](HOSTING.md). On a hosted server the documents folder in the build form must be inside the project (for example `demos/hr/docs`),
builds use Groq if you add `GROQ_API_KEY` to the app's secrets (otherwise offline mode), and the disk is temporary, so copy `runs/<name>/` off before the app sleeps.

## Things to know

- The two bundled demos (`runs/hr`, `runs/procurement`) were built in **offline mode**: no AI model was used, so their scores are optimistic. Rebuild them with `./run_demos.sh --llm groq ...` and commit the new `runs/`. The Groq client is unit-tested against a mock server, and a full build against a deliberately useless model finishes and reports a low score instead of crashing.
- Search is keyword-based, so questions phrased very differently from the documents can be missed.
- The test questions are generated from your own documents. They measure faithfulness to those documents, not real user behaviour, and there are only a few of them, so read the confidence range.

## Project layout

```
app.py          Streamlit entry point
webui/          UI page (page.html) and its backend (backend.py)
forgeai/        the agent factory: intake, generator, evalgen, judge, optimizer, report, runner
prompts/        every LLM prompt used by the factory
demos/          inputs for the HR and procurement demos
runs/           built agents and their reports
tests/          unit tests
forge.py        command-line interface
```
