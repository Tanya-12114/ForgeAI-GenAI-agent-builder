"""Stage 6: critic-optimizer. Run evals -> classify failures -> targeted fixes -> re-run (max 3 iterations).
Classification is deterministic (authoritative). Retrieval/gate parameters are tuned by *simulation* on dev failures
only; holdout cases are scored every iteration but never used for diagnosis."""
import copy, itertools, json
from pathlib import Path
from .agent import Agent
from .generator import assemble_prompt
from .judge import fact_present
from .retrieval import chunk_docs, Index
from .llm import BudgetExceeded
from .textutil import wilson

CATS = ["retrieval_miss", "prompt_defect", "hallucination", "wrong_refusal"]


# ---------------- evaluation ----------------
def run_evals(agent, judge, cases, label=""):
    rows = []
    for i, c in enumerate(cases, 1):
        if i == 1 or i % 6 == 0 or i == len(cases):
            print(f"[ForgeAI]   {label or 'eval'}: case {i}/{len(cases)}", flush=True)
        try:
            out, trace = agent.ask(c["question"])
        except BudgetExceeded:
            raise
        except Exception as e:
            out, trace = None, {"error": str(e), "context_text": "", "tool_text": ""}
        r = judge.score(c, out, trace)
        r.update(question=c["question"], answer=(out or {}).get("answer", ""), sources=(out or {}).get("sources", []),
                 gate=trace.get("gate"), best_coverage=trace.get("best_coverage"), retrieved=[x["id"] for x in trace.get("retrieved", [])],
                 tools_called=[t["name"] for t in trace.get("tools", [])], _ctx=trace.get("context_text", "") + " " + trace.get("tool_text", ""))
        rows.append(r)
    return rows


def summarize(rows, cases):
    def rate(sel):
        n = len(sel); p = sum(r["pass"] for r in sel)
        return {"n": n, "pass": p, "rate": round(p / n, 3) if n else None, "ci95": list(wilson(p, n))}
    by_type = {t: rate([r for r in rows if r["type"] == t]) for t in sorted({r["type"] for r in rows})}
    refuse = [r for r in rows if r["mode"] == "refuse"]
    ans = [r for r in rows if r["mode"] != "refuse"]
    return {"overall": rate(rows), "dev": rate([r for r in rows if r["split"] == "dev"]),
            "holdout": rate([r for r in rows if r["split"] == "holdout"]), "by_type": by_type,
            "refusal_correct_rate": round(sum(r["pass"] for r in refuse) / len(refuse), 3) if refuse else None,
            "answer_pass_rate": round(sum(r["pass"] for r in ans) / len(ans), 3) if ans else None,
            "mean_fact_recall": round(sum(r["correct"] for r in ans) / len(ans), 3) if ans else None,
            "grounded_rate": round(sum(bool(r["grounded"]) for r in ans) / len(ans), 3) if ans else None}


# ---------------- failure classification ----------------
def classify(case, r):
    mode, facts = case["expected"]["mode"], case["expected"]["key_facts"]
    if not r["contract_ok"]:
        return "prompt_defect", "contract", "output violated the JSON output contract"
    if mode == "refuse":
        return "hallucination", "answered_oos", "answered an out-of-scope/unsupported question instead of refusing"
    in_ctx = all(fact_present(f, r["_ctx"]) for f in facts) if facts else True
    refused = r["refusal_ok"] is False
    if refused:
        if not in_ctx:
            return "retrieval_miss", "refused_no_passage", "refused because the supporting passage was not retrieved"
        return "wrong_refusal", "refused_with_passage", "refused although the supporting passage was retrieved (gate/prompt too strict)"
    if case["type"] == "multi_doc" and in_ctx and len(set(case["expected"]["sources"]) & set(r["sources"])) < len(case["expected"]["sources"]):
        return "prompt_defect", "multi_source_missing", "multi-document question answered from fewer sources than required"
    if r["correct"] < 1:
        if not in_ctx:
            return "retrieval_miss", "answered_no_passage", "answer lacks key facts because the supporting passage was not retrieved"
        if not r["grounded"]:
            return "hallucination", "ungrounded", "answer contains claims/numbers not supported by the context"
        return "prompt_defect", "facts_omitted", "supporting passage was retrieved but the answer omitted or misstated key facts"
    if not r["grounded"]:
        return "hallucination", "ungrounded", "answer has facts but also unsupported claims"
    if not r["citation_ok"]:
        n = len(case["expected"]["sources"])
        return "prompt_defect", ("multi_source_missing" if n > 1 else "citation"), "required source(s) not cited"
    return "prompt_defect", "other", "failed for an unclassified reason"


# ---------------- simulation for retrieval + gate tuning (cheap, no LLM) ----------------
def _simulate(cases, docs, p):
    idx = Index(chunk_docs(docs, p["chunk_size"], p["overlap"]))
    per = []
    for c in cases:
        hits = idx.search(c["question"], p["top_k"], p["fuzzy"])
        best = max((h.coverage for h in hits), default=0.0)
        text = " ".join(h.chunk.text for h in hits)
        ok_ret = all(fact_present(f, text) for f in c["expected"]["key_facts"])
        per.append((c["id"], c["expected"]["mode"], best, ok_ret))
    return per


def _score_gate(per, thr):
    ok = {}
    for cid, mode, best, ret in per:
        ok[cid] = (best < thr) if mode == "refuse" else (best >= thr and ret)
    return ok


def tune(cases, docs, cur, allowed):
    cases = [c for c in cases if c["type"] in ("answerable", "multi_doc", "out_of_scope") or c.get("subtype") in ("typo", "false_premise", "ambiguous_short")]
    grid = {"chunk_size": [cur["chunk_size"]], "overlap": [cur["overlap"]], "top_k": [cur["top_k"]], "fuzzy": [cur["fuzzy"]]}
    if "retrieval" in allowed:
        grid = {"chunk_size": [80, 120, 180, 250], "overlap": [20, 40], "top_k": [3, 4, 6, 8], "fuzzy": [False, True]}
    thrs = [round(x * 0.05, 2) for x in range(4, 17)] if "gate" in allowed else [cur["min_coverage"]]
    base = _score_gate(_simulate(cases, docs, cur), cur["min_coverage"])
    best_key, best_p, best_ok = (sum(base.values()), 0, -cur["top_k"]), dict(cur), base
    for cs, ov, k, fz in itertools.product(*grid.values()):
        p = {**cur, "chunk_size": cs, "overlap": ov, "top_k": k, "fuzzy": fz}
        per = _simulate(cases, docs, p)
        for th in thrs:
            ok = _score_gate(per, th)
            changes = sum(p[x] != cur[x] for x in ("chunk_size", "overlap", "top_k", "fuzzy")) + (th != cur["min_coverage"])
            key = (sum(ok.values()), -changes, -k)
            if key > best_key:
                best_key, best_p, best_ok = key, {**p, "min_coverage": th}, ok
    return best_p, base, best_ok


# ---------------- fixes ----------------
RULES = {
    "answer_if_supported": ("refusal", "If the CONTEXT contains the answer, you MUST answer it; refuse only when the context truly lacks it."),
    "strict_grounding": ("grounding", "Do not add any fact, number or example that is not literally in the context; if unsure, leave it out."),
    "refuse_oos": ("refusal", "Questions about topics not present in the context (even if plausible for this domain) must be refused with refused=true."),
    "complete_answer": ("grounding", "Give a complete answer: include every figure, limit and condition from the context that is relevant to the question."),
    "multi_source": ("grounding", "When a question concerns several documents, answer from EACH relevant document and cite all of them."),
    "format": ("grounding", "Always reply with the exact JSON object from OUTPUT FORMAT - no extra prose."),
}


def _add_rule(d, rid, it, reason):
    if any(r["id"] == rid for r in d["prompt_sections"]["rules"]):
        return None
    sec, text = RULES[rid]
    d["prompt_sections"]["rules"].append({"id": rid, "section": sec, "text": text, "added_in_iteration": it, "reason": reason})
    return {"kind": "prompt_rule", "path": f"prompt_sections.rules[{rid}]", "old": None, "new": text}


def propose_fixes(d, fails, docs, dev_cases, it):
    """fails: list of (case, result, category, sub, why). Returns (new_definition, change_log)."""
    nd, changes = copy.deepcopy(d), []
    by = {}
    for f in fails: by.setdefault(f[2], []).append(f)
    ids = lambda cat, subs=None: [f[0]["id"] for f in by.get(cat, []) if subs is None or f[3] in subs]

    allowed = set()
    if by.get("retrieval_miss"): allowed.add("retrieval")
    if by.get("wrong_refusal") or ids("hallucination", ["answered_oos"]): allowed.add("gate")
    if allowed:
        new, base, after = tune(dev_cases, docs, d["retrieval"], allowed)
        fixed = [cid for cid in after if after[cid] and not base[cid]]
        broken = [cid for cid in after if base[cid] and not after[cid]]
        for key in ("chunk_size", "overlap", "top_k", "fuzzy", "min_coverage"):
            if new[key] != d["retrieval"][key]:
                cat = "retrieval_miss" if key != "min_coverage" else ("wrong_refusal/hallucination")
                changes.append({"kind": "retrieval_param", "path": f"retrieval.{key}", "old": d["retrieval"][key], "new": new[key],
                                "category": cat, "why": f"simulation on dev cases: {sum(base.values())}->{sum(after.values())} predicted passes",
                                "addresses": fixed, "predicted_regressions": broken})
                nd["retrieval"][key] = new[key]
    if by.get("wrong_refusal"):
        c = _add_rule(nd, "answer_if_supported", it, "wrong refusals")
        if c: changes.append({**c, "category": "wrong_refusal", "why": "model refused though passage was retrieved", "addresses": ids("wrong_refusal")})
    if ids("hallucination", ["answered_oos"]):
        c = _add_rule(nd, "refuse_oos", it, "answered OOS")
        if c: changes.append({**c, "category": "hallucination", "why": "agent answered unsupported questions", "addresses": ids("hallucination", ["answered_oos"])})
    if ids("hallucination", ["ungrounded"]):
        c = _add_rule(nd, "strict_grounding", it, "ungrounded claims")
        if c: changes.append({**c, "category": "hallucination", "why": "answers had unsupported claims", "addresses": ids("hallucination", ["ungrounded"])})
    if ids("prompt_defect", ["multi_source_missing"]):
        nd["runtime"]["multi_source"] = True
        changes.append({"kind": "runtime", "path": "runtime.multi_source", "old": d["runtime"]["multi_source"], "new": True,
                        "category": "prompt_defect", "why": "multi-document answers cited/used only one source", "addresses": ids("prompt_defect", ["multi_source_missing"])})
        c = _add_rule(nd, "multi_source", it, "multi-source")
        if c: changes.append({**c, "category": "prompt_defect", "why": "multi-document answers used one source", "addresses": ids("prompt_defect", ["multi_source_missing"])})
    if ids("prompt_defect", ["facts_omitted"]):
        old = nd["runtime"]["max_sentences"]
        if old < 5:
            nd["runtime"]["max_sentences"] = old + 1
            changes.append({"kind": "runtime", "path": "runtime.max_sentences", "old": old, "new": old + 1, "category": "prompt_defect",
                            "why": "retrieved passage had the facts but the answer dropped them", "addresses": ids("prompt_defect", ["facts_omitted"])})
        c = _add_rule(nd, "complete_answer", it, "omitted facts")
        if c: changes.append({**c, "category": "prompt_defect", "why": "answers omitted facts present in context", "addresses": ids("prompt_defect", ["facts_omitted"])})
    if ids("prompt_defect", ["contract"]):
        c = _add_rule(nd, "format", it, "contract")
        if c: changes.append({**c, "category": "prompt_defect", "why": "output violated JSON contract", "addresses": ids("prompt_defect", ["contract"])})
    nd["system_prompt"] = assemble_prompt(nd)
    return nd, changes


# ---------------- loop ----------------
def optimize(defn, agent_dir, cases, llm, judge, max_iters, out_dir):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    case_by = {c["id"]: c for c in cases}
    agent = Agent(defn, agent_dir, llm)
    history, stop = [], None

    def evaluate(d, label):
        a = Agent(d, agent_dir, llm)
        rows = run_evals(a, judge, cases, label)
        return rows, summarize(rows, cases)

    try:
        rows, summ = evaluate(defn, "baseline")
    except BudgetExceeded as e:
        return defn, [], f"budget exhausted before baseline: {e}", []
    history.append({"iteration": 0, "label": "baseline", "summary": summ, "changes": [], "failures": _fail_counts(rows, case_by)})
    _dump(out_dir, 0, rows, defn, None, case_by)
    cur, cur_rows, cur_sum = defn, rows, summ
    for it in range(1, max_iters + 1):
        dev_fail = [(case_by[r["id"]], r, *classify(case_by[r["id"]], r)) for r in cur_rows if not r["pass"] and r["split"] == "dev"]
        if not dev_fail:
            stop = "all dev cases pass - nothing left to fix"; break
        new, changes = propose_fixes(cur, dev_fail, agent.docs, [c for c in cases if c["split"] == "dev"], it)
        if not changes:
            stop = "no applicable targeted fix for the remaining dev failures"; break
        try:
            rows, summ = evaluate(new, f"iter{it}")
        except BudgetExceeded as e:
            stop = f"budget exhausted during iteration {it}: {e}"; break
        before = {r["id"]: r["pass"] for r in cur_rows}
        flips = {"fixed": [r["id"] for r in rows if r["pass"] and not before[r["id"]]],
                 "regressed": [r["id"] for r in rows if not r["pass"] and before[r["id"]]]}
        reverted = summ["dev"]["pass"] < cur_sum["dev"]["pass"]
        entry = {"iteration": it, "label": f"iter{it}", "summary": summ, "changes": changes, "reverted": reverted, "flips": flips,
                 "dev_failures_before": [{"id": f[0]["id"], "category": f[2], "sub": f[3], "why": f[4]} for f in dev_fail],
                 "score_before": {"dev": cur_sum["dev"]["rate"], "holdout": cur_sum["holdout"]["rate"], "overall": cur_sum["overall"]["rate"]},
                 "score_after": {"dev": summ["dev"]["rate"], "holdout": summ["holdout"]["rate"], "overall": summ["overall"]["rate"]},
                 "failures": _fail_counts(rows, case_by)}
        history.append(entry)
        _dump(out_dir, it, rows, new, changes, case_by)
        if reverted:
            stop = f"iteration {it} reduced the dev pass count; change set reverted and loop stopped"; break
        if not flips["fixed"]:
            cur, cur_rows, cur_sum = new, rows, summ
            stop = f"iteration {it} fixed no case - further identical fixes would not help; stopping early"; break
        cur, cur_rows, cur_sum = new, rows, summ
    else:
        stop = f"reached max iterations ({max_iters})"
    return cur, history, stop, cur_rows


def _fail_counts(rows, case_by):
    out = {c: 0 for c in CATS}
    for r in rows:
        if not r["pass"]:
            out[classify(case_by[r["id"]], r)[0]] += 1
    return out


def _dump(out_dir, it, rows, d, changes=None, case_by=None):
    for r in rows:
        if not r["pass"] and case_by:
            r["diagnosis"] = list(classify(case_by[r["id"]], r))
    clean = [{k: v for k, v in r.items() if k != "_ctx"} for r in rows]
    (out_dir / f"iter_{it}_results.json").write_text(json.dumps(clean, indent=2))
    (out_dir / f"agent_iter_{it}.json").write_text(json.dumps(d, indent=2))
    if changes is not None:
        (out_dir / f"iter_{it}_changes.json").write_text(json.dumps(changes, indent=2))
