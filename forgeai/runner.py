"""Minimal generic chat runner: loads ANY produced agent.json.  python -m forgeai.runner path/agent.json"""
import argparse, json, sys
from .agent import Agent
from .llm import get_llm


def main(argv=None):
    ap = argparse.ArgumentParser(description="Chat with a ForgeAI-produced agent")
    ap.add_argument("definition"); ap.add_argument("--llm", default=None, help="override model: offline | ollama:<model> | groq[:model]")
    ap.add_argument("--ask", help="one-shot question"); ap.add_argument("--debug", action="store_true")
    a = ap.parse_args(argv)
    d = json.load(open(a.definition))
    spec = a.llm or ("offline" if d["model"]["llm"] == "offline" else d["model"]["llm"])
    ag = Agent.from_file(a.definition, get_llm(spec))

    def one(q):
        out, tr = ag.ask(q)
        print(("\n[refused] " if out["refused"] else "\n") + out["answer"])
        if out["sources"]: print("sources:", ", ".join(out["sources"]))
        if a.debug: print("trace:", json.dumps({k: tr[k] for k in ("gate", "best_coverage", "retrieved", "tools") if k in tr}))
    if a.ask:
        return one(a.ask)
    print(f"{d['name']}  (tools: {[t['name'] for t in d['tools']] or 'none'}; model: {spec})\nAsk a question (Ctrl-D to quit).")
    while True:
        try: q = input("\nyou> ").strip()
        except EOFError: break
        if q: one(q)


if __name__ == "__main__":
    main()
