#!/usr/bin/env python3
"""ForgeAI CLI.
  python forge.py build --brief "..." --docs ./docs --out runs/x [--answers answers.json] [--llm ollama:qwen2.5:3b]
  python forge.py chat runs/x/agent/agent.json
  python forge.py demos [--llm ...]
"""
import argparse, json, sys
from pathlib import Path
from forgeai.pipeline import build
from forgeai import runner


def main():
    ap = argparse.ArgumentParser(prog="forge")
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("--brief", help="one-paragraph brief (or --brief-file)"); b.add_argument("--brief-file")
    b.add_argument("--docs", required=True); b.add_argument("--out", required=True)
    b.add_argument("--answers", help="JSON file with pre-supplied interview answers (non-interactive)")
    b.add_argument("--non-interactive", action="store_true")
    b.add_argument("--llm", default="auto"); b.add_argument("--judge-llm", default=None)
    b.add_argument("--max-iters", type=int, default=3); b.add_argument("--n-cases", type=int, default=24)
    b.add_argument("--seed", type=int, default=7); b.add_argument("--force", action="store_true")
    b.add_argument("--max-llm-calls", type=int, default=600); b.add_argument("--max-seconds", type=int, default=3600)
    c = sp.add_parser("chat"); c.add_argument("definition"); c.add_argument("--llm"); c.add_argument("--ask"); c.add_argument("--debug", action="store_true")
    d = sp.add_parser("demos"); d.add_argument("--llm", default="auto"); d.add_argument("--judge-llm", default=None)
    u = sp.add_parser("ui"); u.add_argument("--port", type=int, default=8765); u.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.cmd == "ui":
        from forgeai.ui import serve
        return serve(a.port, not a.no_browser)
    if a.cmd == "chat":
        args = [a.definition] + (["--llm", a.llm] if a.llm else []) + (["--ask", a.ask] if a.ask else []) + (["--debug"] if a.debug else [])
        return runner.main(args)
    if a.cmd == "demos":
        for name in ("hr", "procurement"):
            base = Path("demos") / name
            build((base / "brief.txt").read_text().strip(), base / "docs", Path("runs") / name, a.llm, a.judge_llm,
                  json.loads((base / "answers.json").read_text()), interactive=False)
        return
    brief = a.brief or (Path(a.brief_file).read_text() if a.brief_file else None)
    if not brief:
        sys.exit("provide --brief or --brief-file")
    answers = json.loads(Path(a.answers).read_text()) if a.answers else None
    build(brief, a.docs, a.out, a.llm, a.judge_llm, answers, interactive=not (a.non_interactive or a.answers),
          max_iters=a.max_iters, n_cases=a.n_cases, seed=a.seed, force=a.force, max_calls=a.max_llm_calls, max_seconds=a.max_seconds)


if __name__ == "__main__":
    main()
