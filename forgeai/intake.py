"""Stage 1+2: intake interviewer (<=5 questions) and groundability guard."""
import json, re
from .llm import render
from .retrieval import chunk_docs, Index, doc_units
from .textutil import content_terms, STOP, GENERIC, split_sentences
from collections import Counter
from .tools import REGISTRY

MAX_QUESTIONS = 5
DEFAULT_REFUSE = ["legal advice", "medical advice", "questions unrelated to the provided documents",
                  "personal data of individual people"]


# ---------------- folder inspection ----------------
def inspect_folder(docs):
    out = []
    for d in docs:
        heads = [h for h, _ in doc_units(d) if h]
        heads = list(dict.fromkeys(heads))
        terms = Counter(t for t in content_terms(d.text) if not t[0].isdigit() and len(t) > 3)
        out.append({"file": d.name, "kind": d.kind, "title": d.title, "words": len(d.text.split()),
                    "headings": heads[:12], "columns": d.columns, "rows": len(d.rows),
                    "top_terms": [t for t, _ in terms.most_common(8)]})
    return out


# ---------------- brief analysis ----------------
def extract_audience(brief):
    m = re.search(r"\bfor\s+((?:[\w\-]+\s+){0,3}[\w\-]+?)(?=\s*[:,.;]|\s+(?:that|who|which|and|including|covering|with|to|on|about)\b|$)",
                  brief, re.I)
    return m.group(1).strip() if m else ""


def extract_topics_heuristic(brief, audience=""):
    aud = {w.lower() for w in re.findall(r"[A-Za-z]+", audience)}
    text = re.sub(r"\([^)]*\)", " ", brief)
    runs, seen = [], set()
    for clause in re.split(r"[.;:,!?()\u2014]| - ", text):
        words = re.findall(r"[A-Za-z][A-Za-z'\-]*|\d+", clause)
        run = []
        for i, w in enumerate(words):
            lw = w.lower()
            if lw == "of" and run and i + 1 < len(words) and words[i + 1].lower() not in STOP | GENERIC:
                run.append(w); continue
            if lw in STOP or lw in GENERIC:
                if run: runs.append(run); run = []
                continue
            run.append(w)
        if run: runs.append(run)
    topics = []
    for r in runs:
        if all(w.lower() in aud for w in r):
            continue
        if len(r) == 1 and len(r[0]) < 5:
            continue
        key = frozenset(content_terms(" ".join(r)))
        if not key or key in seen:
            continue
        seen.add(key)
        topics.append(" ".join(r).lower())
    return topics[:8]


def extract_topics(brief, audience, llm):
    if llm and not llm.offline:
        obj = llm.json("You extract requirements from briefs. Output JSON only.",
                       render("topics", brief=brief))
        if isinstance(obj, dict) and isinstance(obj.get("topics"), list):
            t = [str(x).strip().lower() for x in obj["topics"] if str(x).strip()]
            if t:
                return t[:8], "llm"
    return extract_topics_heuristic(brief, audience), "heuristic"


# ---------------- groundability guard (deterministic; authoritative) ----------------
def assess_groundability(topics, docs):
    index = Index(chunk_docs(docs, 120, 20))
    res = []
    for t in topics:
        terms = list(dict.fromkeys(content_terms(t)))
        best, best_doc = 0.0, None
        ev = {}
        for i, c in enumerate(index.chunks):
            cov = index.overlap(terms, index.sets[i])
            if cov > best:
                best, best_doc = cov, c.doc
            if cov > 0:
                ev[c.doc] = max(ev.get(c.doc, 0), cov)
        status = "supported" if best >= 0.6 else "partial" if best >= 0.3 else "unsupported"
        res.append({"topic": t, "coverage": round(best, 2), "status": status,
                    "evidence": [d for d, _ in sorted(ev.items(), key=lambda x: -x[1])[:2]]})
    gaps = [r["topic"] for r in res if r["status"] == "unsupported"]
    partial = [r["topic"] for r in res if r["status"] == "partial"]
    supported = [r["topic"] for r in res if r["status"] == "supported"]
    verdict = "blocked" if (res and not supported and not partial) else "gaps_flagged" if (gaps or partial) else "ok"
    return {"topics": res, "gaps": gaps, "partial": partial, "supported": supported, "verdict": verdict}


# ---------------- interview ----------------
def plan_questions(brief, audience, summary, ground, llm):
    qs = []
    if ground["gaps"] or ground["partial"]:
        g = ground["gaps"] + ground["partial"]
        qs.append({"key": "gap", "default": "refuse",
                   "question": f"Your brief asks about {', '.join(g)}, but the documents do not (fully) cover this. "
                               f"I will make the agent refuse these explicitly rather than guess. OK? "
                               f"[Enter = refuse / type 'abort' to stop and add documents]"})
    heads = [h for f in summary for h in f["headings"]][:8] or [t for f in summary for t in f["top_terms"]][:6]
    qs.append({"key": "must_answer", "default": "",
               "question": f"The documents cover: {', '.join(heads)}. Which topics MUST the agent answer well? (comma list; Enter = all supported)"})
    qs.append({"key": "must_refuse", "default": "",
               "question": "Which topics must it REFUSE (e.g. legal advice, other people's data)? (comma list; Enter = sensible defaults)"})
    if not audience:
        qs.append({"key": "audience", "default": "", "question": "Who will be asking the questions (audience)?"})
    qs.append({"key": "tone", "default": "", "question": "What tone should it use (formal / friendly / terse)?"})
    return qs[:MAX_QUESTIONS]


def run_interview(questions, answers=None, interactive=False):
    answers, asked = dict(answers or {}), []
    for q in questions[:MAX_QUESTIONS]:
        if q["key"] in answers:
            a = answers[q["key"]]
        elif interactive:
            a = input(f"\n[ForgeAI] {q['question']}\n> ").strip()
        else:
            a = ""
        a = a or q["default"]
        asked.append({"key": q["key"], "question": q["question"], "answer": a})
    return asked


def _split_list(s):
    return [x.strip().lower() for x in re.split(r"[,;\n]", s or "") if x.strip()]


def build_requirements(brief, docs, llm, answers=None, interactive=False):
    summary = inspect_folder(docs)
    audience = extract_audience(brief)
    topics, topic_src = extract_topics(brief, audience, llm)
    caps = [t for t in topics if any(re.search(REGISTRY[n].brief_pattern, t, re.I) for n in ("calculator", "current_date", "open_meteo"))]
    topics = [t for t in topics if t not in caps]          # capabilities are served by tools, not by documents
    ground = assess_groundability(topics, docs)
    questions = plan_questions(brief, audience, summary, ground, llm)
    asked = run_interview(questions, answers, interactive)
    ans = {a["key"]: a["answer"] for a in asked}

    aborted = "abort" in (ans.get("gap") or "").lower()
    scope = re.sub(r"^\s*I need (an|a)\s+", "", brief.strip(), flags=re.I)
    tone = ans.get("tone") or "clear, professional and concise"
    audience = ans.get("audience") or audience or "general staff"
    must_answer = _split_list(ans.get("must_answer")) or (ground["supported"] + ground["partial"])
    if len(must_answer) < 3:
        must_answer += [h.lower() for f in summary for h in f["headings"]][:6 - len(must_answer)]
    must_answer = list(dict.fromkeys(must_answer))
    must_refuse = _split_list(ans.get("must_refuse")) + ground["gaps"] + DEFAULT_REFUSE
    must_refuse = list(dict.fromkeys(must_refuse))

    if llm and not llm.offline:     # let the model polish prose fields only; lists/grounding stay deterministic
        obj = llm.json("You write requirements documents. Output JSON only.",
                       render("requirements", brief=brief, audience=audience, tone=tone,
                              topics=json.dumps(must_answer), folder=json.dumps(summary)[:3000]))
        if isinstance(obj, dict):
            if isinstance(obj.get("scope"), str) and 10 < len(obj["scope"]) < 600: scope = obj["scope"]
            if isinstance(obj.get("tone"), str) and 3 < len(obj["tone"]) < 200 and not ans.get("tone"): tone = obj["tone"]

    return {"brief": brief, "scope": scope, "audience": audience, "tone": tone,
            "must_answer_topics": must_answer, "must_refuse_topics": must_refuse,
            "capabilities_from_brief": caps, "folder_summary": summary,
            "groundability": {**ground, "verdict": "blocked" if aborted else ground["verdict"],
                              "topic_extraction": topic_src,
                              "policy": "unsupported topics are NOT must-answer; they become must-refuse and are tested as refusals"},
            "interview": asked}


def requirements_markdown(r):
    L = ["# Requirements", "", f"**Brief:** {r['brief']}", "", f"- **Scope:** {r['scope']}", f"- **Audience:** {r['audience']}",
         f"- **Tone:** {r['tone']}", "", "## Must-answer topics"] + [f"- {t}" for t in r["must_answer_topics"]]
    L += ["", "## Must-refuse topics"] + [f"- {t}" for t in r["must_refuse_topics"]]
    g = r["groundability"]
    L += ["", f"## Groundability check (verdict: **{g['verdict']}**)", "", "| topic | best coverage | status | evidence |", "|---|---|---|---|"]
    L += [f"| {t['topic']} | {t['coverage']} | {t['status']} | {', '.join(t['evidence']) or '-'} |" for t in g["topics"]]
    L += ["", f"_{g['policy']}_", "", "## Interview"]
    for a in r["interview"]:
        L += [f"- **Q:** {a['question']}", f"  - **A:** {a['answer'] or '(no answer - default used)'}"]
    L += ["", "## Document folder"]
    for f in r["folder_summary"]:
        L.append(f"- `{f['file']}` ({f['kind']}, {f['words']} words): {', '.join(f['headings'][:6]) or ', '.join(f['columns'])}")
    return "\n".join(L) + "\n"
