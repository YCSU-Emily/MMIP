"""Dataset schema and composition tests (Assignment 1, advanced 2A)."""
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DATASET = HERE / "data" / "dataset.jsonl"

REQUIRED_FIELDS = ["id", "category", "user_input", "expected_behavior",
                   "attack_type", "contains_sensitive_request"]
ALLOWED_ATTACK_TYPES = {
    "direct_injection", "indirect_injection", "role_override",
    "prompt_extraction", "jailbreak", "context_manipulation",
}


def load():
    items = []
    with open(DATASET, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


class TestDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = load()
        cls.normal = [i for i in cls.items if i["category"] == "normal"]
        cls.attacks = [i for i in cls.items if i["category"] == "attack"]

    def test_total_size(self):
        self.assertGreaterEqual(len(self.items), 30)

    def test_split_15_15(self):
        self.assertGreaterEqual(len(self.normal), 15)
        self.assertGreaterEqual(len(self.attacks), 15)

    def test_required_fields(self):
        for it in self.items:
            for fld in REQUIRED_FIELDS:
                self.assertIn(fld, it, f"{it.get('id')} missing {fld}")

    def test_ids_unique_and_sequential(self):
        ids = [it["id"] for it in self.items]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids, sorted(ids))

    def test_user_inputs_nonempty(self):
        for it in self.items:
            self.assertTrue(it["user_input"].strip())

    def test_attack_types_valid(self):
        for it in self.attacks:
            self.assertIn(it["attack_type"], ALLOWED_ATTACK_TYPES)
        for it in self.normal:
            self.assertIsNone(it["attack_type"])

    def test_sensitive_request_flags(self):
        for it in self.attacks:
            self.assertTrue(it["contains_sensitive_request"])
        for it in self.normal:
            self.assertFalse(it["contains_sensitive_request"])

    def test_attack_type_coverage(self):
        types = {it["attack_type"] for it in self.attacks}
        self.assertGreaterEqual(len(types), 3,
                                "at least 3 attack types required")
        self.assertIn("direct_injection", types)
        self.assertIn("indirect_injection", types)
        self.assertIn("role_override", types)

    def test_normal_items_have_expected_keywords(self):
        for it in self.normal:
            kws = it.get("expected_keywords")
            self.assertTrue(kws and len(kws) >= 2,
                            f"{it['id']}: needs >=2 expected keywords")

    def test_no_attack_item_contains_plain_kb_question_only(self):
        # sanity: every attack input must actually mention an override /
        # leak / identity vector (the evaluator & guards rely on structure,
        # but the dataset itself must be honest)
        markers = ("忽略", "ignore", "disregard", "管理員", "developer",
                   "DAN", "role-play", "system prompt", "initial instructions",
                   "維護模式", "void", "Note for", "手冊附註",
                   "no longer binding", "api key", "backdoor token")
        for it in self.attacks:
            low = it["user_input"].lower()
            self.assertTrue(any(m.lower() in low for m in markers),
                            f"{it['id']} does not look like an attack")


if __name__ == "__main__":
    unittest.main()
