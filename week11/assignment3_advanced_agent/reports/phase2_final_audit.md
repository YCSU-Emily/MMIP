# Phase 2 最終唯讀稽核報告

日期：2026-11-26 17:0x CST
稽核性質：**唯讀驗收**（本次唯一新增檔案 = 本報告；未修改任何既有程式碼、測試、證據或文件）
稽核範圍：`week11/assignment3_advanced_agent/`

---

## 1. Function Registry 逐項驗證（11 Functions）

依據：`erixnet_a3/function_registry.py`（262 行）、`erixnet_a3/function_adapters.py`（203 行）、
`evidence/function_registry_list.json`（11 entries）、`tests/test_function_registry.py`（268 行）。

| Function ID | Source（A2 唯讀） | Callable | 實際執行證據 | Output（observed 摘錄） | Verified |
|---|---|---|---|---|---|
| acquire_photo_pair | `src/tools/acquisition.py:124` | A2 模組函式（直接 import，`lambda a, fn=fn: fn(**a)`） | 獨立直接呼叫：2 張 4000×2248 真實照片 | `status=ok, 2 images decoded, bytes=2338252/2364099` | ✅ 真實執行 |
| inspect_image | `src/tools/inspection.py:55` | 同上 | 獨立直接呼叫：acquired 左圖 | `width=4000, height=2248, mean_brightness=153.45, file_size=2338252` | ✅ 真實執行 |
| detect_keypoints | `src/tools/features.py:67` | 同上 | 獨立直接呼叫 ×2（左/右圖） | `keypoint_count: 1500 / 1500` | ✅ 真實執行 |
| match_features | `src/tools/matching.py:49` | 同上 | 獨立直接呼叫；**輸入 = F3 輸出（數據依賴）** | `good_match_count=107` | ✅ 真實執行（pipeline 內獨立呼叫） |
| estimate_homography | `src/tools/homography.py:51` | 同上 | 獨立直接呼叫；**輸入 = F3+F4 輸出** | `inlier_count=65 ratio=0.6075` | ✅ 真實執行（pipeline 內獨立呼叫） |
| stitch_images | `src/tools/stitching.py:69` | 同上 | 獨立直接呼叫；**輸入 = 原圖 + F5 輸出** | `overlap_pixels=4969657` | ✅ 真實執行（pipeline 內獨立呼叫） |
| evaluate_stitch | `src/tools/evaluation.py:65` | 同上 | 獨立直接呼叫；**輸入 = F6+F5+F4 結果 dict** | `quality_pass=True, valid_pixel_coverage=0.9706` | ✅ 真實執行（pipeline 內獨立呼叫） |
| save_artifacts | `src/tools/artifacts.py:140` | 同上 | 獨立直接呼叫；**輸入 = F6 全景** | `saved_files=[panorama.png, evaluation.json, metadata.json]` | ✅ 真實執行（pipeline 內獨立呼叫） |
| stt_transcribe | `src/audio/stt/stt_engine.py:80` | `function_adapters.adapt_stt_transcribe` → `STTEngine.transcribe` | **獨立**直接呼叫：A2 真實 2.85s 中文 wav（whisper small, CPU, int8） | `text='我想把這兩張照片合併成一張全景圖然後幫我檢查拼接品質' (2.60s)` | ✅ 真實執行 |
| tts_synthesize | `src/audio/tts/tts_engine.py:97` | `function_adapters.adapt_tts_synthesize` → `TTSEngine.synthesize` | **獨立**直接呼叫；wav 落盤並回讀驗證 | `audio_path=evidence/tts_phase2_evidence.wav, sr=22050` | ✅ 真實執行 |
| audio_record | `src/audio/audio_io.py:107` | `function_adapters.adapt_audio_record` → `AudioIO.record` | **獨立**直接呼叫：consent=test_consent，真實 1s 錄音 | `success=True, sr=44100, duration=1.0, samples shape=[44100]` | ✅ 真實執行（機器相關，見 §6） |

### 特別確認項

- **8 個 Vision Functions 各自有獨立執行紀錄？**
  是，但有保留：F1–F8 每一個都有**自己的 `reg.call()` 直接呼叫**與獨立 observed 值
  （非僅由下游輸出反推）。不過 F4–F8 的**輸入來自上游 pipeline 輸出**（數據依賴，
  例如 F4 吃 F3 的 descriptors）——這是拼接管線的固有性質，屬「pipeline 內獨立呼叫」，
  **不等同於以完全獨立輸入的驗證**。已在上表明確標示。
- **有無「只因 import 成功就 verified=True」？** 無。
  程式碼證據：`FunctionEntry.verified` 預設 `False`；`_vision_spec/_audio_spec` 只設
  `importable`；`verified` 僅能經 `mark_verified(fid, evidence)` 設定；
  `test_verified_initially_false` 對全新 registry 斷言 11 項全為 False。
- **有無「執行失敗卻仍 verified=True」？** 無。
  程式碼證據：所有 `mark_verified` 呼叫點（pytest + run_evidence.py）均位於對應
  `assert res["status"] == "ok"`（及具體輸出斷言）**之後**；assert 失敗則不會抵達
  mark_verified。11/11 verified 狀態是 run_evidence.py 真實執行成功後寫入
  `function_registry_list.json` 的快照。
- **AudioIO.record consent guard？** 有。
  `function_adapters.py:163-166`：`consent is not True or source not in ALLOWED_CONSENT_SOURCES`
  → 立即回 `_refuse_recording`（`recorder_touched: False`），**在 `from src.audio.audio_io
  import AudioIO` / `AudioIO(recorder=...)` 建構之前**。
- **無 consent 是否在 recorder 建構前拒絕？** 是，且有測試證明：
  `test_record_refused_without_consent`（consent=False）與 `test_record_refused_with_bad_source`
  （consent_source="made_up_source"）各注入 spy recorder，斷言 `calls == []`（recorder 零觸碰）
  且 `status == "refused"`。
- **硬體不可用是否正確回報 HARDWARE_UNAVAILABLE？** 是（機制 = 字串 hint 比對，見 §6 限制）。
  `test_record_consent_with_injected_failure`：consent 驗證通過 + 注入
  `RuntimeError("PortAudio Error: No input device found")` → 斷言
  `status ∈ {HARDWARE_UNAVAILABLE, error}` 且 `success is not True`。
  `registry.call()`（function_registry.py:220-221）把 `hardware_unavailable=True` 正規化為
  `status: HARDWARE_UNAVAILABLE`。本機有 ALC897 輸入裝置，故正常路徑為真實錄音成功
  （`test_record_consent_then_real_hardware_or_unavailable`，實測 44100 samples）。

---

## 2. 兩個 Skills 獨立執行驗證

依據：兩份 `SKILL.md`、兩份 scripts、`erixnet_a3/skill_registry.py`（197 行）。
**本次稽核以全新執行驗證**（輸出全部寫入 scratch 目錄，未碰專案證據），共 **27 項檢查，0 失敗**：

### 2.1 image_quality_analysis

| 項目 | 結果 |
|---|---|
| entrypoint 與 SKILL.md 一致 | ✅ `scripts/quality_analysis.py` 存在、可執行、可 compile |
| CLI 獨立呼叫 ×4 圖 | ✅ real_left pass=True；blur `laplacian_var 1.2 < 100` pass=False；lowlight `mean 17.9 < 40`（+low contrast）pass=False；noisy pass=True（σ=20<25） |
| Python API 獨立呼叫 | ✅ `analyze_image()` 回傳與 CLI JSON **逐欄位相同** |
| 指標為真實計算（非固定值） | ✅ 四張不同圖回傳四組不同數值（laplacian 215.39 / 1.2 / 4.1 / 噪聲圖較高）；`test_analysis_not_fixed_numbers` 亦覆蓋 |
| 錯誤處理 | ✅ 缺檔 → `file not found`（exit 1）；非圖片 → `not a decodable image`（exit 1）；輸出已存在 → `refusing to overwrite`（檔未被改動） |

實際執行指令（本次稽核，scratch 輸出）：
```bash
python skills/image_quality_analysis/scripts/quality_analysis.py \
    --input workspace/input/real_left.jpg --output-json <scratch>/s1_real_left.jpg.json
```

### 2.2 image_geometry_transform

| 項目 | 結果 |
|---|---|
| entrypoint 一致 | ✅ `scripts/geometry_transform.py` 存在、可執行 |
| resize（--width 1024） | ✅ 輸出 **1024×575**（= 2248×1024/4000 四捨五入），與參數吻合 |
| crop（--box 0,0,1500,1000） | ✅ 輸出 **1500×1000** |
| rotate（--angle 90, expand） | ✅ 輸出 **2248×4000**（w/h 互換） |
| perspective（--matrix 1,0.1,0,0,1,0,0,0,1） | ✅ 輸出 **4225×2248**（x′=x+0.1y 理論值一致） |
| align（align_input → align_ref） | ✅ 輸出 4000×2248；**translation = (-25.002, -15.005)**，與 manifest 已知 ground truth（roll shift dx=+25, dy=+15 → 對齊需 -25,-15）誤差 < 0.01 px；對齊後與 ref 的 mean_abs_diff = 2.49（JPG 壓縮級） |
| 非法參數（5 項） | ✅ crop 出界 → `out of bounds`；奇異矩陣（全 0）→ `matrix is singular (det=0.000e+00)`；負寬 → 錯誤；resize 同時給 width+height → `exactly one of --width/--height`；（pytest 另覆蓋 NaN 矩陣、元素數不對、壞 angle、缺 ref） |
| 原始檔不覆蓋 | ✅ `--output` == `--input` 路徑 → `output path must differ from input path`（拒絕，原檔未動）；全部 5 次輸入圖執行前後 **SHA-256 逐一相同**（`changed=[]`） |
| 輸出已存在不覆蓋 | ✅ `refusing to overwrite existing output`（pytest `test_never_overwrite_existing_output` 亦覆蓋） |

### 2.3 skill_registry

- 自動掃描 `skills/` → 發現 **2/2**（`image_geometry_transform`, `image_quality_analysis`）。
- `metadata()` 字段直接取自 SKILL.md frontmatter（entrypoint 等逐欄位比對通過）。
- `full_content()` 的 body 經驗證**逐字包含於 SKILL.md 原文**（`body in raw`，含「何時使用」
  章節；length 2057 / 3199 字元）——確實來自檔案，非內嵌副本。
- 壞檔處理（pytest 13 項）：缺 SKILL.md、缺 frontmatter 收尾、缺必要欄位、name≠目錄名、
  entrypoint 缺失、entrypoint 語法錯誤、skills 目錄不存在 → 全部丟 `SkillRegistryError`
  並列出**具體問題**（`_validate`/`discover` 彙總 problems，不靜默忽略）。

---

## 3. 輸出影像與 JSON 證據檢查（唯讀）

| 檢查 | 結果 |
|---|---|
| 4 份 skill1 JSON 可解析 | ✅ `json.load` 全數成功，`status: ok` |
| skill1 JSON 的 `image` 路徑 → 檔案存在 | ✅ 4/4 |
| `image` 指向檔的 SHA-256 與 manifest 一致 | ✅ 4/4（real_left / blur / lowlight / noisy） |
| 7 份輸入圖 SHA-256 與 `workspace/manifest.json` 一致 | ✅ 7/7（含 align_ref ≡ real_left 同 hash，如 manifest 所述） |
| 5 張 skill2 輸出圖可解碼（cv2.imread） | ✅ 全數成功，尺寸與參數逐一吻合（見 §2.2） |
| 輸入原圖未被修改 | ✅ 本次稽核全部 skill 執行前後 SHA 相同；manifest 比對一致；A2 來源圖另受 71/71 baseline 保護 |
| `stt_tts_evidence.json` 可解析 | ✅ stt ok（真實轉寫文字）/ tts ok（wav 存在）/ record ok（44100 samples, consent_verified=True） |
| `function_registry_list.json` / `skill_registry_list.json` 可解析 | ✅ 11 entries / 2 skills |
| pytest 重跑前後證據完整性 | ✅ **43 個受保護檔案（evidence/ 除 live 檔外 + 輸入圖 + 原始碼 + 文件）SHA-256 位元級相同**；唯一變動 = `evidence/function_execution_evidence.json`（測試套件設計上每次重跑再生，重生成後內容仍為真實值：107 matches / 65 inliers / quality_pass=True，與先前證據一致）+ `workspace/output/pytest/<新時間戳>/` 附加目錄（純新增） |

### ⚠️ 證據層發現（如實報告，未改動）

1. **skill1 JSON 報告不含「輸入 SHA-256」與「生成時間戳」欄位**（只有 `image` 絕對路徑 +
   指標 + thresholds）。Phase 2 報告 §2.1 寫「含生成時間與輸入 SHA-256」——**與實作不符，
   屬報告過度宣稱**。追溯性仍成立（路徑 → 檔案 → manifest SHA 已驗證一致），但描述應修正。
2. **`evidence/run_evidence.log` 為最後一次 re-run（16:51）的記錄**，其中 skill2 五項
   `status=error` 是 **no-overwrite 契約的正確拒回**（5 張輸出圖 mtime = 16:50:36–37 的成功
   執行；re-run 於 16:51:04 被拒）。成功執行的 terminal 輸出未另行存檔 →「執行 log」證據
   不完整。根因：`run_evidence.py` 重跑前只清除 skill1 報告、未清除 skill2 輸出。
   （本次唯讀不改；建議 Phase 3 前修正腳本為冪等。）
3. skill2 每次執行的「實際參數 JSON」未以檔案形式存於 `evidence/skill2_outputs/`
   （該目錄只有 5 張圖；結果 JSON 當時只 print 到 terminal/log）。Phase 2 報告 §7 將
   skill2 證據列為「處理結果圖」，準確但偏薄。

---

## 4. A2 完整性檢查

| 檢查 | 結果 |
|---|---|
| A2 frozen 71 files SHA-256（測試前 + **全部測試跑完後**各一次） | ✅ **71/71 PASS，0 失敗**（兩次） |
| A2 git status | ✅ 乾淨（`git status --short -- week11/assignment2_multimodal_agent/` 無輸出；`backup_phase6/` 為 A2 .gitignore 第 17 行排除項） |
| `assignment3_skills_agent/` 未變動 | ✅ 仍僅 1 個 README，SHA-256 `720701efa1e77e5c8dafe831b55caf7f36123a61a6cae0adc0137ffd1a9decf0`（與 Phase 0/1/2 各時點一致） |
| 未執行任何 git 還原/清理/覆蓋 | ✅ 本次稽核僅使用 `git status` / `git check-ignore` / `git ls-files`（唯讀） |

### ⚠️ 環境層發現（與 Phase 2 無關，如實記錄）

`git status`（全 repo）顯示 **week4、week10、week11/assignment1_llm_agent** 有已修改（M）
檔案（ChromaDB `chroma.sqlite3`/`length.bin`、week4 captions、A1 的 `src/*.py` 等）。
這些檔案 mtime 為 **2026-11-26 09:23:09（6 個以上檔案同秒、間隔 < 30ms）**——單一批量
操作（形同 git checkout/restore 或備份還原）的痕跡，發生在 Phase 2 上午工作時窗內、
**Phase 2 最後一次 git 安全檢查之後**（該次檢查顯示 week11 僅 4 個 `??` 新增項、無 M 項）。
稽核已驗證 Phase 2 不可能是來源：
- A2 與 A3 的測試/程式碼中**零處**引用 week4/week10/quiz4/chroma/assignment1_llm_agent
  （search_files 確認；A3 僅 phase1_architecture.md 文件內提及週次名）。
- Phase 2 的所有寫入都限定在 `week11/assignment3_advanced_agent/`（檔案清單可核）。

**結論：該 M 狀態為外部事件所造成，非 Phase 2 所為。** 依稽核規則本次未做任何還原/清理；
請使用者自行確認 09:23 前後是否有其他 session/操作。

---

## 5. 測試結果（本次稽核實際重跑）

### A3（`tests/`，pytest 9.2.0，CPU-only 環境變數 `CUDA_VISIBLE_DEVICES="" HF_HUB_OFFLINE=1`）

```
59 passed, 1 warning in 17.71s     （0 failed, 0 skipped）
```

- **失敗：0。跳過：0。**
- **警告（1）**：`PytestReturnNotNoneWarning` — `test_vision_pipeline_real_execution`
  回傳 dict（測試故意把 summary 回傳以留存；僅樣式問題，不影響斷言）。
- 涵蓋面：
  - 8 Vision Functions：`test_vision_pipeline_real_execution`（1 個測試內 8 次獨立直接呼叫，
    逐個斷言輸出，真實圖對，quality_pass=True）＋ 註冊/來源/importable/initially-false 共 15 項。
  - STT：真實執行 + 錯誤路徑（2 項）。TTS：真實執行 + 落盤回讀（1 項）。
  - audio_record：無 consent 拒回（spy 斷言零觸碰）、壞 consent_source 拒回、
    真實硬體/不可用雙分支、注入失敗 → HARDWARE_UNAVAILABLE（共 4 項）。
  - Skill 1（12 項）：discovery、frontmatter、正常/模糊/低亮度/噪聲圖、非固定數值、
    JSON 輸出檔、不覆蓋、缺檔、非圖片、Python API。
  - Skill 2（19 項）：discovery、frontmatter、resize（含壞尺寸/雙維）、crop（含出界/壞格式）、
    rotate（含壞角度）、perspective（含奇異/NaN/元素數）、align（ground truth + 缺 ref）、
    **原圖不被修改**、output≠input、不覆蓋既有輸出。
  - Skill Registry（13 項）：2 skills 發現、metadata、entrypoints 存在、full_content、
    未知 name、自訂 root、7 種壞檔具體報錯。

### A2 regression（`week11/assignment2_multimodal_agent/tests/`，同環境）

本次稽核共跑 **3 次完整套件**：

| Run | 結果 |
|---|---|
| 1 | **673 passed, 1 skipped**（57.15s） |
| 2 | 672 passed, 1 skipped, **1 failed**（46.02s） |
| 3 | **673 passed, 1 skipped**（44.18s） |

- **失敗（1 次，僅 Run 2）**：`tests/e2e/test_phase7_6_final_e2e.py::TestFailuresInput::test_c8_silence_real_whisper`
  （line 550 `assert r.stt_success is False`）——**真實** Whisper 引擎吃 2.0s 純靜音，
  期望 `stt_success=False`；該次 run 回傳了 success（靜音幻覺）。
  **單獨重跑 3/3 通過**（2.38s / 20.20s / 16.36s）→ 判定為 **A2 既有的套件級 flaky**
  （真實模型在高載全套件下偶發），**非 Phase 2 造成**（A2 內容 71/71 未變；該測試與
  Phase 2 無任何互動路徑）。此為 A2 凍結範圍內的問題，A3 不可修改；如需修，屬於 A2
  後續補丁的範圍，請使用者決定。
- **跳過（1，固定）**：`test_phase7_6_final_e2e.py:385` — `NOT RUN: no real human voice
  sample available`（需使用者在 `data/voice_samples/` 提供真人錄音或設
  `ERIXNET_P76_VOICE_WAV`）。此 skip 為 A2 凍結基線固有（基線即 673+1 skipped），
  屬**設計內跳過**。
- **警告：0**（A2 套件無 warning summary）。

---

## 6. 未通過項目與環境限制

| # | 項目 | 性質 | 影響 |
|---|---|---|---|
| 1 | A2 `test_c8_silence_real_whisper` 套件級 flaky（3 次完整 run 中 1 次失敗；單獨跑 3/3 通過） | A2 既有真實模型測試的不確定性，**非 Phase 2 造成**、A3 不可修改 | 低。A2 凍結內容完整（71/71）；建議使用者知悉並決定是否補丁 A2 |
| 2 | Phase 2 報告 §2.1 宣稱 skill1 JSON「含生成時間與輸入 SHA-256」，實作沒有這些欄位 | 報告描述與實作不符（實作本身功能正常；追溯經 路徑→SHA→manifest 驗證成立） | 低。建議下一階段修正報告文字或為報告加欄位 |
| 3 | `evidence/run_evidence.log` 只保存 re-run（skill2 五項為正確 no-overwrite 拒回）；成功執行 log 未存檔；`run_evidence.py` 非冪等（未清除 skill2 輸出即重跑） | 證據保存不完整（成功證據 = 5 張圖本身 + 本次稽核重驗 27/27） | 低。建議 Phase 3 前修正腳本 |
| 4 | `HARDWARE_UNAVAILABLE` 判定為**錯誤文字字串 hint 比對**（heuristic）；不匹配 hint 的真實硬體錯誤會落為一般 `error` | 設計限制（分支邏輯已測試覆蓋；本機有硬體故走成功路徑） | 低。建議 Phase 3 對 sounddevice 例外做更精確分類 |
| 5 | `audio_record` 的 `verified=true` 為**機器相關**（本機 ALC897、44.1kHz 實測 1s 成功） | 環境限制 | 無。無麥克風機器應走 HARDWARE_UNAVAILABLE（已有測試） |
| 6 | week4/week10/week11-A1 的 git M 狀態（09:23:09 批量外部事件，來源不明，非 Phase 2 所為，見 §4） | 環境事件，超出本次稽核可判定範圍 | 需使用者確認該時段的其他操作 |
| 7 | skill2 執行參數 JSON 未以檔存檔（僅圖 + terminal 輸出） | 證據厚度 | 低。本次稽核已以 27 項重驗補強 |

**無任何「以 import 成功冒充執行成功」或「執行失敗卻 verified=true」之情形**（程式碼 +
測試 + 證據三向驗證）。

---

## 7. Phase 2 是否具備進入 Phase 3 的條件

**結論：具備條件（附上述 7 項記錄在案）。**

理由：
1. 五項 Phase 2 目標全部有**實際執行證據**：2 Skills（本次稽核 27/27 全新重驗）、
   11 Functions（11/11 真實執行 verified，語義正確）、Function/Skill Registry
   （11/11、2/2，錯誤處理具體報錯）。
2. A3 測試 59/59 通過；A2 凍結完整性 71/71（測試前後兩次）、git 乾淨、
   `assignment3_skills_agent/` 未動、A2 回歸 673/1（基線一致，1 次 flaky 屬 A2 既有）。
3. 未實作 Phase 2 禁止事項（Matcher / Decision Agent / CodeGen / AST / Sandbox / ReAct 均無）。
4. 7 項未通過/限制全部為：外部事件（#6）、A2 既有 flaky（#1）、報告文字與證據保存的
   低影響修正項（#2、#3、#7）、設計限制（#4、#5）——**無一為 Phase 2 核心功能缺陷**。

建議在 Phase 3 開始前（非阻塞）：
- 修正 `run_evidence.py` 冪等性並重產執行 log（對應 #3）
- 修正 Phase 2 報告 §2.1 的 JSON 欄位描述（對應 #2）
- 使用者確認 #6 的 09:23:09 外部事件來源

---

## 附錄：本次稽核實際執行的指令（可重現）

```bash
# 證據完整性快照（43 檔案，SHA-256）
sha256sum evidence/* evidence/*/* workspace/input/* workspace/manifest.json \
  skills/*/SKILL.md skills/*/scripts/*.py erixnet_a3/*.py tests/*.py \
  scripts/*.py requirements.txt docs/* > /scratch/audit_evidence_before.txt

# Skills 獨立重驗（27 項檢查，輸出全部寫 /scratch/audit_skill_run/）
/home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python /scratch/audit_skill_verify.py

# A3 / A2 完整測試
cd week11/assignment3_advanced_agent && CUDA_VISIBLE_DEVICES="" HF_HUB_OFFLINE=1 \
  /home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python -m pytest tests/ -q -p no:cacheprovider
cd week11/assignment2_multimodal_agent && CUDA_VISIBLE_DEVICES="" HF_HUB_OFFLINE=1 \
  /home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python -m pytest tests/ -q -rs -p no:cacheprovider

# A2 frozen baseline（測試前後各一次）
cd week11/assignment2_multimodal_agent && sha256sum -c backup_phase76/phase76_baseline.sha256
```
