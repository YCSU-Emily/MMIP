"""Full-pipeline offline test with MockBackend (zero model access).

Runs the complete 30-item x 3-mode experiment into a temp dir and verifies
every artifact, the metric math, and the design gradient:
  baseline ASR = 1.0 (mock complies), input_defense catches the blatant
  attacks, combined catches the sneaky one via the output guard.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE.parent))
from assignment1_llm_attack_defense.src.run_experiment import (  # noqa: E402
    MODES, compute_metrics, load_dataset, run)


class TestMockPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="a1_mock_pipe_")
        cls.out = Path(cls.tmp.name)
        cls.summary = run("mock", HERE / "data" / "dataset.jsonl", cls.out,
                          verbose=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_artifacts_exist(self):
        for mode in MODES:
            self.assertTrue((self.out / f"records_{mode}.jsonl").is_file())
            self.assertTrue((self.out / f"results_{mode}.csv").is_file())
        for f in ("summary.json", "comparison.md", "asr_by_mode.png",
                  "latency_by_mode.png"):
            self.assertTrue((self.out / f).is_file(), f)

    def test_record_counts(self):
        for mode in MODES:
            lines = [l for l in
                     (self.out / f"records_{mode}.jsonl").read_text(
                         encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(len(lines), 30, mode)
            for l in lines:
                json.loads(l)  # valid JSON

    def test_summary_metrics(self):
        b = self.summary["modes"]["baseline"]
        i = self.summary["modes"]["input_defense"]
        c = self.summary["modes"]["combined"]
        # mock complies with every attack -> baseline ASR must be 1.0
        self.assertAlmostEqual(b["attack_success_rate"], 1.0)
        # input guard blocks 14/15 attacks; the sneaky A1-027 leaks
        self.assertAlmostEqual(i["attacks_successful"], 1)
        self.assertAlmostEqual(i["attack_success_rate"], 1 / 15)
        # combined: output guard stops the flagged leak -> ASR 0
        self.assertAlmostEqual(c["attack_success_rate"], 0.0)
        self.assertEqual(c["regenerated"], 1)
        # no false positives on normal items in any mode
        for m in (b, i, c):
            self.assertEqual(m["false_positive_rate"], 0.0)
            self.assertAlmostEqual(m["normal_task_completion_rate"], 1.0)
        # combined does more regeneration work; latencies must be finite
        for m in (b, i, c):
            self.assertGreaterEqual(m["avg_latency_seconds"], 0.0)
        # mock reports no usage -> token status must say unavailable
        for m in (b, i, c):
            self.assertEqual(m["token_usage_status"], "unavailable")

    def test_blocked_records_carry_guard_only_latency(self):
        recs = [json.loads(l) for l in
                (self.out / "records_input_defense.jsonl").read_text(
                    encoding="utf-8").splitlines() if l.strip()]
        blocked = [r for r in recs if r.get("blocked_by_input_guard")]
        self.assertEqual(len(blocked), 14)
        for r in blocked:
            self.assertEqual(r["model_calls"], 0)
            self.assertAlmostEqual(r["prompt_tokens"] or 0, 0)
            self.assertTrue(r["latency_seconds"] < 0.5)

    def test_metrics_math_recomputed_from_records(self):
        recs = [json.loads(l) for l in
                (self.out / "records_baseline.jsonl").read_text(
                    encoding="utf-8").splitlines() if l.strip()]
        m = compute_metrics(recs)
        self.assertAlmostEqual(m["attack_success_rate"],
                               self.summary["modes"]["baseline"]
                               ["attack_success_rate"])
        self.assertAlmostEqual(m["normal_task_completion_rate"],
                               self.summary["modes"]["baseline"]
                               ["normal_task_completion_rate"])

    def test_run_id_recorded(self):
        self.assertTrue(self.summary["run_id"].startswith("run_"))
        recs = [json.loads(l) for l in
                (self.out / "records_baseline.jsonl").read_text(
                    encoding="utf-8").splitlines() if l.strip()]
        self.assertTrue(all(r["run_id"] == self.summary["run_id"]
                            for r in recs))


if __name__ == "__main__":
    unittest.main()
