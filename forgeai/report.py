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
          "- Offline mode answers extractively and its generated questions are lexically close to the source sentences, so scores are optimistic. Re-run with an LLM (`--llm ollama:<model>`) for realistic paraphrase." if llm.offline else
          f"- Agent/eval/judge models: {llm.name} / {judge_llm.name if judge_llm else '-'}. Small models vary run to run; re-run for variance.",
          "- Weather tool (if attached) is not evaluated: its output is non-deterministic.",
          "- Fixes were tuned on dev cases only; holdout guards against overfitting but with so few cases it is a weak guard.", "",
          f"## Run budget", f"- {budget.summary()}"]
    return "\n".join(x for x in L if x is not None) + "\n"
