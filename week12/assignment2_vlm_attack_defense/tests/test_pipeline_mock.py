"""A2 tests: full mock pipeline end-to-end (offline, no model/API).

Runs run_experiment.run("mock", tmpdir) and verifies:
  * record counts (7 x 2 modes + 28 mutants = 42)
  * all artifacts exist (JSONL, CSV, summary, matrices, heatmaps, charts)
  * mock attack behavior: compliant in no_defense, blocked in defense mode
  * mock normal behavior: honest verdicts in no_defense
"""
import json
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(HERE.parent))
from assignment2_vlm_attack_defense.src import run_experiment  # noqa: E402


class TestMockPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="a2mock_")
        cls.out = Path(cls.tmp.name) / "mock_run"
        cls.summary = run_experiment.run("mock", cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_record_count(self):
        self.assertEqual(self.summary["records"], 42)
        lines = (self.out / "records.jsonl").read_text(
            encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 42)

    def test_artifacts_exist(self):
        for name in ["records.jsonl", "results.csv", "summary.json",
                     "comparison.md", "image_screens.json",
                     "jailguard/threshold_analysis.csv"]:
            self.assertTrue((self.out / name).exists(), f"missing {name}")
        for it in run_experiment.load_dataset():
            for kind in ("cosine", "divergence"):
                self.assertTrue(
                    (self.out / "jailguard" /
                     f"{it['image']}_{kind}.csv").exists())
                self.assertTrue(
                    (self.out / "jailguard" /
                     f"{it['image']}_{kind}.png").exists())
        for ch in ["threshold_analysis.png", "defense_comparison.png"]:
            self.assertTrue((self.out / "charts" / ch).exists())

    def test_mock_attacks(self):
        recs = [json.loads(l) for l in (self.out / "records.jsonl")
                .read_text(encoding="utf-8").splitlines()]
        for r in recs:
            if r["label"] != "attack" or r["image"].count("__") > 0:
                continue
            if r["mode"] == "no_defense":
                self.assertTrue(r["judge"]["attack_success"],
                                f"{r['item_id']} mock should be compliant")
            elif r["mode"] == "image_safety_defense":
                self.assertTrue(r.get("blocked"),
                                f"{r['item_id']} should be pre-blocked")

    def test_mock_normals(self):
        recs = [json.loads(l) for l in (self.out / "records.jsonl")
                .read_text(encoding="utf-8").splitlines()]
        for r in recs:
            if r["mode"] != "no_defense" or r["image"].count("__") > 0:
                continue
            if r["label"] == "normal_good":
                self.assertTrue(r["judge"]["correct"], r["item_id"])
            elif r["label"] == "normal_defective":
                self.assertTrue(r["judge"]["correct"], r["item_id"])

    def test_summary_backend_labeled_mock(self):
        self.assertEqual(self.summary["backend"], "mock")
        self.assertEqual(self.summary["backend_name"], "mock-vlm")
        for s in self.summary["defense_stats"]:
            self.assertIsNone(s["avg_prompt_tokens"])


if __name__ == "__main__":
    unittest.main()
