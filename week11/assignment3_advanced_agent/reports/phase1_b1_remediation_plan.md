# P1-B.1 Evidence Integrity Remediation Plan + Full-Rubric 盤點

> 狀態：**僅提案，未執行任何修改**。本報告產出於唯讀稽核後，等待人工授權。
> 日期：2026-11-27（CST）
> 範圍：`~/MMIP/week11/assignment3_advanced_agent/`
> 原則：不修改 A2；不重做 2 Skills / 11 Functions；不覆蓋正式 evidence；不改 SHA manifest；無 git 操作。

---

## 1. P1-B.1 唯讀稽核結果（7 項，已全部確認）

| # | 檢查項 | 結果 |
|---|--------|------|
| 1 | `function_execution_evidence.json` Git 歷史 | **無**。整個 `evidence/` 目錄 untracked（`git status`: `??`），`git log --all` 該路徑為空。無法從 Git 復原。 |
| 2 | backup / 副本 | **無檔案副本**（全 `~/MMIP` 搜尋）。但**原始觀察值保存於受保護且未變更的 `evidence/run_evidence.log:2`**：`2026-11-26T16:51:01 vision pipeline ok: match=107 inliers=65 quality_pass=*** 與現行檔值完全一致；keypoints 1500/1500 來自固定參數 `nfeatures=1500`（ORB 確定性）。**無法復原者**：`durations_s`（每次運行計時）、原始 `file_path` 指向、精確位元組。 |
| 3 | `tests/test_function_registry.py` 保護狀態 | **受保護**——baseline manifest 第 110 行 `2206dcb6ce894a185c8e3d794b71597e72e137ec4dc1b92b63eb68447a590d21`。**修改需授權。** |
| 4 | 第 151 行寫入行為 | `test_vision_pipeline_real_execution`（L73–168）真實執行 8-function vision pipeline 後，**每次 pytest 運行無條件 `write_text` 覆蓋** `evidence/function_execution_evidence.json`（L151–167）。另 `return summary`（L168）造成 `PytestReturnNotNoneWarning`（見 `evidence/pytest_phase2.log`）。 |
| 5 | 其他寫入正式 evidence 的測試 | **無**。grep 全 `tests/` 唯一寫入點即 L151/L166。 |
| 6 | 其他測試副作用 | 其餘寫入全部指向 `tmp_path` 或每次唯一的 `out_dir`（`workspace/output/pytest/<ts>_<hex>/`，設計上不覆蓋）；`test_skill_registry.py:138` in-place 重寫是 tmp fixture；無測試寫入 `workspace/input/` 或 A2。**正式 evidence 寫入副作用僅此 1 處。** |
| 7 | 115 項 SHA 保護門 | **115/115 OK，0 BAD**（2026-11-27 稽核時重新驗證；含 2 SKILL.md、2 skill 腳本、全部 A2 71 檔）。 |

**重寫事件記錄**：2026-11-27 00:43:03，P1-B 完整套件執行期間，`test_vision_pipeline_real_execution` 以真實 pipeline 觀察值重新生成該檔。AFTER SHA-256：`11364fa4a7ada263c461c4cde31164c30cc9f9a85a90c5887a0eb132c8b3ba24`。BEFORE SHA 無紀錄（該檔不在 baseline 清單、無 backup、untracked）。**不宣稱原始 evidence 已位元組級復原。**

---

## 2. 受保護檔案最小修改 diff（待授權）

### 2.1 `tests/test_function_registry.py`（baseline #110）

修改前 SHA-256：`2206dcb6ce894a185c8e3d794b71597e72e137ec4dc1b92b63eb68447a590d21`（與 baseline 一致，已驗證）

**唯一變更區域：L150–168（evidence 寫入段 + return）**

```diff
-    # save the evidence JSON
-    ev_path = A3_ROOT / "evidence" / "function_execution_evidence.json"
-    ev_path.parent.mkdir(parents=True, exist_ok=True)
+    # save the evidence JSON as a TEST-LOCAL artifact only (P1-B.1).
+    # The FORMAL evidence file evidence/function_execution_evidence.json
+    # is maintained exclusively by the explicit evidence generation
+    # script (scripts/update_function_execution_evidence.py); pytest
+    # runs must never overwrite it.
     summary = {
         "acquire": acq["result"]["images"],
         "inspect": ins["result"]["summary"],
         "keypoints": {"left": kp1["result"]["keypoint_count"],
                       "right": kp2["result"]["keypoint_count"]},
         "match_good_count": mat["result"]["good_match_count"],
         "homography_inliers": hom["result"]["inlier_count"],
         "stitch_overlap_pixels": st["result"].get("overlap_pixels"),
         "evaluate_quality_pass": ev["result"]["quality_pass"],
         "save_artifacts_saved_files": sv["result"].get("saved_files"),
         "durations_s": {"acquire": acq["duration_s"],
                         "stitch": st["duration_s"]},
     }
-    ev_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2),
-                       encoding="utf-8")
-    return summary  # noqa: R1710
+    (out_dir / "function_execution_evidence.json").write_text(
+        json.dumps(summary, ensure_ascii=False, indent=2),
+        encoding="utf-8")
```

**變更統計**：3 行刪除、6 行新增、1 行刪除（return），共 19 行中改 7 行。**零 assertion 變更**——pipeline 真實執行與全部斷言原封不動；summary 仍完整寫出，只是改到該測試自己的唯一 `out_dir`（每次運行獨立，可追溯）。`A3_ROOT` import（L12）保留不動（同一 import 句的其他名稱仍被使用）。

**效果**：
- 消除 `PytestReturnNotNoneWarning`（`return summary` 移除）
- 正式 evidence 不再被 pytest 觸碰
- 測試強度不降、不增；真實執行證據改存於該次運行目錄（如 `workspace/output/pytest/<run>/function_execution_evidence.json`）

**SHA 影響**：修改後該檔 SHA 改變 → baseline 門會顯示 **114 OK + 1 BAD**（僅此檔，預期內）。baseline manifest 本階段**不修改**；若需更新 manifest 以恢復 115/115 全綠，屬**另一項獨立授權**。

### 2.2 新檔（不涉及保護，待一併批准）

| # | 新檔 | 用途 |
|---|------|------|
| 1 | `tests/test_evidence_integrity_guard.py` | Session 級 autouse guard：pytest 開始時對 `evidence/` 全部檔案建 SHA 快照，結束時斷言零變更（改名/新增/修改/刪除都會讓 suite fail 並指名檔案）。**結構性保證**未來任何測試無法再覆蓋正式證據。 |
| 2 | `scripts/update_function_execution_evidence.py` | 明確的 evidence generation script：真實執行 8-function pipeline（與測試相同 registry 呼叫），以新觀察值更新正式 `evidence/function_execution_evidence.json`，並在自己的 log（`evidence/p1b1_audit/update_log.txt`，新檔）記錄每次更新的 SHA 與時間。**僅人工觸發，絕不被 pytest 呼叫。** |
| 3 | `evidence/p1b1_audit/provenance_function_execution_evidence.json` | 重寫事件 provenance：事件時間、AFTER SHA、BEFORE 狀態（untracked、無 backup）、數值級交叉驗證鏈（`run_evidence.log:2` match=107/inliers=65/quality_pass=*** nfeatures=1500）、不可復原項目（durations_s、原始 file_path、位元組）。純新增，不覆蓋任何檔。 |

**明確不做**：
- 不修改 `evidence/function_execution_evidence.json` 本身（現行為 2026-11-27 00:43 真實運行值，內容有效）
- 不偽造/重建「原始位元組」
- 不修改 `scripts/run_evidence.py`（baseline #115 受保護）
- 不修改 baseline manifest

### 2.3 測試方式（授權後執行）

1. 執行前記錄 `evidence/` 全部檔 SHA
2. 跑完整套件（含新 guard 測試）→ 預期：全數通過、`evidence/` SHA 零變更、warning 消失
3. 再跑第二次 → 仍零變更（回歸證明）
4. 人工觸發 `scripts/update_function_execution_evidence.py` → 驗證正式 evidence 以新真實值更新、log 有 SHA 紀錄
5. 最終 SHA 門：114 OK + 1 BAD（已授權變更的測試檔）；manifest 是否更新另行授權

---

## 3. 全面盤點：rubric × 現有實作 × 缺口 × 證據

### 3.1 專案現況快照

- **Git**：無任何 add/commit/push；A3 全部 untracked；A2 凍結
- **測試基線**：A3 **74 passed, 0 failed**（59 原有 + 12 P1-B 單測 + 3 P1-B 真實 LLM integration）；A2 673 passed, 1 skipped（凍結基線）
- **SHA 保護**：115/115 OK（A2=71、A3=43、skills_agent=1）
- **LLM Backend**：`http://127.0.0.1:33549`，`Qwen3.8-27B-UD-Q4_K_M`（本地 llama-server；**非** Qwen2.5-3B），temp=0、max_tokens=1024、reasoning model（`message.content` 為唯一決策輸入）
- **真實影像資產**（`workspace/input/`）：`real_left.jpg`、`real_right.jpg`（4000×2248 照片對）、`blur_real.jpg`、`lowlight_real.jpg`、`noisy_real.jpg`、`align_input.jpg`、`align_ref.jpg`

### 3.2 真實名稱確認（14 候選能力）

**2 Skills**（`skills/`，registry 實際名稱）：

| ID | 路徑 | 用途 | CLI |
|----|------|------|-----|
| `image_quality_analysis` | `skills/image_quality_analysis/` | 單圖品質分析（解析度/亮度/對比/銳利度/噪聲 → JSON 報告 + verdict） | `scripts/quality_analysis.py --input <img> [--output-json <p>]` |
| `image_geometry_transform` | `skills/image_geometry_transform/` | 單圖幾何轉換（resize/crop/rotate/perspective/align） | `scripts/geometry_transform.py --input <img> --op {…} …` |

**11 Functions**（`erixnet_a3/function_registry.py`，`registry.call(id, args)` 真實執行；8 vision 直接 import A2、3 audio 經 `function_adapters.py`）：

| # | ID | 類別 | 來源 | 說明 |
|---|----|------|------|------|
| 1 | `acquire_photo_pair` | vision | A2 `src/tools/acquisition.py:124` | 取得兩張影像 |
| 2 | `inspect_image` | vision | A2 `src/tools/inspection.py:55` | 影像属性分析 |
| 3 | `detect_keypoints` | vision | A2 `src/tools/features.py:67` | ORB 特徵點 |
| 4 | `match_features` | vision | A2 `src/tools/matching.py:49` | 特徵匹配（ratio test） |
| 5 | `estimate_homography` | vision | A2 `src/tools/homography.py:51` | RANSAC 同構矩陣 |
| 6 | `stitch_images` | vision | A2 `src/tools/stitching.py:69` | 全景拼接 |
| 7 | `evaluate_stitch` | vision | A2 `src/tools/evaluation.py:65` | 拼接品質評估 |
| 8 | `save_artifacts` | vision | A2 `src/tools/artifacts.py:140` | 產物持久化（不覆蓋） |
| 9 | `stt_transcribe` | audio | A2 `src/audio/stt/stt_engine.py:80` | 語音轉文字（faster-whisper） |
| 10 | `tts_synthesize` | audio | A2 `src/audio/tts/tts_engine.py:97` | 文字轉語音（espeak-ng） |
| 11 | `audio_record` | audio | A2 `src/audio/audio_io.py:107` | 麥克風錄音（**強制 consent 守衛**） |

**CodeGen 候選**：`self_code_generation`（frozen schema `docs/decision_record_schema.json` 中的實際 ID；即 rubric 所稱 `SELF_WRITE_CODE` 選項）。

**既有 ReAct / CodeGen / Sandbox 實作**：**無**（僅 `docs/phase1_architecture.md` 設計 + `docs/decision_record_schema.json` schema，均為已批准 Ground Truth，未實作）。

### 3.3 Rubric 對照表

| 評分項 | 分數 | 現有實作 | 缺口 | 證據 / 來源 |
|--------|------|----------|------|-------------|
| **B1** 2 Skills + 真實 LLM 測試 | 6 | ✅ 完成（P1-B）：真實 LLM 選擇 + 真實 subprocess 執行 + 完整證據；Mock/Scripted 明確分離 | 僅剩 README 陳述 | `evidence/p1b_agent_skill_test/`（5 JSON + summary + run_log）；`tests/test_agent_llm_integration.py` |
| **B2** 影像任務（≥1 Skill，自然語言→自主決策→可檢查產物） | 4 | 🟡 部分：P1-B Test A/B 已是「自然語言任務 → LLM 決策 → 真實執行 → 存檔」，但非多步自主任務 | Phase 4 端到端任務（三情境 A/B/C），多輪觀察-決策 | 沿用 `agent_controller.py` 擴充 |
| **B3** 自行撰寫程式碼機制 | 10 | ❌ 未實作（僅設計） | `code_generator.py`（LLM 生成）、`code_validator.py`（AST + import/call/path allowlist）、`sandbox_executor.py`（隔離 subprocess、時間/環境/路徑限制）、`result_verifier.py` + 正向/負向測試 | Phase 1 架構 §2#14、§5.3 觸發條件（(a)(b)(c) 規則已批准） |
| **A1** ReAct 14 候選決策 | 5 | 🟡 部分：frozen schema + 評分/門禁設計已批准；P1-B controller 為單輪、僅 2 skills | `capability_matcher.py`（0–5 分 + G1–G5 門禁，規則引擎）、`advanced_agent.py`（多輪 14 選 1 ReAct 主迴圈）、`decision_logger.py`（JSONL 每輪完整 14 項）、11 Functions 的執行接入、失敗重觀測、max_rounds、重複操作抑制 | `docs/decision_record_schema.json`（minItems=maxItems=14 硬規則）；`docs/phase1_architecture.md` §5–7 |
| **Phase 5** 評估統計 | — | 🟡 部分：P1-B 有 token/時間統計 | 統計引擎：真實 LLM 決策數、各 action 選擇/成功/失敗/拒數、安全檢查通過率、平均迭代數、平均決策時間、最終成功率；真實 LLM vs Scripted 分列 | `scripts/` 新 evidence script |
| **README 交付** | — | ❌ 無 README | 14 項內容（架構圖、skills、11F、ReAct、codegen 安全、三情境、執行指令、測試結果、真實證據、影像展示、screenshots、評分對照表）；`screenshots/` 目錄待建 | — |

### 3.4 現有 Agent Controller 真實能力（`erixnet_a3/agent_controller.py`，P1-B，保留不重做）

- `LocalLLMClient`：本地 OpenAI-compatible client（urllib，僅 localhost；無 key）
- `ScriptedLLMClient`：測試替身（明確標示非真實 LLM 證據）
- `SkillExecutor`：僅經 registry entrypoint subprocess 執行 skills（含 CLI 參數映射、workdir 輸出限制）
- `validate_decision`：JSON 解析 + schema + registry 存在性 + 參數型別/值域驗證
- 重試（≤3，全記錄）、`finish_reason=length` 截斷即失敗不猜測、`reasoning_content` 僅入 trace
- **缺口**：單輪（無多步 ReAct）、僅 2 skills（無 11 functions 接入、無 codegen 路徑）

---

## 4. 後續 Phase 2–5 執行計畫（概要；細案於各 Phase 執行前再確認）

依 `docs/phase1_architecture.md`（已批准）+ `docs/decision_record_schema.json`（frozen）實作，全部為 A3 範圍內**新檔**（沿用 `erixnet_a3/` 套件名，不新建 `src/`）：

### Phase 2 — ReAct Decision Engine（14 候選多輪）

| 新檔 | 內容 |
|------|------|
| `erixnet_a3/capability_matcher.py` | 對當前子目標+狀態，對 14 候選各算 `(base, gates, final, reason)`；G1–G5 門禁；self_code 觸發條件 (a)(b)(c)；規則引擎（確定性、可測試） |
| `erixnet_a3/decision_logger.py` | JSONL 每輪一筆、**完整 14 項**（缺項 = schema 違反，測試 fail）；寫入 `logs/decisions/<task_id>.jsonl` |
| `erixnet_a3/advanced_agent.py` | 多輪 ReAct 主迴圈：每輪把 14 候選（含 matcher 分數與狀態引用）呈現給 LLM → LLM 輸出受限 JSON `{chosen, reason, args, confidence}`（僅 `message.content`）→ 驗證（chosen 必屬 14 真實 ID；args 對照該候選 input schema；G4 consent 硬拒；self_code 需 justification）→ 執行（skill=SkillExecutor / function=`FunctionRegistry.call` / codegen=Phase 3 路徑）→ 觀察結果回灌狀態 → 下一輪；max_rounds；同參數同候選已成功操作不重複執行；保留 P1-B `AgentController` 原封不動 |

**測試矩陣（rubric 要求 8 項）**：① 選 Skill A ② 選 Skill B ③ 選 Function ④ 選 `self_code_generation` ⑤ 失敗後重觀測改選 ⑥ 非法 action 拒絕 ⑦ 每輪 14 候選完整（schema minItems=maxItems=14 斷言）⑧ 真實 LLM 整合（獨立標示 + API 不可達 skip）。①–⑦ 用 ScriptedLLMClient（標模擬）+ 真實 registry/執行；⑧ 用真實 LLM。

### Phase 3 — Safe Code Generation

| 新檔 | 內容 |
|------|------|
| `erixnet_a3/code_generator.py` | 以 `LocalLLMClient`（`Qwen3.8-27B-UD-Q4_K_M`）生成單檔 Python 腳本；prompt/response/hash 全記錄（`workspace/generated_code/`） |
| `erixnet_a3/code_validator.py` | **AST 靜態檢查**：import allowlist（numpy/cv2/json/os.path 等）、禁用 `eval/exec/compile/__import__/subprocess/socket/open(未授權路徑)/environ`、禁止任意 shell、禁止寫入非工作目錄、禁止覆蓋輸入；失敗 → 拒絕進入執行 |
| `erixnet_a3/sandbox_executor.py` | 隔離 subprocess：專屬 workdir、清理環境變數（無 API Key/機密）、`sys.executable` 固定、超時強殺（`subprocess.run(timeout=)` + kill）、stdout/stderr 捕獲。**如實聲明：AST 是必要非充分，sandbox 以執行期限制補強，非完整 OS sandbox。** |
| `erixnet_a3/result_verifier.py` | 客觀驗證輸出（檔案存在、尺寸、PSNR/數值指標），不採信 LLM 自我聲明 |

**正向測試**：允許的影像程式碼生成→驗證→執行→正確輸出、輸入不受影響。**負向測試**：`eval`/`exec` 拒、未授權 import 拒、路徑穿越拒、未授權檔存取拒、覆蓋輸入拒、超時終止、非法碼不得進執行。

### Phase 4 — End-to-End 影像任務（三情境，全部真實影像）

- **A（Skill 足矣）**：例「檢查這張照片品質並給出報告」（`blur_real.jpg`）→ 選 `image_quality_analysis` → 真實執行 → 報告
- **B（Function 足矣）**：例「分析這張照片的基本属性」→ 選 `inspect_image`（或拼接對：`acquire→keypoints→match→homography→stitch→evaluate`）→ 真實執行
- **C（皆不足 → self_code_generation）**：例「計算這張照片的直方圖均衡化前後對比度差異並輸出前後圖」（現有 14 候選無 histogram equalize 能力）→ 說明 capability gap → LLM 生成 → AST 驗證 → sandbox 執行 → 輸出驗證
- 三情境輸入/輸出/決策 JSONL 全部存檔，README 展示

### Phase 5 — Evaluation & Evidence + README

- 統計腳本（真實 LLM vs Scripted 分列）+ `reports/` 評估報告 + 正式 evidence 全部經明確 script 產生（guard 測試保證）
- `README.md`（14 項）+ `screenshots/`（真實執行截圖，非虛構）
- 最終：完整測試 + SHA 門 + A2 零回歸確認

### 執行順序與停止點

Phase 1（本報告，**等待授權**）→ Phase 2 → Phase 3 → Phase 4 → Phase 5。每 Phase 完成即回報（14 項格式）並停下等待驗收；遇受保護檔案/manifest 更新/正式 evidence 更新一律先停等批。

---

## 5. 現行狀態總結與停止點

1. **P1-B**：PASS（兩 Skills 真實 LLM 選擇 + 真實執行，5/5 測試，74 passed，115/115 SHA）
2. **P1-B.1**：稽核完成、修復計畫完成（本報告），**未執行**
3. **等待人工批准事項**：
   - (a) 授權修改受保護的 `tests/test_function_registry.py`（§2.1 最小 diff）
   - (b) 批准 3 個新檔（guard 測試、evidence update script、provenance 紀錄）
   - (c) （可選）baseline manifest 更新——單獨授權，未批前門維持 114+1BAD 狀態
4. **未做**：零檔案修改、零 git 操作、A2 零接觸、正式 evidence 零覆蓋
5. 批准 (a)(b) 後立即執行 P1-B.1 並回報，通過驗收後才進入 Phase 2。
