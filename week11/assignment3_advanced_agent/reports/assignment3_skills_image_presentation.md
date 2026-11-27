# Assignment 3 — Skills（6 分）＋影像處理任務（4 分）展示驗收文件

- 日期：2026-11-27
- 本文件為**展示/驗收導讀**：每一項評分要求 → 對應證據（逐字內容＋檔案路徑＋SHA-256 前 16）。
- 所有證據為**既有真實執行紀錄**，本階段零重跑、零重做、零新 probe；僅整理與索引。
- SHA 格式：前 16 hex；`sha256sum <路徑> | cut -c1-16` 可自行複核。

---

## 0. 驗收快查（3 分鐘版）

| 老師要看的 | 直接看 |
|---|---|
| 2 個 Skills 是什麼、有什麼用 | §1.1 表＋`skills/*/SKILL.md`（文件本身即用途說明） |
| 用哪個 AI Agent 測過、真實執行過 | §1.3（開源 LLM Qwen3.8-27B-UD-Q4_K_M＋P1-B 正式證據跑，A/B/E 三組 REAL LLM + REAL skill） |
| 真實輸入/過程/輸出 | §1.3 逐字 trace＋`evidence/p1b_agent_skill_test/test_A…E_*.json` |
| 影像任務完整循環 | §2（任務 A 品質判定、任務 B 旋轉 90°，各含輸入/決策/執行/輸出逐字） |
| 可視對照 | 圖 01–06（§5 清單；圖 04 = 旋轉前/後並排＋SHA） |
| 要自己跑一遍 | §6 重現步驟（離線即可跑 Skill CLI 與全部測試） |

---

## 1. Task 1 — 兩個 Agent Skills

### 1.1 Skill 名冊（註冊證據：`evidence/skill_registry_list.json`，SHA `5d3369c87e8b8b58`）

| Skill | 版本 | 用途（SKILL.md description 原文） | 實作 |
|---|---|---|---|
| `image_quality_analysis` | 1.0 | 影像品質分析：解析度、亮度、對比、銳利度（Laplacian 變數）、噪聲估計、模糊評估，輸出客觀 JSON 報告與結論 | `skills/image_quality_analysis/scripts/quality_analysis.py`（SHA `0ecd0403fda6e1f1`） |
| `image_geometry_transform` | 1.0 | 影像幾何轉換：resize、crop、rotate、perspective（自訂 3x3 透視矩陣）、align（相位相關平移對齊），輸出處理後影像與執行參數 JSON | `skills/image_geometry_transform/scripts/geometry_transform.py`（SHA `b536abb16cf5940b`） |

### 1.2 Skill 文件及實際內容（文件本身就是用途說明）

**Skill 1 `image_quality_analysis/SKILL.md`**（SHA `8ed50b48a5b8dab0`，79 行）含：
- YAML frontmatter：name / version / description / category=vision / entrypoint / inputs（`image` 必選、`output_json` 選填）/ outputs
- **何時使用**（品質門禁、客觀可重現數字）與**何時不使用**（與 Function `evaluate_stitch`、`inspect_image` 的職責邊界；只分析不修圖）
- 輸入格式、CLI 與 Python API 兩種呼叫方式、退出碼契約（0=ok/1=分析錯誤/2=用法錯誤）
- 輸出 JSON 完整格式範例、`verdict.issues` 解讀表（blur/low light/low contrast/high noise 四門檻）
- 常見錯誤處理表（含「報告檔已存在時拒絕覆蓋」安全契約）
- 明文聲明：全部數值由像素實際計算（Laplacian 變數＋Immerkaer MAD 噪聲估計器），**不是固定假數值**

**Skill 2 `image_geometry_transform/SKILL.md`**（SHA `7fa2f06d5ee19081`，121 行）含：
- YAML frontmatter：inputs 含 `op` enum（resize/crop/rotate/perspective/align）＋各 op 參數格式（box、matrix row-major、ref）
- **安全契約（硬性）**：`--input` 原始檔永遠不被修改；`--output` 必填、必須與 input 不同、已存在時拒絕；所有非法參數回傳結構化錯誤 JSON 不崩潰
- 5 個可直接執行真實使用範例（§6 重現步驟直接引用）
- 輸出 JSON 格式（before/after 尺寸、params、align 時含實測 `translation` dx/dy）
- 常見錯誤處理表（奇異矩陣、box 出界、resize 恰一個 width/height 等）

### 1.3 使用的 AI Agent 與真實測試紀錄

**使用的 AI Agent（開源路線，文件明文）**：本地 llama-server 承載開源模型 **`Qwen3.8-27B-UD-Q4_K_M`**，由 **EriXNet Agent**（`SkillRegistry`＋LLM 決策＋`SkillExecutor` subprocess）驅動。未使用商用 GPT/Claude API——開源路線原因：端點、模型、token 數可完整稽核（README §4.4 明文）。

**P1-B 正式證據跑**（2026-11-27 00:40；`evidence/p1b_agent_skill_test/`，`summary.json` SHA `469554bdabacf04a`、`run_log.txt` SHA `eb374f667cf3855b`）：

| 測試 | 模式（summary.json 原文分類） | 結果 | 證據檔（SHA） |
|---|---|---|---|
| A quality_selection | **REAL LLM + REAL skill execution** | PASS（2 LLM 呼叫、1 skill 執行、10.22s、4,761 tokens） | `test_A_quality_selection.json`（`c1f8f950030dfed0`） |
| B geometry_selection | **REAL LLM + REAL skill execution** | PASS（2 LLM 呼叫、1 skill 執行、8.53s、4,386 tokens） | `test_B_geometry_selection.json`（`72a898cd565b1089`） |
| E execution_failure | **REAL LLM + REAL skill execution**（失敗誠實回報） | PASS | `test_E_execution_failure.json`（`10669b76c173c9c1`） |
| C invalid_skill | SIMULATED LLM（ScriptedLLMClient test double）＋真實 registry 驗證 | PASS（**明示模擬，不宣稱真實 LLM**） | `test_C_invalid_skill.json`（`edeb7cbde0037370`） |
| D invalid_json | SIMULATED LLM（scripted double）＋真實 registry 驗證 | PASS（**明示模擬**） | `test_D_invalid_json.json`（`6745714e34e85b2f`） |

總計：**6 次真實 LLM 呼叫（12,970 tokens）＋3 次真實 skill subprocess 執行**；temperature=0.0。

#### 真實執行循環（Task A 逐字，`test_A…json` 內 trace 欄位）

```
① 使用者任務（自然語言）：
   請幫我檢查這張照片的品質，判斷它是否適合作為後續處理的輸入。
   照片路徑：…/workspace/input/blur_real.jpg。
   請把 JSON 報告寫到 …/p1b_20261127_004010_d713/test_A_quality_report.json
② LLM 原始輸出（逐字 raw_content）：
   {"selected_skill": "image_quality_analysis",
    "reason": "使用者要求檢查照片品質並判斷是否適合作為後續處理輸入，這正是
    image_quality_analysis 的核心用途：…輸出 JSON 報告與 pass/fail 結論。",
    "task_parameters": {"image": "…/blur_real.jpg",
                        "output_json": "…/test_A_quality_report.json"}}
③ registry lookup：found=true, entrypoint=…/quality_analysis.py, version=1.0
④ 真實 subprocess 執行：
   argv = [--input, …/blur_real.jpg, --output-json, …/test_A_quality_report.json]
   exit_code=0, duration=0.697s
   結果（真實像素計算）：4000×2248, brightness.mean=153.45, contrast.std=57.27,
   sharpness.laplacian_var=1.21 → blur=true, verdict.pass=false
   issues=["blur (laplacian_var 1.2 < 100)"]
⑤ Agent 最終回應（grounded_in_real_execution=true）：
   「結論：❌ 不通過（pass = false）…Laplacian variance 僅 1.21，遠低於模糊門檻 100…
   若以此圖作為後續處理輸入，結果品質將極差…建議重新拍攝…」
⑥ 測試斷言 6/6 PASS：選對 skill / registry 找到 / 真實 subprocess 執行 /
   報告檔真實寫入 / 模糊被真實分析偵測到 / 最終回應非空且基於真實結果
```

Task B 同構（7/7 斷言）：LLM 選 `image_geometry_transform`＋`op=rotate, angle=90`（reason 逐字：「…rotate 操作（angle=90）正好對應此需求，且預設 expand 保留全部內容」）→ subprocess exit 0（0.236s）→ **4000×2248 → 2248×4000**（寬高交換，旋轉真實發生的客觀證據）→ 輸出檔真實寫入、輸入檔未被修改。

### 1.4 全部真實輸出（4 份品質報告＋5 張幾何輸出，皆在案）

**Skill 1（`evidence/skill1_outputs/`）**：

| 報告（SHA） | 輸入 | 真實數值 | verdict |
|---|---|---|---|
| `blur_real_report.json`（`83b0a60a8987e7b3`） | blur_real.jpg | 4000×2248, bright=153.45, lap=**1.21** | **fail**（blur） |
| `lowlight_real_report.json`（`e89bce61c3eb41a5`） | lowlight_real.jpg | bright=**17.93**, contrast=**7.63**, lap=4.14 | **fail**（blur＋low light＋low contrast 三項） |
| `noisy_real_report.json`（`ce69d3bc6482f67d`） | noisy_real.jpg | lap=3593.2, noise=13.261 | pass |
| `real_left_report.json`（`eef4fff74ed3f09c`） | real_left.jpg | bright=153.46, lap=215.39, noise=0.663 | pass |

**Skill 2（`evidence/skill2_outputs/`，尺寸已實測）**：

| 輸出（SHA） | op | 尺寸 |
|---|---|---|
| `resize_1024.jpg`（`44f54d4323dc0b3a`） | resize | 1024×575 |
| `crop_1500x1000.jpg`（`b6d118544e12db4d`） | crop | 1500×1000 |
| `rotate_90.jpg`（`da6cf785c62fe8c5`） | rotate 90° | 2248×4000 |
| `perspective_shear.jpg`（`b2028dddae94231f`） | perspective（10% x 剪切） | 4225×2248 |
| `aligned.jpg`（`6db7439260c41927`） | align（相位相關） | 4000×2248 |

---

## 2. Task 2 — 影像處理任務

### 2.1 任務 A：影像品質判定（使用 Skill `image_quality_analysis`）

| 項目 | 內容 |
|---|---|
| 任務目標（自然語言原文） | 「請幫我檢查這張照片的品質，判斷它是否適合作為後續處理的輸入」 |
| 輸入影像 | `workspace/input/blur_real.jpg`（真實失焦照片，4000×2248，SHA `8f74fbd3c9953a7c`） |
| Agent 如何選擇 Skill | 兩個 SKILL.md 的 description 注入 prompt → LLM 回傳結構化決策 JSON（`selected_skill`＋`reason`＋`task_parameters`，逐字見 §1.3 ②）→ registry 查表確認存在 → 才派送 |
| Agent 如何執行 | `SkillExecutor` 以**獨立 python subprocess** 執行 entrypoint（300s 超時、獨立工作目錄），argv 逐字留痕 |
| 實際輸出 | ① JSON 報告（`…/p1b_…/test_A_quality_report.json`，SHA `83b0a60a8987e7b3`，與 `evidence/skill1_outputs/blur_real_report.json` 同一檔案）：lap=1.21 → `verdict.pass=false, issues=["blur"]`；② Agent 自然語言結論（逐字見 §1.3 ⑤），**依據 skill 回傳的客觀數據**判定「不適合直接作為後續處理輸入」 |
| 執行紀錄 | `evidence/p1b_agent_skill_test/test_A_quality_selection.json`（完整 trace）；圖 01、03 |

### 2.2 任務 B：影像旋轉（使用 Skill `image_geometry_transform`）

| 項目 | 內容 |
|---|---|
| 任務目標（自然語言原文） | 「請把這張照片順時針旋轉 90 度，保留完整內容，輸出到新檔 …/test_B_rot90.jpg」 |
| 輸入影像 | `workspace/input/real_left.jpg`（真實街景照片，4000×2248，SHA `a3b0dc6ecbdd8bac`） |
| Agent 如何選擇 Skill | 同上機制；LLM 決策 `op=rotate, angle=90, expand`（reason 逐字見 §1.3 Task B） |
| 實際輸出 | `…/p1b_…/test_B_rot90.jpg`（SHA `da6cf785c62fe8c5`，與 `evidence/skill2_outputs/rotate_90.jpg` 同一檔案）：**2248×4000**——寬高交換為旋轉 90° 的客觀驗證；結果 JSON 含 before/after 尺寸與實際參數（angle=90.0, expand=true） |
| 執行紀錄 | `evidence/p1b_agent_skill_test/test_B_geometry_selection.json`；**圖 04 = 輸入/輸出並排對照（兩檔 SHA 標註於圖上）** |

### 2.3 同一任務在 ReAct 引擎內的執行（進階證據，交叉引用）

ReAct Demo **Run 2 round 2**（真實 LLM，12 輪任務之第 2 輪）：Agent 於 ReAct 迴圈中選取 `image_quality_analysis` 並真實 subprocess 成功——4000×2248, brightness=153.46, lap=215.39, verdict.pass=true（逐字見 `reports/assignment3_react_decision_evidence.md` §3，來源 `run2_max_rounds_param_guessing/react_20261127T172119.jsonl`）。→ 同一個 Skill 同時有「直接 agent 測試」與「ReAct 迴圈內執行」兩種真實紀錄。

### 2.4 可供老師查看的執行紀錄及截圖（圖 01–06）

| 圖 | 內容 | SHA |
|---|---|---|
| `docs/assignment3/screenshots/01_p1b_real_llm_decision_A.png` | 任務 A 完整證據：任務原文 → LLM 逐字 raw_content → parsed decision → 真實執行結果 → 6 斷言 PASS（來源檔＋SHA 標註於圖上） | `3f078f48dff19c80` |
| `02_p1b_real_llm_decision_B.png` | 同上（任務 B，rotate 決策） | `36fb0acdce96598c` |
| `03_skill1_quality_report.png` | 品質報告 JSON（真實數值） | `33308bc1d2ed3435` |
| `04_skill2_rotate_io.png` | **旋轉前/後並排**：4000×2248 → 2248×4000，雙檔 SHA 標註 | `35417f0ff8a71916` |
| `05_skill2_five_ops.png` | Skill 2 五種 op 真實輸出對照 | `a8739dc1d75c8adc` |
| `06_skill1_four_reports.png` | Skill 1 四份報告（含 fail/pass 分佈） | `199c5c438635692e` |

> 圖片直接開啟即為「截圖」；若老師需要終端截圖，執行 §6 指令時的輸出與 `evidence/p1b_agent_skill_test/run_log.txt` 內容一致（該檔逐字在案）。

---

## 3. Agent 選擇及執行 Skill 的機制（供老師理解流程）

1. **注入**：啟動時 `SkillRegistry` 載入 2 個 SKILL.md 的 description＋entrypoint，寫入 LLM prompt（候選表標註「objective data — do not modify」）。
2. **決策**：LLM 回傳單一 JSON（`selected_skill`／`reason`／`task_parameters`）；**raw 逐字保留**於 trace。
3. **驗證**：registry lookup（id 存在？entrypoint 存在？）＋參數結構檢查；不合法 → 錯誤原文回灌重試（≤3 次），不派送。
4. **執行**：`SkillExecutor.execute(name, params)` → 組裝 argv → 獨立 python subprocess（300s 超時）→ 回傳標準化 record（skill/params/entrypoint/argv/exit_code/stdout/result/duration_s）。
5. **落盤**：trace JSON（含全部上述欄位）＋實際輸出檔（JSON 報告/處理後影像）皆寫入該次執行 workdir，永不移除。

---

## 4. 驗收對照（評分要求 → 證據）

| 要求 | 證據 | 狀態 |
|---|---|---|
| Skill 名稱與用途 | §1.1＋兩份 SKILL.md（frontmatter＋何時使用/不使用） | ✅ |
| Skill 文件及實際內容 | §1.2（79 行＋121 行，含安全契約、I/O 格式、錯誤表） | ✅ |
| 使用哪個商用或開源 AI Agent 測試 | §1.3：開源 Qwen3.8-27B-UD-Q4_K_M（llama-server）＋EriXNet Agent；**未用商用 API，明文說明原因** | ✅ |
| 真實輸入、執行過程及輸出 | §1.3 逐字 trace（A/B/E 三組 REAL）＋§1.4 全部 9 份真實輸出 | ✅ |
| 對應測試紀錄及證據檔案路徑 | §1.3 表（5 檔＋SHA）＋§2.4 圖表＋本文件 §7 總表 | ✅ |
| 影像任務：任務目標及輸入影像 | §2.1/2.2（自然語言原文＋輸入檔 SHA） | ✅ |
| 使用了哪一個 Agent Skill | A → quality；B → geometry（各 1 個，合計 2 個皆用到） | ✅ |
| Agent 如何選擇及執行 Skill | §3 五步機制＋§1.3 逐字決策 JSON＋subprocess argv/exit_code | ✅ |
| 實際影像處理輸出 | §2.1 JSON 報告（lap=1.21, fail）＋§2.2 2248×4000 旋轉檔（SHA 在案） | ✅ |
| 可展示的執行紀錄及截圖 | §2.4 圖 01–06（真實執行紀錄生成，來源檔＋SHA 標註於圖上）＋run_log.txt | ✅ |

---

## 5. 重現步驟（老師可實際執行）

```bash
cd ~/MMIP/week11/assignment3_advanced_agent
# 環境：專案 venv（含 cv2/PIL/numpy/pytest；重建方式見 reports/stage2_a/CHECKPOINT.md 環境備註）
VPY=/home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python

# (1) Skill 1：直接 CLI 執行（離線，0.7s）【已實測：lap=1.21, verdict.pass=false】
$VPY skills/image_quality_analysis/scripts/quality_analysis.py \
    --input workspace/input/blur_real.jpg \
    --output-json /tmp/quality_repro.json
cat /tmp/quality_repro.json        # 預期 lap≈1.21, verdict.pass=false

# (2) Skill 2：五種 op（離線，各 <1s；範例即 SKILL.md §實際使用範例）
$VPY skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg --output /tmp/rot90.jpg \
    --op rotate --angle 90
# 預期 before 4000x2248 / after 2248x4000【已實測通過】
$VPY skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg --output /tmp/rs.jpg \
    --op resize --width 1024
$VPY skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg --output /tmp/crop.jpg \
    --op crop --box "0,0,1500,1000"
$VPY skills/image_geometry_transform/scripts/geometry_transform.py \
    --input workspace/input/real_left.jpg --output /tmp/persp.jpg \
    --op perspective --matrix "1,0.1,0,0,1,0,0,0,1"

# (3) 完整測試回歸（離線，181 collected）
$VPY -m pytest tests/ -q
# 預期：178 passed, 3 skipped（3 skip = 本地 LLM 端點不可達之環境性跳過）

# (4) Skill 專屬測試（離線）
$VPY -m pytest tests/test_skill1_quality.py tests/test_skill2_geometry.py \
    tests/test_skill_registry.py -v

# (5) 查看既有真實執行紀錄（讀檔即可，不需 LLM）
cat evidence/p1b_agent_skill_test/run_log.txt
python3 -m json.tool evidence/p1b_agent_skill_test/test_A_quality_selection.json | less

# (6)（選做，需本地 LLM 端點 http://127.0.0.1:36293 可達）
#     重跑 P1-B 型 agent 決策＋真實 skill 執行，或 ReAct Demo（README §12）
```

> 重現 (1)/(2) 的輸出數值應與 §1.4 表一致（同一輸入、同一演算法、決定性結果）。
> (5) 不需要 LLM；(6) 需要本地端點，缺端點時以 (5) 的既有真實紀錄為準。

---

## 6. 證據檔案總表（本文件引用全部）

| 檔案 | SHA（前 16） | 角色 |
|---|---|---|
| `skills/image_quality_analysis/SKILL.md` | `8ed50b48a5b8dab0` | Skill 1 文件 |
| `skills/image_quality_analysis/scripts/quality_analysis.py` | `0ecd0403fda6e1f1` | Skill 1 實作 |
| `skills/image_geometry_transform/SKILL.md` | `7fa2f06d5ee19081` | Skill 2 文件 |
| `skills/image_geometry_transform/scripts/geometry_transform.py` | `b536abb16cf5940b` | Skill 2 實作 |
| `evidence/skill_registry_list.json` | `5d3369c87e8b8b58` | 2 Skills 註冊清單 |
| `evidence/p1b_agent_skill_test/summary.json` | `469554bdabacf04a` | P1-B 總摘要（real/simulated 分類原文） |
| `evidence/p1b_agent_skill_test/run_log.txt` | `eb374f667cf3855b` | P1-B 執行 log（逐字） |
| `evidence/p1b_agent_skill_test/test_A_quality_selection.json` | `c1f8f950030dfed0` | 任務 A 完整 trace（real） |
| `evidence/p1b_agent_skill_test/test_B_geometry_selection.json` | `72a898cd565b1089` | 任務 B 完整 trace（real） |
| `evidence/p1b_agent_skill_test/test_C_invalid_skill.json` | `edeb7cbde0037370` | negative（simulated，明示） |
| `evidence/p1b_agent_skill_test/test_D_invalid_json.json` | `6745714e34e85b2f` | negative（simulated，明示） |
| `evidence/p1b_agent_skill_test/test_E_execution_failure.json` | `10669b76c173c9c1` | 失敗路徑（real） |
| `evidence/skill1_outputs/blur_real_report.json` | `83b0a60a8987e7b3` | 真實報告（= 任務 A 輸出） |
| `evidence/skill1_outputs/lowlight_real_report.json` | `e89bce61c3eb41a5` | 真實報告（三項 fail） |
| `evidence/skill1_outputs/noisy_real_report.json` | `ce69d3bc6482f67d` | 真實報告 |
| `evidence/skill1_outputs/real_left_report.json` | `eef4fff74ed3f09c` | 真實報告 |
| `evidence/skill2_outputs/resize_1024.jpg` | `44f54d4323dc0b3a` | 真實輸出 1024×575 |
| `evidence/skill2_outputs/crop_1500x1000.jpg` | `b6d118544e12db4d` | 真實輸出 1500×1000 |
| `evidence/skill2_outputs/rotate_90.jpg` | `da6cf785c62fe8c5` | 真實輸出 2248×4000（= 任務 B 輸出） |
| `evidence/skill2_outputs/perspective_shear.jpg` | `b2028dddae94231f` | 真實輸出 4225×2248 |
| `evidence/skill2_outputs/aligned.jpg` | `6db7439260c41927` | 真實輸出 4000×2248 |
| `workspace/input/blur_real.jpg` | `8f74fbd3c9953a7c` | 任務 A 輸入 |
| `workspace/input/real_left.jpg` | `a3b0dc6ecbdd8bac` | 任務 B 輸入 |
| `workspace/output/pytest/p1b_20261127_004010_d713/test_A_quality_report.json` | `83b0a60a8987e7b3` | 任務 A 實際寫入檔（與上行同 SHA） |
| `workspace/output/pytest/p1b_20261127_004010_d713/test_B_rot90.jpg` | `da6cf785c62fe8c5` | 任務 B 實際寫入檔（與上行同 SHA） |
| `docs/assignment3/screenshots/01…06_*.png` | 見 §2.4 表 | 展示圖（真實紀錄生成） |

---

## 7. 誠實限制

1. **C/D 兩組 negative 測試為模擬 LLM**（ScriptedLLMClient test double）——summary.json 原文即標註 SIMULATED；真實 LLM 證據僅 A/B/E 三組（6 次呼叫、3 次真實 skill 執行）。
2. 未使用**商用** AI Agent 測試——本專案選擇開源路線並明文說明（README §4.4、§13）；如需商用對照屬額外工作，未做。
3. 展示圖 01–06 為「以真實執行紀錄數據生成的圖檔」（非螢幕截圖）；其內容與來源 JSON 一一对應（來源檔＋SHA 標註於圖上），`run_log.txt` 提供逐字終端紀錄對照。
