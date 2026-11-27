"""Chunking + BM25 retrieval with an IDF-weighted *coverage* signal used as a grounding gate."""
import math, difflib
from collections import Counter
from dataclasses import dataclass
from .textutil import content_terms, split_sentences


@dataclass
class Chunk:
    id: str
    doc: str
    heading: str
    sents: list          # [(heading, sentence)]
    text: str


@dataclass
class Hit:
    chunk: Chunk
    score: float
    coverage: float


def doc_units(doc):
    """-> list of (heading, sentence)."""
    if doc.kind == "csv":
        return [("", "; ".join(f"{k}: {v}" for k, v in r.items())) for r in doc.rows]
    units, heading = [], ""
    for line in doc.text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            heading = s.lstrip("#").strip()
            continue
        for sent in split_sentences(s):
            units.append((heading, sent))
    return units


def _mk(doc, idx, cur):
    text = " ".join(f"{h}: {s}" if h else s for h, s in cur)
    if doc.title:
        text = f"{doc.title}. {text}"          # document title is searchable too
    return Chunk(f"{doc.name}#{idx}", doc.name, cur[0][0], list(cur), text)


def chunk_docs(docs, chunk_size=120, overlap=20):
    chunks = []
    for doc in docs:
        units = doc_units(doc)
        if doc.kind == "csv":
            chunks += [_mk(doc, i, [u]) for i, u in enumerate(units)]
            continue
        cur, words, idx, fresh = [], 0, 0, False
        for u in units:
            w = len(u[1].split())
            if cur and fresh and words + w > chunk_size:
                chunks.append(_mk(doc, idx, cur)); idx += 1
                keep, ow = [], 0
                for x in reversed(cur):
                    xw = len(x[1].split())
                    if ow + xw > overlap:
                        break
                    keep.insert(0, x); ow += xw
                cur, words, fresh = keep, ow, False
            cur.append(u); words += w; fresh = True
        if cur and fresh:
            chunks.append(_mk(doc, idx, cur))
    return chunks


class Index:
    def __init__(self, chunks, k1=1.5, b=0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.tf = [Counter(content_terms(c.text)) for c in chunks]
        self.sets = [set(t) for t in self.tf]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1
        self.df = Counter()
        for s in self.sets:
            self.df.update(s)
        self.N = len(chunks)
        self.vocab = sorted(self.df)

    def idf(self, t):
        df = self.df.get(t, 0)
        return math.log(1 + (self.N - df + 0.5) / (df + 0.5))

    def qterms(self, query, fuzzy=False):
        terms = list(dict.fromkeys(content_terms(query)))
        if fuzzy:
            fixed = []
            for t in terms:
                if t not in self.df and len(t) >= 5 and not t[0].isdigit():
                    m = difflib.get_close_matches(t, self.vocab, n=1, cutoff=0.8)
                    t = m[0] if m else t
                fixed.append(t)
            terms = list(dict.fromkeys(fixed))
        return terms

    def overlap(self, qterms, termset):
        den = sum(self.idf(t) for t in qterms)
        return (sum(self.idf(t) for t in qterms if t in termset) / den) if den else 0.0

    def search(self, query, k=4, fuzzy=False):
        q = self.qterms(query, fuzzy)
        hits = []
        for i, c in enumerate(self.chunks):
            tf, L = self.tf[i], self.len[i]
            s = 0.0
            for t in q:
                f = tf.get(t, 0)
                if f:
                    s += self.idf(t) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * L / self.avg))
            if s > 0:
                hits.append(Hit(c, s, self.overlap(q, self.sets[i])))
        hits.sort(key=lambda h: (-h.score, -h.coverage))
        return hits[:k]
