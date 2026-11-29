"""Stage 7: honest reporting - scorecard, iteration log, final report."""
import json
from .optimizer import classify

CAT_EXPLAIN = {
    "retrieval_miss": "the passage holding the answer never reached the model (lexical retrieval limit, chunking, or top-k)",
    "prompt_defect": "the right passage was retrieved but the answer omitted facts, mis-cited, or broke the output contract",
    "hallucination": "the agent answered something the documents do not support, or added unsupported claims",
    "wrong_refusal": "the agent refused although the answer was retrievable (grounding gate too strict)",
}


def pct(x): return "n/a" if x is None else f"{x*100:.0f}%"


def scorecard_md(history):
    L = ["# Scorecard", "", "| iter | overall (95% CI) | dev | holdout | refusal correct | answer pass | mean fact recall | grounded | failures (retr/prompt/halluc/refusal) | reverted |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for h in history:
        s = h["summary"]; f = h["failures"]
        L.append(f"| {h['iteration']} | {pct(s['overall']['rate'])} ({pct(s['overall']['ci95'][0])}-{pct(s['overall']['ci95'][1])}) "
                 f"| {s['dev']['pass']}/{s['dev']['n']} | {s['holdout']['pass']}/{s['holdout']['n']} | {pct(s['refusal_correct_rate'])} "
                 f"| {pct(s['answer_pass_rate'])} | {s['mean_fact_recall']} | {pct(s['grounded_rate'])} "
                 f"| {f['retrieval_miss']}/{f['prompt_defect']}/{f['hallucination']}/{f['wrong_refusal']} | {h.get('reverted', '')} |")
    L += ["", "## Final pass rate by case type", "", "| type | pass | n |", "|---|---|---|"]
    for t, v in history[-1]["summary"]["by_type"].items():
        L.append(f"| {t} | {v['pass']} | {v['n']} |")
    return "\n".join(L) + "\n"


def iteration_log_md(history, stop):
    L = ["# Iteration log", ""]
    for h in history:
        if h["iteration"] == 0:
            L += ["## Iteration 0 - baseline (no changes)", f"- overall {pct(h['summary']['overall']['rate'])}, dev {pct(h['summary']['dev']['rate'])}, holdout {pct(h['summary']['holdout']['rate'])}",
                  f"- failures by category: {h['failures']}", ""]
            continue
        L += [f"## Iteration {h['iteration']}" + (" - REVERTED" if h["reverted"] else ""),
              f"- score before -> after (dev / holdout / overall): {h['score_before']['dev']} / {h['score_before']['holdout']} / {h['score_before']['overall']}"
              f"  ->  {h['score_after']['dev']} / {h['score_after']['holdout']} / {h['score_after']['overall']}",
              f"- dev failures diagnosed: " + ", ".join(f"{f['id']}={f['category']}/{f['sub']}" for f in h["dev_failures_before"]),
              f"- cases fixed: {h['flips']['fixed'] or '-'}; regressed: {h['flips']['regressed'] or '-'}", "", "| change | old -> new | category | why | addresses |", "|---|---|---|---|---|"]
        for c in h["changes"]:
            new = str(c["new"]); new = new if len(new) < 90 else new[:87] + "..."
            L.append(f"| `{c['path']}` | {c['old']} -> {new} | {c['category']} | {c['why']} | {', '.join(c['addresses']) or '-'} |")
        L.append("")
    L.append(f"**Stopped because:** {stop}")
    return "\n".join(L) + "\n"


def final_report_md(req, defn, cases, gen_log, history, stop, final_rows, judge, llm, judge_llm, budget):
    case_by = {c["id"]: c for c in cases}
    s0, sN = history[0]["summary"], history[-1]["summary"]
    cal = judge.calibration or {}
    L = ["# ForgeAI quality report", "", f"**Agent:** `{defn['name']}`  |  **Brief:** {req['brief']}", "",
         "## Headline", f"- Baseline overall pass rate **{pct(s0['overall']['rate'])}** -> final **{pct(sN['overall']['rate'])}** "
         f"({sN['overall']['pass']}/{sN['overall']['n']}, 95% CI {pct(sN['overall']['ci95'][0])}-{pct(sN['overall']['ci95'][1])}).",
         f"- Dev (used for diagnosis): {sN['dev']['pass']}/{sN['dev']['n']}.  **Holdout (never used for diagnosis): {sN['holdout']['pass']}/{sN['holdout']['n']}** - read this one as the honest estimate.",
         f"- Loop stopped because: {stop}.", "", "## What still fails and why"]
    fails = [r for r in final_rows if not r["pass"]]
    if not fails:
        L.append("- No case fails - which on a small, self-generated eval set should NOT be read as 'the agent is perfect' (see limitations).")
    for r in fails:
        c = case_by[r["id"]]; cat, sub, why = classify(c, r)
        L += [f"- **{r['id']}** ({r['type']}{'/' + c['subtype'] if c.get('subtype') else ''}, {r['split']}): _{c['question']}_",
              f"  - category **{cat}** ({sub}): {why}. Typically means: {CAT_EXPLAIN[cat]}.",
              f"  - gate={r['gate']}, best_coverage={r['best_coverage']}, expected facts={c['expected']['key_facts']}, flags={r['flags']}"]
    g = req["groundability"]
    L += ["", "## Groundability", f"- Verdict: **{g['verdict']}**."]
    for t in g["topics"]:
        L.append(f"  - `{t['topic']}`: {t['status']} (coverage {t['coverage']})" + (" -> excluded from must-answer, tested as refusal" if t["status"] == "unsupported" else ""))
    L += ["", "## Tools", "- Attached: " + (", ".join(f"`{t['name']}` ({t['reason']})" for t in defn["tools"]) or "none"),
          "- Rejected: " + "; ".join(f"`{t['name']}` ({t['reason']})" for t in defn["tools_rejected"])]
    L += ["", "## Evaluation set", f"- {gen_log['total']} cases generated by `{gen_log['generator']}`: {gen_log['counts']}. Verified: facts occur in source text; refusal cases have low corpus coverage.",
          f"- Cases dropped by verification: {len(gen_log['dropped'])}.", ("- WARNING: " + gen_log["warning"]) if gen_log.get("warning") else ""]
    L += ["", "## Judge reliability",
          f"- Deterministic checks (key-fact match, number/claim support vs retrieved context, refusal flag, citations, JSON contract) are authoritative.",
          f"- LLM judge: {judge_llm.name if judge_llm and not judge_llm.offline else 'not used (offline) - verdicts are fully deterministic'}; "
          f"bias controls: swapped-order double pass, facts-only rubric, length-guarded upgrades, can only change verdict when both passes agree.",
          f"- Calibration canaries: {cal.get('passed')}/{cal.get('total')} correct" + ("" if cal.get("reliable") else "  **JUDGE NOT FULLY RELIABLE**"),
          "- Self-preference risk: " + ("YES (judge model == agent model)" if cal.get("self_preference_risk") else "none flagged")]
    L += ["", "## Limitations (read before trusting the numbers)",
          "- The eval set is generated from the same documents by the same factory: it tests what the documents say, not what users will really ask. Real users paraphrase more.",
          f"- N={sN['overall']['n']} is small; the confidence interval above is wide. A few cases moving changes the headline.",
          "- Offline mode answers extractively and its generated questions are lexically close to the source sentences, so scores are optimistic. Re-run with an LLM (`--llm groq` or `--llm ollama:<model>`) for realistic paraphrase." if llm.offline else
          f"- Agent/eval/judge models: {llm.name} / {judge_llm.name if judge_llm else '-'}. Small models vary run to run; re-run for variance.",
          "- Weather tool (if attached) is not evaluated: its output is non-deterministic.",
          "- Fixes were tuned on dev cases only; holdout guards against overfitting but with so few cases it is a weak guard.", "",
          f"## Run budget", f"- {budget.summary()}"]
    return "\n".join(x for x in L if x is not None) + "\n"


# ====================== plain-English summary ======================
from pathlib import Path

PLAIN_CAT = {
    "retrieval_miss": ("Could not find the right passage", "The agent did not locate the paragraph that holds the answer.",
                       "Use clearer headings in the documents, or run with a local AI model for smarter search."),
    "prompt_defect": ("Incomplete or badly sourced answer", "It found the right material but the answer left out details or did not cite every document.",
                      "Run with a local AI model so answers are written from several passages, then re-test."),
    "hallucination": ("Said something the documents do not support", "It answered a question it should have declined, or added claims that are not in the documents.",
                      "Tighten the refusal rules and add the topic to the must-refuse list."),
    "wrong_refusal": ("Declined a question it should have answered", "The answer exists in the documents but the agent said it could not help.",
                      "Relax the strictness setting or reword the document so the answer is easier to find."),
}
TYPE_PLAIN = {"answerable": ("Direct questions", "The answer sits in one document"),
              "multi_doc": ("Two-document questions", "Needs facts from two documents together"),
              "out_of_scope": ("Questions it must decline", "Not in your documents, so the right answer is a polite no"),
              "edge": ("Tricky questions", "Typos, false claims, vague wording and prompt-injection attempts"),
              "tool": ("Tool questions", "Needs the calculator or date tool")}
TOOL_PLAIN = {"calculator": "Do arithmetic (totals, percentages)", "current_date": "Check today's date (for deadlines)",
              "csv_lookup": "Look up exact rows in your spreadsheet", "open_meteo": "Fetch live weather"}


def build_summary(run_dir):
    import json
    run = Path(run_dir)
    J = lambda *p: json.loads(run.joinpath(*p).read_text())
    req, hist, cases = J("requirements.json"), J("scorecard.json"), {c["id"]: c for c in J("evals", "eval_set.json")}
    agent = J("agent", "agent.json")
    cfg = J("run_config.json") if (run / "run_config.json").exists() else {}
    good = [h for h in hist if not h.get("reverted")][-1]
    rows = J("iterations", f"iter_{good['iteration']}_results.json")
    s0, sN = hist[0]["summary"], good["summary"]
    rate, hold = sN["overall"]["rate"] or 0, sN["holdout"]["rate"]
    if rate >= 0.9 and (hold is None or hold >= 0.8):
        v = {"level": "good", "title": "Ready for a pilot", "text": "The agent handled almost every automatic test. Try it with a few real users before wider rollout."}
    elif rate >= 0.7:
        v = {"level": "ok", "title": "Usable, with supervision", "text": "It works for most questions but has clear weak spots. Review the problems below before relying on it."}
    else:
        v = {"level": "bad", "title": "Not ready yet", "text": "Too many tests failed. Fix the problems below first."}
    g = req["groundability"]
    problems = []
    for r in rows:
        if r["pass"]:
            continue
        c = cases[r["id"]]; d = r.get("diagnosis") or ["prompt_defect", "", ""]
        title, expl, fix = PLAIN_CAT[d[0]]
        refused = r.get("refusal_ok") is False or (r.get("gate") or "").startswith(("low_cov", "inject", "blocked"))
        problems.append({"id": r["id"], "kind": TYPE_PLAIN[c["type"]][0], "question": c["question"],
                         "expected": ", ".join(c["expected"]["key_facts"]) or "A polite refusal",
                         "got": "It declined to answer." if (refused and c["expected"]["mode"] != "refuse") else (r["answer"][:240] or "(no answer)"),
                         "title": title, "explain": d[2] or expl, "fix": fix})
    journey = []
    for h in hist:
        ch = [f"{c['path'].split('.')[-1].replace('_', ' ')}: {c['old']} to {c['new']}" if c["kind"] != "prompt_rule" else "added a prompt rule: " + c["path"].split("[")[-1].rstrip("]")
              for c in h.get("changes", [])]
        journey.append({"label": "Before any improvement" if h["iteration"] == 0 else f"Improvement round {h['iteration']}" + (" (undone)" if h.get("reverted") else ""),
                        "rate": h["summary"]["overall"]["rate"], "changes": ch})
    nxt = []
    for gp in g["gaps"]:
        nxt.append(f"Your brief asked about '{gp}', but your documents do not cover it. Add a document that does, or keep the agent declining (current behaviour).")
    if problems:
        nxt.append(f"Look at the {len(problems)} failed question(s) below. Each one shows exactly what went wrong and how to fix it.")
    if cfg.get("llm", "offline") == "offline":
        nxt.append("This run used no AI model, so the tests are easier than real life. Re-run with a local model (Ollama) for a realistic score.")
    nxt.append("Ask 5 to 10 real questions from your staff in the Chat tab before rolling it out.")
    return {
        "name": agent["name"].replace("-", " ").title(), "brief": req["brief"], "verdict": v,
        "scores": {"before": s0["overall"]["rate"], "after": rate, "n": sN["overall"]["n"], "passed": sN["overall"]["pass"],
                   "holdout_pass": sN["holdout"]["pass"], "holdout_n": sN["holdout"]["n"], "ci": sN["overall"]["ci95"]},
        "does": {"audience": req["audience"], "scope": req["scope"], "tone": req["tone"], "topics": req["must_answer_topics"],
                 "tools": [{"name": t["name"], "plain": TOOL_PLAIN.get(t["name"], t["name"])} for t in agent["tools"]], "docs": agent["knowledge"]["files"]},
        "refuses": {"topics": [t for t in req["must_refuse_topics"] if t not in g["gaps"]], "gaps": g["gaps"], "partial": g["partial"]},
        "tests": [{"label": TYPE_PLAIN[k][0], "desc": TYPE_PLAIN[k][1], "pass": v_["pass"], "n": v_["n"]} for k, v_ in sN["by_type"].items()],
        "journey": journey, "problems": problems, "next": nxt, "model": cfg.get("llm", "offline"),
    }


def summary_md(s):
    pc = lambda x: "n/a" if x is None else f"{round(x*100)}%"
    sc, d, rf = s["scores"], s["does"], s["refuses"]
    L = [f"# {s['name']}: plain-English summary", "", f"## Verdict: {s['verdict']['title']}", s["verdict"]["text"], "",
         f"- Passed **{sc['passed']} of {sc['n']}** automatic tests ({pc(sc['after'])}); it was {pc(sc['before'])} before improvement.",
         f"- On {sc['holdout_n']} test(s) that were never used to tune it, it passed **{sc['holdout_pass']}**.",
         f"- The true success rate is probably between {pc(sc['ci'][0])} and {pc(sc['ci'][1])} (the test set is small).", "",
         "## What this agent does", f"- Helps: {d['audience']}", f"- Tone: {d['tone']}", "- Answers about: " + ", ".join(d["topics"]),
         "- Tools: " + ("; ".join(t["plain"] for t in d["tools"]) or "none (it only reads your documents)"), "- Documents it reads: " + ", ".join(d["docs"]), "",
         "## What it will refuse"] + [f"- {t}" for t in rf["topics"]]
    for gp in rf["gaps"]:
        L.append(f"- **{gp}**: your brief asked for this, but your documents do not cover it, so the agent politely declines")
    L += ["", "## How it did on the tests", "", "| Type of question | What it checks | Passed |", "|---|---|---|"]
    L += [f"| {t['label']} | {t['desc']} | {t['pass']} of {t['n']} |" for t in s["tests"]]
    L += ["", "## Improvement rounds"] + [f"- {j['label']}: {pc(j['rate'])}" + (" (" + "; ".join(j["changes"]) + ")" if j["changes"] else "") for j in s["journey"]]
    L += ["", "## What went wrong"]
    if not s["problems"]:
        L.append("- Nothing failed. Because the tests are auto-generated, this does not prove it is perfect.")
    for p in s["problems"]:
        L += [f"### {p['id']}: {p['title']}", f"- **Question:** {p['question']}", f"- **Should have said:** {p['expected']}", f"- **Actually said:** {p['got']}",
              f"- **Why:** {p['explain']}", f"- **Suggested fix:** {p['fix']}", ""]
    L += ["## What to do next"] + [f"{i+1}. {n}" for i, n in enumerate(s["next"])]
    return "\n".join(L) + "\n"
