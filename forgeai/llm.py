"""LLM backends. Every stage works with a small local open model (Ollama) and degrades to a
deterministic heuristic path ("offline") when no model is reachable."""
import json, os, re, time, urllib.request, urllib.error
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"


class LLMError(Exception):
    pass


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, max_calls=600, max_seconds=3600):
        self.max_calls, self.max_seconds = max_calls, max_seconds
        self.calls, self.t0 = 0, time.time()

    def tick(self):
        self.calls += 1
        if self.calls > self.max_calls:
            raise BudgetExceeded(f"LLM call budget exhausted ({self.max_calls})")
        if time.time() - self.t0 > self.max_seconds:
            raise BudgetExceeded(f"time budget exhausted ({self.max_seconds}s)")

    def exhausted(self):
        return self.calls >= self.max_calls or time.time() - self.t0 > self.max_seconds

    def summary(self):
        return {"llm_calls": self.calls, "seconds": round(time.time() - self.t0, 1)}


def render(name: str, **kw) -> str:
    text = (PROMPT_DIR / f"{name}.txt").read_text()
    for k, v in kw.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text


def extract_json(text):
    """Lenient JSON extraction - small models wrap JSON in prose / code fences."""
    if not text:
        return None
    text = re.sub(r"```(?:json)?", "", text).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    for i, ch in enumerate(text):
        if ch in "{[":
            depth, in_str, esc = 0, False, False
            for j in range(i, len(text)):
                c = text[j]
                if in_str:
                    if esc: esc = False
                    elif c == "\\": esc = True
                    elif c == '"': in_str = False
                    continue
                if c == '"': in_str = True
                elif c in "{[": depth += 1
                elif c in "}]":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[i:j + 1])
                        except Exception:
                            break
            break
    return None


class LLM:
    offline = False
    name = "llm"

    def __init__(self, budget=None):
        self.budget = budget or Budget()

    def chat(self, system, user, json_mode=False, temperature=0.0):
        raise NotImplementedError

    def json(self, system, user, retries=1, temperature=0.0):
        if self.offline:
            return None
        for _ in range(retries + 1):
            try:
                obj = extract_json(self.chat(system, user, json_mode=True, temperature=temperature))
            except LLMError:
                obj = None
            if obj is not None:
                return obj
        return None


class OfflineLLM(LLM):
    offline = True
    name = "offline"

    def chat(self, *a, **k):
        raise LLMError("offline mode: no model available")


class OllamaLLM(LLM):
    def __init__(self, model="qwen2.5:3b", host=None, budget=None):
        super().__init__(budget)
        self.model = model
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host
        self.name = f"ollama:{model}"

    def chat(self, system, user, json_mode=False, temperature=0.0):
        self.budget.tick()
        body = {"model": self.model, "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"temperature": temperature, "seed": 7}}
        if json_mode:
            body["format"] = "json"
        req = urllib.request.Request(self.host + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())["message"]["content"]
        except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError, OSError) as e:
            raise LLMError(str(e))


def ollama_available(host=None, model=None):
    host = (host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
    if not host.startswith("http"):
        host = "http://" + host
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=2) as r:
            tags = json.loads(r.read()).get("models", [])
        names = [t.get("name", "") for t in tags]
        return (model in names or any(n.startswith(model.split(":")[0]) for n in names)) if model else bool(names)
    except Exception:
        return False


def get_llm(spec="auto", budget=None):
    """spec: 'offline' | 'ollama[:model]' | 'auto' (ollama if reachable, else offline)."""
    default_model = os.environ.get("FORGE_MODEL", "qwen2.5:3b")
    if spec in (None, "auto"):
        return OllamaLLM(default_model, budget=budget) if ollama_available(model=default_model) else OfflineLLM(budget)
    if spec == "offline":
        return OfflineLLM(budget)
    if spec.startswith("ollama"):
        model = spec.split(":", 1)[1] if ":" in spec else default_model
        return OllamaLLM(model, budget=budget)
    raise ValueError(f"unknown llm spec {spec}")
