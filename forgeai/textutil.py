"""Tokenisation, stemming and sentence splitting shared by every stage."""
import re

STOP = set("""a an the of in on at to for from by with and or but if then than that this these those is are was were be
been being am do does did done have has had having i you he she it its we they me my your our their them us what which
who whom whose when where why how can could should would will shall may might must not no yes any some all each every
there here also about into over under per as so such very more most much many other another own same just only up out
off again further once between both during before after above below s t don according please tell explain describe give
get need want know say says said state states mention mentioned within whether still tomorrow today regarding percentage amount number""".split())

# words that are fluff inside a *brief* (used only for topic extraction)
GENERIC = set("""assistant agent chatbot bot answers answer questions question staff users user people team teams help helps
helping build make create tool system information info details policy policies looks look calculates calculate explains
explain advise advises tells tell provides provide gives give finds find checks check handles handle summarise summarize
summarises summarizes compare compares list lists track tracks recommend recommends able ability including include includes
related relevant specific various general basic simple quick new current latest topics topic documents document docs
internal company wants want needs need uses use country countries things thing stuff really should would could able
answering support helper helpers officers""".split())

_NUM_COMMA = re.compile(r"(?<=\d),(?=\d{3}\b)")


def tokenize(text: str):
    text = _NUM_COMMA.sub("", text.lower())
    toks = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text)
    out = []
    for t in toks:
        if re.fullmatch(r"\d+\.\d+", t):            # 1251.50 -> 1251.5, 45.0 -> 45
            t = t.rstrip("0").rstrip(".")
        out.append(t)
    return out


def stem(w: str) -> str:
    if w[0].isdigit():
        return w
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    for suf in ("ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    if len(w) > 3 and w.endswith("e"):
        w = w[:-1]
    return w


def content_terms(text: str):
    return [stem(t) for t in tokenize(text) if t not in STOP]


def all_terms(text: str):
    return [stem(t) for t in tokenize(text)]


def split_sentences(text: str):
    out = []
    for line in text.splitlines():
        line = line.strip()
        line = re.sub(r"^(?:[-*\u2022]\s+|\d+[.)]\s+)", "", line)
        if not line:
            continue
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"(])", line):
            s = s.strip()
            if s:
                out.append(s)
    return out


def wilson(passes: int, n: int, z: float = 1.96):
    """95% Wilson score interval - used so small eval sets are not over-claimed."""
    if n == 0:
        return (0.0, 0.0)
    p = passes / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return (round((c - m) / d, 3), round((c + m) / d, 3))
