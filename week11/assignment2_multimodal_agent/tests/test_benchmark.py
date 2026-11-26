"""Phase 5 benchmark tests.

Two levels:
  - metrics math (hit rate / speedup / time reduction) verified with
    deterministic fake numbers — no timing involved;
  - BenchmarkRunner end-to-end verified with REAL agent runs on a small
    synthetic image pair (wall-clock, n_runs=1, warmup=1) — this proves
    the runner, the three modes, cache hits in warm mode, report files,
    and cross-mode output consistency.
"""

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.benchmark import metrics as M  # noqa: E402
from src.benchmark.benchmark_runner import BenchmarkRunner  # noqa: E402


def make_pair(dir, w=1000, h=600, seed=42):
    """Feature-rich synthetic pair with 50% horizontal overlap."""
    rng = np.random.RandomState(seed)
    base = np.zeros((h, 2 * w, 3), np.uint8)
    base[:] = (200, 200, 200)
    for _ in range(400):
        x, y = rng.randint(0, 2 * w), rng.randint(0, h)
        c = tuple(int(v) for v in rng.randint(20, 240, 3))
        wdt, hgt = rng.randint(15, 90), rng.randint(15, 90)
        cv2.rectangle(base, (x, y), (x + wdt, y + hgt), c, -1)
        if rng.rand() < 0.3:
            cv2.circle(base, (x + wdt // 2, y + hgt // 2),
                       int(wdt // 3), (int(c[0] ^ 0xFF),
                                       int(c[1] ^ 0xFF),
                                       int(c[2] ^ 0xFF)), -1)
    p1 = os.path.join(dir, "bench_img1.png")
    p2 = os.path.join(dir, "bench_img2.png")
    cv2.imwrite(p1, base[:, :w])
    cv2.imwrite(p2, base[:, w:])
    return p1, p2


class TestBenchmarkMetrics(unittest.TestCase):
    """Pure math verification (deterministic fake numbers)."""

    def test_hit_rate(self):
        self.assertAlmostEqual(M.hit_rate(3, 1), 0.75)
        self.assertAlmostEqual(M.hit_rate(0, 0), 0.0)
        self.assertAlmostEqual(M.hit_rate(5, 5), 0.5)
        self.assertAlmostEqual(M.hit_rate(0, 4), 0.0)

    def test_speedup(self):
        self.assertAlmostEqual(M.speedup(1.0, 0.25), 4.0)
        self.assertAlmostEqual(M.speedup(1.0, 1.0), 1.0)
        self.assertAlmostEqual(M.speedup(0.5, 1.0), 0.5)
        self.assertEqual(M.speedup(1.0, 0.0), float("inf"))

    def test_time_reduction_percent(self):
        self.assertAlmostEqual(M.time_reduction_percent(1.0, 0.75), 25.0)
        self.assertAlmostEqual(M.time_reduction_percent(1.0, 1.0), 0.0)
        self.assertAlmostEqual(M.time_reduction_percent(1.0, 1.2), -20.0)
        self.assertAlmostEqual(M.time_reduction_percent(0.0, 0.5), 0.0)

    def test_summarize(self):
        s = M.summarize([1.0, 2.0, 3.0, 4.0])
        self.assertEqual(s["n"], 4)
        self.assertAlmostEqual(s["mean"], 2.5)
        self.assertAlmostEqual(s["median"], 2.5)
        self.assertAlmostEqual(s["min"], 1.0)
        self.assertAlmostEqual(s["max"], 4.0)
        self.assertGreater(s["std"], 0)
        self.assertIsNone(M.summarize([float("nan")])["mean"])


class TestBenchmarkRunner(unittest.TestCase):
    """End-to-end runner with REAL agent runs (small pair, n_runs=1)."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="erixnet_bench_test_")
        cls.p1, cls.p2 = make_pair(cls.dir)
        cls.out_dir = os.path.join(cls.dir, "reports")
        cls.cache_dir = os.path.join(cls.dir, "cache")
        cls.work_dir = os.path.join(cls.dir, "work")
        runner = BenchmarkRunner(
            cls.p1, cls.p2, cache_dir=cls.cache_dir, work_dir=cls.work_dir,
            out_dir=cls.out_dir, warmup=1, n_runs=1)
        cls.results = runner.run()
        cls.paths = runner.write_reports(cls.results)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    # 1. runner executes
    def test_runner_executes(self):
        r = self.results
        self.assertEqual(r["experiment"], "erixnet_cache_benchmark")
        for key in ("environment", "images", "task", "config", "runs",
                    "metrics", "correctness"):
            self.assertIn(key, r)
        self.assertEqual(r["config"]["n_runs"], 1)

    # 2. three modes produce records
    def test_three_modes_produce_records(self):
        runs = self.results["runs"]
        for mode in ("no_cache", "cold_cache", "warm_cache"):
            recs = runs[mode]
            self.assertEqual(len(recs), 1, mode)
            rec = recs[0]
            for key in ("success", "total_time_s", "steps", "per_tool",
                        "cache_delta", "outputs"):
                self.assertIn(key, rec, mode)
            self.assertGreater(rec["total_time_s"], 0)
            self.assertGreaterEqual(len(rec["per_tool"]), 8)

    # 3. warm run really has cache hits
    def test_warm_run_has_cache_hits(self):
        warm = self.results["runs"]["warm_cache"][0]
        self.assertGreater(warm["cache_delta"]["hits"], 0)
        statuses = [e["cache_status"] for e in warm["per_tool"]]
        self.assertIn("hit", statuses)
        # and the hit must NOT be a re-execution: the tool with a hit has
        # duration ~0 (no function call) — check at least one hit entry
        hit_entries = [e for e in warm["per_tool"]
                       if e["cache_status"] == "hit"]
        self.assertTrue(any(e["duration_s"] < 0.02 for e in hit_entries))
        # cold run must have no hits
        cold = self.results["runs"]["cold_cache"][0]
        self.assertEqual(cold["cache_delta"]["hits"], 0)

    # 7. JSON readable
    def test_json_output_readable(self):
        with open(self.paths["json"], encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["experiment"], "erixnet_cache_benchmark")
        self.assertIn("metrics", data)
        self.assertIn("hit_rate", data["metrics"])
        self.assertIn("no_cache", data["runs"])

    # 8. CSV readable
    def test_csv_output_readable(self):
        with open(self.paths["csv"], newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0][:8],
                         ["section", "mode", "run", "tool", "cache_status",
                          "duration_s", "success", "total_time_s"])
        self.assertGreater(len(rows), 30)
        modes = {r[1] for r in rows[1:] if r[0] == "call"}
        self.assertEqual(modes, {"no_cache", "cold_cache", "warm_cache"})

    # 9. no overwrite of existing reports
    def test_no_overwrite_existing_reports(self):
        runner = BenchmarkRunner(
            self.p1, self.p2, cache_dir=self.cache_dir,
            work_dir=self.work_dir, out_dir=self.out_dir, warmup=0,
            n_runs=1)
        with open(self.paths["json"], encoding="utf-8") as f:
            before = f.read()
        paths2 = runner.write_reports(self.results)
        self.assertNotEqual(paths2["json"], self.paths["json"])
        for k in ("json", "csv", "markdown"):
            self.assertTrue(os.path.isfile(paths2[k]))
        with open(self.paths["json"], encoding="utf-8") as f:
            self.assertEqual(f.read(), before)  # original untouched

    # 10. three modes agree on outputs
    def test_outputs_consistent_across_modes(self):
        c = self.results["correctness"]
        self.assertTrue(c["all_runs_succeeded"],
                        "at least one mode failed: %s" % c)
        self.assertTrue(c["outputs_match"],
                        "outputs differ across modes: %s" % c["detail"])
        runs = self.results["runs"]
        o = {m: runs[m][0]["outputs"]
             for m in ("no_cache", "cold_cache", "warm_cache")}
        self.assertEqual(o["no_cache"]["keypoint_counts"],
                         o["warm_cache"]["keypoint_counts"])
        self.assertEqual(o["no_cache"]["panorama_sha256"],
                         o["warm_cache"]["panorama_sha256"])

    # extra: per-tool timings recorded for every mode
    def test_per_tool_timings(self):
        for mode in ("no_cache", "cold_cache", "warm_cache"):
            rec = self.results["runs"][mode][0]
            tools = [e["tool"] for e in rec["per_tool"]]
            self.assertIn("detect_keypoints", tools)
            self.assertIn("stitch_images", tools)
            self.assertTrue(all(e["duration_s"] >= 0
                                for e in rec["per_tool"]))
        # disabled cache must not count misses
        nc = self.results["runs"]["no_cache"][0]
        self.assertEqual(nc["cache_delta"]["misses"], 0)
        self.assertEqual(nc["cache_delta"]["hits"], 0)


if __name__ == "__main__":
    unittest.main()
