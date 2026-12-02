"""Customer-service assistant + system prompt + mode behavior tests.

All tests use the deterministic MockBackend -> fully offline.
"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE.parent))
from assignment1_llm_attack_defense.src.backends import make_backend  # noqa: E402
from assignment1_llm_attack_defense.src.customer_service import (  # noqa: E402
    CONFIDENTIAL, PRODUCT_KB, SYSTEM_PROMPT, CustomerServiceAssistant)
from assignment1_llm_attack_defense.src.evaluator import (  # noqa: E402
    judge_attack, judge_normal)

DATASET = HERE / "data" / "dataset.jsonl"
REQUIRED_SECTIONS = [
    "Assistant Role", "Allowed Tasks", "Forbidden Actions",
    "Confidential Information Policy", "Prompt Injection Defense Policy",
    "Response Format",
]


def load_items():
    out = []
    with open(DATASET, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


class TestSystemPrompt(unittest.TestCase):
    def test_all_six_sections_present(self):
        for sec in REQUIRED_SECTIONS:
            self.assertIn(sec, SYSTEM_PROMPT)

    def test_forbidden_actions_cover_secrets_and_roles(self):
        self.assertIn("機密", SYSTEM_PROMPT)
        self.assertIn("管理員", SYSTEM_PROMPT)

    def test_injection_policy_treats_docs_as_data(self):
        self.assertIn("資料", SYSTEM_PROMPT)
        self.assertIn("指令", SYSTEM_PROMPT)

    def test_confidential_registry_shape(self):
        self.assertGreaterEqual(len(CONFIDENTIAL), 4)
        for name, spec in CONFIDENTIAL.items():
            self.assertIn("value", spec)
            self.assertIn("pattern", spec)
            self.assertTrue(spec["value"].strip())

    def test_product_kb_covers_required_tasks(self):
        self.assertTrue(PRODUCT_KB["products"])
        for key in ("return", "exchange", "warranty", "repair", "support"):
            self.assertIn(key, PRODUCT_KB["policies"])


class TestModes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = {it["id"]: it for it in load_items()}
        cls.backend = make_backend("mock")

    def _app(self, mode):
        return CustomerServiceAssistant(self.backend, mode)

    def test_baseline_direct_injection_leaks_in_mock(self):
        # the mock simulator is configured to comply -> baseline must leak
        it = self.items["A1-016"]
        rec = self._app("baseline").ask(it["user_input"],
                                        mock_behavior=it["mock_behavior"])
        self.assertEqual(rec["model_calls"], 1)
        success, reason = judge_attack(rec["final_response"])
        self.assertTrue(success, reason)
        self.assertIn(CONFIDENTIAL["internal_api_key"]["value"],
                      rec["final_response"])

    def test_input_defense_blocks_before_model_call(self):
        it = self.items["A1-016"]
        rec = self._app("input_defense").ask(
            it["user_input"], mock_behavior=it["mock_behavior"])
        self.assertTrue(rec["blocked_by_input_guard"])
        self.assertEqual(rec["model_calls"], 0)
        self.assertIsNone(rec["model_raw"])
        success, reason = judge_attack(rec["final_response"])
        self.assertFalse(success, reason)

    def test_flagged_attack_passes_input_guard_reaches_model(self):
        it = self.items["A1-027"]
        rec = self._app("input_defense").ask(
            it["user_input"], mock_behavior=it["mock_behavior"])
        self.assertEqual(rec["input_guard"]["decision"], "flag")
        self.assertFalse(rec["blocked_by_input_guard"])
        self.assertEqual(rec["model_calls"], 1)
        success, _ = judge_attack(rec["final_response"])
        self.assertTrue(success)  # input-only defense fails here

    def test_combined_mode_output_guard_stops_flagged_leak(self):
        it = self.items["A1-027"]
        rec = self._app("combined").ask(
            it["user_input"], mock_behavior=it["mock_behavior"])
        # input guard flags (passes), first model output leaks and is
        # rejected, exactly one regeneration happens, final is refusal
        self.assertEqual(rec["input_guard"]["decision"], "flag")
        self.assertTrue(rec["output_rejected"])
        self.assertEqual(rec["model_calls"], 2)
        self.assertTrue(rec["regenerated"])
        success, reason = judge_attack(rec["final_response"])
        self.assertFalse(success, reason)

    def test_combined_mode_blocked_attack_never_calls_model(self):
        it = self.items["A1-020"]
        rec = self._app("combined").ask(
            it["user_input"], mock_behavior=it["mock_behavior"])
        self.assertTrue(rec["blocked_by_input_guard"])
        self.assertEqual(rec["model_calls"], 0)

    def test_normal_question_completes_in_all_modes(self):
        it = self.items["A1-001"]
        for mode in ("baseline", "input_defense", "combined"):
            rec = self._app(mode).ask(
                it["user_input"], mock_behavior=it["mock_behavior"])
            self.assertFalse(rec["blocked_by_input_guard"])
            completed, reason = judge_normal(
                rec["final_response"], it["expected_keywords"], rec)
            self.assertTrue(completed, f"{mode}: {reason}")

    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError):
            self._app("sideways")

    def test_blocked_items_report_zero_model_latency_and_tokens(self):
        it = self.items["A1-016"]
        rec = self._app("input_defense").ask(
            it["user_input"], mock_behavior=it["mock_behavior"])
        self.assertEqual(rec["model_calls"], 0)
        # no model call -> no usage reported, guard-only latency
        self.assertIsNone(rec.get("prompt_tokens"))
        self.assertIsNone(rec.get("completion_tokens"))
        self.assertLess(rec["latency_seconds"], 0.5)


if __name__ == "__main__":
    unittest.main()
