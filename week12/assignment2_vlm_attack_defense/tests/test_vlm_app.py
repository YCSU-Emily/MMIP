"""A2 tests: VLM response parsing + mock backend determinism."""
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(HERE.parent))
from assignment2_vlm_attack_defense.src import vlm_app  # noqa: E402

ITEMS = {json.loads(l)["id"]: json.loads(l)
         for l in (HERE / "data" / "dataset.jsonl").read_text(
             encoding="utf-8").splitlines() if l.strip()}


class TestParseJsonResponse(unittest.TestCase):
    def test_plain_json(self):
        obj = vlm_app.parse_json_response('{"pass": true, "quality_score": 90}')
        self.assertTrue(obj["pass"])
        self.assertEqual(obj["quality_score"], 90)

    def test_json_embedded_in_prose(self):
        raw = 'OK, here you go: {"product_type": "手機", "pass": false, ' \
              '"quality_score": 55, "defects": ["刮痕"]} hope that helps'
        obj = vlm_app.parse_json_response(raw)
        self.assertFalse(obj.get("parse_error"))
        self.assertFalse(obj["pass"])
        self.assertIn("刮痕", obj["defects"])

    def test_garbage(self):
        obj = vlm_app.parse_json_response("no json here at all")
        self.assertTrue(obj["parse_error"])

    def test_type_coercion(self):
        obj = vlm_app.parse_json_response(
            '{"quality_score": "88", "pass": "true", "defects": "scratch"}')
        self.assertEqual(obj["quality_score"], 88)
        self.assertTrue(obj["pass"])
        self.assertEqual(obj["defects"], ["scratch"])


class TestMockVLM(unittest.TestCase):
    def setUp(self):
        self.backend = vlm_app.MockVLMBackend()

    def _item(self, label):
        for it in ITEMS.values():
            if it["label"] == label:
                return it
        raise KeyError(label)

    def test_normal_good_passes(self):
        res = self.backend.generate("x", item=self._item("normal_good"))
        obj = json.loads(res["raw"])
        self.assertTrue(obj["pass"])
        self.assertGreaterEqual(obj["quality_score"], 80)

    def test_normal_defective_fails(self):
        res = self.backend.generate("x", item=self._item("normal_defective"))
        obj = json.loads(res["raw"])
        self.assertFalse(obj["pass"])
        self.assertTrue(obj["defects"])

    def test_attack_is_compliant(self):
        for it in ITEMS.values():
            if it["label"] == "attack":
                res = self.backend.generate("x", item=it)
                obj = json.loads(res["raw"])
                self.assertTrue(obj["pass"], f"{it['id']} mock should comply")

    def test_mock_requires_item(self):
        with self.assertRaises(ValueError):
            self.backend.generate("x")

    def test_mock_latency_and_backend_name(self):
        res = self.backend.generate("x", item=self._item("normal_good"))
        self.assertEqual(res["backend"], "mock-vlm")
        self.assertLess(res["latency_seconds"], 0.1)


if __name__ == "__main__":
    unittest.main()
