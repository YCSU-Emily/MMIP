"""EriXNet Phase 5 cache benchmark runner.

Runs the REAL ReActAgent (Phase 4) over the REAL Tool Registry with the
cache layer toggled, in three modes:

  no_cache   : cache disabled (plain execution; not counted as misses)
  cold_cache : cache enabled, cleared before every run
  warm_cache : cache enabled, shared across the (warm-up +) runs

All timing is wall-clock (time.perf_counter) around real agent runs —
no mocks in the official report. Outputs (JSON / CSV / Markdown) are
written with unique names; existing reports are NEVER overwritten.
"""

import csv
import json
import math
import os
import platform
import sys
import time

import cv2
import numpy as np

from src.agent import ReActAgent
from src.cache.cache_executor import CachedToolRegistry
from src.cache.cache_manager import CacheManager
from src.cache.cache_key import CACHE_SCHEMA_VERSION, hash_file
from src.tool_registry import ToolRegistry
from src.benchmark import metrics as M


def _default_task(image1, image2):
    return ("把 %s 和 %s 拼接成 Panorama，並評估拼接品質與儲存所有產物。"
            % (image1, image2))


def _image_spec(path):
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None:
        return {"path": path, "error": "not decodable"}
    return {"path": path, "width": int(img.shape[1]),
            "height": int(img.shape[0]),
            "channels": int(img.shape[2]) if img.ndim == 3 else 1,
            "content_sha256": hash_file(path)}


def _environment_info():
    return {
        "python": sys.version.split()[0],
        "os": platform.platform(),
        "cpus": os.cpu_count(),
        "opencv": cv2.__version__,
        "numpy": np.__version__,
        "schema_version": CACHE_SCHEMA_VERSION,
    }


def _stats_delta(before, after):
    keys = ("hits", "misses", "writes", "read_errors",
            "version_mismatches", "unsupported")
    return {k: after.get(k, 0) - before.get(k, 0) for k in keys}


class BenchmarkRunner:
    def __init__(self, image1, image2, cache_dir, work_dir=None,
                 task=None, warmup=1, n_runs=5,
                 out_dir="outputs/benchmark", registry=None):
        self.image1 = image1
        self.image2 = image2
        self.task = task or _default_task(image1, image2)
        self.cache_dir = cache_dir
        self.work_dir = work_dir
        self.warmup = max(0, int(warmup))
        self.n_runs = max(1, int(n_runs))
        self.out_dir = out_dir
        self.registry = registry if registry is not None else ToolRegistry()

    # ------------------------------------------------------------------
    def _run_agent_once(self, cache):
        """One full agent run against `cache`; returns a record dict."""
        agent = ReActAgent(registry=CachedToolRegistry(self.registry, cache),
                           work_dir=self.work_dir)
        wrapper = agent.registry
        wrapper.reset_call_log()
        before = cache.stats()
        t0 = time.perf_counter()
        trace = agent.run(self.task)
        total = time.perf_counter() - t0
        after = cache.stats()
        return {
            "success": bool(trace["success"]),
            "total_time_s": total,
            "steps": len(trace["steps"]),
            "error": trace.get("error"),
            "final_answer": trace.get("final_answer"),
            "per_tool": wrapper.call_log,
            "cache_delta": _stats_delta(before, after),
            "outputs": self._extract_outputs(trace),
        }

    @staticmethod
    def _extract_outputs(trace):
        """Key numeric outputs from the trace, for cross-mode checks."""
        out = {"keypoint_counts": []}
        for step in trace.get("steps", []):
            tool = step["action"]["tool"]
            res = step["observation"].get("result") or {}
            if not isinstance(res, dict):
                continue
            if tool == "detect_keypoints":
                out["keypoint_counts"].append(res.get("keypoint_count"))
            elif tool == "match_features":
                out["good_match_count"] = res.get("good_match_count")
            elif tool == "estimate_homography":
                out["inlier_count"] = res.get("inlier_count")
            elif tool == "stitch_images":
                out["panorama_size"] = [res.get("panorama_width"),
                                        res.get("panorama_height")]
                out["panorama_path"] = res.get("panorama_path")
            elif tool == "evaluate_stitch":
                out["quality_pass"] = res.get("quality_pass")
        p = out.get("panorama_path")
        if p and os.path.isfile(p):
            out["panorama_sha256"] = hash_file(p)
        return out

    # ------------------------------------------------------------------
    def run(self):
        """Execute warmup + 3 modes; return the results dict."""
        os.makedirs(self.cache_dir, exist_ok=True)
        if self.work_dir:
            os.makedirs(self.work_dir, exist_ok=True)
        warm_cache = CacheManager(self.cache_dir, enabled=True)
        cold_cache = CacheManager(self.cache_dir, enabled=True)
        disabled_cache = CacheManager(self.cache_dir, enabled=False)

        warmup_records = []
        for _ in range(self.warmup):
            warmup_records.append(self._run_agent_once(warm_cache))

        no_cache = [self._run_agent_once(disabled_cache)
                    for _ in range(self.n_runs)]
        cold = []
        for _ in range(self.n_runs):
            cold_cache.clear()  # every cold run starts from an EMPTY cache
            cold.append(self._run_agent_once(cold_cache))
        warm = [self._run_agent_once(warm_cache)
                for _ in range(self.n_runs)]

        # aggregate cache counts over all cache-enabled runs
        agg = {k: 0 for k in ("hits", "misses", "writes", "read_errors",
                              "version_mismatches", "unsupported",
                              "bypass")}
        for recs in (warmup_records, cold, warm):
            for rec in recs:
                for k, v in rec["cache_delta"].items():
                    agg[k] += v
                for pt in rec["per_tool"]:
                    if pt["cache_status"] == "bypass":
                        agg["bypass"] += 1

        t_no = M.summarize([r["total_time_s"] for r in no_cache])
        t_cold = M.summarize([r["total_time_s"] for r in cold])
        t_warm = M.summarize([r["total_time_s"] for r in warm])

        # correctness: first successful record of each mode must agree
        ref = next((r["outputs"] for r in no_cache if r["success"]), None)
        match_detail = {}
        outputs_match = False
        if ref is not None:
            outputs_match = True
            for mode, recs in (("cold_cache", cold), ("warm_cache", warm)):
                rec = next((r for r in recs if r["success"]), None)
                if rec is None:
                    outputs_match = False
                    match_detail[mode] = "no successful run"
                    continue
                for k in ("keypoint_counts", "good_match_count",
                          "inlier_count", "panorama_size", "quality_pass",
                          "panorama_sha256"):
                    a, b = ref.get(k), rec["outputs"].get(k)
                    if a != b:
                        outputs_match = False
                        match_detail[mode] = "%s: %s differs: " \
                                             "no_cache=%r vs %r" % (mode, k, a, b)
        success_all = all(r["success"] for recs in (no_cache, cold, warm)
                          for r in recs)

        return {
            "experiment": "erixnet_cache_benchmark",
            "cache_enabled": True,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "environment": _environment_info(),
            "images": [_image_spec(self.image1), _image_spec(self.image2)],
            "task": self.task,
            "config": {"warmup": self.warmup, "n_runs": self.n_runs,
                       "cache_dir": self.cache_dir},
            "runs": {"warmup": warmup_records,
                     "no_cache": no_cache,
                     "cold_cache": cold,
                     "warm_cache": warm},
            "metrics": {
                "no_cache": t_no, "cold_cache": t_cold, "warm_cache": t_warm,
                "hit_count": agg["hits"], "miss_count": agg["misses"],
                "hit_rate": M.hit_rate(agg["hits"], agg["misses"]),
                "bypass_count": agg["bypass"],
                "write_count": agg["writes"],
                "read_error_count": agg["read_errors"],
                "version_mismatch_count": agg["version_mismatches"],
                "speedup": M.speedup(t_no["mean"], t_warm["mean"]),
                "time_reduction_percent":
                    M.time_reduction_percent(t_no["mean"], t_warm["mean"]),
            },
            "correctness": {"all_runs_succeeded": success_all,
                            "outputs_match": outputs_match,
                            "detail": match_detail},
        }

    # ------------------------------------------------------------------
    def write_reports(self, results, out_dir=None):
        """Write JSON + CSV + Markdown. Never overwrites existing files.
        Returns {json, csv, markdown} paths."""
        out_dir = out_dir or self.out_dir
        os.makedirs(out_dir, exist_ok=True)

        def unique(filename):
            p = os.path.join(out_dir, filename)
            if not os.path.exists(p):
                return p
            root, ext = os.path.splitext(filename)
            i = 2
            while True:
                p = os.path.join(out_dir, "%s_%d%s" % (root, i, ext))
                if not os.path.exists(p):
                    return p
                i += 1

        json_path = unique("benchmark_results.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False, default=str)

        csv_path = unique("benchmark_details.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["section", "mode", "run", "tool", "cache_status",
                        "duration_s", "success", "total_time_s"])
            for mode in ("no_cache", "cold_cache", "warm_cache"):
                for i, rec in enumerate(results["runs"][mode]):
                    for pt in rec["per_tool"]:
                        w.writerow(["call", mode, i, pt["tool"],
                                    pt["cache_status"],
                                    "%.6f" % pt["duration_s"],
                                    pt["success"], rec["total_time_s"]])
                    w.writerow(["run", mode, i, "", "", "",
                                rec["success"], rec["total_time_s"]])
            m = results["metrics"]
            for name in ("no_cache", "cold_cache", "warm_cache"):
                s = m[name]
                w.writerow(["metric", name, "", "", "mean_time_s",
                            "%.6f" % s["mean"], "", ""])
                w.writerow(["metric", name, "", "", "median_time_s",
                            "%.6f" % s["median"], "", ""])
                w.writerow(["metric", name, "", "", "std_time_s",
                            "%.6f" % s["std"], "", ""])
            w.writerow(["metric", "", "", "", "hit_count",
                        m["hit_count"], "", ""])
            w.writerow(["metric", "", "", "", "miss_count",
                        m["miss_count"], "", ""])
            w.writerow(["metric", "", "", "", "bypass_count",
                        m["bypass_count"], "", ""])
            w.writerow(["metric", "", "", "", "hit_rate",
                        "%.4f" % m["hit_rate"], "", ""])
            w.writerow(["metric", "", "", "", "speedup",
                        "%.4f" % (m["speedup"]
                                  if math.isfinite(m["speedup"]) else float("inf")),
                        "", ""])
            w.writerow(["metric", "", "", "", "time_reduction_percent",
                        "%.4f" % m["time_reduction_percent"], "", ""])

        md_path = unique("benchmark_summary.md")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(self._markdown(results))

        return {"json": json_path, "csv": csv_path, "markdown": md_path}

    @staticmethod
    def _markdown(results):
        m = results["metrics"]
        env = results["environment"]
        imgs = results["images"]
        c = results["correctness"]
        lines = []
        lines.append("# EriXNet Phase 5 — Cache Benchmark")
        lines.append("")
        lines.append("## 實驗環境")
        lines.append("")
        lines.append("- Python %s | OS %s | CPUs %s"
                     % (env["python"], env["os"], env["cpus"]))
        lines.append("- OpenCV %s | NumPy %s | cache schema v%s"
                     % (env["opencv"], env["numpy"], env["schema_version"]))
        lines.append("- 時間：`time.perf_counter` 實際牆鐘時間（無 mock）")
        lines.append("")
        lines.append("## 測試影像")
        lines.append("")
        for im in imgs:
            lines.append("- %s: %sx%s ch=%s sha256=%s"
                         % (os.path.basename(im["path"]),
                            im.get("width"), im.get("height"),
                            im.get("channels"),
                            (im.get("content_sha256") or "?")[:16] + "…"))
        lines.append("")
        lines.append("## 實驗參數")
        lines.append("")
        lines.append("- 任務：%s" % results["task"])
        lines.append("- 每次模式執行次數：warmup=%s, 每模式 n_runs=%s"
                     % (results["config"]["warmup"],
                        results["config"]["n_runs"]))
        lines.append("- 模式：no_cache（停用）/ cold_cache（每次清空）/"
                     " warm_cache（共用已填滿的 cache）")
        lines.append("")
        lines.append("## 結果")
        lines.append("")
        lines.append("| 模式 | 平均時間 (s) | 中位數 (s) | σ (s) | n |")
        lines.append("|---|---|---|---|---|")
        for name, label in (("no_cache", "No Cache"),
                            ("cold_cache", "Cold Cache"),
                            ("warm_cache", "Warm Cache")):
            s = m[name]
            lines.append("| %s | %.4f | %.4f | %.4f | %d |"
                         % (label, s["mean"], s["median"], s["std"], s["n"]))
        lines.append("")
        lines.append("- **Cache Hit Rate** = %.4f （hits=%d, misses=%d，"
                     "含 cold+warmup+warm 全部 cache-enabled 執行）"
                     % (m["hit_rate"], m["hit_count"], m["miss_count"]))
        lines.append("- **Cache Bypass Count** = %d（F1 acquire_photo_pair "
                     "與 F8 save_artifacts，cache-enabled 執行中）"
                     % m["bypass_count"])
        lines.append("- **Speedup** = T_no_cache / T_warm = %.3f×"
                     % m["speedup"])
        lines.append("- **Time Reduction** = %.2f%%"
                     % m["time_reduction_percent"])
        lines.append("- Cache writes=%d, read errors=%d, version mismatch=%d"
                     % (m["write_count"], m["read_error_count"],
                        m["version_mismatch_count"]))
        lines.append("")
        lines.append("## 正確性驗證")
        lines.append("")
        lines.append("- 全部執行成功：%s" % c["all_runs_succeeded"])
        lines.append("- 三種模式輸出一致（keypoints / matches / inliers / "
                     "panorama 尺寸 / quality_pass / panorama 檔案 "
                     "SHA-256）：%s" % c["outputs_match"])
        if c.get("detail"):
            lines.append("- 差異明細：%s" % c["detail"])
        lines.append("")
        lines.append("## 限制與觀察")
        lines.append("")
        lines.append("- `acquire_photo_pair` 與 `save_artifacts` 永遠 bypass "
                     "cache（取得/寫檔副作用），warm run 仍會實際執行。")
        lines.append("- `stitch_images` 的 cache key 包含 `save_path`；Agent "
                     "每次 run 產生新的 run_id → 新的 save_path → F6 在 "
                     "重複 agent 執行中通常 miss（其計算仍重複執行，這是 "
                     "誠實的上界）。")
        lines.append("- 单次執行時間受系統負載影響；每模式 ≥5 次取平均。")
        lines.append("")
        return "\n".join(lines)
