"""Tool registry. The generator must attach only tools the brief needs (see generator.select_tools)."""
import ast, json, operator as op, re, urllib.parse, urllib.request
from dataclasses import dataclass
from datetime import date
from .textutil import content_terms

_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Pow: op.pow,
        ast.Mod: op.mod, ast.USub: op.neg, ast.UAdd: op.pos}


def _eval(n):
    if isinstance(n, ast.Expression):
        return _eval(n.body)
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
        return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
        a, b = _eval(n.left), _eval(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 100:
            raise ValueError("exponent too large")
        return _OPS[type(n.op)](a, b)
    if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
        return _OPS[type(n.op)](_eval(n.operand))
    raise ValueError("unsupported expression")


def fmt_num(v):
    v = round(v, 2)
    return str(int(v)) if v == int(v) else f"{v:,.2f}".rstrip("0")


def calculator(expression: str) -> str:
    expr = expression.replace("^", "**").replace(",", "")
    return f"{expression.strip()} = {fmt_num(_eval(ast.parse(expr, mode='eval')))}"


def current_date() -> str:
    d = date.today()
    return f"Today's date is {d.isoformat()} ({d.strftime('%A')})."


def open_meteo(city: str) -> str:
    try:
        g = json.load(urllib.request.urlopen("https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                                             + urllib.parse.quote(city), timeout=8))
        r = g["results"][0]
        w = json.load(urllib.request.urlopen(
            f"https://api.open-meteo.com/v1/forecast?latitude={r['latitude']}&longitude={r['longitude']}&current_weather=true",
            timeout=8))["current_weather"]
        return f"Weather in {r['name']}: {w['temperature']} C, wind {w['windspeed']} km/h (open-meteo)."
    except Exception as e:
        return f"Weather service unavailable ({type(e).__name__})."


def csv_lookup(query: str, docs) -> list:
    """AND-match question terms that occur in CSV *values*; returns matching rows as (doc, row_index, text)."""
    out = []
    for d in docs:
        if d.kind != "csv" or not d.rows:
            continue
        rows = [set(content_terms(" ".join(r.values()))) for r in d.rows]
        df = {}
        for s in rows:
            for t in s:
                df[t] = df.get(t, 0) + 1
        q = [t for t in dict.fromkeys(content_terms(query)) if t in df and df[t] <= 0.5 * len(rows)]
        if not q:
            continue
        scored = [(sum(t in s for t in q), i) for i, s in enumerate(rows)]
        top = max(s for s, _ in scored)
        if top < 1:
            continue
        tied = [i for s, i in scored if s == top]
        if len(tied) > 3:                      # ambiguous (e.g. a supplier name shared by many rows) -> not an exact lookup
            continue
        out += [(d.name, i, "; ".join(f"{k}: {v}" for k, v in d.rows[i].items())) for i in tied]
    return out[:3]


@dataclass
class ToolSpec:
    name: str
    description: str
    brief_pattern: str          # attach-gate: brief must match
    needs_csv: bool = False


REGISTRY = {
    # Patterns are deliberately specific: a bare word like "part", "record", "total" or "today" appears in
    # unrelated briefs and used to attach tools the brief never needed (a factory defect).
    "calculator": ToolSpec("calculator", "Evaluate an arithmetic expression (totals, percentages, conversions).",
                           r"calculat|order totals?|\bcompute|multipl|\bsum of\b|add(?:ing)? up|percentage of|work(?:s|ing)? out (?:the )?(?:cost|total)"),
    "current_date": ToolSpec("current_date", "Return today's date (deadlines, 'how many days left').",
                             r"deadline|current date|today'?s date|still within|due date|days (?:left|until|remaining)|expir|overdue|how long ago|how many days"),
    "csv_lookup": ToolSpec("csv_lookup", "Exact row lookup in the CSV catalogue/table supplied with the knowledge base.",
                           r"look ?up|\bprices?\b|pricing|catalog(?:ue)?|lead times?|\bskus?\b|inventory|part numbers?|stock levels?|unit costs?",
                           needs_csv=True),
    "open_meteo": ToolSpec("open_meteo", "Live weather for a city via the keyless open-meteo public API.",
                           r"weather|forecast|temperature|sea state|wind speed|rainfall"),
}

_NEGATORS = re.compile(r"\b(?:no|not|never|without|exclud\w*|except|nor|don'?t|doesn'?t|won'?t|can'?t|shouldn'?t|isn'?t|aren'?t)\b", re.I)


def brief_signal(pattern: str, text: str, window: int = 40):
    """First match of `pattern` in `text` that is NOT negated in the same clause ("no weather", "without price lookups").
    Returns the matched string or None."""
    for m in re.finditer(pattern, text, re.I):
        clause = re.split(r"[.;!?\n]", text[max(0, m.start() - window):m.start()])[-1]
        if not _NEGATORS.search(clause):
            return m.group(0)
    return None


def csv_column_signal(text: str, docs):
    """Data-driven evidence for csv_lookup: the brief names one of the CSV's own column headers (e.g. 'unit price')."""
    low = re.sub(r"[_\-]+", " ", text.lower())
    for d in docs:
        if d.kind != "csv":
            continue
        for c in d.columns:
            name = re.sub(r"[_\-]+", " ", c.lower()).strip()
            if len(name) >= 5 and name not in ("name", "item", "description", "supplier", "category") and re.search(r"\b" + re.escape(name) + r"\b", low):
                return f"column '{c}'"
    return None


# ---- runtime argument extraction (deterministic fallback; also used offline) ----
_ARITH = re.compile(r"(\d[\d,]*(?:\.\d+)?(?:\s*(?:[-+*/x\u00d7^%]|times|plus|minus|multiplied by|divided by)\s*\d[\d,]*(?:\.\d+)?)+)", re.I)
_QTY_AT = re.compile(r"(\d[\d,]*)\s*(?:units?|pcs|pieces|items)?\s*(?:@|x|\u00d7|at)\s*(?:usd\s*|\$)?(\d[\d,]*(?:\.\d+)?)", re.I)
_PCT_OF = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*of\s*(\d[\d,]*(?:\.\d+)?)", re.I)


def calc_args(q):
    m = _PCT_OF.search(q)
    if m:
        return {"expression": f"({m.group(1)}/100)*{m.group(2).replace(',', '')}"}
    m = _ARITH.search(q)
    if m:
        e = m.group(1)
        for a, b in ((" multiplied by ", "*"), (" times ", "*"), (" plus ", "+"), (" minus ", "-"), (" divided by ", "/"),
                     ("\u00d7", "*"), (" x ", "*")):
            e = re.sub(re.escape(a), b, e, flags=re.I)
        e = re.sub(r"(?<=\d)x(?=\d)", "*", e)
        return {"expression": e}
    m = _QTY_AT.search(q)
    if m:
        return {"expression": f"{m.group(1).replace(',', '')}*{m.group(2).replace(',', '')}"}
    return None


def route_deterministic(tool, q):
    if tool == "calculator":
        return calc_args(q)
    if tool == "current_date":
        return {} if re.search(r"\b(today|current date|today's date|what day|what date|todays date)\b", q, re.I) else None
    if tool == "csv_lookup":
        return {"query": q}
    if tool == "open_meteo":
        m = re.search(r"(?:weather|forecast|temperature).*?\bin\s+([A-Z][A-Za-z\- ]+)", q)
        return {"city": m.group(1).strip()} if m else None
    return None


def run_tool(name, args, docs):
    if name == "calculator":
        return calculator(args["expression"])
    if name == "current_date":
        return current_date()
    if name == "open_meteo":
        return open_meteo(args["city"])
    if name == "csv_lookup":
        rows = csv_lookup(args["query"], docs)
        return "\n".join(f"[{d}] {t}" for d, _, t in rows) if rows else "No matching rows."
    raise KeyError(name)
