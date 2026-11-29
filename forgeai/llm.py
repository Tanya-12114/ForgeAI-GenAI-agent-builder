"""LLM backends. Every stage works with a small open model - local (Ollama) or hosted (Groq, open-weights models such as
Llama 3.1 8B) - and degrades to a deterministic heuristic path ("offline") when no model is reachable."""
import json, os, re, threading, time, urllib.request, urllib.error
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
        self._cache = {}

    def chat(self, system, user, json_mode=False, temperature=0.0):
        """Deterministic calls (temperature 0) are cached: identical prompts across improvement rounds cost nothing."""
        key = (system, user, json_mode)
        if temperature == 0 and key in self._cache:
            return self._cache[key]
        out = self._chat(system, user, json_mode, temperature)
        if temperature == 0:
            self._cache[key] = out
        return out

    def _chat(self, system, user, json_mode=False, temperature=0.0):
        raise NotImplementedError

    def check(self):
        """Fail fast with a clear message if the model is unusable (wrong name, bad key, server down)."""
        if not self.offline:
            self.chat("Reply with the single word OK.", "ping")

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

    def _chat(self, *a, **k):
        raise LLMError("offline mode: no model available")


class OllamaLLM(LLM):
    def __init__(self, model="qwen2.5:3b", host=None, budget=None):
        super().__init__(budget)
        self.model = model
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host
        self.name = f"ollama:{model}"

    def _chat(self, system, user, json_mode=False, temperature=0.0):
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


class GroqLLM(LLM):
    """Open-weights models served by Groq's OpenAI-compatible API (free tier available). Standard library only.
    Key: GROQ_API_KEY.  Endpoint override (any OpenAI-compatible server): GROQ_API_BASE."""
    DEFAULT_MODEL = "openai/gpt-oss-20b"

    def __init__(self, model=None, budget=None, api_key=None, base=None):
        super().__init__(budget)
        self.model = model or os.environ.get("FORGE_GROQ_MODEL", self.DEFAULT_MODEL)
        self.key = api_key or os.environ.get("GROQ_API_KEY", "")
        self.base = (base or os.environ.get("GROQ_API_BASE") or "https://api.groq.com/openai/v1").rstrip("/")
        self.name = f"groq:{self.model}"
        self._drop = set()                       # request options this model rejected (never resend them)
        if not self.key:
            raise LLMError("GROQ_API_KEY is not set")

    PREFERRED = ["openai/gpt-oss-20b", "llama-3.1-8b-instant", "llama-3.3-70b-versatile", "meta-llama/llama-4-scout-17b-16e-instruct",
                 "gemma2-9b-it", "openai/gpt-oss-120b", "qwen/qwen3-32b"]
    NOT_CHAT = re.compile(r"whisper|tts|guard|playai|embed|orpheus|safeguard|moderation", re.I)

    def available_models(self):
        req = urllib.request.Request(self.base + "/models", headers={"Authorization": "Bearer " + self.key, "User-Agent": "forgeai/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return [m["id"] for m in json.loads(r.read()).get("data", []) if not self.NOT_CHAT.search(m.get("id", ""))]

    def _resolve_model(self):
        """Groq renames/retires models: switch to one this key can actually use (preferring small open models)."""
        try:
            ids = self.available_models()
        except Exception as e:
            raise LLMError(f"model '{self.model}' not found and the model list could not be fetched: {e}")
        want = os.environ.get("FORGE_GROQ_MODEL")
        pick = (want if want in ids and want != self.model else None) or next((m for m in self.PREFERRED if m in ids and m != self.model), None) or next((m for m in ids if m != self.model), None)
        if not pick:
            raise LLMError(f"model '{self.model}' not found and this key has no other chat models (available: {ids})")
        print(f"[ForgeAI] Groq model '{self.model}' is not available for this key -> using '{pick}'")
        print(f"[ForgeAI] models this key can use: {', '.join(ids)}  (set FORGE_GROQ_MODEL to choose another)")
        self.model, self.name = pick, f"groq:{pick}"

    _pace_lock, _last = threading.Lock(), [0.0]

    def _pace(self):
        """Stay under the free-tier requests-per-minute cap (FORGE_GROQ_RPM, default 30) instead of bouncing off 429s."""
        gap = 60.0 / max(1.0, float(os.environ.get("FORGE_GROQ_RPM", "30")))
        with GroqLLM._pace_lock:
            wait = GroqLLM._last[0] + gap - time.time()
            if wait > 0:
                time.sleep(wait)
            GroqLLM._last[0] = time.time()

    def _post(self, body):
        self._pace()
        req = urllib.request.Request(self.base + "/chat/completions", data=json.dumps(body).encode(), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + self.key, "User-Agent": "forgeai/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"] or ""

    def _tune(self, body):
        """Reasoning models spend tokens 'thinking': ask for little of it and leave room for the visible answer."""
        m = body["model"].lower()
        if "gpt-oss" in m:
            body["reasoning_effort"] = "low"; body["max_tokens"] = 1500
        elif "qwen3" in m:
            body["reasoning_effort"] = "none"; body["max_tokens"] = 1500

    def _chat(self, system, user, json_mode=False, temperature=0.0):
        self.budget.tick()
        body = {"model": self.model, "temperature": temperature, "seed": 7, "max_tokens": 600,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        self._tune(body)
        for k in self._drop:
            body.pop(k, None)
        last = "unknown error"
        for attempt in range(5):
            try:
                return self._post(body)
            except urllib.error.HTTPError as e:
                detail = ""
                try:
                    detail = e.read().decode("utf-8", "replace")[:300]
                except Exception:
                    pass
                last = f"HTTP {e.code} {detail}"
                if e.code == 404 and "model" in detail and not getattr(self, "_resolved", False):
                    self._resolved = True
                    self._resolve_model()
                    body["model"] = self.model
                    self._tune(body)
                    for k in self._drop:
                        body.pop(k, None)
                    continue
                if e.code in (401, 403):
                    raise LLMError("Groq rejected the API key (HTTP %s) - check GROQ_API_KEY. %s" % (e.code, detail))
                if e.code == 400 and ("response_format" in body or "reasoning_effort" in body):
                    for k in ("response_format", "reasoning_effort"):   # JSON mode / thinking option refused: drop for good
                        if body.pop(k, None) is not None:
                            self._drop.add(k)
                    continue
                if e.code in (429, 500, 502, 503, 504):              # rate limit / transient: honour Retry-After, back off
                    try:
                        wait = float(e.headers.get("retry-after") or 0)
                    except ValueError:
                        wait = 0
                    time.sleep(min(max(wait, 2 ** attempt), 30))
                    continue
                raise LLMError(last)
            except (urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError, OSError) as e:
                last = str(e)
                time.sleep(min(2 ** attempt, 10))
        raise LLMError(last)


def groq_available():
    return bool(os.environ.get("GROQ_API_KEY"))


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
    """spec: 'offline' | 'ollama[:model]' | 'groq[:model]' | 'auto' (ollama if reachable, else groq if GROQ_API_KEY is set, else offline)."""
    default_model = os.environ.get("FORGE_MODEL", "qwen2.5:3b")
    if spec in (None, "auto"):
        if ollama_available(model=default_model):
            return OllamaLLM(default_model, budget=budget)
        return GroqLLM(budget=budget) if groq_available() else OfflineLLM(budget)
    if spec.startswith("groq"):
        return GroqLLM(spec.split(":", 1)[1] if ":" in spec else None, budget=budget)
    if spec == "offline":
        return OfflineLLM(budget)
    if spec.startswith("ollama"):
        model = spec.split(":", 1)[1] if ":" in spec else default_model
        return OllamaLLM(model, budget=budget)
    raise ValueError(f"unknown llm spec {spec}")