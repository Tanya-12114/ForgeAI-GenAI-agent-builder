"""Load a folder of documents (.md .txt .csv .pdf)."""
import csv, re
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED = {".md", ".txt", ".csv", ".pdf"}


@dataclass
class Doc:
    name: str
    kind: str                 # md | txt | csv | pdf
    text: str
    rows: list = field(default_factory=list)
    title: str = ""
    columns: list = field(default_factory=list)


def _pdf_text(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        print(f"  [warn] pypdf not installed - skipping {path.name} (pip install pypdf)")
        return None
    r = PdfReader(str(path))
    lines = []
    for p in r.pages:
        for ln in (p.extract_text() or "").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            # heuristic heading: short, no terminal punctuation, Title-ish
            if len(ln.split()) <= 8 and not re.search(r"[.!?,;:]$", ln) and ln[0].isupper():
                lines.append("## " + ln)
            else:
                lines.append(ln)
    return "\n".join(lines)


def load_folder(folder):
    docs = []
    for p in sorted(Path(folder).iterdir()):
        if p.suffix.lower() not in SUPPORTED or not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext == ".csv":
            with open(p, newline="", encoding="utf-8") as f:
                rd = csv.DictReader(f)
                rows = [dict(r) for r in rd]
                cols = rd.fieldnames or []
            text = "\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in rows)
            docs.append(Doc(p.name, "csv", text, rows, p.stem.replace("_", " ").title(), list(cols)))
            continue
        text = _pdf_text(p) if ext == ".pdf" else p.read_text(encoding="utf-8", errors="ignore")
        if text is None:
            continue
        m = re.search(r"^#\s+(.+)$", text, re.M)
        title = m.group(1).strip() if m else p.stem.replace("_", " ").title()
        docs.append(Doc(p.name, ext[1:], text, [], title))
    return docs
