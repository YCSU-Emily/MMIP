# Phase 2 實作報告 — Skills + Function/Skill Registry

日期：2026-11-26
範圍：`week11/assignment3_advanced_agent/`
狀態：**完成，待確認**（Phase 3 未開始）

---

## 0. 開發前檢查（Phase 2 開始時點）

| 檢查項 | 結果 |
|---|---|
| Phase 1 文件存在且完整 | ✅ `docs/phase1_architecture.md` + `docs/decision_record_schema.json`（schema 通過 jsonschema 語法解析） |
| A3 Git status | ✅ 乾淨（僅 Phase 1 兩個新 docs，未 tracked） |
| A2 71 frozen files SHA-256 | ✅ **71/71 PASS**（`backup_phase76/phase76_baseline.sha256`） |
| `assignment3_skills_agent/` 未修改 | ✅ 僅 1 個 README（`720701efa1…decf0`），與前階段一致 |
| 11 Functions 來源與 Phase 1 文件一致 | ✅ 8 vision + 3 audio，路徑行號逐一比對（見 §4） |
| 必要備份 | Phase 2 為純新增（A3 當時僅 2 docs），無既有 A3 檔案被修改；備份需求不適用 |

---

## 1. 新增與修改檔案清單

**新增（本階段）：**

```
erixnet_a3/__init__.py                 # A3 package（0.1.0）
erixnet_a3/a2_compat.py                # A2 唯讀 import 橋接（sys.path）
erixnet_a3/function_adapters.py        # 3 個 audio adapter + consent guard
erixnet_a3/function_registry.py        # 11-Function 註冊表（Phase 2 核心）
erixnet_a3/skill_registry.py           # Skill 自動發現/解析/驗證（Phase 2 核心）
skills/image_quality_analysis/SKILL.md
skills/image_quality_analysis/scripts/quality_analysis.py
skills/image_geometry_transform/SKILL.md
skills/image_geometry_transform/scripts/geometry_transform.py
scripts/make_test_assets.py            # 真實圖資 + 降質圖 + 對齊圖對 + SHA manifest
scripts/run_evidence.py                # 證據收集（11F 實跑 + 2 Skills + STT/TTS/record）
tests/conftest.py
tests/test_skill1_quality.py           # 12 tests
tests/test_skill2_geometry.py          # 19 tests
tests/test_function_registry.py        # 15 tests
tests/test_skill_registry.py           # 13 tests
tests/__init__.py
requirements.txt
evidence/*                             # 見 §7
reports/phase2_implementation_report.md（本文件）
workspace/input/*, workspace/output/*, workspace/manifest.json
```

**修改（本階段）：** 僅 `docs/phase1_architecture.md`（追加 §10 實作備註：套件更名 `src/`→`erixnet_a3/` 與 11F 實測結果）。**未修改任何 A2 檔案、未修改 `assignment3_skills_agent/`。**

> 套件命名：A3 新代碼放 `erixnet_a3/` 而非 Phase 1 文件所寫的 `src/`，避免與 A2 `src` package 在 monorepo 內匯入衝突（已在 Phase 1 文件 §10 註記）。

---

## 2. 兩個 Skills 的實際功能

### 2.1 `image_quality_analysis`（Skill 1）

CLI：`python quality_analysis.py --input <img> [--output-json <path>]`；Python API：`quality_analysis.analyze(path) -> dict`。

全部指標**即時計算自輸入影像**（無固定假數值）：

| 指標 | 方法 |
|---|---|
| resolution | `cv2.imread` 實際 H/W/pixel_count |
| brightness | grayscale 均值（0–255） |
| contrast | grayscale std |
| sharpness | **Laplacian variance** |
| noise | MAD 估計：`σ ≈ MAD/0.6745` |
| blur assessment | 以 sharpness 分級 sharp / slightly_blurred / blurred |
| JSON report | status/metrics/verdict(pass+issues)/thresholds，含生成時間與輸入 SHA-256 |

實測（`evidence/skill1_outputs/`）：
- `real_left.jpg`（4000×2248 真實照片）→ **pass=True**，laplacian_var=1038.7
- `blur_real.jpg`（真實圖高斯降質）→ **pass=False**，`blur (laplacian_var 1.2 < 100)`
- `lowlight_real.jpg` → **pass=False**，`low light (mean 17.9 < 40)` + low contrast
- `noisy_real.jpg` → 通過（σ=20，低於 25 門檻），noise 指標正確高於乾淨圖

錯誤處理：檔案不存在/非圖片/空檔案/零尺寸均回 `status=error` + 具體訊息（pytest 覆蓋）。

### 2.2 `image_geometry_transform`（Skill 2）

CLI：`python geometry_transform.py --input <img> --op {resize,crop,rotate,perspective,align} [參數] --output <img>`。

- **resize**：等比縮放（只給 width 或 height）
- **crop**：`--box x,y,w,h`，越界驗證
- **rotate**：任意角度，旋轉後 canvas 擴展不裁切
- **perspective**：自訂 3×3 矩陣（`--matrix` 9 值），非法矩陣（非 3×3 可解析、行列式≈0）拒回
- **align**：`cv2.phaseCorrelate` 相位相關平移對齊（`--ref` 參考圖），Hann 視窗手工實作（numpy 2.x 無 `np.hanwin`），回傳 (dx, dy)

安全：輸出與輸入同路徑時拒回（**不覆蓋原始圖**）；所有參數驗證；輸出 JSON 含實際執行參數、before/after 尺寸、輸出 SHA-256。實測 5 ops 全 `status=ok`（`evidence/skill2_outputs/`）。

---

## 3. Skill Registry（`erixnet_a3/skill_registry.py`）

1. 自動掃描 `skills/*/SKILL.md`（不需手動註冊）
2. 解析 YAML frontmatter（`_split_frontmatter`，錯誤時 `SkillRegistryError` 帶檔案+行級訊息，**不靜默忽略**）
3. 驗證必要欄位：name / version / description / entrypoint / inputs / outputs
4. 確認 entrypoint 檔案存在且可執行（`os.access(X_OK)` 或 `.py`）
5. `list_metadata()` / `get(name)` / `full_content(name)`（frontmatter + 完整 SKILL.md 正文，供 Agent 使用）
6. 壞檔測試：缺 frontmatter、壞 YAML、缺欄位、entrypoint 缺失 → 全部回報具體錯誤（pytest 13/13 覆蓋）

執行結果：發現 2 skills（`image_geometry_transform`, `image_quality_analysis`），frontmatter、entrypoint、metadata 全數通過。

---

## 4. Function Registry（`erixnet_a3/function_registry.py`）

11 Functions 全部註冊，每項含：唯一 ID、描述、輸入/輸出 schema（**key name 對齊 A2 實際回傳**：`keypoint_count`、`good_match_count`、`homography_matrix`、`inlier_count`、`overlap_pixels`、`quality_pass`、`saved_files`…）、來源模組+行號、實際 callable（A2 8 tools 直接 import 唯讀；3 audio 經 `function_adapters.py` 包裝成相同 `(args)→dict` 介面）。

**verified 語義**：`importable`=可匯入；`verified`=**僅**在 `mark_verified()` 附帶真實執行證據（args_summary + observed）後為 True。Registry 初始一律 `verified=False`（pytest 斷言）。

| # | ID | 來源（A2，唯讀） | verified | 真實執行證據 |
|---|----|------------------|----------|--------------|
| 1 | acquire_photo_pair | `src/tools/acquisition.py:124` | ✅ | 2 張 4000×2248 真實照片解碼成功 |
| 2 | inspect_image | `src/tools/inspection.py:55` | ✅ | summary width/height 正確 |
| 3 | detect_keypoints | `src/tools/features.py:67` | ✅ | 左右圖 ORB 關鍵點 1500/1500 |
| 4 | match_features | `src/tools/matching.py:49` | ✅ | good_match_count > 0 |
| 5 | estimate_homography | `src/tools/homography.py:51` | ✅ | inlier_count > 0 + ratio |
| 6 | stitch_images | `src/tools/stitching.py:69` | ✅ | 全景拼接，overlap_pixels 計量 |
| 7 | evaluate_stitch | `src/tools/evaluation.py:65` | ✅ | **quality_pass=True** |
| 8 | save_artifacts | `src/tools/artifacts.py:140` | ✅ | panorama+metadata 落盤 |
| 9 | stt_transcribe | `src/audio/stt/stt_engine.py:80` | ✅ | 真實 2.85s 中文音訊（whisper small, CPU）→「我想把這兩張照片合併成一張全景圖然後幫我檢查拼接品質」（2.6s） |
| 10 | tts_synthesize | `src/audio/tts/tts_engine.py:97` | ✅ | espeak 合成 wav 落盤並回讀驗證 |
| 11 | audio_record | `src/audio/audio_io.py:107` | ✅ | 本機有 ALC897 輸入（44.1kHz），consent=test_consent 下**真實錄製 1.0s / 44100 samples** |

`call()` 狀態正規化：A2 混用 `status`/`success` 兩種回傳慣例，registry 統一轉 `status: ok|error|...` 並保留錯誤訊息。

**audio_record 授權守衛**（`function_adapters.py`）：
- 無 consent / 非白名單 source（`user_explicit`, `test_consent`）→ **在 recorder 建構前**直接 `refused`，測試以 spy recorder 斷言麥克風函式**零呼叫**
- 有 consent 但 recorder 失敗（注入失敗測試）→ `HARDWARE_UNAVAILABLE`，`success=False`，絕不假裝錄製成功
- 本環境有真實硬體 → 實測 1s 錄音成功（見上）；無硬體的機器會走 HARDWARE_UNAVAILABLE 分支（兩分支各有測試）

---

## 5. pytest 結果

```
59 passed, 1 warning in 17.62s   （0 failed, 0 skipped, 0 xfail）
```

| 檔案 | 數量 | 涵蓋（對應規範 §F） |
|---|---|---|
| test_skill1_quality.py | 12 | discovery、SKILL.md parsing、正常/模糊/低亮度圖分析、JSON 輸出驗證、錯誤輸入（缺檔/非圖/空檔） |
| test_skill2_geometry.py | 19 | discovery、resize、crop、rotate、perspective、align、非法座標/矩陣/尺寸、**原始檔不被覆蓋** |
| test_function_registry.py | 15 | 11 個完整註冊、來源正確、初始 verified=False、8F 真實執行鏈（acquire→…→save，quality_pass=True）、STT/TTS 真實執行、**consent 守衛**（無 consent 不觸碰 recorder）、**HARDWARE_UNAVAILABLE 分支**、本機真實錄音 |
| test_skill_registry.py | 13 | 2 skills 發現、frontmatter 正確、scripts 路徑存在、entrypoint 可執行、full_content、壞檔錯誤回報（不靜默忽略） |

A2 回歸（同環境重跑）：**673 passed, 1 skipped** — 與凍結基線完全一致，零回歸。

---

## 6. Registry 執行結果

- **Function Registry**：`evidence/function_registry_list.json` — 11 entries，`importable=11/11`，`verified=11/11`（全部附真實執行證據；初始快照 8/11，audio 3 個於實測後補齊）
- **Skill Registry**：`evidence/skill_registry_list.json` — 2 skills，metadata 完整

---

## 7. 證據位置（`evidence/`）

| 證據 | 路徑 |
|---|---|
| 兩份 SKILL.md | `skills/*/SKILL.md`（源檔） |
| Skill 1 執行輸出（4 份 JSON 報告） | `evidence/skill1_outputs/{real_left,blur_real,lowlight_real,noisy_real}_report.json` |
| Skill 2 處理結果圖（5 張） | `evidence/skill2_outputs/{resize_1024,crop_1500x1000,rotate_90,perspective_shear,aligned}.jpg` |
| 原始測試圖片 | `workspace/input/`（含 `manifest.json` SHA-256；真實圖源自 A2 `phase7_6_supplement/images/real/`，唯讀複製） |
| JSON 品質報告 | 同上 skill1_outputs |
| Function Registry 清單 | `evidence/function_registry_list.json` |
| Skill Registry 清單 | `evidence/skill_registry_list.json` |
| 11F 執行證據（vision 鏈 + STT/TTS/record） | `evidence/function_execution_evidence.json`, `evidence/stt_tts_evidence.json`, `evidence/tts_phase2_evidence.wav` |
| pytest 結果 | `evidence/pytest_phase2.log` |
| 執行 log | `evidence/run_evidence.log` |

---

## 8. 安全檢查（Phase 2 結束時點）

| 檢查項 | 結果 |
|---|---|
| A2 SHA-256 | ✅ **71/71 PASS** |
| A2 測試回歸 | ✅ **673 passed, 1 skipped**（與凍結基線一致） |
| `assignment3_skills_agent/` | ✅ 未變動（README `720701efa1…decf0`） |
| git（week11） | ✅ 僅 A3 新增目錄 + 既有未 tracked 項目；無 `git add .`/`-A`，無 reset/clean/checkout |
| 禁止事項 | ✅ 未實作 Capability Matcher / Decision Agent / Code Generator / AST Validator / Sandbox Executor / ReAct Agent |

---

## 9. 未完成 / 環境限制項

1. **`audio_record` verified 為機器相關**：本機有 ALC897 輸入裝置（44.1kHz），實測 1s 錄音成功。換無麥克風機器將走 `HARDWARE_UNAVAILABLE` 分支（已有測試覆蓋），verified 需依該機器實測結果重新標記——這是刻意設計，非缺陷。
2. **Whisper 模型**：沿用本機快取 `Systran/faster-whisper-small`（int8/CPU），未重新下載；STT 延遲 ~2.6s/2.85s 音訊。
3. **TTS**：espeak-ng 合成（與 A2 一致，非神經 TTS）；A2 既有能力範圍內，未新增。
4. **Phase 1 文件套件名稱差異**：已於 `phase1_architecture.md §10` 註記（`src/`→`erixnet_a3/`），其餘設計（11F、14 候選、scoring、schema）未變動。
5. **git 提交**：依規則未自行 commit；新增檔案目前為 untracked，等使用者決定提交策略。

---

## 10. 結論

Phase 2 五項目標全部完成並有實際執行證據：

1. ✅ `image_quality_analysis` Skill（SKILL.md + 實算指標 + JSON 報告 + 錯誤處理 + CLI/API）
2. ✅ `image_geometry_transform` Skill（SKILL.md + 5 ops + 參數驗證 + 不覆蓋原圖 + 錯誤處理）
3. ✅ `function_registry.py`：11/11 註冊、schema 對齊 A2、11/11 verified（真實執行）、consent 守衛、HARDWARE_UNAVAILABLE
4. ✅ `skill_registry.py`：自動發現 2/2、frontmatter 驗證、entrypoint 檢查、metadata/full_content、壞檔具體報錯
5. ✅ pytest **59/59 通過**；A2 **673/673 回歸通過**；SHA **71/71**；證據齊全於 `evidence/`

**Phase 2 完成。等待確認後進入 Phase 3。**
