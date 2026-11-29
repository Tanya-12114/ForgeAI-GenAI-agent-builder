# Hosting ForgeAI on a free tier

The UI is `app.py` (Streamlit). Streamlit is **only** the UI/hosting layer; the factory in `forgeai/` has no third-party dependencies.

## What to expect on any free host
- With no model configured, builds and chat run in **offline deterministic mode** (every report says scores are optimistic).
- **To use a real open model, add a Groq key** (free at https://console.groq.com): set `GROQ_API_KEY` as a secret/environment variable, then pick
  **Groq (open model)** (or leave **Auto-detect**) in the Model dropdown. Optional: `FORGE_GROQ_MODEL` to change the default model.
  Or host Ollama somewhere reachable and set `OLLAMA_HOST`.
- Disk is ephemeral and the app sleeps when idle: copy `runs/<name>/` off the server before it sleeps (the committed demo runs ship with the repo).
- Speed knobs (hosted defaults keep builds short): `FORGE_MAX_ITERS` (improvement rounds, default 2), `FORGE_N_CASES` (test questions, default 20),
  `FORGE_GROQ_RPM` (requests per minute to pace to, default 30 = Groq free tier; raise it on a paid plan).
- Per-build budget is capped by `FORGE_MAX_SECONDS` (default 900) and `FORGE_MAX_LLM_CALLS` (default 400). Groq's free tier is rate-limited; the client waits and retries on 429.

## Hugging Face Spaces
1. New Space -> SDK **Streamlit** -> push this repo (the YAML block at the top of `README.md` is the Space config: `sdk: streamlit`, `app_file: app.py`).
2. Settings -> Variables and secrets: add the secret `GROQ_API_KEY`; optional variable `FORGE_MAX_SECONDS`.

## Streamlit Community Cloud
1. Push the repo to GitHub -> share.streamlit.io -> New app -> main file `app.py`. It installs `requirements.txt` automatically.
2. App -> Settings -> Secrets, add:
   ```toml
   GROQ_API_KEY = "gsk_..."
   ```
   (never commit the key to the repo).

## Render
1. New -> Blueprint -> select the repo. `render.yaml` sets the build (`pip install -r requirements.txt`) and start command
   (`streamlit run app.py --server.port $PORT --server.address 0.0.0.0`). Free web services sleep after inactivity.

## Local
```bash
pip install -r requirements.txt && streamlit run app.py
```
