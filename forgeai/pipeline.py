"""Orchestrates the whole factory: brief + docs -> tested agent + evidence."""
import json, shutil
from pathlib import Path
from .llm import get_llm, Budget
from .loader import load_folder
from .intake import build_requirements, requirements_markdown
from .generator import generate_agent, save_definition
from .evalgen import generate_evals
from .judge import Judge
from .optimizer import optimize
from .report import scorecard_md, iteration_log_md, final_report_md, build_summary, summary_md


def build(brief, docs_dir, out_dir, llm_spec="auto", judge_spec=None, answers=None, interactive=False,
          max_iters=3, n_cases=24, seed=7, force=False, max_calls=600, max_seconds=3600):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    budget = Budget(max_calls, max_seconds)
    llm = get_llm(llm_spec, budget)
    judge_llm = get_llm(judge_spec, budget) if judge_spec else llm
    say = lambda m: print(f"[ForgeAI] {m}")
    for m in {id(llm): llm, id(judge_llm): judge_llm}.values():       # fail fast instead of silently degrading to heuristics
        try:
            m.check()
        except Exception as e:
            raise SystemExit(f"model check failed for {m.name}: {e}")
        if not m.offline:
            say(f"model ready: {m.name}")
    if llm.offline:
        say("NO LLM REACHABLE -> running in OFFLINE deterministic mode (heuristic stages, extractive agent). "
            "Use --llm groq or --llm ollama:<model> for real runs.")
    docs = load_folder(docs_dir)
    if not docs:
        raise SystemExit("no supported documents found (.md .txt .csv .pdf)")
    say(f"loaded {len(docs)} documents: {[d.name for d in docs]}")

    say("1/6 intake + groundability guard")
    req = build_requirements(brief, docs, llm, answers, interactive)
    (out / "requirements.json").write_text(json.dumps(req, indent=2))
    (out / "requirements.md").write_text(requirements_markdown(req))
    g = req["groundability"]
    say(f"groundability verdict: {g['verdict']}  gaps={g['gaps']} partial={g['partial']}")
    if g["verdict"] == "blocked" and not force:
        (out / "report.md").write_text("# ForgeAI halted\n\nThe documents cannot support this brief (or the requester aborted). "
                                       "No agent was generated. See requirements.md. Use --force to override.\n")
        raise SystemExit("factory halted: brief is not groundable in the supplied documents (see requirements.md)")

    say("2/6 agent generation")
    agent_dir = out / "agent"; agent_dir.mkdir(exist_ok=True)
    defn = generate_agent(req, docs, llm, docs_dir, agent_dir)
    save_definition(defn, out / "agent_v0.json")
    say(f"tools attached: {[t['name'] for t in defn['tools']]}  rejected: {[t['name'] for t in defn['tools_rejected']]}")

    say("3/6 eval generation")
    cases, gen_log = generate_evals(req, docs, defn["tools"], llm, n_cases, seed)
    (out / "evals").mkdir(exist_ok=True)
    (out / "evals" / "eval_set.json").write_text(json.dumps(cases, indent=2))
    (out / "evals" / "generation_log.json").write_text(json.dumps(gen_log, indent=2))
    say(f"{gen_log['total']} cases {gen_log['counts']}")

    say("4/6 judge calibration")
    judge = Judge(judge_llm, llm.name)
    cal = judge.calibrate(cases)
    (out / "evals" / "judge_calibration.json").write_text(json.dumps(cal, indent=2))
    say(f"judge canaries {cal.get('passed')}/{cal.get('total')}")

    say("5/6 critic-optimizer loop")
    final, history, stop, rows = optimize(defn, agent_dir, cases, llm, judge, max_iters, out / "iterations")
    save_definition(final, agent_dir / "agent.json")
    (out / "scorecard.json").write_text(json.dumps(history, indent=2))
    (out / "scorecard.md").write_text(scorecard_md(history))
    (out / "iteration_log.md").write_text(iteration_log_md(history, stop))

    say("6/6 report")
    (out / "report.md").write_text(final_report_md(req, final, cases, gen_log, history, stop, rows, judge, llm, judge_llm, budget))
    (out / "run_config.json").write_text(json.dumps({"llm": llm.name, "judge": judge_llm.name, "seed": seed, "max_iters": max_iters,
                                                     "n_cases": n_cases, "budget": budget.summary(), "stop_reason": stop}, indent=2))
    (out / "summary.md").write_text(summary_md(build_summary(out)))
    s = history[-1]["summary"]
    say(f"DONE overall {s['overall']['pass']}/{s['overall']['n']}  holdout {s['holdout']['pass']}/{s['holdout']['n']}  -> {out}")
    return out
