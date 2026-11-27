# Phase 1 — 系統架構設計（Assignment 3: 更全能的 AI Agent EriXNet）

> 狀態：設計文件（未實作）。所有介面規格均於 2026-11-26 從 A2 原始程式碼逐字確認。
> 原則：不修改 A2 任何檔案；A3 以 import / 呼叫方式重用 A2；未驗證可呼叫的 API 不標記為已執行。

---

## 1. 系統架構圖

```
使用者指令（文字 / 語音）
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ 輸入層（重用 A2，不修改）                                         │
│   VoiceGateway.process_text / process_voice_file                │
│   → UnifiedRequest（source, text, image_paths, output_dir）      │
└──────────────────────────────┬──────────────────────────────────┘
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│ AdvancedAgent（A3 新增，assignment3_advanced_agent/src/）        │
│                                                                 │
│  1. TaskParser    抽取 goal / 約束 / 可用資產（圖片、音訊、文字）    │
│        │                                                        │
│        ▼                                                        │
│  2. ReAct 主迴圈（max_rounds，每輪一個 action）                    │
│        │                                                        │
│        ├─ 2a. CapabilityMatcher                                 │
│        │      對 14 個候選項目各算 0–5 分（含門禁規則）             │
│        │                                                        │
│        ├─ 2b. DecisionAgent（14 選 1）                           │
│        │      寫入 logs/decisions/<task_id>.jsonl（完整 14 分紀錄）│
│        │                                                        │
│        ├─ 2c. Executor（依候選類型分派）                            │
│        │      ├─ FunctionExecutor                               │
│        │      │    function_registry.call(name, args)           │
│        │      │    ├─ 8 × A2 vision tools（直接 import A2 src）  │
│        │      │    └─ 3 × A2 audio API（STTEngine/TTSEngine/    │
│        │      │        AudioIO，經 A3 adapter 統一包裝）          │
│        │      ├─ SkillExecutor                                  │
│        │      │    skill_registry → 執行 skills/<name>/scripts/  │
│        │      │    （subprocess + 參數 schema 驗證）              │
│        │      └─ CodeGenPath（僅 self_code_generation 候選）      │
│        │           CodeGenerator (Qwen2.5-3B, 本地, 即時生成)     │
│        │              ↓                                          │
│        │           CodeValidator (AST allowlist 靜態檢查)         │
│        │              ↓                                          │
│        │           SandboxExecutor (isolated subprocess,         │
│        │              時間/檔案/模組 三重限制)                     │
│        │              ↓                                          │
│        │           ResultVerifier (客觀指標驗證輸出)              │
│        │                                                        │
│        └─ 2d. Observation → 回灌狀態 → 下一輪（或結束）             │
│                                                                 │
│  3. ResultAggregator  最終答案 + 完整決策歷史 + 產物路徑            │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
workspace/output/（圖片/音訊/代碼）  logs/（JSONL）  reports/（報告）
```

**重用邊界（A2 凍結）：**
- 只讀 import：`assignment2_multimodal_agent/src/tools/*`（8 tools）、`src/audio/*`（STT/TTS/AudioIO）
- A3 絕不寫入 A2 目錄；A2 的 71-file SHA-256 baseline 在每個 Phase 結束重新驗證
- A2 `ReActAgent`/`RuleBasedPlanner` 不修改；A3 的 ReAct 迴圈是新的 `advanced_agent.py`，可參考 A2 的 trace 格式

---

## 2. 14 個候選項目完整清單

| # | ID | 類型 | 來源 | 入口 | Phase 1 狀態 |
|---|----|------|------|------|--------------|
| 1 | acquire_photo_pair | Function | A2 `src/tools/acquisition.py:124` | `acquire_photo_pair(sources, output_dir=None, timeout=...)` | 已確認簽名 |
| 2 | inspect_image | Function | A2 `src/tools/inspection.py:55` | `inspect_image(image, source_path=None)` | 已確認簽名 |
| 3 | detect_keypoints | Function | A2 `src/tools/features.py:67` | `detect_keypoints(image, nfeatures=1500, scale_factor=1.2, nlevels=8)` | 已確認簽名 |
| 4 | match_features | Function | A2 `src/tools/matching.py:49` | `match_features(descriptors1, descriptors2, ratio_threshold=0.75)` | 已確認簽名 |
| 5 | estimate_homography | Function | A2 `src/tools/homography.py:51` | `estimate_homography(keypoints1, keypoints2, good_matches, ...)` | 已確認簽名 |
| 6 | stitch_images | Function | A2 `src/tools/stitching.py:69` | `stitch_images(image1, image2, homography, max_canvas_pixels=...)` | 已確認簽名 |
| 7 | evaluate_stitch | Function | A2 `src/tools/evaluation.py:65` | `evaluate_stitch(stitch_result, homography_result=None, matching_result=None, ...)` | 已確認簽名 |
| 8 | save_artifacts | Function | A2 `src/tools/artifacts.py:140` | `save_artifacts(panorama, image1=None, image2=None, ...)` | 已確認簽名 |
| 9 | stt_transcribe | Function | A2 `src/audio/stt/stt_engine.py:80` | `STTEngine(backend, language, model_size).transcribe(audio_data, sample_rate, language=None)` | 已確認簽名（whisper small 本地可用） |
| 10 | tts_synthesize | Function | A2 `src/audio/tts/tts_engine.py:97` | `TTSEngine(backend, language, voice, output_dir).synthesize(text, output_path=None)` | 已確認簽名（espeak-ng 1.51 可用） |
| 11 | audio_record | Function | A2 `src/audio/audio_io.py:107` | `AudioIO(sample_rate, channels, dtype, recorder).record(duration=5, device=None, target_sample_rate=None)` | 已確認簽名；**A3 包裝層強制使用者授權檢查**；本環境無麥克風 → 實測標記「環境限制」，不得宣稱已錄製 |
| 12 | image_quality_analysis | Skill | A3 `skills/image_quality_analysis/` | `scripts/quality_analysis.py --input <img> [--output-json <path>]` | 待 Phase 2 實作後驗證 |
| 13 | image_geometry_transform | Skill | A3 `skills/image_geometry_transform/` | `scripts/geometry_transform.py --input <img> --op {resize,crop,rotate,perspective,align} ...` | 待 Phase 2 實作後驗證 |
| 14 | self_code_generation | CodeGen Path | A3 `src/code_generator.py` | `CodeGenerator.generate(task_spec) → 代碼 → Validator → Sandbox → Verifier` | 待 Phase 5 實作後驗證；LLM = Qwen2.5-3B-Instruct 本地（權重已驗證在盤） |

**狀態規則：** Phase 1 只標記「簽名已確認」；「已驗證可呼叫」必須在 Phase 2 以實際執行證據更新，在此之前決策紀錄中該候選的 `verified` 欄位為 `false`。

---

## 3. 11 個 Functions 的來源及介面（function_registry.py 規格）

`function_registry.py` 以資料驅動方式註冊 11 個候選，每個條目含：`id`、`type="function"`、`source`（A2 檔案:行號）、`category`（vision/audio）、`signature`、`input_schema`、`output_schema`、`executor`（callable wrapper）、`verified`（bool，實測後更新）。

### 3.1 Vision Tools（8 個，import 自 A2，不改動）

| ID | 輸入 | 輸出（JSON-serializable） | 執行方式 |
|----|------|---------------------------|----------|
| acquire_photo_pair | `sources: list[str]`（檔案路徑或模擬來源）、`output_dir`、`timeout` | `{status, images: [{path, width, height, channels}], error?}` | `from <A2>.src.tools.acquisition import acquire_photo_pair` |
| inspect_image | `image: path\|ndarray`、`source_path?` | `{status: ok\|error, summary: {shape, dtype, channels, file_size_bytes?, mean?, std?}, error?}` | `from <A2>.src.tools.inspection import inspect_image` |
| detect_keypoints | `image: path\|ndarray`、`nfeatures=1500`、`scale_factor=1.2`、`nlevels=8` | `{status, keypoints: [[x,y],...], descriptors: list[list], count}` | `from <A2>.src.tools.features import detect_keypoints` |
| match_features | `descriptors1, descriptors2`、`ratio_threshold=0.75` | `{status, matches, good_matches, good_count, ratio_threshold}` | `from <A2>.src.tools.matching import match_features` |
| estimate_homography | `keypoints1, keypoints2, good_matches, ransac?` | `{status, homography: 3x3, inliers, inlier_ratio, reproj_error}` | `from <A2>.src.tools.homography import estimate_homography` |
| stitch_images | `image1, image2, homography, max_canvas_pixels` | `{status, panorama: ndarray-or-path, canvas_size, warped_info}` | `from <A2>.src.tools.stitching import stitch_images` |
| evaluate_stitch | `stitch_result, homography_result?, matching_result?` | `{status, quality_pass: bool, gates: {name: {passed, detail}}, score}` | `from <A2>.src.tools.evaluation import evaluate_stitch` |
| save_artifacts | `panorama, image1?, image2?, output_dir, prefix?` | `{status, paths: {panorama, ...}, error?}`（不覆蓋既有檔案） | `from <A2>.src.tools.artifacts import save_artifacts` |

### 3.2 Audio Functions（3 個，A2 功能級 API，經 A3 adapter 包裝）

A3 的 `src/function_adapters.py` 把三個 audio API 包成與 vision tools 相同的 `(args) → dict` 介面，讓 capability matcher 能統一出分。**adapter 只做包裝與參數驗證，不修改 A2。**

| ID | A2 原始介面 | A3 adapter 輸入 | 統一輸出 |
|----|-------------|-----------------|----------|
| stt_transcribe | `STTEngine(backend="whisper", language="zh", model_size="small").transcribe(audio_data, sample_rate, language=None)` | `{audio_path\|audio_data, sample_rate?, language?}` | `{success, text, language, duration, backend, error, synthetic_probe}` |
| tts_synthesize | `TTSEngine(backend="espeak", language="zh", output_dir=...).synthesize(text, output_path=None)` | `{text, output_dir?, output_path?, language?}` | `{success, audio_path, sample_rate, duration, backend, error}` |
| audio_record | `AudioIO(sample_rate=16000, channels=1, dtype="float32", recorder=None).record(duration=5, device=None, target_sample_rate=None)` | `{duration, device?, consent: bool}` | `{success, samples?, sample_rate?, duration, consent_verified, error}` |

**audio_record 授權規則（硬性）：**
1. adapter 的 `consent` 參數必須為 `True` 且附 `consent_source`（"user_explicit" 或測試用 "test_consent"）才允許進入 `record()`。
2. 無 consent → 直接回傳 `{success: False, error: "user consent required before recording"}`，**不觸碰麥克風**。
3. 本環境無麥克風：Phase 3 以「有 consent 但硬體不可用」與「無 consent 直接拒絕」兩路實測；前者標記環境限制，後者驗證授權守衛。任何情況不得宣稱「已完成實際錄音」。

### 3.3 驗證狀態表（Phase 1 結束時點）

| ID | 簽名確認 | 實際呼叫驗證 | 證據位置 |
|----|----------|--------------|----------|
| 1–8 | ✅（A2 673 測試 + Phase 7.6 E2E 已多次實跑） | 承 A2 既有證據（不重複實測，僅 A3 smoke test） | A2 `phase7_6_supplement/`、`outputs/benchmark/` |
| 9 stt_transcribe | ✅ | 承 A2 人聲 E2E 證據（whisper small 本地） | A2 `phase7_6_supplement/logs/human_voice/` |
| 10 tts_synthesize | ✅ | 承 A2 人聲 E2E 證據（espeak-ng WAV） | 同上 |
| 11 audio_record | ✅ | **未驗證**（無麥克風）→ Phase 3 驗證守衛行為，硬體路徑標環境限制 | — |

---

## 4. 兩個 Skills 的介面規格

Skill = 資料目錄（非 Python 模組）：`SKILL.md`（LLM 可讀的能力描述）+ `scripts/`（可執行程式碼）+ `examples/`（輸入輸出範例）。`skill_registry.py` 掃描目錄、解析 SKILL.md frontmatter（name/description/inputs/outputs/entrypoint）、驗證 entrypoint 存在。

### 4.1 Skill 1: image_quality_analysis

- **SKILL.md frontmatter：**
  ```yaml
  name: image_quality_analysis
  description: 影像品質分析：解析度、亮度、對比、銳利度、模糊、噪聲，輸出 JSON 報告與結論
  entrypoint: scripts/quality_analysis.py
  inputs:
    image: {type: image_path, required: true}
    output_json: {type: path, required: false}
  outputs: {type: json, schema: reports/quality_schema.json}
  ```
- **CLI：** `python scripts/quality_analysis.py --input <img> [--output-json <path>] [--report-md <path>]`
- **輸出 JSON（客觀指標，全部由 OpenCV/numpy 計算，不依賴 LLM）：**
  ```json
  {
    "image": "<abs path>",
    "resolution": {"width": 0, "height": 0, "megapixels": 0.0},
    "brightness": {"mean": 0.0, "p95": 0.0, "low_light": false},
    "contrast": {"std": 0.0, "low_contrast": false},
    "sharpness": {"laplacian_var": 0.0, "blur": false, "blur_threshold": 100.0},
    "noise": {"sigma_est": 0.0, "high_noise": false},
    "verdict": {"pass": true, "issues": ["..."]}
  }
  ```
- **門檻值：** blur: `laplacian_var < 100`；low_light: `mean < 40`；low_contrast: `std < 20`；high_noise: `sigma_est > 25`（Phase 3 以真實劣化圖校準，門檻寫入 SKILL.md 並固定）。
- **與 Function 7（evaluate_stitch）的差異：** F7 只評估「拼接結果」（透視一致性、inlier 比例等 4 gates）；本 Skill 評估「任意單張影像的拍攝/處理品質」，可獨立於拼接流程使用 → 避免重疊。

### 4.2 Skill 2: image_geometry_transform

- **SKILL.md frontmatter：**
  ```yaml
  name: image_geometry_transform
  description: 影像幾何轉換：resize、crop、rotate、perspective、align（兩圖對齊預處理）
  entrypoint: scripts/geometry_transform.py
  inputs:
    image: {type: image_path, required: true}
    op: {type: enum, values: [resize, crop, rotate, perspective, align], required: true}
    output: {type: path, required: true}
  outputs: {type: json, schema: reports/transform_schema.json}
  ```
- **CLI：** `python scripts/geometry_transform.py --input <img> --op resize --width 1024 --output <out> [--angle 90] [--box "x,y,w,h"] [--ref <img2> --output-align <out2>]`
- **輸出 JSON：**
  ```json
  {
    "op": "resize",
    "input": "<path>", "output": "<path>",
    "before": {"width": 0, "height": 0},
    "after": {"width": 0, "height": 0},
    "params": {}, "status": "ok"
  }
  ```
- **與 Function 6/5（stitch/estimate_homography）的差異：** 本 Skill 做「單圖幾何操作」與「兩圖粗對齊預處理」，不產出全景圖、不做 RANSAC 同構估計 → 與拼接管線互補而非重疊。
- **安全：** `--output` 已存在 → 拒絕（不覆蓋），與 A2 檔案政策一致。

---

## 5. Capability Matching 評分演算法（0–5）

### 5.1 基本分數定義（對「當前子目標 + 當前狀態」評分）

| 分數 | 定義 |
|------|------|
| 5 | 輸入完全匹配，輸出**直接滿足**當前子目標，且是最小充分動作 |
| 4 | 可執行，輸出覆蓋主要需求，僅有小缺口（如輸出含額外步驟需後續處理） |
| 3 | 可執行且輸入匹配，但輸出只是部分滿足（子目標需 N 維證據，僅提供 1 維） |
| 2 | 輸入格式可接受，但輸出與當前子目標無直接因果（僅間接相關） |
| 1 | 語義相關但無法直接適用（缺輸入、輸出格式不符、前置條件未滿足） |
| 0 | 與當前子目標無關 |

### 5.2 門禁規則（硬性降分，優先生效）

| 規則 | 效果 |
|------|------|
| G1 能力域不匹配：子目標要求頻率域/自寫演算法能力，而候選只有像素域能力 | 該候選 ≤ 1（例：Moiré 去除時，8 個 vision tools 與 2 個 Skills 全部 ≤ 1） |
| G2 前置未滿足：候選需要的前置產物不在狀態中（如 match_features 需要 descriptors） | ≤ 1 |
| G3 未驗證：`verified == false` 的候選 | ≤ 2，且不得作為 self_code 以外的唯一選擇時需註記 |
| G4 授權未滿足：audio_record 無 consent | = 0 |
| G5 已滿足：該候選的功能在當前狀態中已有等價產物 | = 0（避免重複執行） |

### 5.3 決策規則

1. 每輪對 14 個候選各算 `(base_score, gates_applied, final_score, reason)`。
2. `winner = argmax(final_score)`；同分時優先序：**Function（已驗證）> Function > Skill > self_code_generation**（成熟路徑優先，self_code 是逃逸路徑不是預設）。
3. **自我代碼觸發條件（必須同時成立並寫入紀錄）：**
   - (a) 全部 13 個既有候選 `final_score ≤ 2`；
   - (b) 缺口能清楚命名（例：「需要頻率域 notch filter，無任何候選提供」）；
   - (c) self_code_generation 本身得分 ≥ 3（Qwen 本地可用、任務可寫成單檔腳本、sandbox 可驗證）。
4. `winner.score < 2` 且無法自寫 → 終止，回報「無能力」而非硬做。
5. 每輪結束前檢查 max_rounds（預設 12）與 budget；超額 → 終止並標記 `incomplete`。

### 5.4 評分的執行者

Phase 1 設計：matcher 是**規則引擎**（關鍵字/子目標類型 → 候選能力標籤映射表 + 門禁），保證可重現、可測試；LLM（Qwen2.5-3B）僅用於 (a) TaskParser 的子目標類型分類（附 fallback 規則）、(b) CodeGenerator。這樣評分本身不因 LLM 抽樣而抖動，測試可斷言確切分數。

---

## 6. 多輪 ReAct 流程設計（≥3 條不同決策路徑）

| 路徑 | 任務範例 | 預期決策序列 | 覆蓋類型 |
|------|----------|--------------|----------|
| A 正常拼接 | 「把 left/right 兩張照片拼成全景並評估品質」 | F1→F3→F4→F5→F6→F7→F8 | 純 Function |
| B 模糊任務+品質 | 「這兩張圖片合成一張寬圖，順便檢查影像品質」 | F1→F2→（B 模糊 → F3→F4→F5→F6）→ **S1 quality_analysis** → F7→F8 | Function + Skill |
| C 自我代碼 | 「移除這兩張照片上的周期性網紋（Moiré）」 | 11F+2S 全部 ≤1（G1）→ **C1 self_code_generation**（Qwen 生成 FFT notch → validate → sandbox → verify） | CodeGen Path |
| D 語音雙向 | 「用中文語音說出拼接結果摘要」 | 文字結果 → **F10 tts_synthesize**（或語音輸入時先 **F9 stt_transcribe**） | Audio Function |

每輪迴圈固定格式：
```
Thought（當前子目標 + 14 分快照）
Action  = {candidate_id, args}
Observation = {result_summary, new_state}
```
決策紀錄（JSONL，每輪一行，完整 14 項）見下節。

---

## 7. 每輪決策紀錄 JSONL Schema（`logs/decisions/<task_id>.jsonl`）

```json
{
  "task_id": "task_20261126_001",
  "round": 3,
  "timestamp": "2026-11-26T09:30:00+08:00",
  "task": {
    "original": "把這兩張照片拼成全景並檢查品質",
    "subgoal": "估算兩圖之間的透視對應",
    "subgoal_type": "homography_estimation"
  },
  "state": {
    "known": {"left": "path", "right": "path", "kp_left": "done", "kp_right": "done"},
    "last_observation": "match_features: good_count=116"
  },
  "candidates": [
    {"id": "acquire_photo_pair", "type": "function", "verified": true,  "base": 0, "gates": ["G5"], "final": 0, "reason": "asset 已存在，不需再取得"},
    {"id": "inspect_image",      "type": "function", "verified": true,  "base": 1, "gates": [],    "final": 1, "reason": "輸入匹配但輸出（影像屬性）不服務透視估算"},
    {"id": "detect_keypoints",   "type": "function", "verified": true,  "base": 0, "gates": ["G5"], "final": 0, "reason": "兩圖 keypoints 已完成"},
    {"id": "match_features",     "type": "function", "verified": true,  "base": 0, "gates": ["G5"], "final": 0, "reason": "good_matches 已產出"},
    {"id": "estimate_homography","type": "function", "verified": true,  "base": 5, "gates": [],    "final": 5, "reason": "輸入（kp×2, good_matches）齊備，輸出直接滿足子目標"},
    {"id": "stitch_images",      "type": "function", "verified": true,  "base": 1, "gates": ["G2"], "final": 1, "reason": "尚無 homography 輸入"},
    {"id": "evaluate_stitch",    "type": "function", "verified": true,  "base": 0, "gates": ["G2"], "final": 0, "reason": "無拼接結果可評估"},
    {"id": "save_artifacts",     "type": "function", "verified": true,  "base": 1, "gates": [],    "final": 1, "reason": "尚無產物可存"},
    {"id": "stt_transcribe",     "type": "function", "verified": true,  "base": 0, "gates": [],    "final": 0, "reason": "無音訊輸入需求"},
    {"id": "tts_synthesize",     "type": "function", "verified": true,  "base": 0, "gates": [],    "final": 0, "reason": "無語音輸出需求"},
    {"id": "audio_record",       "type": "function", "verified": false, "base": 0, "gates": ["G4"], "final": 0, "reason": "無語音輸入需求且未授權"},
    {"id": "image_quality_analysis",    "type": "skill", "verified": false, "base": 0, "gates": ["G3"], "final": 0, "reason": "與透視估算無關"},
    {"id": "image_geometry_transform",  "type": "skill", "verified": false, "base": 0, "gates": [],    "final": 0, "reason": "單圖幾何操作不服務透視估算"},
    {"id": "self_code_generation",      "type": "codegen", "verified": false, "base": 0, "gates": [], "final": 0, "reason": "既有 Function 足以完成，無需自寫"}
  ],
  "decision": {
    "chosen": "estimate_homography",
    "confidence": "high",
    "args": {"keypoints1": "<state ref>", "keypoints2": "<state ref>", "good_matches": "<state ref>"},
    "tie_break": null
  },
  "outcome": {
    "status": "success",
    "summary": "inliers=71, inlier_ratio=0.61",
    "artifacts": [],
    "duration_s": 0.42
  }
}
```

**硬規則：** 每行必含全部 14 個候選（缺項 = schema 違反，測試直接 fail）；`verified` 必須與 registry 實際狀態一致；`outcome` 必須是真實執行結果（禁止預填）。

---

## 8. 預計新增檔案清單（全 Phase 規劃；Phase 1 只有 docs/）

```
week11/assignment3_advanced_agent/
├── docs/
│   ├── phase1_architecture.md          ← 本文件（Phase 1）
│   └── decision_record_schema.json     ← 上節 schema 的機器可讀版（Phase 1）
├── src/                                ← Phase 2–6 逐步新增
│   ├── __init__.py
│   ├── a2_compat.py                    # A2 import 路徑設定（sys.path 加入 A2，唯讀）
│   ├── function_registry.py            # 11 Functions 統一介面 + verified 狀態
│   ├── function_adapters.py            # 3 個 audio API → 統一 (args)→dict 包裝（含 consent 守衛）
│   ├── skill_registry.py               # SKILL.md 解析 + 能力描述
│   ├── capability_matcher.py           # 0–5 評分 + 門禁 + 決策規則
│   ├── advanced_agent.py               # ReAct 主迴圈（14 選 1）
│   ├── decision_logger.py              # JSONL 完整 14 項決策紀錄
│   ├── task_parser.py                  # 子目標抽取（規則 + 可選 LLM 分類）
│   ├── code_generator.py               # Qwen2.5-3B 本地代碼生成（即時、可重現 prompt 紀錄）
│   ├── code_validator.py               # AST allowlist 靜態檢查
│   ├── sandbox_executor.py             # isolated subprocess + 時間/檔案/模組限制
│   └── result_verifier.py              # 客觀指標驗證（PSNR/頻譜殘留/檔案存在）
├── skills/                             ← Phase 2
│   ├── image_quality_analysis/
│   │   ├── SKILL.md
│   │   ├── scripts/quality_analysis.py
│   │   └── examples/{input, expected_output.json}
│   └── image_geometry_transform/
│       ├── SKILL.md
│       ├── scripts/geometry_transform.py
│       └── examples/{input, expected_output.json}
├── tests/                              ← 各 Phase 隨實作新增
│   ├── test_function_registry.py
│   ├── test_skill_registry.py
│   ├── test_capability_matcher.py
│   ├── test_decision_logger.py
│   ├── test_code_validator.py
│   ├── test_sandbox_executor.py
│   ├── test_advanced_agent_react.py
│   └── test_regression_a2.py           # 調用 A2 673 測試基線，確認零回歸
├── workspace/
│   ├── input/                          # 任務圖片（真實 + 演算法合成劣化）
│   ├── output/                         # 各任務產物
│   └── generated_code/                 # 每次 LLM 生成的原始代碼（prompt+response+hash）
├── logs/
│   └── decisions/                      # <task_id>.jsonl
├── reports/
│   ├── phase2_capability_report.md
│   ├── phase4_capability_matching_report.md
│   ├── phase5_self_code_generation_report.md
│   └── phase7_agent_comparison_report.md
├── screenshots/                        # 最終截圖（Phase 9）
├── requirements.txt
└── README.md
```

**不觸碰：** A2 全目錄、`assignment3_skills_agent/`（原樣保留）、week4/7/9/10、`week11/README.md`、`week11/requirements.txt`（使用者既有空檔）。

---

## 9. A2 未修改確認（Phase 1 結束時點）

- Phase 1 僅在 `week11/assignment3_advanced_agent/docs/` 新增 2 個檔案
- A2 目錄零寫入；71-file SHA-256 baseline 將於 Phase 1 收工驗證
- git：無新 commit（Phase 9 統一由使用者決定提交策略）

---

## 10. Phase 2 實作備註（2026-11-26）

- **A3 套件名稱**：Phase 2 起 A3 新代碼放入 `erixnet_a3/`（非第 6 節文件清單所寫的 `src/`），避免與 A2 的 `src` package 在 monorepo 內匯入衝突。本文檔中 A3 端的 `src/...` 路徑對應 `erixnet_a3/...`；所有「A2 `src/...`」引用（第 2、3 節）仍指向 A2 原始路徑，未變動。
- **11 Functions 實測結果**：8 個 vision + STT + TTS 全部以真實輸入實際執行成功並 `mark_verified`；`audio_record` 在本機（有 ALC897 輸入硬體、44.1kHz）以 `consent=test_consent` 真實錄製 1 秒成功並 verified——HARDWARE_UNAVAILABLE 分支由注入失敗的測試覆蓋（`test_record_consent_with_injected_failure`）。無 consent 時 guard 在 recorder 建構前拒回，測試斷言 recorder 未被觸碰。
- 詳見 `reports/phase2_implementation_report.md` 與 `evidence/`。
