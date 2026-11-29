# Hosting ForgeAI on a free tier

The UI is `app.py` (Streamlit). Streamlit is **only** the UI/hosting layer; the factory in `forgeai/` has no third-party dependencies.

## What to expect on any free host
- No Ollama -> builds and chat run in **offline deterministic mode** (the UI says so, and every report says scores are optimistic).
  To use a real model, host Ollama somewhere reachable and set the `OLLAMA_HOST` environment variable (and enter `ollama:<model>` in the sidebar).
- Disk is ephemeral and the app sleeps when idle: copy `runs/<name>/` off the server before it sleeps (the committed demo runs ship with the repo). The committed demo runs ship with the repo.
- Per-build budget is capped by `FORGE_MAX_SECONDS` (default 900) and `FORGE_MAX_LLM_CALLS` (default 400).

## Hugging Face Spaces
1. New Space -> SDK **Streamlit** -> push this repo (the YAML block at the top of `README.md` is the Space config: `sdk: streamlit`, `app_file: app.py`).
2. Optional: Settings -> Variables: `OLLAMA_HOST`, `FORGE_MAX_SECONDS`.

## Streamlit Community Cloud
1. Push the repo to GitHub -> share.streamlit.io -> New app -> main file `app.py`. It installs `requirements.txt` automatically.

## Render
1. New -> Blueprint -> select the repo. `render.yaml` sets the build (`pip install -r requirements.txt`) and start command
   (`streamlit run app.py --server.port $PORT --server.address 0.0.0.0`). Free web services sleep after inactivity.

## Local
```bash
pip install -r requirements.txt && streamlit run app.py
```
