"""Minimal local web UI (stdlib only):  python forge.py ui   -> opens http://127.0.0.1:8765
Tabs: Chat with any produced agent, Build a new agent from a brief + docs folder, view Reports."""
import io, json, re, threading, traceback, webbrowser, contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path.cwd()
AGENTS = {}          # path -> Agent (cached)
JOBS = {"log": "", "running": False, "out": None}

PAGE = (Path(__file__).parent / "ui_page.html").read_text(encoding="utf-8")


def _agent(path):
    from .agent import Agent
    from .llm import get_llm
    p = (ROOT / path).resolve()
    if str(p) not in AGENTS:
        d = json.loads(p.read_text())
        spec = "offline" if d["model"]["llm"] == "offline" else d["model"]["llm"]
        AGENTS[str(p)] = Agent.from_file(p, get_llm(spec))
    return AGENTS[str(p)]


def _list():
    runs = sorted(p.parent.name for p in (ROOT / "runs").glob("*/requirements.md")) if (ROOT / "runs").exists() else []
    agents = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "runs").glob("*/agent/agent.json")) if (ROOT / "runs").exists() else []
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
            build(a["brief"], a["docs"], ROOT / "runs" / a["out"], a.get("llm", "auto"), None,
                  {k: v for k, v in a.get("answers", {}).items() if v}, interactive=False)
    except SystemExit as e:
        JOBS["log"] += f"\nHALTED: {e}\n"
    except Exception:
        JOBS["log"] += "\nERROR:\n" + traceback.format_exc()
    JOBS["running"] = False


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, obj, ctype="application/json"):
        body = (obj if isinstance(obj, str) else json.dumps(obj)).encode()
        self.send_response(200); self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/":
            return self._send(PAGE, "text/html")
        if u.path == "/api/agents":
            return self._send(_list())
        if u.path == "/api/status":
            return self._send({"log": JOBS["log"], "running": JOBS["running"]})
        if u.path == "/api/summary":
            from .report import build_summary
            run = q["run"][0]
            try:
                assert re.fullmatch(r"[\w\-]+", run)
                return self._send(build_summary(ROOT / "runs" / run))
            except Exception as e:
                return self._send({"error": str(e)})
        if u.path == "/api/file":
            run, f = q["run"][0], q["file"][0]
            if not re.fullmatch(r"[\w\-]+", run) or f not in ("report.md", "requirements.md", "scorecard.md", "iteration_log.md", "scorecard.json"):
                return self._send({"text": "not allowed"})
            p = ROOT / "runs" / run / f
            return self._send({"text": p.read_text() if p.exists() else "(file not found)"})
        self.send_error(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/chat":
            try:
                out, tr = _agent(data["agent"]).ask(data["question"])
                return self._send({**out, "trace": {k: tr.get(k) for k in ("gate", "best_coverage", "retrieved", "tools")}})
            except Exception as e:
                return self._send({"error": str(e)})
        if self.path == "/api/build":
            if JOBS["running"]:
                return self._send({"error": "a build is already running"})
            if not data.get("brief") or not Path(data.get("docs", "")).is_dir():
                return self._send({"error": "need a brief and an existing documents folder path"})
            if not re.fullmatch(r"[\w\-]+", data.get("out") or "mine"):
                return self._send({"error": "run name: letters, digits, - and _ only"})
            threading.Thread(target=_run_build, args=(data,), daemon=True).start()
            return self._send({"started": True})
        self.send_error(404)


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
