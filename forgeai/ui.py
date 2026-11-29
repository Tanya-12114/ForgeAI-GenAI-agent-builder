"""Minimal local web UI (stdlib only):  python forge.py ui   -> opens http://127.0.0.1:8765
Tabs: Chat with any produced agent, Build a new agent from a brief + docs folder, view Reports."""
import io, json, re, threading, traceback, webbrowser, contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path.cwd()
RUNS_DIR = None      # None -> ROOT/"runs"; the Streamlit host overrides this (FORGE_RUNS_DIR)
SANDBOX_DOCS = False  # True -> a build may only read document folders inside ROOT (used when hosted)
LIMITS = {}          # optional build limits, e.g. {"max_calls": 400, "max_seconds": 900}
AGENTS = {}          # path -> Agent (cached)
JOBS = {"log": "", "running": False, "out": None}

PAGE = (Path(__file__).parent / "ui_page.html").read_text(encoding="utf-8")


def _runs():
    return Path(RUNS_DIR) if RUNS_DIR else ROOT / "runs"


def _rel(p):
    """Agent paths are exchanged with the page relative to ROOT (or absolute when runs live elsewhere)."""
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def _llm(spec):
    """Never crash a session because Ollama is unreachable: fall back to offline."""
    from .llm import get_llm, OfflineLLM, ollama_available
    spec = spec or "auto"
    if spec.startswith("ollama"):
        model = spec.split(":", 1)[1] if ":" in spec else None
        if not ollama_available(model=model):
            return OfflineLLM()
    return get_llm(spec)


def _agent(path):
    from .agent import Agent
    p = (ROOT / path).resolve()
    if not p.is_relative_to(_runs().resolve()) or p.name != "agent.json":
        raise ValueError("not an agent definition")
    if str(p) not in AGENTS:
        d = json.loads(p.read_text())
        AGENTS[str(p)] = Agent.from_file(p, _llm(d["model"]["llm"]))
    return AGENTS[str(p)]


def _list():
    R = _runs()
    runs = sorted(p.parent.name for p in R.glob("*/requirements.md")) if R.exists() else []
    agents = sorted(_rel(p) for p in R.glob("*/agent/agent.json")) if R.exists() else []
    samples = {}
    for a in agents:
        f = (ROOT / a).parent.parent / "evals" / "eval_set.json"
        try:
            cs = json.loads(f.read_text())
            pick = [c["question"] for c in cs if c["type"] == "answerable"][:2] + [c["question"] for c in cs if c["type"] == "out_of_scope"][:1]
            samples[a] = pick
        except Exception:
            samples[a] = []
    info = {}
    for a in agents:
        try:
            d = json.loads((ROOT / a).read_text())
            info[a] = {"tools": [t["name"] for t in d.get("tools", [])], "docs": len(d["knowledge"]["files"]), "model": d["model"]["llm"]}
        except Exception:
            info[a] = {}
    return {"agents": agents, "runs": runs, "samples": samples, "info": info}


def _run_build(a):
    from .pipeline import build
    buf = io.StringIO()
    JOBS.update(running=True, log="", out=None)

    class Tee(io.StringIO):
        def write(self, s):
            JOBS["log"] += s
            return len(s)
    try:
        with contextlib.redirect_stdout(Tee()):
            build(a["brief"], a["docs"], _runs() / a["out"], a.get("llm", "auto"), None,
                  {k: v for k, v in a.get("answers", {}).items() if v}, interactive=False, **LIMITS)
    except SystemExit as e:
        JOBS["log"] += f"\nHALTED: {e}\n"
    except Exception:
        JOBS["log"] += "\nERROR:\n" + traceback.format_exc()
    JOBS["running"] = False


def route(method, path, query=None, data=None):
    """The whole JSON API as a pure function: returns a JSON-able object, or ("html", text) for the page.
    Shared by the stdlib HTTP server below and by the Streamlit host (app.py), so both serve the identical UI."""
    q, data = query or {}, data or {}
    if method == "GET":
        if path == "/":
            return ("html", PAGE)
        if path == "/api/agents":
            return _list()
        if path == "/api/status":
            return {"log": JOBS["log"], "running": JOBS["running"]}
        if path == "/api/summary":
            from .report import build_summary
            run = q["run"][0]
            try:
                assert re.fullmatch(r"[\w\-]+", run)
                return build_summary(_runs() / run)
            except Exception as e:
                return {"error": str(e)}
        if path == "/api/file":
            run, f = q["run"][0], q["file"][0]
            if not re.fullmatch(r"[\w\-]+", run) or f not in ("report.md", "requirements.md", "scorecard.md", "iteration_log.md", "scorecard.json"):
                return {"text": "not allowed"}
            p = _runs() / run / f
            return {"text": p.read_text() if p.exists() else "(file not found)"}
        return None
    if method == "POST":
        if path == "/api/chat":
            try:
                out, tr = _agent(data["agent"]).ask(data["question"])
                return {**out, "trace": {k: tr.get(k) for k in ("gate", "best_coverage", "retrieved", "tools")}}
            except Exception as e:
                return {"error": str(e)}
        if path == "/api/build":
            if JOBS["running"]:
                return {"error": "a build is already running"}
            docs = (ROOT / data.get("docs", "")).resolve() if data.get("docs") else None
            if not data.get("brief") or not docs or not docs.is_dir():
                return {"error": "need a brief and an existing documents folder path"}
            if SANDBOX_DOCS and not docs.is_relative_to(ROOT.resolve()):
                return {"error": "on this server the documents folder must be inside the project (e.g. demos/hr/docs)"}
            name = data.get("out") or "mine"
            if not re.fullmatch(r"[\w\-]{1,40}", name):
                return {"error": "run name: letters, digits, - and _ only"}
            if (_runs() / name).exists() and SANDBOX_DOCS:
                return {"error": f"run '{name}' already exists - choose another name"}
            threading.Thread(target=_run_build, args=({**data, "docs": str(docs)},), daemon=True).start()
            return {"started": True}
    return None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, obj, ctype="application/json"):
        body = (obj if isinstance(obj, str) else json.dumps(obj)).encode()
        self.send_response(200); self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def _reply(self, r):
        if r is None:
            return self.send_error(404)
        return self._send(r[1], "text/html") if isinstance(r, tuple) else self._send(r)

    def do_GET(self):
        u = urlparse(self.path)
        self._reply(route("GET", u.path, parse_qs(u.query)))

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        self._reply(route("POST", urlparse(self.path).path, None, data))


def serve(port=8765, open_browser=True):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{port}"
    print(f"ForgeAI UI running at {url}  (Ctrl-C to stop)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
