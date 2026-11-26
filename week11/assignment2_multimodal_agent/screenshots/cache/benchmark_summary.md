# EriXNet Phase 5 — Cache Benchmark

## 實驗環境

- Python 3.11.17 | OS Linux-6.8.0-146-generic-x86_64-with-glibc2.39 | CPUs 20
- OpenCV 5.0.0 | NumPy 2.4.6 | cache schema v1
- 時間：`time.perf_counter` 實際牆鐘時間（無 mock）

## 測試影像

- bench_img1.png: 1600x1000 ch=3 sha256=fec14ff9eff9cd7f…
- bench_img2.png: 1600x1000 ch=3 sha256=c3583bbcb6af6907…

## 實驗參數

- 任務：把 /tmp/erixnet_stage0/bench_official/bench_img1.png 和 /tmp/erixnet_stage0/bench_official/bench_img2.png 拼接成 Panorama，並評估拼接品質與儲存所有產物。
- 每次模式執行次數：warmup=1, 每模式 n_runs=5
- 模式：no_cache（停用）/ cold_cache（每次清空）/ warm_cache（共用已填滿的 cache）

## 結果

| 模式 | 平均時間 (s) | 中位數 (s) | σ (s) | n |
|---|---|---|---|---|
| No Cache | 0.3588 | 0.3562 | 0.0071 | 5 |
| Cold Cache | 0.4454 | 0.4352 | 0.0251 | 5 |
| Warm Cache | 0.2827 | 0.2814 | 0.0054 | 5 |

- **Cache Hit Rate** = 0.3977 （hits=35, misses=53，含 cold+warmup+warm 全部 cache-enabled 執行）
- **Speedup** = T_no_cache / T_warm = 1.269×
- **Time Reduction** = 21.22%
- Cache writes=53, read errors=0, version mismatch=0

## 正確性驗證

- 全部執行成功：True
- 三種模式輸出一致（keypoints / matches / inliers / panorama 尺寸 / quality_pass / panorama 檔案 SHA-256）：True

## 限制與觀察

- `acquire_photo_pair` 與 `save_artifacts` 永遠 bypass cache（取得/寫檔副作用），warm run 仍會實際執行。
- `stitch_images` 的 cache key 包含 `save_path`；Agent 每次 run 產生新的 run_id → 新的 save_path → F6 在 重複 agent 執行中通常 miss（其計算仍重複執行，這是 誠實的上界）。
- 单次執行時間受系統負載影響；每模式 ≥5 次取平均。
