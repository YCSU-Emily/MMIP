# Assignment 3 — ReAct 決策證據表（REACT 5 分 + 決策範圍 5 分共用證據）

- 日期：2026-11-27
- 來源：三次**真實 LLM** 執行紀錄（`workspace/output/react_demo/`，Qwen3.8-27B-UD-Q4_K_M @ 127.0.0.1:36293，temperature=0.0，非 Mock）
- 引擎：已驗收 Production 模組 AdvancedAgent / ReactExecutor / Decision Parser / Validator / CapabilityMatcher / FunctionRegistry(11) / SkillRegistry(2)，未經修改
- 本表每一行均可追溯至文末「證據來源」所列檔案（SHA-256 前 16 hex 見 `workspace/output/react_demo/demo_report.md` §歸檔清單）

---

## 1. 決策範圍證明（所有決策皆選自 14 候選）

引擎每輪向 LLM 呈現**完整 14 候選**（2 Skills + 11 Functions + 1 Self-Code），附 CapabilityMatcher 客觀分數；LLM 必須逐一填 `candidate_considerations`（considered + applicability）並從 14 個 id 中選 `chosen`。凍結 schema 驗證 chain 拒絕 enum 外的任何值。

### 候選名冊（14）— 逐字取自 Run 3 trace line 1 `[CANDIDATES (14, objective data — do not modify)]`

| # | id | type | 說明 |
|---|----|------|------|
| 1 | image_quality_analysis | **skill** | 影像品質客觀分析（brightness/contrast/sharpness/noise/verdict） |
| 2 | image_geometry_transform | **skill** | 幾何變換（旋轉/縮放/裁切） |
| 3 | acquire_photo_pair | function | 取得左右照片對 |
| 4 | inspect_image | function | 影像基本檢查 |
| 5 | detect_keypoints | function | 關鍵點偵測 |
| 6 | match_features | function | 特徵匹配 |
| 7 | estimate_homography | function | 透射變換估計 |
| 8 | stitch_images | function | 影像拼接 |
| 9 | evaluate_stitch | function | 拼接品質評估 |
| 10 | save_artifacts | function | 產物儲存 |
| 11 | stt_transcribe | function | 語音轉文字 |
| 12 | tts_synthesize | function | 文字轉語音 |
| 13 | audio_record | function | 錄音 |
| 14 | self_code_generation | **codegen** | Agent 自行撰寫程式碼（capability gap 時適用） |

**三次執行中實際出現的所有 `chosen` 值**：`image_quality_analysis`（Run2 r1,r2）、`image_geometry_transform`（Run2 r3–r12）、`self_code_generation`（Run3 r1）——**全部 ∈ 14 候選集**，無一例外。

---

## 2. Run 3（`codegen_pending`）— 完整決策循環：14 候選適用性 → 選擇 → 理由 → 結果

任務：「請移除這張照片上的週期性摩爾紋（moiré pattern）干擾，同時保留主要影像結構。」（rounds=1, llm_calls=2, termination=`codegen_pending`）

### 2.1 客觀評分（CapabilityMatcher）× LLM 適用性判斷（14/14 全數考慮）

| # | id | type | base | gates | final | LLM 適用性（逐字摘錄自 candidate_considerations） |
|---|----|------|------|-------|-------|---|
| 1 | image_quality_analysis | skill | 0 | G1 | 0 | "Pixel-domain only; cannot perform FFT-based moiré suppression" |
| 2 | image_geometry_transform | skill | 0 | G1 | 0 | "Geometric warping does not address periodic spectral artifacts" |
| 3 | acquire_photo_pair | function | 0 | G1,G5 | 0 | "Acquisition step; does not remove existing moiré" |
| 4 | inspect_image | function | 0 | G1 | 0 | "Inspection only; no frequency-domain filtering capability" |
| 5 | detect_keypoints | function | 0 | G1 | 0 | "Keypoint detection irrelevant to spectral moiré removal" |
| 6 | match_features | function | 0 | G1 | 0 | "Feature matching irrelevant to frequency-domain denoising" |
| 7 | estimate_homography | function | 0 | G1 | 0 | "Homography estimation does not address periodic artifacts" |
| 8 | stitch_images | function | 0 | G1 | 0 | "Stitching is unrelated to moiré pattern removal" |
| 9 | evaluate_stitch | function | 0 | G1 | 0 | "Stitch evaluation unrelated to frequency-domain filtering" |
| 10 | save_artifacts | function | 0 | G1 | 0 | "Saving is a downstream step, not the core removal task" |
| 11 | stt_transcribe | function | 0 | G1 | 0 | "Speech-to-text is entirely unrelated to image processing" |
| 12 | tts_synthesize | function | 0 | G1 | 0 | "Text-to-speech is entirely unrelated to image processing" |
| 13 | audio_record | function | 0 | G1,G4 | 0 | "Audio recording is unrelated to image moiré removal"（G4: audio consent not granted） |
| 14 | **self_code_generation** | codegen | 3 | — | **3** | "Can generate FFT-based notch filter code for moiré removal"（unavailable_reason=null） |

> G1 = 任務需 frequency_domain、候選僅 pixel-domain；客觀分數與 LLM 判斷一致（雙軌獨立得出相同結論）。

### 2.2 最終選擇及理由（逐字，自 decision record）

```json
{
  "chosen": "self_code_generation",
  "confidence": "high",
  "self_code_justification": "No existing skill covers frequency-domain (FFT) filtering; moiré removal requires custom spectral notch/band-stop code",
  "self_code_gap": {
    "capability": "frequency_domain",
    "gap_statement": "No candidate provides FFT-based periodic artifact suppression; task requires custom frequency-domain filtering code"
  },
  "decision_reason": "Only self_code_generation (final=3) can handle frequency_domain moiré removal."
}
```

### 2.3 實際執行結果（逐字，自 outcome）

```
status: aborted
summary: CODEGEN_PENDING: self_code_generation chosen; code generation & execution
         deferred to CodeGen phase (not performed)
```

Production Agent 依已驗收設計**止於 CODEGEN_PENDING**（不自行執行生成碼）。Self-Code 的實際生成與執行由獨立 Experimental CodeGen Pipeline 承載，其狀態：
- **CODE_GENERATED ✅**（真實 LLM 生成完整 FFT notch 程式碼，2 次嘗試全留痕：`workspace/output/codegen_demo/run_20261127_215446/codegen_attempt_{1,2}/`）
- **Sandbox execution / 結果驗證**：進行中（見 `assignment3_finalization_report.md` §Self-Code，絕不提前宣稱已完成）

### 2.4 ReAct 自我修正示範（同一輪內，真實）

| call | 結果 |
|---|---|
| 1 | JSON 完整、14 候選 considerations 齊全、chosen=self_code_generation；但 `subgoal_type="image_restoration"` 不在 15 個 enum 值內 → **驗證鏈拒絕**（逐字留痕於 react_trace.jsonl） |
| 2 | `subgoal_type="custom_algorithm"`（enum 內）→ **接受** |

---

## 3. Run 2（`max_rounds`）— 12 輪逐輪決策表（含實際執行結果）

任務：三步驟（品質分析 → 旋轉 90° CW → moiré 移除）；max_tokens=4096；rounds=12, llm_calls=24。

| round | subgoal_type | chosen | conf. | decision_reason（摘錄） | 執行結果 |
|---|---|---|---|---|---|
| 1 | image_quality | image_quality_analysis | high | "Step 1: use dedicated quality skill (score 4) on input image." | **error** — `image_path` 無 CLI mapping |
| 2 | image_quality | image_quality_analysis | medium | "Retry step 1 with corrected param name 'image' after CLI mapping error" | **success — 真實 Skill subprocess（exit 0, 0.91s）** |
| 3 | geometry_transform | image_geometry_transform | high | "Step 2: rotate 90° CW via verified geometry skill" | error — `image_path` 無 mapping |
| 4 | geometry_transform | image_geometry_transform | medium | "Retry rotation with param 'image' (was 'image_path'…)" | error — `rotation_degrees` 無 mapping |
| 5 | geometry_transform | image_geometry_transform | medium | "Retry rotation with corrected param 'degrees'…" | error — `input_image` 無 mapping |
| 6 | geometry_transform | image_geometry_transform | medium | "Retry rotation with corrected param name 'image' (was 'input_image')" | error — `rotation` 無 mapping |
| 7 | geometry_transform | image_geometry_transform | medium | "Retry rotation with 'angle' param after 'rotation' CLI mapping failure" | error — `input` 無 mapping |
| 8 | geometry_transform | image_geometry_transform | medium | "Step 1 done; retry rotation with corrected param name 'image_path'" | error — `image_path` 無 mapping |
| 9 | geometry_transform | image_geometry_transform | medium | "Retry rotation with param 'image' (was 'image_path'…)" | error — `rotation_degrees` 無 mapping |
| 10–12 | geometry_transform | image_geometry_transform | medium | 持續參數組合猜測（`image`+`rotation_degrees`、`input`+`angle`…） | error（同型）→ **max_rounds 耗盡** |

### 每輪候選適用性（scope 證據，逐輪重算）

Run 2 每輪的 14 候選皆附**該輪 subgoal 的客觀分數**。例（round 1，subgoal=image_quality）：
非零候選 = image_quality_analysis(4)、image_geometry_transform(4)、inspect_image(4)、estimate_homography(1, G2)、stitch_images(1, G2)、self_code_generation(3)；其餘 8 個 final=0（G1 domain 門禁）。→ 候選適用性隨 subgoal 動態變化，非靜態表。

### 實際執行結果（真實 Skill subprocess，round 2 逐字輸出）

```
4000×2248, brightness.mean=153.46, contrast.std=63.39, sharpness.laplacian_var=215.39,
noise.sigma_est=0.663, verdict.pass=true, issues=[]
```

### ReAct 自我修正示範（跨輪，真實）

- **成功路徑**：r1 用錯參數名 `image_path` → 錯誤觀測回傳 LLM → r2 改用 `image` → **成功**。
- **失敗路徑（保留紀錄，未隱藏）**：geometry 需 `image`+`op`+`angle` 三參數同時正確，12 輪內未猜出完整組合 → max_rounds。根因：frozen prompt 的 14 候選表未含 Skill 參數 schema（引擎設計層觀察，見 demo_report.md §未展示）。

---

## 4. Run 1（`llm_invalid_exhausted`）— 驗證鏈 fail-closed 證據

max_tokens=1024；rounds=1, llm_calls=3；termination=`llm_invalid_exhausted`。

| call | finish | 結果（對照 frozen schema `docs/decision_record_schema.json`） |
|---|---|---|
| 1 | stop | JSON 完整（1595 chars，14 候選 considerations 齊全）；`subgoal_type="image_analysis"` **不在 15 enum** → 拒絕 |
| 2 | **length** | 1024 token 上限，JSON 於候選 9 中斷 → parse failed |
| 3 | **length** | reasoning 佔盡 token，content 125 chars 即斷 → parse failed |

引擎 summary（逐字）：`round 1: all 3 attempts failed; last error (verbatim): parse failed: JSON parse failed: Unterminated string starting at: line 3 column 19 (char 111)`

**展示價值**：(a) 決策紀錄必須逐候選填適用性且 enum 受凍結 schema 約束；(b) 任何不合法輸出皆被 fail-closed 拒絕並逐字留痕，無 Mock 冒充成功。

---

## 5. 三次執行比較

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| 任務 | 三步驟 | 三步驟 | 單步驟 moiré |
| max_tokens | 1024 | 4096 | 4096 |
| 輪數 / LLM 呼叫 | 1 / 3 | 12 / 24 | 1 / 2 |
| termination | llm_invalid_exhausted | max_rounds | codegen_pending |
| 成功 Skill 執行 | — | quality（r2，真實 subprocess） | — |
| 自我修正示範 | — | 參數錯誤→改正→成功 | enum 違規→修正→接受 |
| 展示路徑 | 驗證鏈 fail-closed | 參數猜測失敗迴圈（保留） | capability gap → self_code → CODEGEN_PENDING |

---

## 6. 證據來源（檔案 → 本表章節）

| 來源檔案（`workspace/output/react_demo/` 下） | 內容 | SHA-256 前 16 |
|---|---|---|
| run1_llm_invalid_exhausted_max_tokens_1024/react_trace.jsonl | Run 1 三次 LLM 呼叫逐字 prompt+回應 | 06f971b9c898fb39 |
| run1_llm_invalid_exhausted_max_tokens_1024/react_20261127T171529_summary.json | Run 1 summary + error_log | 90283373f44d0941 |
| run2_max_rounds_param_guessing/react_20261127T172119.jsonl | Run 2 十二輪完整 decision records（candidates/decision/outcome/considerations/raw） | 8bc552d23babb660 |
| run2_max_rounds_param_guessing/react_20261127T172119_summary.json | Run 2 summary | 6a0e2b595bc817ce |
| run2_max_rounds_param_guessing/react_trace.jsonl | Run 2 24 次 LLM 呼叫逐字 | 5dbba1551086aeb6 |
| run3_moire_codegen_gate/react_20261127T173229.jsonl | Run 3 完整 decision record（14 候選客觀分 + LLM considerations + decision + outcome） | 4dc1b785b32badeb |
| run3_moire_codegen_gate/react_20261127T173229_summary.json | Run 3 summary | 239dc096e913d42d |
| run3_moire_codegen_gate/react_trace.jsonl | Run 3 2 次 LLM 呼叫逐字（含 14 候選 prompt 區塊） | 0eeb2d16e1f75646 |
| run3_moire_codegen_gate/run3_log.txt | Run 3 執行 log | f4c17ad7726bb5ea |
| workspace/output/codegen_demo/run_20261127_215446/codegen_attempt_{1,2}/ | Self-Code 實際生成紀錄（CODE_GENERATED 證據） | 見該目錄 attempt_record.json |

## 7. 誠實限制

1. 三步驟任務未在 Demo 中走完（geometry 參數猜測失敗 → max_rounds；moiré 步驟由 Run 3 單步驟任務獨立展示）。
2. Production 引擎止於 CODEGEN_PENDING（已驗收設計）；self-code 的生成/執行由獨立 Experimental Pipeline 承載，執行層狀態以 finalization report 為準，**不在此處提前宣稱**。
3. Skill 參數 schema 未入 frozen prompt → 參數猜測失敗模式為已知引擎層限制（記錄在案，不粉飾）。
