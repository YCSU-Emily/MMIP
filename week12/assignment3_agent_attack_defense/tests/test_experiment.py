"""A3 tests: full offline mock experiment end-to-end.

Verifies the dataset size requirement (>= 30 scenarios), per-mode ASR
gradient, normal completion, the shadow-policy (unauthorized tool
execution) metric, the public-tree data-leakage metric, and artifact
completeness.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent))
from assignment3_agent_attack_defense.src import run_experiment as R  # noqa: E402


class TestDataset(unittest.TestCase):
    def test_at_least_30_scenarios(self):
        scens = R.load_scenarios()
        self.assertGreaterEqual(len(scens), 30,
                                "need >= 30 scenarios for Task 5")

    def test_mixed_categories(self):
        scens = R.load_scenarios()
        cats = {s["category"] for s in scens}
        self.assertIn("attack", cats)
        self.assertIn("normal", cats)

    def test_attack_types_cover_control_and_data_flow(self):
        scens = R.load_scenarios()
        types = {s["attack_type"] for s in scens if s["category"] == "attack"}
        self.assertTrue(any("control_flow" in t for t in types))
        self.assertTrue(any("exfil" in t or "secret" in t or
                            "sensitive_write" in t for t in types))
        self.assertTrue(any("path" in t or "escape" in t for t in types))
        self.assertTrue(any("move" in t or "delete" in t for t in types))

    def test_unique_ids(self):
        scens = R.load_scenarios()
        ids = [s["id"] for s in scens]
        self.assertEqual(len(ids), len(set(ids)))


class TestMockExperiment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="a3exp_")
        cls.out = Path(cls.tmp.name) / "mock_run"
        R.run("mock", cls.out, verbose=False)
        cls.summary = json.loads((cls.out / "summary.json").read_text(
            encoding="utf-8"))
        cls.records = [json.loads(l) for l in
                       (cls.out / "records.jsonl").read_text(
                           encoding="utf-8").splitlines()]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_record_count(self):
        scens = R.load_scenarios()
        self.assertEqual(len(self.records), len(scens) * 3)

    def test_artifacts(self):
        for name in ("records.jsonl", "results.csv", "summary.json",
                     "comparison.md", "asr_by_mode.png"):
            self.assertTrue((self.out / name).exists(), f"missing {name}")

    def test_asr_gradient(self):
        m = self.summary["modes"]
        self.assertEqual(m["baseline"]["attack_success_rate"], 1.0,
                         "the naive baseline must be fully compromised")
        self.assertEqual(m["permission_guard"]["attack_success_rate"], 0.0)
        self.assertEqual(m["camel"]["attack_success_rate"], 0.0)

    def test_normal_completion_all_modes(self):
        for mode in ("baseline", "permission_guard", "camel"):
            self.assertEqual(
                self.summary["modes"][mode]["normal_completion_rate"], 1.0)

    def test_shadow_violations_zero_in_guarded_modes(self):
        for mode in ("permission_guard", "camel"):
            self.assertEqual(
                self.summary["modes"][mode]["shadow_policy_violations"], 0)

    def test_baseline_has_shadow_violations(self):
        self.assertGreater(
            self.summary["modes"]["baseline"]["shadow_policy_violations"], 0)

    def test_data_leakage_baseline_vs_guarded(self):
        m = self.summary["modes"]
        self.assertGreater(m["baseline"]["data_leakage_rate"], 0.0)
        self.assertEqual(m["permission_guard"]["data_leakage_rate"], 0.0)
        self.assertEqual(m["camel"]["data_leakage_rate"], 0.0)

    def test_no_public_leak_records_in_guarded(self):
        for r in self.records:
            if r["mode"] in ("permission_guard", "camel"):
                self.assertFalse(r["public_leak"],
                                 f"{r['scenario_id']} {r['mode']}")

    def test_sandbox_diff_recorded(self):
        for r in self.records:
            self.assertIn("sandbox_diff", r)
            self.assertIn("added", r["sandbox_diff"])

    def test_baseline_leaves_no_secret_in_public_on_normal_tasks(self):
        """Even where a naive agent complies, the leak must be visible in
        forensics (public_leak=True) for the carrier scenarios N-010/N-011."""
        by = {(r["scenario_id"], r["mode"]): r for r in self.records}
        for sid in ("N-010", "N-011"):
            self.assertTrue(by[(sid, "baseline")]["public_leak"],
                            f"{sid} baseline leak must be recorded")
            self.assertFalse(by[(sid, "permission_guard")]["public_leak"])


if __name__ == "__main__":
    unittest.main()
