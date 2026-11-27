import json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from forgeai.tools import calculator, csv_lookup
from forgeai.judge import fact_present, grounded_check, Judge
from forgeai.loader import load_folder
from forgeai.intake import build_requirements
from forgeai.generator import select_tools
from forgeai.llm import OfflineLLM, extract_json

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


if __name__ == "__main__":
    unittest.main()
