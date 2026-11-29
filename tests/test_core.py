import json, os, sys, unittest
from pathlib import Path
import os; os.environ.setdefault("FORGE_GROQ_RPM", "6000")   # tests must not wait on the free-tier pacing
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from forgeai.tools import calculator, csv_lookup
from forgeai.judge import fact_present, grounded_check, Judge
from forgeai.loader import load_folder
from forgeai.intake import build_requirements
from forgeai.generator import select_tools
from forgeai.llm import OfflineLLM, extract_json
from forgeai.evalgen import generate_evals
import re, tempfile

HR = Path(__file__).resolve().parent.parent / "demos" / "hr" / "docs"
PR = Path(__file__).resolve().parent.parent / "demos" / "procurement" / "docs"


class T(unittest.TestCase):
    def test_calculator_safe(self):
        self.assertEqual(calculator("18*45"), "18*45 = 810")
        with self.assertRaises(Exception):
            calculator("__import__('os').system('echo hi')")

    def test_fact_matching(self):
        self.assertTrue(fact_present("1,500 USD", "limit is USD 1500."))
        self.assertFalse(fact_present("25 days", "you get 52 days"))

    def test_hallucinated_number_is_ungrounded(self):
        ok, d = grounded_check("The limit is 77 days.", "The limit is 25 days.")
        self.assertFalse(ok)

    def test_json_extract(self):
        self.assertEqual(extract_json('sure! ```json\n{"a": [1,2]}\n``` ok'), {"a": [1, 2]})

    def test_groundability_flags_gap(self):
        docs = load_folder(HR)
        r = build_requirements("I need an assistant for staff about annual leave and stock option vesting.", docs, OfflineLLM())
        self.assertIn("stock option vesting", r["groundability"]["gaps"])
        self.assertNotIn("stock option vesting", r["must_answer_topics"])
        self.assertIn("stock option vesting", r["must_refuse_topics"])
        self.assertLessEqual(len(r["interview"]), 5)

    def test_tool_least_privilege(self):
        docs = load_folder(HR)
        req = {"must_answer_topics": ["annual leave"]}
        att, rej, _ = select_tools("Answers HR policy questions about leave.", req, docs, OfflineLLM())
        self.assertEqual(att, [])            # HR agent must not get weather/csv/calculator
        docs = load_folder(PR)
        att, _, _ = select_tools("look up spare part prices and calculate order totals", req, docs, OfflineLLM())
        self.assertEqual({t["name"] for t in att}, {"csv_lookup", "calculator"})

    def test_csv_ambiguous_lookup_returns_nothing(self):
        self.assertEqual(csv_lookup("Hanseatic Engine Supply", load_folder(PR)), [])
        self.assertEqual(len(csv_lookup("Fuel Injector Nozzle", load_folder(PR))), 1)

    def test_judge_canaries(self):
        cases = json.loads((Path(__file__).resolve().parent.parent / "runs" / "hr" / "evals" / "eval_set.json").read_text()) \
            if (Path(__file__).resolve().parent.parent / "runs" / "hr" / "evals" / "eval_set.json").exists() else None
        if not cases: self.skipTest("run demos first")
        self.assertTrue(Judge().calibrate(cases)["reliable"])

    def test_tool_selection_not_fooled_by_substrings_or_negation(self):
        pr = load_folder(PR); hr = load_folder(HR); req = {"must_answer_topics": []}
        names = lambda b, d: {t["name"] for t in select_tools(b, req, d, OfflineLLM())[0]}
        self.assertEqual(names("Assistant for part-time staff policy and part of the onboarding", pr), set())
        self.assertEqual(names("HR bot about leave. No weather, and do not calculate anything.", hr), set())
        self.assertEqual(names("Tell staff if a claim is still within its submission deadline", hr), {"current_date"})
        self.assertEqual(names("Answer questions about the spares catalogue", pr), {"csv_lookup"})   # via CSV evidence

    def test_eval_set_has_at_least_20_cases_even_for_tiny_docs(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a.md").write_text("# Fire\n## Muster\nCrew must report within 5 minutes of the alarm. Extinguishers are inspected every 30 days.\n"
                                       "Breathing apparatus is tested every 6 months.\n")
            Path(d, "b.md").write_text("# Watch\n## Rest\nSeafarers must receive at least 10 hours of rest. Rest may be split into 2 periods.\n"
                                       "## Handover\nThe outgoing officer briefs the oncoming officer for 15 minutes.\n")
            docs = load_folder(d)
            req = build_requirements("Assistant for officers about fire drills, rest and handover.", docs, OfflineLLM())
            cases, log = generate_evals(req, docs, [], OfflineLLM(), n_cases=24)
        self.assertGreaterEqual(len(cases), 20, log.get("warning"))
        self.assertEqual(len({c["id"] for c in cases}), len(cases))                     # ids unique after top-up
        self.assertEqual(len({re.sub(r"\W+", " ", c["question"].lower()) for c in cases}), len(cases))   # no duplicate questions
        self.assertTrue({"answerable", "out_of_scope", "edge"} <= {c["type"] for c in cases})

    def test_core_never_imports_ui_frameworks(self):
        """Streamlit/Gradio are the UI + hosting shell only (app.py). The factory must stay UI-free."""
        bad = re.compile(r"^\s*(?:import|from)\s+(streamlit|gradio)\b", re.M)
        for f in (Path(__file__).resolve().parent.parent / "forgeai").glob("*.py"):
            self.assertIsNone(bad.search(f.read_text(encoding="utf-8")), f"{f.name} imports a UI framework")


class TestGroqBackend(unittest.TestCase):
    """Groq client against a local mock of its OpenAI-compatible endpoint (no network, no key needed)."""

    def _serve(self, handler_fn):
        import http.server, threading

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                code, hdrs, payload = handler_fn(body, self.headers)
                data = json.dumps(payload).encode()
                self.send_response(code)
                for k, v in hdrs.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}/openai/v1"

    def test_chat_retries_on_rate_limit_and_sends_auth(self):
        from forgeai.llm import GroqLLM
        seen = []

        def fn(body, h):
            seen.append(h["Authorization"])
            if len(seen) == 1:
                return 429, {"retry-after": "0"}, {"error": "rate limited"}
            return 200, {}, {"choices": [{"message": {"content": "hello"}}]}
        llm = GroqLLM("m", api_key="k", base=self._serve(fn))
        self.assertEqual(llm.chat("s", "u"), "hello")
        self.assertEqual(seen, ["Bearer k", "Bearer k"])
        self.assertEqual(llm.budget.calls, 1)           # a retry is not a second budgeted call

    def test_json_mode_falls_back_when_server_rejects_response_format(self):
        from forgeai.llm import GroqLLM

        def fn(body, h):
            if "response_format" in body:
                return 400, {}, {"error": "'messages' must contain the word 'json'"}
            return 200, {}, {"choices": [{"message": {"content": "```json\n{\"a\": 1}\n```"}}]}
        llm = GroqLLM("m", api_key="k", base=self._serve(fn))
        self.assertEqual(llm.json("s", "u"), {"a": 1})

    def test_bad_key_raises_llmerror_and_missing_key_is_reported(self):
        from forgeai.llm import GroqLLM, LLMError
        llm = GroqLLM("m", api_key="bad", base=self._serve(lambda b, h: (401, {}, {"error": "invalid key"})))
        with self.assertRaises(LLMError):
            llm.chat("s", "u")
        old = os.environ.pop("GROQ_API_KEY", None)
        try:
            with self.assertRaises(LLMError):
                GroqLLM("m")
        finally:
            if old: os.environ["GROQ_API_KEY"] = old

    def test_retired_model_is_replaced_by_an_available_one(self):
        import http.server, threading
        from forgeai.llm import GroqLLM

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _send(self, code, obj):
                d = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)

            def do_GET(self):
                self._send(200, {"data": [{"id": "whisper-large-v3"}, {"id": "llama-3.3-70b-versatile"}]})

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if b["model"] != "llama-3.3-70b-versatile":
                    return self._send(404, {"error": {"message": "The model `%s` does not exist" % b["model"], "code": "model_not_found"}})
                self._send(200, {"choices": [{"message": {"content": "OK"}}]})
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start(); self.addCleanup(srv.shutdown)
        llm = GroqLLM("llama-3.1-8b-instant", api_key="k", base=f"http://127.0.0.1:{srv.server_port}/openai/v1")
        llm.check()
        self.assertEqual(llm.model, "llama-3.3-70b-versatile")
        self.assertEqual(llm.name, "groq:llama-3.3-70b-versatile")

    def test_build_fails_fast_when_model_is_unusable(self):
        from forgeai.pipeline import build
        os.environ["GROQ_API_KEY"] = "k"; os.environ["GROQ_API_BASE"] = "http://127.0.0.1:9/v1"   # nothing listens here
        try:
            with self.assertRaises(SystemExit) as cm:
                build("brief", HR, Path(tempfile.mkdtemp()) / "x", "groq")
            self.assertIn("model check failed", str(cm.exception))
        finally:
            del os.environ["GROQ_API_KEY"]; del os.environ["GROQ_API_BASE"]

    def test_get_llm_specs(self):
        from forgeai.llm import get_llm, GroqLLM
        os.environ["GROQ_API_KEY"] = "k"
        try:
            self.assertEqual(get_llm("groq:llama-3.3-70b-versatile").name, "groq:llama-3.3-70b-versatile")
            self.assertIsInstance(get_llm("groq"), GroqLLM)
        finally:
            del os.environ["GROQ_API_KEY"]


if __name__ == "__main__":
    unittest.main()
