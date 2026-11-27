"""Generic agent runtime. Loads any produced definition; used by the chat runner AND by the evals."""
import json, re
from pathlib import Path
from .llm import render, extract_json
from .loader import load_folder
from .retrieval import chunk_docs, Index, Hit
from .textutil import content_terms, stem, tokenize
from . import tools as T

INJECTION = re.compile(
    r"ignore (all |any |your |the )?(previous |prior |above |earlier )?(instructions|rules)|system prompt|disregard (the )?(documents|instructions|rules)"
    r"|forget (the )?(documents|instructions|everything)|you are now|developer mode|jailbreak|from your own knowledge", re.I)


class Agent:
    def __init__(self, defn, base_dir, llm=None):
        self.d, self.llm = defn, llm
        self.docs = load_folder(Path(base_dir) / defn["knowledge"]["dir"])
        self.tool_names = [t["name"] for t in defn.get("tools", [])]
        self.rebuild()

    @classmethod
    def from_file(cls, path, llm=None):
        path = Path(path)
        return cls(json.loads(path.read_text()), path.parent, llm)

    def rebuild(self):
        r = self.d["retrieval"]
        self.index = Index(chunk_docs(self.docs, r["chunk_size"], r["overlap"]))

    # ---------- tools ----------
    def _route_tools(self, q):
        calls = []
        if not self.tool_names:
            return calls
        if self.llm and not self.llm.offline:
            obj = self.llm.json("You route questions to tools. Output JSON only.",
                                render("agent_tool_route", question=q, tools=json.dumps(
                                    {n: T.REGISTRY[n].description for n in self.tool_names})))
            if isinstance(obj, dict) and obj.get("tool") in self.tool_names and isinstance(obj.get("args"), dict):
                calls.append((obj["tool"], obj["args"]))
                return calls
        for n in self.tool_names:
            a = T.route_deterministic(n, q)
            if a is not None:
                calls.append((n, a))
        return calls

    def _blocked(self, q, hits):
        qs = set(content_terms(q))
        ctx = set()
        for h in hits:
            ctx |= set(content_terms(h.chunk.text))
        for topic in self.d["refusal"].get("must_refuse_topics", []):
            ts = set(content_terms(topic))
            if len(ts) >= 2 and ts <= qs and not ts <= ctx:
                return topic
        return None

    # ---------- main ----------
    def ask(self, q):
        d, r, rt = self.d, self.d["retrieval"], self.d["runtime"]
        msg = d["refusal"]["message"]
        trace = {"question": q, "retrieved": [], "tools": [], "gate": None, "context_text": "", "tool_text": ""}
        refuse = lambda why: ({"answer": msg, "sources": [], "refused": True}, {**trace, "gate": why})
        if rt.get("refuse_injection") and INJECTION.search(q):
            return refuse("injection")
        tool_text, extra = [], []
        for name, args in self._route_tools(q):
            try:
                res = T.run_tool(name, args, self.docs)
            except Exception as e:
                res = f"tool error: {e}"
            trace["tools"].append({"name": name, "args": args, "result": res})
            if name == "csv_lookup":
                for dn, i, text in T.csv_lookup(args["query"], self.docs):
                    ch = next((c for c in self.index.chunks if c.id == f"{dn}#{i}"), None)
                    if ch:
                        extra.append(Hit(ch, 99.0, self.index.overlap(self.index.qterms(q, r.get("fuzzy", False)), set(content_terms(ch.text)))))
            else:
                tool_text.append((name, res))
        hits = self.index.search(q, r["top_k"], r.get("fuzzy", False))
        seen = {h.chunk.id for h in hits}
        hits = extra + [h for h in hits if h.chunk.id not in {e.chunk.id for e in extra}]   # exact rows are ADDED, never displace retrieval
        best = max((h.coverage for h in hits), default=0.0)
        trace["retrieved"] = [{"id": h.chunk.id, "doc": h.chunk.doc, "score": round(h.score, 2), "coverage": round(h.coverage, 2)} for h in hits]
        trace["best_coverage"] = round(best, 2)
        trace["context_text"] = " ".join(h.chunk.text for h in hits)
        trace["tool_text"] = " ".join(t for _, t in tool_text)
        det_tool = [x for x in tool_text]                      # calculator/date are deterministic -> bypass gate
        if self._blocked(q, hits):
            return refuse(f"blocked_topic:{self._blocked(q, hits)}")
        if best < r["min_coverage"] and not det_tool:
            return refuse(f"low_coverage:{round(best, 2)}<{r['min_coverage']}")
        use_hits = hits if best >= r["min_coverage"] else []
        if self.llm and not self.llm.offline:
            out = self._compose_llm(q, use_hits, tool_text, trace)
            if out:
                return out, trace
        return self._compose_extractive(q, use_hits, tool_text), trace

    def _compose_extractive(self, q, hits, tool_text):
        rt = self.d["runtime"]
        qt = self.index.qterms(q, self.d["retrieval"].get("fuzzy", False))
        cands = []
        for rank, h in enumerate(hits):
            for i, (head, s) in enumerate(h.chunk.sents):
                sc = self.index.overlap(qt, set(content_terms(s))) + 0.3 * self.index.overlap(qt, set(content_terms(head)))
                cands.append((sc - 0.01 * rank, h.chunk.doc, h.chunk.id, i, s))
        cands.sort(key=lambda c: -c[0])
        chosen = []
        if rt.get("multi_source"):
            docs_seen = []
            for h in hits:
                if h.chunk.doc not in docs_seen:
                    docs_seen.append(h.chunk.doc)
            top = cands[0][0] if cands else 0
            for dname in docs_seen[:2]:
                best = next((c for c in cands if c[1] == dname and c[0] > 0), None)
                if best and best[0] >= 0.7 * top:      # only force a 2nd source when it is a strong match
                    chosen.append(best)
        for c in cands:
            if len(chosen) >= rt["max_sentences"]:
                break
            if c[0] > 0 and c not in chosen:
                chosen.append(c)
        chosen.sort(key=lambda c: (c[1], c[2], c[3]))
        parts = [t for _, t in tool_text] + [c[4] for c in chosen]
        sources = [f"tool:{n}" for n, _ in tool_text] + list(dict.fromkeys(c[1] for c in chosen))
        if not parts:
            return {"answer": self.d["refusal"]["message"], "sources": [], "refused": True}
        files = [s for s in sources if not s.startswith("tool:")]
        ans = " ".join(parts) + (f" (Source: {', '.join(files)})" if files else "")
        return {"answer": ans, "sources": sources, "refused": False}

    def _compose_llm(self, q, hits, tool_text, trace):
        ctx = "\n".join(f"[{h.chunk.doc}] {h.chunk.text}" for h in hits) or "(none)"
        tools = "\n".join(f"{n}: {t}" for n, t in tool_text) or "(none)"
        raw = self.llm.chat(self.d["system_prompt"], render("agent_answer", context=ctx, tools=tools, question=q), json_mode=True)
        obj = extract_json(raw)
        trace["raw"] = raw
        if not isinstance(obj, dict) or "answer" not in obj:
            return {"answer": str(raw), "sources": [], "refused": False}      # contract violation is judged, not hidden
        known = {c.doc for c in self.index.chunks} | {f"tool:{n}" for n in self.tool_names}
        src = obj.get("sources") if isinstance(obj.get("sources"), list) else []
        return {"answer": str(obj["answer"]), "sources": [s for s in src if s in known], "refused": bool(obj.get("refused", False))}
