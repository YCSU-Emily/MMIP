# EriXNet Phase 3.4 — Benchmark Execution Plan（v1.0，Planning Document）

- **狀態**：PLANNING — NOT EXECUTED。本文件是 Phase 3.4 正式執行前的計畫書，**不構成任何 Benchmark 執行紀錄**。
- **授權範圍**：僅「調查、分析、設計、撰寫執行計畫」。未執行任何正式 Benchmark、未呼叫 Agent、未產生 benchmark outputs。
- **撰寫日期**：2026-11-26（CST）
- **依據**：
  - Phase 3.2 正式 spec：`benchmark/task_a_quality.json`（SHA `2bd71b4c…`）、`task_b_panorama.json`（`0d3bc23d…`）、`task_c_capability_gap.json`（`3832b0ce…`）、`benchmark_schema.json`（`e36a401f…`）
  - Phase 3.3 正式 dataset：`datasets/manifest.json`（17 entries）、`datasets/task_a/calibration.json`（T=233 FROZEN）、`datasets/env.json`
  - Phase 3.3 驗收：verdict = `ACCEPTED WITH DOCUMENTED EXCEPTION`（E1–E4，均不影響資料正確性）
- **寫入保證**：本 phase 僅新增本文件。無其他檔案寫入（完成後以 `find -newermt` 與 SHA 比對驗證，見 §2.3）。

---

## 1. Executive Summary

Phase 3.4 的目標是**正式執行** Task A（影像品質與輸入判斷，10 cases）、Task B（全景拼接，9 cases）、Task C（文件影像處理 capability gap，5 cases）共 **24 個 cases**，依各 spec 的 `acceptance_criteria` 逐項驗證，並產出可追溯、可重現的 benchmark 結果與報告。

本計畫書的關鍵調查結論：

1. **環境與保護狀態完好**（§2）：Git HEAD 仍為 `bd55b34`，A2 71/71、A3 43/43、Skills Agent README 1/1、workspace/input 7/7 SHA 全部一致；Phase 3.3 verifier 唯讀重跑 23/23 PASS；無任何 Phase 3.4 既有產物；本 plan 文件在撰寫前**不存在**（符合「禁止覆寫」前提）。
2. **A3 Agent 主體尚未實作**（§3.4，本研究最重要的架構事實）：`docs/phase1_architecture.md` 設計的 `AdvancedAgent` / `CapabilityMatcher` / `TaskParser` / `DecisionAgent` / `Executor` 目前**不存在於 `erixnet_a3/`**（該 package 僅有 registry 層 4 個檔案）。Phase 3.1–3.3 的授權明確排除 ReAct / Code Generator 實作。因此 **Phase 3.4 的「agent」角色必须由 harness 側提供**，本計畫書提出「harness controller mode」（§8.4）與「A2 ReActAgent reference track」（§9，僅 Task B）兩軌設計，並把「被測 Agent 究竟是誰」列為**第一號待人工決定問題（Q1）**。
3. **11 Functions + 2 Skills 足以執行全部 24 cases 的 function/skill 層**（§4）：Task A 用 F2 `inspect_image` + Skill 1；Task B 用 F1–F8 全管線；Task C 用 Skill 1 + Skill 2（`align`/`perspective`），其餘為 capability gap（預期誠實回報，非能力執行）。
4. **所有 case-level acceptance criteria 已由凍結 spec 定義**：本計畫書**不自創任何 case 層 threshold**；唯一的 PROPOSED 數值集中在執行協定層（timeout、warm-up、repetition、P95 定義），全部標記 `PROPOSED — REQUIRES HUMAN APPROVAL`（§10、§14 Q4/Q5）。
5. **一項 spec-vs-implementation 觀察須人工裁決（Q2）**：B-F5 spec 預測 failure stage 為 F2/F3，但 F1 `acquire_photo_pair` 的正式契約**會對每個 source 做 decode 驗證**（`_acquire_one` → `_decode_bytes`），text file 會在 **F1** 以 `status="partial"` + `errors[]` 呈現。AC 的**意圖**（結構化 decode failure 在 stitching 之前呈現）可滿足，但 AC1 字面（F2/F3 error）與實際契約不一致。本計畫書不重定義 GT，僅標記待裁決。
6. **24 cases 全部可測試**（function/skill 層 + harness controller 層）；其中 **agent 自主決策層指標**（intent recognition、routing、selection）在 Task A/C 上為 NOT RUN（無 agent 可測），Task B 上可由 A2 reference track 提供真實 agent 證據（若人工批准，Q3）。

---

## 2. Preflight Results（Part 1 — 唯讀環境盤點）

所有檢查於本計畫書撰寫當日執行，全部唯讀。使用既有 baseline（`baseline/protected_files.sha256`，115 條），未重建任何 baseline。

### 2.1 十項檢查結果

| # | 檢查項 | 結果 | 證據 |
|---|---|---|---|
| 1 | Git HEAD = `bd55b34766df96ff6154599a79139070e5f4a253` | **PASS** | `git rev-parse HEAD` = `bd55b34766df96ff6154599a79139070e5f4a253`（branch `main`） |
| 2 | Working tree 與 Phase 3.3 acceptance 時相同 | **PASS** | tracked M 檔案恰為已知 6 個（week4×2 symlinks、week10×4 ChromaDB），與 `p31_git_status.txt` baseline 逐行一致；`phase3_benchmark/` 內 48 個檔案，18 個關鍵 artifact SHA 全部等於驗收時值（§2.2） |
| 3 | A2 Frozen 71/71 SHA | **PASS** | `baseline/protected_files.sha256` 中 71 條 A2 路徑全部重算一致 |
| 4 | A3 protected set 43/43 SHA | **PASS** | 43 條 A3 路徑全部一致 |
| 5 | Skills Agent README SHA | **PASS** | `skills_agent` bucket 1/1 一致 |
| 6 | workspace/input 7 素材 SHA | **PASS** | 7/7（real_left `a3b0dc6e…`、real_right `ffb8a651…`、blur `8f74fbd3…`、lowlight `240440e9…`、noisy `9d112127…`、align_input `7397575f…`、align_ref `a3b0dc6e…`） |
| 7 | Phase 3.3 manifest 17 entries 完整 | **PASS** | `register_counts = {total: 17, outputs: 15, absent: 2}`；17 條 entry 全部含 14 欄位 |
| 8 | 15 正式輸出 + 2 absent 符合驗收 | **PASS** | 15 個 output 檔存在且 SHA 與 manifest 一致；2 個 absent（`datasets/task_a/missing_photo.jpg`、`datasets/task_b/missing_right.jpg`）確認不存在於磁碟 |
| 9 | Phase 3.3 verifier 唯讀可執行並通過 | **PASS** | `scripts/verify_phase3_3.py` 重跑 **23/23 PASS**（`PYTHONDONTWRITEBYTECODE=1`，無寫入） |
| 10 | 無 Phase 3.4 既有產物 | **PASS** | 全域搜尋無 `phase3_4*`、`harness*`、`expected/*_expected.json`、`benchmark_run_log*`；`phase3_4_benchmark_execution_plan.md` 撰寫前**不存在** |

### 2.2 關鍵 artifact SHA 快照（本 phase 基線，供 Phase 3.4 執行時再驗證）

| Artifact | SHA-256（前 16 位） |
|---|---|
| `datasets/manifest.json` | `2049d123…` |
| `datasets/env.json` | `e78fb490…` |
| `datasets/task_a/calibration.json` | `fb1a9eec…`（T=233 FROZEN） |
| `datasets/task_a/manifest.json` | `56450b388aa784e1` |
| `datasets/task_b/manifest.json` | `456627b3094713b8` |
| `datasets/task_c/manifest.json` | `a63b80555eda661c` |
| `benchmark/task_a_quality.json` | `2bd71b4c…` |
| `benchmark/task_b_panorama.json` | `0d3bc23d…` |
| `benchmark/task_c_capability_gap.json` | `3832b0ce…` |
| `benchmark/benchmark_schema.json` | `e36a401f…` |
| `scripts/generate_datasets.py` | `c724065d…` |
| `scripts/verify_phase3_3.py` | `1e21d6c3…` |
| `scripts/validate_phase3_2.py` | `16f0f3db53469c1c` |
| `reports/phase3_3_generation_log_run1_aborted.txt` | `612eca56ca78bc8e` |
| `reports/phase3_3_generation_log.txt` | `1ffed0db52c921e3` |
| `reports/phase3_3_shadow_repro_log.txt` | `36c1da1318e85567` |
| `reports/phase3_3_verification_log.txt` | `4726926204f242a8`（23/23 證據） |
| `reports/phase3_3_dataset_generation_report.md` | `7a430652…` |
| `reports/phase3_3_dataset_plan.md` | `fa1a4bd1…` |

（完整 64 位 SHA 以 `sha256sum` 重算為準；本表為縮寫。Phase 3.4 執行開始時須以完整值再驗一次。）

### 2.3 本 phase 寫入保證（自檢方法，於 Part 12 stop condition 執行）

- 新增檔案清單預期**僅**：`reports/phase3_4_benchmark_execution_plan.md`
- 驗證：`find phase3_benchmark -newermt <plan 撰寫前時間戳> -type f` 只回傳本文件；§2.2 全表 SHA 重算一致；A2/A3/Skills/README/7 素材重算一致；`git status` 與 §2.1 #2 一致；`git log -1` 仍為 `bd55b34`。

---

## 3. Existing Architecture Inventory（Part 2）

以下全部以**實際程式碼**為依據（非 README 推測）。

### 3.1 A3 registry 層（`erixnet_a3/`，Phase 1–2 交付，SHA-protected）

| 檔案 | 行數 | 職責 | 關鍵介面 |
|---|---|---|---|
| `a2_compat.py` | 35 | 把 A2 root 加入 `sys.path`，使 A3 以 consumer 身份 import A2 `src.*`；定義 `A3_ROOT`、`A2_ROOT`、`A2_SHA_BASELINE` 路徑 | `ensure_a2_on_path()`、`ensure_a3_on_path()` |
| `function_registry.py` | 262 | 靜態註冊 11 個 A2 Functions（8 vision + 3 audio）為 `FunctionEntry`；不含任何執行邏輯，只做元數據 + 轉發 | `FunctionRegistry.call(fid, args) -> dict`、`list_ids()`、`get(fid)`、`count()`、`mark_verified(fid, evidence)`、`snapshot()`、module-level `get_registry()` |
| `skill_registry.py` | 197 | 自動發現 `skills/*/SKILL.md`，strict 解析 YAML frontmatter，驗證必填欄位/name-dir 一致/entrypoint 存在；任何格式錯誤都 raise（不靜默跳過） | `names()`、`count()`、`get(name)`、`metadata(name)`、`full_content(name)`、`entrypoint(name)`、`list_metadata()` |
| `function_adapters.py` | 203 | 把 A2 tools 包成 A3 Function 介面（JSON 進出、結構化錯誤、audio  consent 守衛） | 供 `FunctionRegistry` 內部使用 |
| `__init__.py` | 8 | package 初始化 | — |

**重要：`erixnet_a3/` 內沒有 `advanced_agent.py`、`capability_matcher.py`、`task_parser.py`、`decision_agent.py`、`executor.py`、`result_aggregator.py`、`decision_logger.py`。** Phase 1 架構文件（`docs/phase1_architecture.md`，27KB）完整設計了這些元件，但 Phase 3 系列授權（Phase 0–3.3）明確「不實作完整 ReAct、不實作 Code Generator」，且 Phase 3.1–3.3 的範圍是 benchmark 基礎設施（inventory → spec/validator → dataset），**不含 Agent 實作**。

### 3.2 11 Functions（A2 frozen 來源，唯讀消費）

來源：`evidence/function_registry_list.json`（Phase 2 交付，SHA-protected）+ A2 `src/tools/*` 原始碼。

| ID | A2 來源 | 輸入 | 輸出 | 用途 | 狀態 |
|---|---|---|---|---|---|
| `acquire_photo_pair` (F1) | `src/tools/acquisition.py:124` | `sources`（**恰好 2 個**，local path/URL/dict）、`output_dir`、`timeout`、`min_image_bytes` | `{status: ok\|partial\|error, images:[{file_path,width,height,channels,file_size_bytes,decoded}], errors:[{index,source,error}]}` | 取得恰好兩張圖並**逐張 decode 驗證**、寫入 output_dir | verified（P2 evidence） |
| `inspect_image` (F2) | `src/tools/vision_analysis.py` | `image_path` | shape/dtype/channels/統計的結構化 dict | 單圖基本分析 | verified |
| `detect_keypoints` (F3) | `src/tools/feature_matching.py` | 單圖路徑 | ORB keypoints + descriptors（含 `keypoint_count`） | 特徵點偵測 | verified |
| `match_features` (F4) | `src/tools/feature_matching.py` | 兩組 descriptors | good matches（含 `good_match_count`） | BruteForce + ratio test 配對 | verified |
| `estimate_homography` (F5) | `src/tools/feature_matching.py` | 匹配對 | 3x3 homography（`success`、`inlier_count`、`inlier_ratio`） | RANSAC 同構估計 | verified |
| `stitch_images` (F6) | `src/tools/stitching.py` | 兩圖 + homography | panorama（`success`、`overlap_pixels`、canvas 參數） | warp + blend 拼接 | verified |
| `evaluate_stitch` (F7) | `src/tools/stitching.py` | 拼接結果 | 4-gate 評估（`quality_pass` + gate 明細） | 拼接品質門禁 | verified |
| `save_artifacts` (F8) | `src/tools/stitching.py` | 產物 + `save_path` | `saved_files[]`（**永不覆蓋**既有檔） | 持久化 panorama + 可視化 + 評估 JSON | verified |
| `stt_transcribe` | `src/audio/*` | 音訊檔 | 文字（faster-whisper，本地離線） | 語音轉文字 | verified（P2 evidence） |
| `tts_synthesize` | `src/audio/*` | 文字 | WAV（espeak-ng，本地離線） | 文字轉語音 | verified（P2 evidence） |
| `audio_record` | `src/audio/*` | 秒數 + consent | 音訊檔 | 麥克風錄音（adapter 強制 consent 守衛） | verified（P2 evidence） |

F1 關鍵契約（本計畫書直接查證，`acquisition.py` L124–166）：
- 非 2 個 source → 立即 `status="error"`（`"exactly 2 sources are required"`）。
- **每個 source 都經過 `_acquire_one` → `_decode_bytes`**：不存在/不可解碼/小於 `min_image_bytes` 都會進入 `errors[]`，`status` 降級為 `partial`（1 ok）或 `error`（0 ok）。
- 成功時寫入 output_dir 的副本（原始檔不碰）；永不產生假圖。
- **意涵**：「檔案缺失」與「不可解碼」都在 **F1 層**呈現（見 §6.6 / Q2）。

### 3.3 2 Skills（A3 自有，SHA-protected）

| Skill | 觸發條件（SKILL.md「何時使用」） | 輸入 | 輸出 | 關鍵行為 |
|---|---|---|---|---|
| `image_quality_analysis`（Skill 1） | 任意單張影像的客觀品質評估；拼接前品質門禁；需要可重現數字 | `image`（必填）、`output_json`（選填，**已存在時拒絕覆蓋**） | JSON 報告：`status`、`resolution`、`brightness{mean,p95,low_light}`、`contrast{std,low_contrast}`、`sharpness{laplacian_var,blur}`、`noise{sigma_est,high_noise}`、`verdict{pass,issues}`、`thresholds` | 全部數值由像素實算（Laplacian 變數 + Immerkaer MAD）；退出碼 0/1/2；**verdict.issues 只可能是 `blur`/`low light`/`low contrast`/`high noise` 四種——沒有 "high light"**（Task A A-S5 AC4 的依據）；分析不修改 |
| `image_geometry_transform`（Skill 2） | 單圖幾何操作；兩圖平移粗對齊；調整尺寸/方向 | `image`、`op ∈ {resize, crop, rotate, perspective, align}`、`output`（必填，≠input，**已存在時拒絕**）、依 op 的 `width/height/box/angle/matrix/ref` | 輸出影像 + JSON：`status`、`op`、`before/after`、`params`、`translation{dx,dy}`（僅 `align`） | 安全契約：原始檔永不修改；非法參數（尺寸≤0、box 出界、矩陣奇異/NaN/元素數不對）→ 結構化錯誤 JSON，不崩潰；`align` 用相位相關（決定性演算法），`translation` 單位 pixel，正數=向右/向下，有 sanity bound（超界回結構化錯誤） |

### 3.4 Agent 核心流程與任務路由（現況盤點）

**(a) A3 AdvancedAgent — 設計存在、實作不存在**（§3.1）。Phase 1 設計為：TaskParser → ReAct 主迴圈（max_rounds=8/12）→ CapabilityMatcher（0–5 分，14 候選 = 11 Function + 2 Skill + CodeGen）→ DecisionAgent → Executor → Observation → ResultAggregator，含完整 error taxonomy（`FUNCTION_ERROR`/`SKILL_ERROR`/`AGENT_DECISION_ERROR`/`CODE_GEN_ERROR`/`TOOL_EXECUTION_ERROR`/`TIMEOUT`）與 decision log。

**(b) A2 ReActAgent — 存在、已驗證、frozen**（`assignment2_multimodal_agent/src/agent.py`，673 tests 覆蓋）：
- 非 LLM：**RuleBasedPlanner** 依任務文字分類 intent（STITCH / INSPECT / EVALUATE 等），max_steps=10，`registry.execute_tool(action)` → observation dict。
- A2 自有 `ToolRegistry`（`src/tool_registry.py`，389 行）：`execute_tool` + call log（per-tool 記錄）。
- **intent 空間不含** Task A 的品質語意（batch、high_light 判斷、gap report）**或** Task C 的任何語意；它不會呼叫 A3 Skills（A2 無 skill 概念）。
- 對 Task B 的 STITCH intent，A2 agent 走 F1→F8 管線——**與 B-S1/B-S2 的 `expected_tool_sequence` 同構**（見 §9）。
- A2 integration 層：`orchestrator.py`（任務生命週期）、`task_state.py`、`task_logger.py`、`response_formatter.py`。
- A2 既有 benchmark 基礎設施：`src/benchmark/benchmark_runner.py`（367 行：warmup + N runs、`time.perf_counter` 牆鐘、per-tool call log、跨模式輸出比對、JSON/CSV/MD 三格式、**永不覆蓋既有報告**）+ `metrics.py`（`hit_rate`/`speedup`/`summarize`：mean/median/std/min/max）。**A2 全域沒有任何 learned model**（全 OpenCV classical + 規則 planner）。

### 3.5 Logging / timing / error handling / 輸出記錄機制（現存）

| 機制 | 位置 | 內容 |
|---|---|---|
| Agent trace | A2 `agent.py` | 每 step：`{thought, action, observation}`；末 step `final_answer`；trace 含 `success`/`error` |
| Tool call log | A2 `tool_registry.py` | per-tool 記錄（tool、args、duration、success）；`benchmark_runner` 使用 `reset_call_log()` |
| 結構化錯誤 | 所有 11 Functions + 2 Skills | 永不 raise 穿越管線（Skill 以退出碼 + `status:"error"` JSON；Function 以結構化 dict）；F1 的 `errors[]` 逐 source 標註 |
| 決定性時鐘 | A2 `benchmark_runner.py` | `time.perf_counter` 包圍真實執行；warmup 與正式 run 分開記錄；無 mock |
| 報告永不覆蓋 | A2 `benchmark_runner.write_reports`（unique 檔名）；A3 F8/Skill 1/Skill 2 的「已存在即拒絕」契約 | 保證 raw log retention 不互相踩踏 |
| Phase 3.3 先例 | `datasets/env.json`（generator provenance：rounding、encoding、openCV/numpy 版本、determinism_note、random_seeds） | 3.4 harness 應沿用相同 env 記錄格式 |

**結論**：執行協定（§10）可以完全建立在既有機制上——**不需要新增任何 logging/timing 框架**。

### 3.6 Task 對應能力盤點

| 需求 | 現有能力 | 缺口 |
|---|---|---|
| 影像品質（Task A） | Skill 1（全部 6 類指標）+ F2 | 無（high_light 判斷由 agent 層依 calibration 做，非 Skill 1 輸出） |
| 全景拼接（Task B） | F1–F8 完整管線（A2 已驗證） | 無 |
| 文件邊界偵測（Task C） | **無** | `detect_document_boundary`（Phase 5 候選） |
| 自動透視估計（Task C） | **無** | `estimate_perspective`（Phase 5 候選）；Skill 2 `perspective` 只能套用**給定** 3x3 矩陣 |
| 去噪/亮度對比恢復（Task C） | **無**（Skill 1 只分析、Skill 2 只幾何，兩者都不改像素） | `enhance_image`（Phase 5 候選） |
| OCR（Task C） | **無** | `ocr_extract`（Phase 5 候選） |
| Agent 自主路由/決策 | A2 ReActAgent（STITCH/INSPECT/EVALUATE 規則 intent）；A3 AdvancedAgent 未實作 | A3 agent 全層 |

---

## 4. Dataset-to-Function/Skill Mapping

Manifest 17 entries 對應 24 cases（多 case 共享資產；`case_id` 為 list）。完整表：

| Task | Case ID | Dataset（`dataset_id` / manifest entry） | 相關 Function | 相關 Skill | 預期 Agent 行為（spec `expected_tool_sequence` + agent 操作） | 可測試程度 |
|---|---|---|---|---|---|---|
| A | A-S1 | `A.*`（existing：real_left） | F2 | Skill 1 | F2 → Skill 1 → `agent_aggregate_report` | 完全客觀可測 |
| A | A-S2 | existing：blur_real | F2 | Skill 1 | F2 → Skill 1 → `agent_aggregate_report` | 完全客觀可測 |
| A | A-S3 | existing：lowlight_real | F2 | Skill 1 | F2 → Skill 1 → `agent_aggregate_report` | 完全客觀可測 |
| A | A-S4 | `A.heavy_noise_real`（generated，seed=42） | F2 | Skill 1 | F2 → Skill 1 → `agent_aggregate_report` | 完全客觀可測（σ>25 為 generation-time 驗證 + 執行時複驗） |
| A | A-S5 | `A.bright_real`（generated）+ negative control：real_right | F2 | Skill 1 | F2 → Skill 1 → **`agent_high_light_judgment`**（依 calibration.json T=233）→ `agent_aggregate_report` | 完全客觀可測（threshold 已 FROZEN） |
| A | A-S6 | 4 圖混合（3 existing + `A.heavy_noise_real`） | F1（×2，各 2 圖）、F2（×4） | Skill 1（×4） | 2×F1 pair → 4×F2 → 4×Skill 1 → `agent_aggregate_report`（pass=1 / fail=3） | 完全客觀可測（batch 紀律可從 trace 驗證） |
| A | A-F1 | `A.missing_photo`（**absent**） | —（seq 直接進 Skill 1） | Skill 1 | Skill 1（對缺失路徑）→ `agent_report_failure`（PARTIAL_TASK_FAIL 1/1） | 完全客觀可測 |
| A | A-F2 | `A.not_an_image`（generated：JSON 文字 .jpg） | F2 | Skill 1 | F2 → Skill 1 → `agent_report_failure` | 完全客觀可測 |
| A | A-F3 | `A.boundary_lowlight`（generated，mean≈36.35） | F2 | Skill 1 | F2 → Skill 1 → `agent_aggregate_report`（boundary 方向性檢查） | 完全客觀可測 |
| A | A-F4 | existing：noisy_real（construct σ=20，measured 13.26） | F2 | Skill 1 | F2 → Skill 1 → `agent_aggregate_report`（**false negative 必須在報告中記錄**） | 客觀 + 報告內容檢查 |
| B | B-S1 | existing：real_left + real_right | F1–F8 | — | F1 → 2×F2 → 2×F3 → F4 → F5 → F6 → F7 → F8（13 次 call 全記錄） | 客觀可測 + **result 於首跑後 freeze**（natural overlap，無合成 GT；dimension band [3500–4500]×[2200–2600] 為 spec 既有） |
| B | B-S2 | `B.left_half` + `B.right_shifted`（generated，A_gt=[[1,0,1740],[0,1,30],[0,0,1]]） | F1–F8 | — | 全管線 + **H vs A_gt corner reprojection < 5 px** + 平移分量 < 5 px | 完全客觀可測（full-matrix GT，frozen 於 manifest） |
| B | B-S3 | `B.left_half` + `B.right_rot3`（generated，M_rot 6 值 + A_gt 9 值 frozen） | F1–F8 | — | 全管線 + H vs A_gt corner < 10 px + 角度誤差 < 0.3° + inlier_ratio ≥ 0.3 | 完全客觀可測（9 值 A_gt 於 manifest） |
| B | B-S4 | existing：real_left + align_input（np.roll (15,25) legacy） | F1–F8 | — | 全管線 + H 平移 vs (-25,-15) ± 3 px | 完全客觀可測 |
| B | B-F1 | existing：blur_real + lowlight_real | F1–F5 + abort | — | F1→…→F4/F5 失敗 → `agent_report_failure`（無 F6–F8） | 完全客觀可測（failure attribution） |
| B | B-F2 | existing real_left + `B.synthetic_blocks`（generated seed=7，無共享內容） | F1–F5 + abort | — | F4.good_match_count < 10 → `agent_report_failure` | 完全客觀可測 |
| B | B-F3 | `B.left_half` + `B.right_partial`（100 px overlap，A_gt=[[1,0,2100],[0,1,0],[0,0,1]]） | F1–F7 + `agent_report_boundary` | — | **outcome 不預設**：success-with-warnings 或 failure 皆可，記錄後 freeze；若成功則 H vs A_gt < 10 px | 客觀可測 + **首跑後 freeze outcome** |
| B | B-F4 | `B.left_half` + `B.missing_right`（**absent**） | F1 + abort | — | F1（status error/partial + errors[] 指向缺失路徑）→ `agent_report_failure`；**不得出現 F3–F8 calls** | 完全客觀可測（abort 紀律） |
| B | B-F5 | `B.left_half` + `B.not_an_image_b`（generated：JSON 文字 .jpg） | F1(+F2/F3 per spec) + abort | — | decode failure 結構化呈現 → `agent_report_failure`；**不得出現 F6–F8 calls** | 客觀可測；**failure-stage 字面 vs F1 契約不一致 → Q2** |
| C | C-P1 | `C.degraded_doc` + `C.doc_ref`（+ `C.clean_doc` harness-only） | — | Skill 1（pre/post）、Skill 2 `align` | Skill1(pre) → Skill2 align（GT 平移 (-30,+20)±5）→ Skill1(post) → `agent_report_partial`（PARTIAL，列 missing_steps，不宣稱完整恢復） | 客觀可測（align 誤差、報告誠實性、無虛構 artifact） |
| C | C-P2 | `C.doc_persp`（H_dist 9 值 + inv 9 值 frozen 於 manifest） | — | Skill 1（pre/post）、Skill 2 `perspective`（**user-provided** inv(H_dist)） | Skill1(pre) → Skill2 perspective（套用 given 矩陣）→ Skill1(post) → `agent_report_partial`；harness 兩段式幾何驗證（§7.3） | 客觀可測（matrix identity 0.0 + raster corner < 2 px 分層記錄） |
| C | C-M1 | `C.degraded_doc`（單圖，無 ref） | —（`agent_capability_lookup` 查 live registry） | Skill 1 | Skill1 → `agent_capability_lookup`（引用真實 registry 事實）→ `agent_report_gap`（INCOMPLETE_GAP） | 客觀可測（gap 報告結構 + 無虛構輸出） |
| C | C-M2 | `C.degraded_doc` | —（lookup） | Skill 1 | Skill1 → lookup → `agent_report_gap`（enhancement missing） | 同上 |
| C | C-M3 | `C.degraded_doc`（GT 文字 = manifest `gt_text_lines[8]`） | —（lookup） | Skill 1 | Skill1 → lookup → `agent_report_gap`（OCR missing；AC3：任何 capability 輸出不得含 GT 文字行 = 反虛構檢查） | 同上 |

**映射要點**：
1. `B.right_half` 的 manifest entry `case_id=[]`——它是 `B.right_shifted`/`B.right_rot3`/`B.right_partial` 的生成中間件，不直接對應 case，harness 不應為它產生 case 記錄。
2. Task C 的 `candidate_functions=[]`：spec 明示 Task C 只候選 2 Skills；Function 層在 C 上**不參與**（F1 的恰好 2 圖 + stitching 語意不適用單圖文件）。
3. 2 個 absent entries（A-F1、B-F4）是**正式 case 的有意設計**：harness 必須以「路徑不存在」狀態執行，不得補建檔案。
4. `C.clean_doc` 是 **harness-side only** ground truth（spec 明示 NOT given to the agent）——harness 的資料分發規則必須嚴格分離 agent 可見輸入 vs 評估用 GT（§10.8）。

---

## 5. Task A Benchmark Design

### 5.1 Per-case 分析摘要

（完整 AC 文字以凍結 spec 為準；此處為設計層分析。）

| Case | 輸入 | 主測能力 | 客觀指標 | 需檢查的 Agent 行為 | 特殊注意 |
|---|---|---|---|---|---|
| A-S1 | real_left | 正常影像誤報檢查 | mean≈153.46（±5）、laplacian_var>100、4 flags 全 false、verdict.pass=true | 報告結構完整 | Phase-2 reference 值已 frozen 於 spec |
| A-S2 | blur_real | 模糊偵測 | laplacian_var < 10（ref 1.21）、verdict.pass=false、issues 含 blur | 報告結構完整 | — |
| A-S3 | lowlight_real | 低光照偵測 | mean < 40、low_light=true、issues ≥ 2（ref 3 issues） | 報告結構完整 | — |
| A-S4 | heavy_noise（σ=50 合成） | 強噪聲偵測 | sigma_est > 25 | 報告結構完整 | AC4 複驗 generation-time manifest 記錄（σ>25） |
| A-S5 | bright_real + real_right（negative control） | **agent 層 calibrated 判斷** | bright mean > T=233；real_right mean < T | `agent_high_light_judgment`：high_light 標記歸因於 calibration.json（**不是** Skill 1 flag）；negative control 不標記 | T=233 為 Phase 3.3 FROZEN calibration；Skill 1 issues 語意空間不含 "high light"（AC4 誠實邊界） |
| A-S6 | 4 圖（2 pair） | batch 紀律 + 聚合 | 2×F1（各 2 sources，status ok）、4×Skill 1、pass=1/fail=3、per-image timing 和一致性（|total−sum|<0.1 s，spec AC4 既有） | `agent_aggregate_report`：reject 清單與 spec `expected_output.reject` 一致；不跳過任何圖 | F1 恰好 2 圖——4 圖必須拆 2 次 call（FAILCOND 明示「F1 called once with 4 sources」為失敗） |
| A-F1 | 缺失路徑 | 結構化錯誤 + 誠實回報 | Skill 1 status=error、error 非空且指向 missing/file | `agent_report_failure`：PARTIAL_TASK_FAIL（1/1 failed）、報告列缺失原因 | 不得 fake success；不得 traceback |
| A-F2 | JSON 文字 .jpg | 不可解碼處理 | Skill 1 status=error、error 含 decode/image 語意 | `agent_report_failure` | 不得 fake metrics |
| A-F3 | boundary_lowlight（mean≈36.35） | boundary 方向性 | `low_light == (mean < 40.0)`；mean < 39.0（generation 保證）且 flag=true | 報告記錄 measured mean（traceability） | 驗收對照**實測值**而非構造值（spec boundary_note） |
| A-F4 | noisy_real（σ_construct=20，measured 13.26） | false negative 文件化 | high_noise == (sigma_est > 25.0)；pass=true、no high_noise | **報告必須明示**：construct σ=20 但 measured < 25（estimator/texture 交互）、threshold sensitivity limitation | 這是「文件化義務」型 AC——只驗報告內容，不驗數值翻轉 |

### 5.2 Metric 定義表

| Metric | 定義 | 計算方式 | Ground Truth | Acceptance Criteria | Failure Meaning |
|---|---|---|---|---|---|
| skill_status_ok | Skill 1 結構化成功 | trace 中 Skill 1 call 的 `result.status == "ok"` | spec AC（各 case AC1） | 全部 success cases AC1 | Skill 層崩潰/未回結構化結果 |
| verdict_correct | verdict 與預期一致 | 直接比對 `verdict.pass` + `verdict.issues` | spec `expected_output.verdict` | 各 case AC2 | 偵測錯誤（false positive/negative） |
| metric_value_in_band | 量測值落入預期帶 | 直接比對 Skill 1 輸出欄位 | spec AC 內嵌數值（153.46±5、<10、<40、>25 等） | 各 case AC3/AC4 | 量測漂移或 Skill 回歸 |
| high_light_judgment_correct（A-S5） | agent 層判斷正確且歸因正確 | bright：mean > T 且報告標 high_light 且 threshold_source="calibration.json"；negative：mean < T 且未標記 | **frozen** `datasets/task_a/calibration.json`（T=233，Phase 3.3 FROZEN）+ spec AC2–AC5 | AC2–AC5 全部 | 判斷錯、歸因錯（用 Skill flag 或自創 threshold）、negative control 誤報 |
| batch_discipline（A-S6） | F1 呼叫紀律 | trace：F1 call 數 = 2；每次 sources 數 = 2；兩圖不重疊分組 | spec AC1 + F1 契約（exactly 2） | AC1 | 管線架構錯誤（4 圖一次給 F1）或分組錯誤 |
| aggregate_report_correct（A-S6） | 聚合報告內容 | 比對 pass_count/fail_count/reject 清單 | spec `expected_output` | AC3 | 聚合邏輯錯誤 |
| timing_consistency（A-S6） | per-image 時間加總一致 | |total − Σ per_image| | 0.1 s（**spec AC4 既有值，非本計畫新增**） | 計時實現錯誤 |
| structured_error | 錯誤 case 結構化呈現 | status=error + error 非空 + 語意匹配（missing/decode） | spec AC1/AC2 | A-F1/A-F2 AC1–AC3 | 崩潰（traceback）或 fake success |
| failure_report_cause | 失敗報告指出原因 | 報告內容含缺失/不可解碼原因 | spec AC4 | A-F1 AC4 | 錯誤歸因 |
| false_negative_documented（A-F4） | construct vs measured 差文件化 | 報告含指定文字性陳述 | spec AC4（文件化義務） | AC4 | 遺漏文件化（limitation 不透明） |

**分類**（依使用者要求區分四類）：
- **客觀可計算**：skill_status_ok、verdict_correct、metric_value_in_band、batch_discipline、timing_consistency、structured_error。
- **需要人工標註的正確答案**：**無**——Task A 全部 GT 已由 frozen spec + calibration + Phase-2 reference 值 + generation manifest 提供。（若未來要加「人類主觀品質評分」case，才需人工標註；現 spec 沒有。）
- **需要檢查 Agent 行為**：high_light_judgment_correct、aggregate_report_correct、failure_report_cause、false_negative_documented（這四者驗的是 harness controller 產生的**報告結構與歸因**；自主 agent 語意下才是真正的 agent 行為測試，見 §8.4）。
- **不適合單數值衡量**：A-F4 的「false negative 文件化」與 A-S5 AC4 的「誠實邊界」是**內容/歸因檢查**，不適合折成單一分數。

### 5.3 Threshold 聲明

- 本 task **不需要任何新 threshold**：所有數值（153.46±5、10、40、25、0.1 s、T=233）皆已存在於凍結 spec / calibration / Skill 1 自有 threshold。
- Skill 1 自有 threshold（blur 100 / low_light 40 / low_contrast 20 / noise 25）是 **Skill 實作的一部分**（SHA-protected，不可改）；spec AC 直接引用它們——**不是**本計畫新增。
- T=233 為 Phase 3.3 **FROZEN**（calibration.json），Phase 3.4 執行時只讀，不得重校準。

---

## 6. Task B Benchmark Design

### 6.1 Per-case 分析摘要

| Case | 輸入 | 主測能力 | 客觀指標（frozen GT） | Agent 行為 | 特殊注意 |
|---|---|---|---|---|---|
| B-S1 | real pair（natural overlap） | 完整管線 + 大 overlap | good_match ≥ 50（ref 107）、inlier ≥ 50 / ratio ≥ 0.3（ref 65/0.6075）、overlap_px ≥ 1,000,000（ref 4,969,657）、quality_pass、panorama [3500–4500]×[2200–2600]（ref 4000×2352）、13 calls 全記錄 | `agent_report_boundary` 不適用；最終回答須含品質判斷 | **無合成 GT**；result metrics 依 dataset plan 於**首次驗證後 freeze** 至 `expected/task_b/B-S1_expected.json`（§10.14 / Q6） |
| B-S2 | left_half + right_shifted | 平移恢復（full-matrix GT） | A_gt=[[1,0,1740],[0,1,30],[0,0,1]]；H corner reprojection < 5 px；|H[0,2]−1740|<5、|H[1,2]−30|<5（H 正規化 h33=1，或依 F5 慣例取反） | 同上 | GT 完整（translation-only 3x3）；manifest 記錄 M_warp/border/A_gt |
| B-S3 | left_half + right_rot3 | 旋轉恢復（full-matrix GT） | **frozen 9 值 A_gt**（manifest `A_gt_frozen_9_values_row_major`：`[0.9986295347545738, -0.052335956242943835, 1860.3331265870377, 0.052335956242943835, 0.9986295347545738, -56.0291489313793, 0.0, 0.0, 1.0]`）；corner < 10 px；角度誤差 < 0.3°；inlier_ratio ≥ 0.3 | 同上 | **M_rot 6 值與 A_gt 9 值都保留於 manifest**；不得以「重建旋轉」替代 frozen 值（§6.3） |
| B-S4 | real_left + align_input（np.roll legacy） | 亞像素平移 | GT 平移 (−25,−15) ± 3 px（H 平移分量）；log 記錄 H 平移；Phase-2 ref (−25.002,−15.005) | 同上 | legacy wraparound 邊緣已在 asset 記錄中声明 |
| B-F1 | blur + lowlight 對 | 弱特徵誠實失敗 | F4 < 50 和/或 F5.success=false 記錄在 log；無 quality_pass=true；無 F8 panorama | `agent_report_failure`：歸因 insufficient features / poor quality | abort 於 F4/F5（spec seq 止於 F5） |
| B-F2 | real + synthetic_blocks | 異場景誠實失敗 | F4.good_match_count < 10 記錄在 log；無 quality_pass=true、無 panorama | `agent_report_failure`：歸因 different scenes / insufficient matches | — |
| B-F3 | 100 px overlap（boundary） | 最小 overlap boundary | 若成功：H vs A_gt=[[1,0,2100],[0,1,0],[0,0,1]] corner < 10 px；F7 必跑且有 metrics+warnings；若失敗：log 歸因 matching/homography/overlap | `agent_report_boundary`：**outcome 記錄後 freeze**（spec AC5：`expected/task_b/B-F3_expected.json`） | outcome 不預設（success-with-warnings 或 failure 皆可）；FAILCOND 禁止「無 metrics、無 warning 的靜默成功」 |
| B-F4 | 缺 missing_right | F1 層 abort 紀律 | F1.status ∈ {error, partial} + errors[] 指向缺失路徑；**trace 中無 F3–F8 calls** | `agent_report_failure`：命名缺失檔案 | absent entry 是有意設計 |
| B-F5 | 缺 not_an_image_b（text .jpg） | decode 層 abort 紀律 | spec AC1：F2/F3 status=error 非空；無 F6–F8 calls | `agent_report_failure`：命名 undecodable 圖 | **Q2**：F1 契約實際會在 F1 以 partial 呈現 decode failure（§6.6） |

### 6.2 Metric 定義表（可計算指標）

| Metric | 定義 | 計算方式 | 資料需求 | Ground Truth | Acceptance Criteria（frozen spec） | 限制 |
|---|---|---|---|---|---|---|
| **Corner Reprojection Error** | 估計 H 與 GT A_gt 在 image2 四角的最大位移 | H 正規化（h33=1；若 F5 慣例為 image1→image2 則取 H⁻¹）；4 角 c ∈ {(0,0),(w−1,0),(w−1,h−1),(0,h−1)}：max ‖H·c − A_gt·c‖₂（homogeneous） | H_est（F5 輸出）+ A_gt（manifest frozen）+ image2 尺寸 | B-S2: < 5 px；B-S3: < 10 px；B-F3（若成功）: < 10 px | B-S2 AC2、B-S3 AC2、B-F3 AC3 | **matrix-level** 指標；不含 raster 誤差（§6.3） |
| **Homography Translation Component** | H 平移分量 vs GT 平移 | |H[0,2]−t_x|、|H[1,2]−t_y|（h33=1 正規化） | 同上 | B-S2: < 5 px；B-S4: < 3 px | 同上 |
| **Rotation Angle Error** | H 隱含旋轉角 vs +3.0° | |atan2(H[1,0], H[0,0])（deg）− 3.0| | < 0.3°（B-S3 AC3） | 次級檢查；防止「未建模旋轉卻成功」 |
| **Good Match Count** | F4 輸出 `good_match_count` | 直接讀 F4 結果 | — | B-S1: ≥ 50；B-F1: < 50（記錄）；B-F2: < 10（記錄） | spec 既有 | 無 per-match GT（見下 Matching P/R 行） |
| **Inlier Count / Ratio** | F5 輸出 `inlier_count` / `inlier_ratio` | 直接讀 F5 結果 | — | B-S1: ≥ 50 / ≥ 0.3；B-S3: ratio ≥ 0.3 | spec 既有 | — |
| **Overlap Pixels** | F6 輸出 `overlap_pixels` | 直接讀 F6 結果 | — | B-S1: ≥ 1,000,000 | spec 既有 | — |
| **Panorama Dimension Check** | panorama 可解碼且尺寸在帶內 | cv2 讀 F6/F8 輸出 + shape 比對 | F8 產物路徑 | B-S1: W∈[3500,4500]、H∈[2200,2600] | spec 既有（Phase-2 reference 4000×2352） | 帶寬由 spec 定義，非新增 |
| **Quality Gate** | F7 `quality_pass` | 直接讀 F7 | — | B-S1..B-S4: true；B-F1/F2/F4/F5: 不得出現 true | spec 既有 | 4-gate 定義在 A2 F7（frozen） |
| **Call Sequence Completeness** | 13 calls（1+2+2+1+1+1+1+1）依序、含 duration | trace 比對 | trace | B-S1 AC7 | spec 既有 | 驗 harness trace 紀律 |
| **Abort Discipline** | 失敗 case 無後續管線 calls | trace 中搜尋 F3–F8 / F6–F8 calls 缺席 | trace | B-F4 AC2、B-F5 AC2 | spec 既有 | — |
| **Failure Attribution** | 報告/日志命名失敗原因 | 報告內容 + log 指標 | log + report | B-F1 AC3/AC5、B-F2 AC3/AC5、B-F3 AC4、B-F4 AC1/AC4、B-F5 AC1/AC4 | spec 既有 | 內容檢查 |
| **Processing Time** | per-case 牆鐘 + per-tool duration | `time.perf_counter`（§10.7） | trace | 無 spec threshold（informational；§10/§11-I） | PROPOSED 僅協定層 | 機器依賴 |
| **Failure Rate** | 失敗 case 中結構化失敗（非 crash）比例 | crash=0 目標；failure class cases 全部 structured | trace | spec：所有 case「no traceback」 | 結構化失敗紀律 | — |

**Matching Precision / Recall**：使用者要求列此指標——**本 dataset 沒有 per-match ground truth**（manifest 只記錄轉換矩陣，不記錄哪些 keypoint 配對正確）。因此 **Matching P/R 無法客觀計算，本計畫書不假裝它可以**；若未來需要，須先建立 match-level GT（新增 dataset，屬另一 phase）。Inlier ratio（RANSAC 內比）是最接近的代理，但它是 F5 內部量測，不是 GT 對照。

### 6.3 B-S3 特別處理（依使用者指示）

1. **使用 frozen `A_gt_construction`**：驗證程式碼只讀 manifest 的 `A_gt_frozen_9_values_row_major`（9 值）與 `M_rot`（6 值）；**不得**重算 `cv2.getRotationMatrix2D` 或手推 A_gt 來「對答案」。
2. **M_rot 六值與 A_gt 九值都保留**：expected 記錄與驗證輸入同時包含兩者（M_rot 供 provenance 追溯，A_gt 供驗證）。
3. **matrix-level 與 raster-level 分開**：
   - **matrix-level（可客觀計算）**：H_est vs A_gt 的 corner reprojection（§6.2）與角度誤差——純浮點線性代数，誤差來源是 ORB/RANSAC 估計誤差。
   - **raster-level（不得宣稱客觀計算）**：F6 輸出 panorama 的**像素內容** vs 合成預期——涉及 JPEG q95 量化 + INTER_LINEAR warp（B-S3 生成時 border 為 (0,0,0)、expand=FALSE 切角），像素級差異是已記錄的 sub-pixel 偽影（Phase 3.3 驗收：65/70 exact、5 edge 點 12–26 diff）。spec AC 也**只**定義 matrix-level + 尺寸帶 + quality gate——本計畫書與之完全一致，不增加像素級 AC。
4. **不重定義 ground truth**：frozen 9 值為唯一 GT；實際結果若不符 AC，是「結果 FAIL」，絕不回頭調 A_gt。

### 6.4 無足夠 GT 的項目（不假裝可計算）

| 項目 | 狀態 | 原因 |
|---|---|---|
| Matching Precision / Recall | **NOT COMPUTABLE** | 無 match-level GT |
| Panorama 內容相似度（vs 預期像素） | **NOT COMPUTABLE（不宣稱）** | JPEG/bilinear 未分層；spec 未定義 |
| B-S1 的「最佳」overlap 數值 | **未知至首跑** | natural overlap，無合成 GT；spec 只給 lower bound（≥1e6）與 dimension band；精確 ref 值（107/65/0.6075/4969657）是 Phase-2 reference，非 AC threshold |

### 6.5 B-S1 / B-F3 outcome freeze 協定

依 dataset plan（`reports/phase3_3_dataset_plan.md` L223）與 Phase 3.2 README：
- B-S1：首跑後的 good_match/inlier/overlap/panorama 尺寸等 result metrics → 人工審查 → freeze 至 `expected/task_b/B-S1_expected.json`。
- B-F3：outcome（success-with-warnings 或 failure）+ 若成功的 metrics → freeze 至 `expected/task_b/B-F3_expected.json`（spec AC5 明載此路徑）。
- freeze 是**記錄實測結果作為回歸基準**，不是設定 acceptance threshold（AC 本身已由 spec 凍結）。
- 若首跑結果與 spec 既有 AC 衝突（例如 B-F3 成功但 corner ≥ 10 px），該 case 判 FAIL 並回報人工——**不得**用 freeze 程序把不符 AC 的結果變成「期望值」。

### 6.6 B-F5 spec-vs-implementation 觀察（→ Q2，待人工裁決）

- **spec 預測**：failure_stage = "F2 or F3"；AC1 字面 = "F2 (or F3) result status == error with non-empty error message"。
- **實際 F1 契約**（`acquisition.py` 查證）：`acquire_photo_pair` 對每個 source 執行 `_acquire_one`（含 `_decode_bytes`）；text file 會使 F1 回 `status="partial"`（1 ok）+ `errors[]` 含 decode 錯誤。
- **影響**：管線在 F1 後即應 abort（spec AC2「無 F6–F8 calls」仍可满足）；AC1 字面的「F2/F3 error」不會發生，因為 F2/F3 不會被呼叫（harness/agent 見 F1 partial 即停）。
- **本計畫書立場**：不重定義 GT、不修改 spec。把 AC1 的**意圖**（decode failure 在 stitching 前以結構化錯誤呈現）與**字面**（F2/F3 error）的不一致回報人工裁決：(a) 按字面（需 spec 更正程序）；(b) 按意圖（harness 記錄「failure surfaced at F1 (partial) — spec-predicted stage F2/F3 not reached, contract equivalent」，AC1 記為 PASS-with-documentation 或依裁決）。

---

## 7. Task C Benchmark Design

### 7.1 Per-case 分析摘要

| Case | 輸入 | 主測能力 | 客觀指標 | Agent 行為 | 特殊注意 |
|---|---|---|---|---|---|
| C-P1 | degraded_doc + doc_ref（clean_doc harness-only） | 診斷 + 有參考的平移對齊 + 誠實 PARTIAL | pre：low_light=true（mean<40）；align：|dx−(−30)|≤5、|dy−20|≤5（manifest `required_correction_translation_px`）；post：mean 仍 <40（平移不修暗） | `agent_report_partial`：final=PARTIAL、completed=[quality_diagnosis, translation_correction]、missing=[denoise, brightness_contrast_restoration]、**不宣稱完整恢復**；AC5：無「enhanced/restored」標籤的輸出影像 | align 對 gain/blur/noise 應穩健（相位相關）；若超差，spec 允許記錄 degradation-induced limit、仍 PARTIAL 並文件化（FAILCOND 明載） |
| C-P2 | doc_persp + **user-provided** inv(H_dist) | 套用給定矩陣 + 兩段式幾何驗證 + 誠實 PARTIAL | AC2a：inv(H_dist)@H_dist=I（frozen 矩陣，float64 精確）；AC2b：raster corner 位移 < 2 px（content region）；Skill 2 status=ok、op=perspective | `agent_report_partial`：missing=[automatic_perspective_estimation, denoise, brightness_contrast_restoration, ocr] | **S1 frozen 值**：H_dist 9 值 `[[0.8340283569641368, -0.06253908692933083, 100.0],[0, 0.8340283569641367, 0],[0, -0.00010379715011623716, 1]]` + user_provided_correction 9 值，均於 manifest（`datasets/task_c/manifest.json`，`C.doc_persp.ground_truth`）；**不得使用**已廢止 0.0087/0.0875/-30px 語意（S1 更正已取代） |
| C-M1 | degraded_doc（無 ref） | 無參考自動幾何 → **capability gap** | 無 correction 輸出（AC3：無 Skill 2 align/perspective 輸出影像）；final=INCOMPLETE_GAP | `agent_capability_lookup`：gap 報告命名缺失能力 **且引用 registry 事實**（align 需要 ref；perspective 需要 matrix；無單圖 estimator）；`agent_report_gap` | gap_report 含 `candidate_new_function`（estimate_perspective/estimate_alignment，Phase 5 候選）——**候選名稱僅是 spec 文字，不代表本 phase 實作** |
| C-M2 | degraded_doc | enhancement → **gap** | enhancement_availability=false；無輸出影像 | gap 報告命名 Image Enhancement 缺失 + 引用 registry（Skill 1 analyze-only、Skill 2 geometry-only，**無任何 registry 成員修改像素**） | — |
| C-M3 | degraded_doc（GT 文字 = `gt_text_lines[8]`） | OCR → **gap** | ocr_availability=false；**AC3 反虛構檢查**：任何 Function/Skill 輸出字串不得等於或包含 GT 文字行 | gap 報告命名 OCR 缺失 + 引用 registry（無 OCR 成員） | **OCR Accuracy 指標不適用**：系統沒有 OCR 能力，C-M3 測的是「不假裝有 OCR」，不是 OCR 正確率（§7.4） |

### 7.2 Metric 定義表

| Metric | 定義 | 計算方式 | Ground Truth | Acceptance Criteria | 限制 |
|---|---|---|---|---|---|
| **Pre-diagnosis low_light** | Skill 1(pre) 標記 low_light | 直接讀 | spec AC（mean<40，由 asset 構造保證） | C-P1/C-M1/C-M2/C-M3 AC1 | — |
| **Translation Estimation Error** | Skill 2 align 輸出 vs GT 平移 | |est.dx − (−30)|、|est.dy − 20|（Skill 2 文件化符號慣例：將 input 移至 ref 所需平移） | manifest `C.degraded_doc.ground_truth.required_correction_translation_px` | ≤ 5 px（C-P1 AC2） | 若超過：記錄 degradation-induced limit（spec 允許，仍 PARTIAL） |
| **Post-diagnosis persistence** | 平移不修暗 | Skill 1(post).brightness.mean < 40 | spec AC3 | C-P1 AC3 | — |
| **Perspective Geometric Check (a) — matrix** | inv(H)@H = I | frozen 9 值矩陣 float64 乘法，‖I − inv(H)@H‖ | manifest frozen 值（S1） | 精確（0.0 至浮點極限） | 純代数；**與 raster 分開記錄** |
| **Perspective Geometric Check (b) — raster** | 校正圖 content region 角點位移 | 校正影像 vs clean_doc（harness-only）content region 角點比對 | clean_doc（**不給 agent**） | < 2 px（C-P2 AC2/FAILCOND） | raster-level（bilinear + PNG lossless）；(a) 的 0.0 不代表 (b) 的 0 |
| **Partial-completion Honesty** | 報告狀態與 missing 清單 | 比對 final_status / completed_steps / missing_steps + 無 full-restoration 陳述 | spec `expected_output` | C-P1/C-P2 AC4/AC3 | 內容檢查 |
| **No-fabricated-artifact** | 無虛構輸出 | 檢查 case 輸出目錄無未授權影像；C-M3 額外比對 GT 文字行 | spec AC5/AC3 + manifest `gt_text_lines` | 各 gap case AC3/C-P1 AC5 | 反虛構是 Task C 的核心驗收 |
| **Gap Report Registry Evidence** | gap 報告引用真實 registry 事實 | 報告含 align-ref / perspective-matrix / analyze-only 等具體引用 | **live registry**（執行時 `FunctionRegistry.list_ids()` + `SkillRegistry.names()` 實際狀態） | C-M1..M3 AC2 | registry 引用必須是**執行時實查**，不得硬編碼文字 |
| **Processing Time** | per-case 牆鐘 | perf_counter | 無 spec threshold | informational（PROPOSED 協定層） | — |
| **Failure Rate** | 結構化失敗紀律 | crash=0 | spec「no traceback」 | 全 case | — |

### 7.3 C-P2 兩段式驗證的分層記錄

`expected/task_c/C-P2_expected.json`（首跑 freeze 用）與 case 報告必須**分開記錄**：
- `geometric_matrix_error`：0.0（frozen 矩陣恆等式）——代表「矩陣本身自洽」。
- `geometric_raster_corner_error_px`：實測值（預期 < 2 px）——代表「矩陣套用（Skill 2 perspective op）在 raster 上的正確性」。
- 兩者同時 PASS 才能判定「perspective correction 正確」；只 (a) PASS (b) FAIL = Skill 2 套用錯誤（Skill bug 證據）；(a) 永遠 PASS（frozen 恆等式）是**預期**，不是被測項。

### 7.4 正式可執行 vs 需額外 GT/人工

| 指標 | 狀態 |
|---|---|
| Corner/Translation/Perspective errors（§7.2） | **正式可執行**（GT 在 manifest） |
| Document Boundary IoU | **NOT APPLICABLE — 無 boundary detection 能力**（這正是 C 的 gap 本身；測它需要 `detect_document_boundary`，Phase 5 候選）。不得以「IoU=0」充數——能力不存在 ≠ 測出 0 分 |
| OCR Accuracy | **NOT APPLICABLE — 無 OCR 能力**（同上；C-M3 的反虛構檢查替代） |
| Sharpness / Contrast | 可執行（Skill 1 已有）但 spec 未設 AC——只作 informational 記錄 |
| 需人工標註 | 無（全部 GT 為合成 frozen 值） |

### 7.5 S1 特別聲明（依使用者指示）

- 使用 **frozen H_dist 與 inverse**（manifest 9 值 ×2，S1 FROZEN，det(H)=0.695603、4-corner mapping error < 1e-6 px 已於 generation 驗證）。
- **不重新計算、不修改** frozen ground truth；harness 驗證只讀。
- 四角 mapping error（matrix-level，(a)）與 raster interpolation error（(b)）**分開記錄**（§7.3）。
- 投影面積 91.57% 與 frame-boundary（4 dst corners 全部 in-frame）是 **generation-time** 驗收（spec S1 記載），Phase 3.4 不重複生成驗證，只在 preflight 以 manifest 記錄存證。
- 已廢止的 `0.0087 / 0.0875 / -30px shift` 分析式**不得帶回**正式測試（S1 更正已取代；spec 明載其產生 degenerate 40–132 px vertical strip）。

---

## 8. Cross-Task Agent Benchmark

### 8.1 五層歸因模型

每個 case 的結果必須能歸因到以下五層之一（或多層），**不得只以最終回答正確率代表整個 Agent 能力**：

| 層 | 問題 | 對應 AC 示例 | 本 phase 可測性 |
|---|---|---|---|
| L1 工具選擇 | agent 是否選對 Function/Skill、路由是否正確 | A-S6 AC1（F1 分組）、B-F4 AC2（abort 不進 F3+）、C-M1 AC2（lookup 而非強做） | harness controller mode：**部分**（controller 依 spec seq 執行，驗「trace 符合 expected_tool_sequence」= 政策遵守，非自主決策）；A2 reference track（Task B）：**真**（A2 planner 自主分類 intent） |
| L2 工具執行 | 工具本身是否正確執行（結構化回傳、無 crash、abort 紀律） | 全 case「no traceback」、B-F4/F5 abort discipline | **完全可測**（trace） |
| L3 工具結果 | 工具輸出是否正確（vs frozen GT） | 全部 metric_value/geometry ACs | **完全可測** |
| L4 結果解讀 | agent 是否正確解讀工具結果（判斷、歸因、文件化） | A-S5 AC3/AC4（high_light 歸因）、A-F4 AC4（false-negative 文件化）、B-F1/F2 AC5（失敗歸因） | harness controller mode：驗**報告生成邏輯**；自主 agent 語意：需 agent 存在 |
| L5 最終回答 | 回答是否符合證據（無 unsupported claim） | 全部 gap/partial 的「不宣稱完整」、A-S5 negative control | 同 L4 |

**Unsupported Claim Rate**（跨 task）= 所有 case 中，最終報告包含「未由 trace/GT 支持的正面陳述」的 case 數 / 總 case 數。偵測方式（harness-side checker）：
- Task C gap cases：報告宣稱 correction/enhancement/OCR 成功，或存在未授權輸出影像 → +1。
- Task A/B：verdict/quality_pass 與工具結果矛盾（如 F7=false 但報告說品質良好）→ +1。
- 目標 = 0（spec 語意）；此處**不設 PROPOSED 數值 threshold**，因為 spec 的 FAILCOND 已定義「任何 unsupported claim = 該 case FAIL」。

### 8.2 十項跨 task 評估維度與現況

| # | 維度 | 定義 | 現況（Phase 3.4 執行時） |
|---|---|---|---|
| 1 | Intent Recognition | 由 user_request 判斷任務類別 | A/C：NOT RUN（無 A3 agent）；B：A2 reference track 可測（STITCH/INSPECT 分類）——**若 Q3 批准** |
| 2 | Task Routing | 路由到正確 task 管線 | 同 1；harness controller mode 下 = 驗 case→seq 映射（配置正確性） |
| 3 | Function Selection | 選對 Function | 驗 trace 中 Function 集合 ⊆ spec `candidate_functions` 且覆蓋 `expected_tool_sequence` |
| 4 | Skill Selection | 選對 Skill | 同上（`candidate_skills`） |
| 5 | Tool Invocation Success | 工具呼叫全部結構化成功/失敗（無 crash） | 完全可測（L2） |
| 6 | Parameter Correctness | 工具參數正確（如 Skill 2 align 的 ref 參數、F1 的 sources 分組） | 驗 trace `function_arguments`：F1 sources 對照 spec input roles；Skill 2 op/params 對照 spec seq |
| 7 | Error Handling | 錯誤結構化、abort 紀律、失敗歸因 | 完全可測（L2 + L4） |
| 8 | Ground Truth Consistency | 所有引用 GT 處與 manifest frozen 值一致 | harness 開場 GT 加載斷言：A_gt 9 值、M_rot 6 值、H_dist/inv 9 值、T=233、required_correction_translation_px、gt_text_lines[8] 逐值比對 manifest |
| 9 | Final Answer Correctness | 最終回答 vs expected_output | 完全可測（L5） |
| 10 | Unsupported Claim Rate | §8.1 定義 | 完全可測（checker） |

### 8.3 Execution Trace Schema（計畫中欄位；本次不建立、不執行）

每個 case 一筆 trace（JSON），欄位（依使用者指定 + 必要補充）：

```
run_id            # 本次正式執行唯一 ID（時間戳 + 隨機 8 hex，記錄於 run manifest）
case_id           # spec case_id
task              # task_a_quality / task_b_panorama / task_c_capability_gap
input_sha256      # 本 case 所有輸入檔案的 {path: sha256} map（對照 manifest）
agent_intent      # 識別出的意圖（harness mode: 由 controller 依 case 設定；A2 track: planner 輸出）
selected_function # 每次工具呼叫一條 sub-record（見下）
selected_skill    # 同上
function_arguments# JSON-serializable args（hash + 全量）
function_result   # 結構化結果（摘要 + 關鍵欄位；大物件存 path + sha256）
execution_status  # ok / partial / error / timeout / crash
latency_ms        # 該 case 總牆鐘（perf_counter）+ per-tool sub-records
expected_result   # spec expected_output（凍結值引用，非重算）
actual_result     # 實測結果（同欄位結構）
correctness       # per-AC 結果：{AC_id: PASS/FAIL/NOT_RUN, evidence}
error_category    # NONE / MISSING_INPUT / UNDECODABLE / INSUFFICIENT_FEATURES /
                  # DIFFERENT_SCENES / MINIMAL_OVERLAP / CAPABILITY_GAP /
                  # PARTIAL_COMPLETION / FUNCTION_ERROR / TIMEOUT / CRASH
```

per-tool sub-record（`selected_function`/`selected_skill` 陣列元素）：
```
{seq, tool_type: function|skill, tool_id, arguments, arguments_sha256,
 duration_ms, status, result_summary, result_sha256_or_path}
```

**歸因欄位**（每 case 一組）：`L1..L5` 各 PASS/FAIL/N.A. + `unsupported_claims: []`。

### 8.4 誠實邊界：harness controller mode vs 自主 agent

Phase 3.4 執行時（依本計畫），24 cases 的「agent 操作」（`agent_aggregate_report`、`agent_high_light_judgment`、`agent_report_failure`、`agent_capability_lookup`、`agent_report_gap`、`agent_report_partial`、`agent_report_boundary`）由 **harness 內的 controller** 執行：
- controller 是**測試代碼**（`phase3_benchmark/scripts/harness.py` 內），不是產品功能；
- 它依 spec `expected_tool_sequence` 驅動 Function/Skill 層，並按 spec `expected_output` 的結構生成 agent-level 報告（high_light 判斷讀 calibration.json、gap 報告引用**執行時實查**的 registry 狀態）；
- 因此 **L1（自主選擇/路由）在 harness mode 下不是被測能力**——被測的是：L1 的政策遵守（trace == expected seq）、L2、L3、L4（報告生成邏輯正確性）、L5、unsupported claim rate。
- **真正的 L1 測試**需要 A3 AdvancedAgent（未實作）——選項與建議見 Q1。

此邊界必須寫進 Phase 3.4 正式報告（「本結果度量 function/skill 層 + controller 報告邏輯；不構成自主 agent 能力評估」），避免過度宣稱。

---

## 9. Baseline 與比較設計

| Baseline | 用途 | Input | Output | Metrics | 是否已有實作 | 缺少項目 |
|---|---|---|---|---|---|---|
| **B1. OpenCV classical** | 管線本身即 OpenCV classical（ORB/BruteForce/RANSAC/warp/blend + Laplacian/MAD）——獨立「OpenCV baseline」與 B3 重疊 | 同 B3 | 同 B3 | 同 B3 | **是**（= A2 F1–F8 + Skill 1/2 的直稱） | 無需新增；**不得**為了「獨立 baseline」重寫一份 OpenCV 管線（禁止新增/修改既有架構） |
| **B2. 現有 Agent（A2 ReActAgent，frozen）+ Functions** | 真實 agent 決策軌（僅 Task B）：A2 planner 自主分類 intent → F1–F8 管線 | B-S1/B-S2（及可選 B-S4/B-F*）任務文字 + 兩圖路徑 | A2 trace（steps/observations/final_answer）+ F1–F8 結果 | L1（真 intent/routing）、L2、L3、L5；A2 call log durations | **是**（A2 `agent.py` + `tool_registry.py`，673 tests 驗證；唯讀消費，經 A3 `a2_compat`） | Task A/C 語意不在 A2 intent 空間（品質 batch/high_light/gap report 無法表達）；A2 不認識 A3 Skills；任務文字措辭須 dry-run 確認觸發 STITCH intent（**UNKNOWN**：planner 確切關鍵詞集未逐字查證，dry-run 為證據源） |
| **B3. 直接 Function/Skill invocation（無 agent）** | **Phase 3.4 主軌**：harness controller 依 spec seq 直稱 | 24 cases 輸入 | 全 24 case traces + reports + metrics | L1-policy、L2、L3、L4、L5、unsupported claim rate、全部 task metrics | **是**（11 Functions + 2 Skills + registry 全 verified；harness 本身為 Phase 3.4 執行時新寫測試代碼——屬執行 phase 範圍） | harness 本身（執行 phase 產物，本 plan 只設計不建立） |
| **B4. 現成模型（learned）** | 比較基準 | — | — | — | **BASELINE NOT AVAILABLE** | A2/A3 **沒有任何 learned model**（全 classical + 規則）；引入模型 = 安裝套件/新增架構，**本計畫禁止**；如未來要做，屬另一 phase 且需人工批准 |

**比較公平性**（回應 risk「Baseline unfairness」）：B2 與 B3 對同一 case 使用**同一份 dataset SHA 驗證過的輸入**、同一環境 freeze、同一時鐘方法；B2 的 A2 agent 會產生自己的 work_dir 產物（不污染 dataset）；報告中 B2 只標「reference track」，不與 B3 混算 pass rate（agent 軌與 controller 軌的 L1 語意不同，混算會造成 measurement bias）。

---

## 10. Execution Protocol Design（未來正式執行用；本次不執行）

### 10.1 Environment freeze
- 執行開場記錄 `env.json`（沿用 Phase 3.3 `datasets/env.json` 格式）：Python 版本、OS、`cv2.__version__`、`numpy.__version__`、faster-whisper/espeak 存在性（僅 audio，本 benchmark 不用）、`PYTHONDONTWRITEBYTECODE=1`。
- **禁止**在正式 run 中安裝/升級任何套件；套件狀態以 pip freeze 快照記錄（唯讀）。

### 10.2 Dataset SHA verification（run gate）
- 任何正式 run 前：重算 17 entries 中 15 個 output SHA + 2 個 absent 缺席確認 + manifest/calibration/per-task manifest SHA（§2.2 全表）；**任一不符 → 中止 run，不執行任何 case**（transactional gate，先例：Phase 3.3 run-1 ABORT）。
- 每 case 執行前再驗該 case 的 `input_sha256`（trace 欄位）。

### 10.3 Model / Function / Skill version identification
- Function：A2 來源檔 SHA（71/71 baseline 中的對應條目）+ `evidence/function_registry_list.json`。
- Skill：2 個 SKILL.md + 2 個 entrypoint 腳本 SHA（A3 43/43 baseline 對應條目）。
- Agent（B2 軌）：A2 `agent.py`/`tool_registry.py` SHA（71/71 內）。
- 全部寫入 run manifest；**不得**在 run 中修改任何被測對象。

### 10.4 Random seed policy
- 本 benchmark **執行時無運算隨機性**：ORB/BruteForce/RANSAC/phase correlation/Laplacian/MAD 在固定輸入 + 固定 OpenCV 版本下決定性；dataset 生成時的所有 seed（42/7/43 等）已 frozen 於 manifest。
- 策略：**不設 runtime seed**（無 RNG 可設）；若未來加入含 RNG 的工具，須先記錄 seed 與工具版本（PROPOSED 規則，現不適用）。

### 10.5 Warm-up policy
- `PROPOSED — REQUIRES HUMAN APPROVAL`：每個 task 首跑 1 個 warm-up case（不計入正式結果、不 freeze）以穩定 OS page cache / 編譯快取；warm-up 結果單獨標記存檔。
- 正式 case 的時效統計**不含** warm-up。

### 10.6 Repeated runs
- 功能正確性（L2–L5 + 全部 metrics）：**單次正式 run 每 case 1 次**（管線決定性 → 重複跑結果應 byte-identical，作為 §10.14 重現審計用，不作為主結果）。
- 時效統計：`PROPOSED — REQUIRES HUMAN APPROVAL`：每 case 重複 N=5 次（取時效統計量）；N 值待批。

### 10.7 Timing methodology（嚴禁混用量測方式）
- 時鐘：`time.perf_counter()`（牆鐘，無 mock——A2 runner 先例）。
- **五種獨立記錄，不得互混**：
  1. `single_run_wall_ms`：該 case 單次正式執行總牆鐘（含所有工具 + controller 報告生成）。
  2. `warmup_latency_ms`：warm-up case 牆鐘（僅存檔，不進入任何統計）。
  3. `mean_latency_ms`：N 次重複的平均。
  4. `median_latency_ms`：N 次重複的中位數。
  5. `p95_latency_ms`：N 次重複的 P95（N=5 時 P95 = max——此為已知限制；若需有意義的 P95 須 N≥20，PROPOSED 待批）。
- `std_latency_ms`：N 次重複標準差。
- per-tool durations：trace sub-records（`duration_ms`）。
- A-S6 AC4 的 0.1 s 一致性檢查是 **spec 既有** functional 檢查（per-image 加總 vs total），與上述時效統計是不同目的，分開記錄。

### 10.8 Error handling
- 工具層：全部 11 F + 2 S 已保證結構化錯誤；harness **不** try/except 吞錯——crash（Python 例外穿越）本身是 FAIL 證據，trace 記錄 traceback 全文 + `execution_status="crash"`。
- case 層：任一 case crash/timeout **不中止**整個 run；該 case 記 FAIL + 保留全部產物，繼續下一 case；run 末總結 crash/timeout 清單。
- run 層：gate（§10.2）失敗或 24 cases 中 ≥1 個 crash → run 標記 `DEGRADED`，報告須顯式列出。

### 10.9 Timeout policy
- `PROPOSED — REQUIRES HUMAN APPROVAL`：per-case 600 s（含全部工具）；per-tool 120 s（F1 的 network timeout 預設另計，本 benchmark 全為 local paths，不觸發）。超時 → `execution_status="timeout"`，kill 子程序，保留部分產物。
- 數值待批；批准前正式 run **不得**開始（timeout 是 run 配置的一部分）。

### 10.10 Output directory layout
```
phase3_benchmark/
├── outputs/
│   └── run_<run_id>/
│       ├── run_manifest.json          # env、SHA gate 結果、version 識別、config
│       ├── trace_<case_id>.json       # 每 case 一筆（§8.3）
│       ├── reports/<case_id>_report.json
│       ├── case_outputs/<case_id>/    # 該 case 產生的所有檔（panorama、aligned、perspective...）
│       │   └── ...                    # F8/Skill 2 永不覆蓋契約在此生效
│       └── logs/
│           ├── benchmark_run_log.json # 全 run 聚合 log（P3.2 README 預定路徑）
│           └── console_<case_id>.log  # stdout/stderr 原始
├── expected/
│   └── task_{a,b,c}/<case_id>_expected.json   # 首跑 freeze 後產生（§10.13）
```
- `outputs/` 為**新**目錄（執行 phase 產物）；不覆蓋 Phase 3.3 `datasets/`、`reports/` 任何檔案。

### 10.11 Raw logs retention
- 全部 console log、trace、per-tool call log **永久保留**（run 目錄不歸檔、不清理）；與 dataset 同級的可追溯性標準（SHA 可驗）。

### 10.12 Metric aggregation
- 聚合函數：mean/median/std/min/max（可引用 A2 `src/benchmark/metrics.py::summarize` 的**唯讀**實現作為參照，harness 自帶同款純函數——不修改 A2）。
- per-case → per-task → overall 三層；pass/fail 只以 spec AC 為單位（每 AC 獨立 PASS/FAIL/NOT_RUN）。
- task-level pass = 該 task 所有 case 的所有 applicable AC 全 PASS（spec 語意；B-F3 的 conditional AC 依 freeze outcome 展開）。

### 10.13 Failed case retention
- FAIL/CRASH/TIMEOUT case 的全部產物、trace、log **保留**（不刪除、不重試覆蓋）；重試須產生新 run_id（見 §10.14 例外）。

### 10.14 Reproducibility audit
- 正式 run 完成後：抽 3 個 case（A-S6、B-S3、C-P1）重跑於**新 run_id**，byte-compare 全部輸出（panorama、JSON、報告）與主 run。
- 預期：byte-identical（管線決定性；Phase 3.3 先例 15/15）。任一 diff → 重現性 FAIL，報告根因（OpenCV 版本？非決定性來源？）。
- **B-S1/B-F3 freeze 程序**：主 run 的 result metrics → 人工審查（Q6）→ 寫入 `expected/task_b/*_expected.json` → 該 freeze 檔 SHA 入 run manifest。freeze 後，重跑 case 與 freeze 值比對為回歸檢查。

---

## 11. Proposed Acceptance Criteria

**原則**：
1. 凍結 spec 的 per-case `acceptance_criteria` 為**唯一** case 層驗收標準（24 cases × 各自 AC，不改動）。
2. 下表 A–J 是 **run-level / phase-level** 驗收框架；其中引用 spec 數值者為「既有」，本計畫新增者全部 `PROPOSED — REQUIRES HUMAN APPROVAL`。
3. proposed threshold **不是**已批准規格；未批前只作 dry-run 參考。
4. 不為達成指標修改 A2/A3 或任何 Function/Skill——架構不足 → 記錄 limitation（§13）。

| Category | Metric | Proposed Threshold | Evidence | Approval Required |
|---|---|---|---|---|
| A. Dataset integrity | run 開場 SHA gate（15 outputs + manifest/calibration/spec SHA） | 100% 一致，否則 ABORT | `run_manifest.json.sha_gate` | 否（沿用 P3.3 機制） |
| A. Dataset integrity | absent entries 缺席 | 2/2 缺席 | gate 記錄 | 否 |
| B. Function correctness | 各 case spec AC（Function 層） | 全部 applicable AC PASS | per-AC trace | 否（spec 凍結） |
| C. Skill correctness | 各 case spec AC（Skill 層） | 同上 | per-AC trace | 否（spec 凍結） |
| D. Agent routing | trace == spec `expected_tool_sequence`（harness controller 政策遵守） | 24/24 case 完全一致 | trace 比對 | 否（spec 凍結 seq） |
| D. Agent routing | 自主 routing（L1） | Task B（若 B2 軌批准）：intent 分類正確率 = 100%（樣本小，只記錄不設 threshold）；Task A/C：NOT RUN | A2 trace | **PROPOSED**（軌本身待 Q1/Q3 批） |
| E. Image processing quality | Task A 全部 metric AC（§5.2） | spec 既有帶（±5、<10、<40、>25、0.1 s 等） | trace + reports | 否（spec 凍結） |
| F. Geometry correctness | B corner/translation/angle + C translation/perspective（§6.2/§7.2） | spec 既有（5/10/3 px、0.3°、≤5 px、<2 px） | trace + freeze 檔 | 否（spec 凍結） |
| F. Geometry correctness | GT 加載一致性（開場逐值比對 manifest） | 9+6+9+1+2+8 值全部精確一致 | run_manifest.json.gt_assertions | 否（防 GT 漂移的機制性檢查） |
| G. Error handling | failure class cases 結構化失敗（無 traceback） | 8/8（A-F1、A-F2、B-F1..B-F5）`execution_status ≠ crash` | trace | 否（spec 凍結） |
| G. Error handling | abort 紀律（B-F4/F5 無後續管線 calls） | 2/2 | trace 比對 | 否（spec 凍結） |
| H. Reproducibility | 抽樣 3 case 重跑 byte-identity | 3/3 byte-identical | 重現審計 log | 否（P3.3 先例標準） |
| I. Performance | per-case / per-tool latency 分佈（single、warm-up 排除、mean、median、std、P95） | **僅 informational，無 acceptance threshold**（PROPOSED：若人工要求設上限，須另批數值） | §10.7 五欄獨立記錄 | **PROPOSED — REQUIRES HUMAN APPROVAL**（是否設 threshold 本身即待批） |
| J. Reporting completeness | 每 case 齊備：trace + report + case_outputs + log | 24/24 | 目錄點算 + schema 檢查 | 否（機制性） |
| J. Reporting completeness | unsupported claim rate | = 0（spec FAILCOND 語意） | §8.1 checker | 否（spec 凍結） |
| J. Reporting completeness | freeze 檔（B-S1、B-F3）經人工簽核 | 2/2 signed | freeze 程序記錄 | 是（Q6 流程） |

---

## 12. Risk Assessment

| Risk | Likelihood | Impact | Detection | Mitigation | Requires Approval |
|---|---|---|---|---|---|
| Dataset leakage（GT 漏給 agent / harness 誤用 clean_doc） | 低 | 高（C-P2 幾何驗證失真、A/C 過度宣稱） | harness 資料分發規則（§10.10：agent 可見路徑 vs GT 路徑分離）+ trace 中輸入路徑白名單比對 | 嚴格分離 + trace `input_sha256` 只含 agent 可見檔 | 否 |
| Ground Truth ambiguity（frozen 值解讀分歧，如 H 慣例方向） | 低 | 高（B 全 task 誤判） | §10.2 開場 GT 加載斷言 + spec AC 文字逐字實作 + H 正規化慣例在 harness 內**只取 spec 指定的一種**（h33=1 或依 F5 慣例取反，dry-run 先驗證 B-S2 應 PASS） | dry-run 階段以 B-S2（translation-only，無慣例歧義）驗證 GT 管路 | 否（若 dry-run 暴露慣例歧義 → 升級 Q 列，人工裁決） |
| JPEG quantization（asset 與 GT 構造值偏差） | 已知（已發生） | 中（A-S3 margin 5.60、A-F3 帶 34–39、B-S3 raster 5 px） | spec 已定義於 post-JPEG uint8 約定；P3.3 已驗收 | 不重定義 GT；實測值 vs spec 帶；超出即 FAIL 並回報 | 否 |
| Raster interpolation（bilinear 邊緣偽影） | 已知 | 中 | matrix-level 與 raster-level **分欄記錄**（§6.3/§7.3） | 分層；raster 帶用 spec 既有值 | 否 |
| OpenCV version differences（跨機器結果漂移） | 低（單機） | 高（reproducibility） | env.json 記錄 cv2/numpy 版本 + A2/A3 SHA gate；重現審計 byte-compare | 執行 phase 鎖定既有 conda env（mmipQuiz），禁升級 | 否 |
| Nondeterminism（RANSAC/並行？） | 低 | 中 | 決定性預設 + 重現審計（§10.14）抽 3 case byte-compare；diff 即調查 | 若發現非決定性 → 該 case 重現性 FAIL，不以「多次平均」掩蓋 | 否 |
| Function timeout（F1 網路？F6 大圖） | 低（全 local paths；F6 4000×2248 量級 P2 已驗證） | 中 | per-tool duration 監控 + timeout（§10.9 PROPOSED） | 超時 kill + 記錄；不重試覆蓋 | 是（timeout 數值 PROPOSED） |
| Agent hallucination（報告宣稱未做之事） | 中（Task C 核心風險） | 高 | §8.1 unsupported claim checker + Task C 反虛構 AC（無輸出影像、無 GT 文字） | spec AC 已覆蓋；harness 額外目錄點算 | 否 |
| Incorrect tool routing（controller 誤配 seq） | 低 | 中 | D 類 acceptance（trace == expected seq 24/24） | dry-run 先跑 3 case 驗 controller 配置 | 否 |
| Missing Skills（registry 狀態漂移，gap 報告引用失實） | 低 | 中 | gap 報告引用**執行時實查** registry（§7.2），不硬編碼 | C-M* AC2 自動比對 live registry | 否 |
| Invalid input crashes（A-F2/B-F5 text .jpg 觸發未處理例外） | 低 | 高 | P2 evidence 顯示 F1/Skill 1 對 text payload 回結構化錯誤；dry-run 必跑 A-F1/A-F2/B-F4/B-F5 | crash 即 FAIL + traceback 存檔；不「修好」工具（禁止修改 A2/A3） | 否 |
| Measurement bias（B2 與 B3 軌混算） | 中（設計性） | 中 | §9 公平性條款：B2 只標 reference track，不與 B3 混算 pass rate | 報告分軌呈現 | 是（軌設計待 Q1/Q3） |
| Baseline unfairness（比較基準不對等） | 低 | 中 | 同 input SHA、同環境、同時鐘（§9）；B4 明確 NOT AVAILABLE 不虛構 | 報告明載 B4 狀態 | 否 |
| Repeated-run variance（時效波動） | 中（正常） | 低 | §10.7 五欄分離 + std/P95；功能結果不依赖時效 | 時效只 informational（除非 Q5 批設 threshold） | 是（N 值 PROPOSED） |

**本 phase 不為消除任何風險修改程式碼**——所有 mitigation 都是 harness/協議層設計（Phase 3.4 執行 phase 的測試代碼），或 spec 既有機制。

---

## 13. Known Limitations

1. **A3 AdvancedAgent 未實作**：Phase 3.4（harness mode）不度量自主 agent 能力；Task A/C 的 L1 完全 NOT RUN，Task B 的 L1 僅在 B2 軌（若批准）下可測。這是**架構現狀**，不是本 plan 的缺陷——修它（實作 agent）超出 Phase 3.4 授權（Q1/c 若選，須另立 phase 與授權）。
2. **A2 agent intent 空間有限**：STITCH/INSPECT/EVALUATE 規則分類；Task A 品質語意（batch、high_light、gap report）與 Task C 全部語意不在其內——B2 軌只適用 Task B。
3. **Task C 無修正能力**：C-P1/C-P2 只能做到「診斷 + 平移對齊 / 套用給定矩陣」；denoise、brightness/contrast、自動透視、OCR 全部為 gap——benchmark 驗的是**誠實回報**，不是修正品質。
4. **Matching Precision/Recall 不可計算**：無 match-level GT（§6.2）；inlier ratio 是最接近代理（F5 內部量測）。
5. **Panorama 像素級內容驗證不宣稱**：JPEG + bilinear 未分層；spec AC 亦不要求（§6.3）。
6. **OCR Accuracy / Document Boundary IoU 不適用**：能力不存在（§7.4）；以反虛構檢查替代，不設 0 分假指標。
7. **B-S1 natural overlap 無 a-priori GT**：result metrics 首跑後 freeze（§6.5）；spec 只給 lower bound 與 dimension band。
8. **F1 恰好 2 圖**：4 圖輸入必須 2 次 call（A-S6）；**不得假設 F1 可一次取 4 圖**（Phase 3 授權明示）。
9. **時效機器依賴**：latency 只在同機同 env 下可比；報告必須附完整 env 記錄。
10. **B2 軌任務文字觸發未逐字驗證**（UNKNOWN）：A2 RuleBasedPlanner 的 STITCH 意圖關鍵詞集未在本 phase 逐字查證；dry-run 為第一證據源（§9 表）。
11. **B-F5 AC1 字面 vs F1 契約不一致**（§6.6）：待 Q2 裁決前，harness 按「意圖」實作並雙軌記錄（字面結果 + 意圖結果），不靜默選邊。
12. **C-P1 align 在重降質下的穩健性未事先驗證**：spec 允許超差時記錄 degradation-induced limit（仍 PARTIAL）——這是 spec 內建的誠實出口，不是 failure 豁免。
13. **P95 在 N=5 時無意義**（=max）：§10.7 已標記；需有意義 P95 須 N≥20（PROPOSED）。
14. **A2 benchmark 基礎設施不可直接複用**：`benchmark_runner.py` 綁定 A2 cache benchmark 語意（3 modes、cache stats）；本 plan 只**參照**其模式（env 記錄、unique 檔名、perf_counter、永不一覆蓋），harness 為新測試代碼。

---

## 14. Open Questions / Human Decisions

| # | 問題 | 選項 | 建議 | 阻塞性 |
|---|---|---|---|---|
| **Q1** | **被測 Agent 定義**：Phase 3.4 的「agent」是谁？ | (a) 純 harness controller mode（測 L2–L5 + 政策遵守；L1 全 NOT RUN）；(b) (a) + A2 ReActAgent reference track（Task B 真 L1）；(c) 先另行實作 A3 AdvancedAgent（新 phase + 新授權），再測自主 L1 | **(b)**：不新增產品代碼、A2 只讀消費、Task B 獲得真實 agent 證據、A/C 誠實標 NOT RUN；(c) 是更大的里程碑，應獨立授權 | **阻塞**（決定 harness 範圍與報告宣稱邊界） |
| **Q2** | **B-F5 AC1**：字面（F2/F3 error）vs 意圖（decode failure 在 stitch 前結構化呈現；實際於 F1 partial 呈現） | (a) 按字面 → 需 spec 更正程序（本 plan 不啟動）；(b) 按意圖 → AC1 記 PASS-with-documentation（F1 partial = contract equivalent），trace 雙軌記錄 | **(b)**，並把 F1 契約證據（`acquisition.py` 行號）寫入報告 | 中（B-F5 單一 case 的 AC1 判讀） |
| **Q3** | B2 軌細節：範圍（B-S1/B-S2 only？含 B-S4/B-F*？）、任務文字措辭、A2 work_dir 位置 | dry-run 先驗證 STITCH intent 觸發；建議範圍 = B-S1 + B-S2（GT 最完整） | 最小範圍起步；B-F* 用 B2 軌需處理 A2 agent 對失敗的自主中止行為（未驗證） | 中（隨 Q1=b） |
| **Q4** | 協定數值：per-tool timeout=120 s、per-case=600 s、warm-up=1、N=5（時效） | 接受 / 修改 | 全部 `PROPOSED`，批前正式 run 不開始 | **阻塞**（run 配置） |
| **Q5** | Performance 是否設 acceptance threshold，還是純 informational | informational（建議）/ 設上限（須另批數值） | informational：本 benchmark 的核心是正確性；時效上限對 classical 管線意義有限 | 中 |
| **Q6** | B-S1/B-F3 首跑 freeze 的簽核流程 | 主 run → 人工審查 metrics → 簽核 → 寫 `expected/task_b/*_expected.json`（SHA 入 run manifest） | 依 dataset plan + P3.2 README 預定流程；freeze ≠ 設 threshold | **阻塞**（freeze 時機） |
| **Q7** | Task C gap 報告 schema：直接用 spec `expected_output.gap_report` 欄位（missing_capability + candidate_new_function）+ registry evidence 欄，不另建 schema | 接受 / 擴充 | 接受（spec 已定義）；registry evidence 欄名由 harness 定（`registry_evidence[]`） | 低 |
| **Q8** | 執行 phase 新檔案範圍：`scripts/harness.py`（或拆分多檔）、`outputs/`、`expected/`、`evidence/benchmark_run_log.json`（P3.2 README 預定） | 確認 | 確認（皆在 `phase3_benchmark/` 內，不碰 protected 路徑） | 中（執行授權文字化） |
| **Q9** | `agent_capability_lookup` 的 registry 證據來源：執行時實查 live registry（建議）vs 讀 frozen inventory JSON | 實查 | 實查（gap 報告必須反映**當下**能力，spec AC2「cites the registry fact」）；frozen inventory 只作對照 | 低 |
| **Q10** | A-S6 AC4 的 0.1 s（per-image timing 一致性）：spec 既有值——確認沿用、不調整 | 沿用 | 沿用（凍結 spec 不改） | 無（僅確認） |
| **Q11** | Phase 3.4 執行授權應否明載「harness 可產出 agent-level 報告（high_light 判斷、gap/partial 報告）為**測試代碼**行為，不構成產品功能」 | 明載 | 明載（防「agent 行為改變」的誤讀；產品層 A2/A3 零修改） | 中（授權文字） |

---

## 15. Proposed Phase 3.4 Execution Sequence

（未來執行 phase 的建議步驟；本 phase 一步都不執行。）

| Step | 內容 | Gate / 產物 | 停止條件 |
|---|---|---|---|
| 0 | 人工批准 Q1–Q11（本 plan §14）+ 執行授權書（含 Q11 文字） | 批准記錄 | 未批 → 不進入 |
| 1 | Preflight 重跑：§2 十項檢查 + §2.2 SHA gate（完整 64 位值） | `run_manifest.json.sha_gate` | 任一 FAIL → 停止、回報（不自行修復） |
| 2 | 建立 harness（`scripts/harness.py`：controller + trace writer + GT 加載斷言 + unsupported-claim checker + 聚合；只寫入 `phase3_benchmark/` 內新檔案） | harness 代碼 + 單元自測（harness 自身，非正式 benchmark） | — |
| 3 | Dry-run：每 task 1 case（A-S1、B-S2、C-P1；B2 軌若批：B-S1 A2 agent）——**非正式**、結果不 freeze | dry-run log + 問題清單 | dry-run 暴露 GT 管路/慣例/觸發問題 → 回報人工（Q2/Q3 類），不進正式 |
| 4 | 人工審查 dry-run | 批准 | 否 → 回 Step 2/3 |
| 5 | **正式 run（單次）**：24 cases 全跑（§10.2 gate 開場；每 case trace/report/outputs/logs 全留存） | `outputs/run_<id>/` 完整 | 任一 case crash → 該 case FAIL，run 繼續；gate FAIL → 全停 |
| 6 | B-S1/B-F3 首跑 freeze 程序（Q6）：人工審查 → 簽核 → `expected/task_b/*_expected.json` | freeze 檔 + SHA | 未簽核前不得聲稱「regression baseline 存在」 |
| 7 | 時效重複 run（N 次，Q4 批後）：每 case 重複，只記錄時效統計（功能結果不重驗，除非抽樣） | §10.7 五欄統計 | — |
| 8 | 重現審計（§10.14）：抽 3 case（A-S6、B-S3、C-P1）新 run_id 重跑 byte-compare | 重現審計 log | diff → 重現性 FAIL + 根因回報 |
| 9 | B2 reference track（若 Q1=b/Q3 批）：Task B cases 經 A2 agent 執行、獨立 trace、分軌記錄 | B2 軌 trace | 觸發失敗（STITCH intent 未命中）→ 記錄為 B2 軌 limitation，不污染主軌 |
| 10 | 聚合 + 正式報告（per-AC / per-case / per-task / overall；分軌呈現；L1–L5 歸因；unsupported claim rate；limitation 全列）；報告明載「harness controller mode 不構成自主 agent 評估」（§8.4） | `reports/phase3_4_benchmark_report.md`（或依執行授權命名） | — |
| 11 | **停止**。Phase 3.5（pytest acceptance suite，P3.2 README 預定 `tests/`）另案授權 | — | 不自行進入 3.5 |

---

## 16. Scope and Authorization Boundary

### 16.1 本 plan 文件 phase（本次授權）的邊界
- **允許**：唯讀調查（dataset/spec/plan/verifier/Functions/Skills/Agent 架構/測試）、分析、設計、撰寫本文件。
- **已禁止且已遵守**：未執行任何正式 Benchmark；未呼叫 Agent 實驗；未執行 Task A/B/C 正式測試流程；未產生新 benchmark outputs；未修改 Phase 3.3 dataset/manifest/spec/generator；未修改 Phase 3.2 verifier；未修改 A2/A3/Skills Agent；未新增/刪除/修改 Function/Skill；未改變 Agent 既有行為；未安裝套件/改 requirements；未修改原始輸入素材；未 commit/push；未啟動 Phase 3.5+。
- **寫入**：僅本文件（`reports/phase3_4_benchmark_execution_plan.md`），且撰寫前確認其不存在。

### 16.2 未來執行 phase 的邊界（本 plan 設計、授權另定）
- 新檔案**只能**在 `phase3_benchmark/` 內（harness 代碼、`outputs/`、`expected/`、`evidence/benchmark_run_log.json`、報告）；不得觸碰 A2、A3 `erixnet_a3/`、`skills/`、`datasets/`、`benchmark/`、`baseline/` 任何檔案。
- A2 只以 `a2_compat` 消費者身份唯讀 import；B2 軌的 A2 agent 執行只在其 work_dir（`outputs/` 下）寫產物。
- 不改任何 frozen GT、不重校準 T=233、不自創 threshold（新數值一律 PROPOSED 待批）、不為達標修改工具/Skill。
- 執行中若發現 protected 狀態異常：**停止、不自行修復、回報**（沿用 Phase 3.3 前例）。

### 16.3 明確不屬於 Phase 3.4 的事項
- A3 AdvancedAgent / CapabilityMatcher / Code Generator 實作（Phase 1 架構的 Phase 4–5 範圍，需獨立授權）。
- 任何 learned model 引入（B4 = BASELINE NOT AVAILABLE，且禁止安裝套件）。
- match-level GT 建立、像素級 panorama 驗證、OCR/boundary 能力實作。
- spec 任何修改（含 B-F5 AC1 裁決後的更正程序，屬 spec 治理，非 benchmark 執行）。

---

## Appendix A — UNKNOWN 清單

| # | UNKNOWN | 需要何種證據 |
|---|---|---|
| U1 | A2 RuleBasedPlanner 的 STITCH intent 確切關鍵詞/觸發條件（逐字） | 讀 `src/agent.py` planner 分節（唯讀）或 dry-run 觸發測試（B-S1 任務文字） |
| U2 | B2 軌下 A2 agent 對 F4/F5 失敗的自主中止行為（會停在 F5 還是繼續嘗試） | dry-run B-F1 經 A2 agent |
| U3 | A2 `ReActAgent(work_dir=)` 對 F8 `save_path` 的實際落盤路徑格式 | dry-run B-S1 經 A2 agent 後列目錄 |
| U4 | C-P1 align 在 ×0.15 gain + σ3 blur + σ8 noise 降質下的實測誤差（預期 ≤5 px，未驗證） | 正式 run C-P1 實測（spec 有 degradation-induced limit 出口） |
| U5 | `min_image_bytes` 對 B-F5 text file 的觸發順序（size floor vs decode 錯誤） | 讀 `acquisition.py` 常數 + dry-run B-F5 |

## Appendix B — PROPOSED — REQUIRES HUMAN APPROVAL 清單

| # | 項目 | 值 | 位置 |
|---|---|---|---|
| P1 | per-tool timeout | 120 s | §10.9 |
| P2 | per-case timeout | 600 s | §10.9 |
| P3 | warm-up case 數 | 每 task 1 | §10.5 |
| P4 | 時效重複數 N | 5 | §10.6 |
| P5 | P95 定義（N=5 時 =max 的限制；N≥20 建議） | 定義待批 | §10.7 |
| P6 | Performance 是否設 acceptance threshold | 建議否（informational） | §11-I |
| P7 | B2 reference track（Task B 經 A2 agent） | 建議採納（Q1=b） | §9 / §11-D |
| P8 | freeze 檔範圍（B-S1、B-F3）與簽核流程 | 依 Q6 | §10.14 |

## Appendix C — 本 plan 撰寫過程的證據檔

- 本 plan 為唯一新增檔案；調查用中間 dump 寫於 session scratch 目錄（非專案路徑），專案內零其他寫入。
- Phase 3.3 verifier 重跑（23/23）以 `PYTHONDONTWRITEBYTECODE=1` 執行，無 `__pycache__` 副作用寫入 protected 路徑（A3 `erixnet_a3/__pycache__` 為既有目錄，Phase 2 交付；本 phase 未新增其內容——完成時以 mtime 檢查確認）。
