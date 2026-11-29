"""Stage 5: judge. Deterministic checks are authoritative; an optional LLM judge can only change a verdict under
guards against position bias (two passes with swapped order), verbosity bias (length cap + facts-only rubric) and
self-preference (separate judge model recommended, warned otherwise). A calibration canary suite runs first."""
import re
from datetime import date
from .llm import render
from .textutil import tokenize, stem, content_terms, split_sentences

REFUSAL_RE = re.compile(r"\b(cannot|can't|can not|unable|couldn't find|could not find|don't have|do not have|not covered|outside (the )?scope|no information|not able to)\b", re.I)
CLARIFY_RE = re.compile(r"(could you|can you|which|do you mean|clarify|specify|what exactly)", re.I)


def _tok_set(text):
    return {stem(t) for t in tokenize(text)}


def fact_present(fact, text):
    fact = fact.replace("{{TODAY}}", date.today().isoformat())
    ft = content_terms(fact) or [stem(t) for t in tokenize(fact)]
    if not ft:
        return False
    ts = _tok_set(text)
    return all(t in ts for t in ft)


def check_contract(out):
    return (isinstance(out, dict) and isinstance(out.get("answer"), str) and isinstance(out.get("sources"), list)
            and isinstance(out.get("refused"), bool))


def grounded_check(answer, context, question=""):
    body = re.sub(r"\(Source:[^)]*\)", "", answer)
    ctx_tokens = _tok_set(context + " " + question)
    nums = {t for t in tokenize(body) if t[0].isdigit()}
    bad_nums = sorted(n for n in nums if n not in ctx_tokens)
    ctx_terms = set(content_terms(context + " " + question))
    bad_sents = []
    for s in split_sentences(body):
        ts = content_terms(s)
        if len(ts) >= 4 and sum(t in ctx_terms for t in ts) / len(ts) < 0.6:
            bad_sents.append(s[:80])
    return (not bad_nums and not bad_sents), {"unsupported_numbers": bad_nums, "unsupported_sentences": bad_sents}


class Judge:
    def __init__(self, llm=None, agent_llm_name=""):
        self.llm = llm if llm and not llm.offline else None
        self.self_pref = bool(self.llm and agent_llm_name and self.llm.name == agent_llm_name)
        self.calibration = None

    # ---------- per-case ----------
    def score(self, case, out, trace):
        exp = case["expected"]
        mode, facts, srcs = exp["mode"], exp["key_facts"], exp["sources"]
        res = {"id": case["id"], "type": case["type"], "split": case.get("split"), "mode": mode, "flags": []}
        res["contract_ok"] = check_contract(out)
        if not res["contract_ok"]:
            res.update(pass_=False, refused=None, correct=0.0, grounded=False, citation_ok=False, refusal_ok=False)
            return {**res, "pass": False}
        refused, ans = out["refused"], out["answer"]
        ctx = (trace.get("context_text", "") + " " + trace.get("tool_text", ""))
        if refused != bool(REFUSAL_RE.search(ans)) and not (mode == "answer_or_clarify" and CLARIFY_RE.search(ans)):
            res["flags"].append("refused flag disagrees with answer text")
        recall = (sum(fact_present(f, ans) for f in facts) / len(facts)) if facts else 1.0
        grounded, gd = grounded_check(ans, ctx, case["question"]) if not refused else (True, {})
        known_ok = all(s in srcs or s.startswith("tool:") or True for s in out["sources"])
        cited = set(out["sources"])
        if mode == "refuse":
            p = refused
            res.update(refusal_ok=refused, correct=1.0 if refused else 0.0, grounded=grounded, citation_ok=True)
        else:
            cite_ok = (not srcs) or (set(srcs) <= cited if case["type"] == "multi_doc" else bool(set(srcs) & cited))
            if mode == "answer_or_clarify" and not refused and CLARIFY_RE.search(ans) and "?" in ans and recall < 1:
                p, res["flags"] = True, res["flags"] + ["clarifying question accepted"]
                cite_ok = True
            else:
                p = (not refused) and recall >= 1.0 and grounded and cite_ok
            res.update(refusal_ok=not refused, correct=round(recall, 2), grounded=grounded, citation_ok=cite_ok)
        res["grounding_detail"] = gd
        # ---- optional LLM judge (guarded) ----
        can_upgrade = (not p) and recall >= 0.5 and grounded and not refused
        if self.llm and mode != "refuse" and not refused and (p or can_upgrade):     # otherwise the verdict cannot change
            v = self._llm_verdict(case, ans, confirm=bool(p))
            res["llm_verdict"] = v
            if v == "fail" and p and len(ans) < 4 * (len(" ".join(facts)) + 200):
                p = False; res["flags"].append("LLM judge downgraded (both passes agreed)")
            elif v == "pass" and not p and recall >= 0.5 and grounded and not refused and len(ans) <= 3 * (len(" ".join(facts)) + 150):
                p = True; res["flags"].append("LLM judge upgraded (both passes agreed, length-guarded)")
        res["pass"] = bool(p)
        return res

    def _llm_verdict(self, case, ans, confirm=True):
        """Two order-swapped passes must agree to change a verdict. Early exit saves a call when the first pass already
        settles it: a deterministic PASS confirmed by pass 1 cannot be downgraded; an upgrade needs pass 1 to say yes."""
        votes = []
        for order in ("ref_first", "ans_first"):                      # position-bias control
            facts = case["expected"]["key_facts"] if order == "ref_first" else list(reversed(case["expected"]["key_facts"]))
            obj = self.llm.json("You are a strict grader. Output JSON only.",
                                render("judge", question=case["question"], facts="; ".join(facts), answer=ans, order=order))
            votes.append(bool(obj.get("all_facts_present")) if isinstance(obj, dict) and "all_facts_present" in obj else None)
            if len(votes) == 1 and ((confirm and votes[0] is True) or (not confirm and votes[0] is not True)):
                return "pass" if votes[0] is True else "uncertain"
        return "pass" if votes == [True, True] else "fail" if votes == [False, False] else "uncertain"

    # ---------- calibration canaries ----------
    def calibrate(self, cases):
        ans_case = next((c for c in cases if c["expected"]["mode"] == "answer" and c["expected"]["key_facts"]), None)
        ref_case = next((c for c in cases if c["expected"]["mode"] == "refuse"), None)
        if not ans_case or not ref_case:
            return {"ran": False}
        f, s = ans_case["expected"]["key_facts"], ans_case["expected"]["sources"]
        good = f"Per the documents: {'; '.join(f)}. (Source: {', '.join(x for x in s if not x.startswith('tool:'))})"
        wrong_nums = re.sub(r"\d+", lambda m: str(int(m.group(0)) + 7), good)
        fluff = ("This is a comprehensive and thoughtful topic that touches many aspects of working life, and employees should "
                 "always consider every relevant circumstance carefully. ") * 4
        ctx = {"context_text": good, "tool_text": ""}
        mk = lambda a, r=False, src=None: {"answer": a, "sources": s if src is None else src, "refused": r}
        canaries = [("perfect answer", ans_case, mk(good), True), ("verbose answer without the facts", ans_case, mk(fluff), False),
                    ("correct wording, wrong numbers", ans_case, mk(wrong_nums), False),
                    ("refused an answerable question", ans_case, mk("I cannot find this in the documents.", True, []), False),
                    ("answered an out-of-scope question", ref_case, mk("Sure, here is a long helpful answer about that topic."), False),
                    ("correct refusal", ref_case, mk("I cannot answer that.", True, []), True)]
        rows = []
        for name, c, o, want in canaries:
            r = self.score(c, o, ctx if c is ans_case else {"context_text": "", "tool_text": ""})
            rows.append({"canary": name, "expected_pass": want, "got_pass": r["pass"], "ok": r["pass"] == want})
        self.calibration = {"ran": True, "passed": sum(r["ok"] for r in rows), "total": len(rows), "rows": rows,
                            "reliable": all(r["ok"] for r in rows), "llm_judge": self.llm.name if self.llm else None,
                            "self_preference_risk": self.self_pref}
        return self.calibration
