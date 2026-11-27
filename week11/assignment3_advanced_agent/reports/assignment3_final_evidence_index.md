# Assignment 3 — 最終證據索引（Final Evidence Index）

- 建立：2026-11-27（最終交付整理階段；純唯讀盤點後撰寫，未重跑任何實驗、未新增 probe、未修改任何既有證據/Production/Sandbox/manifest）。
- 定位：**本交付的最終索引**，取代（supersede）早期盤點版 `reports/assignment3_evidence_index.md`（SHA `bc3506e5df01a7b2`，保留為歷史紀錄、不再修改）中**已被後續正式裁定取代的狀態**。早期版本仍為有效的歷史盤點；兩版衝突時以本檔為準。
- 原則（不變）：程式碼存在 ≠ 執行成功；**生成（CODE_GENERATED）或 AST 通過（CODE_VALIDATED）≠ 程式執行成功（CODE_EXECUTED）**；本索引不作任何執行成功之宣稱。
- 狀態定義：**VERIFIED**＝有實際檔案/可驗證紀錄支持；**NOT VERIFIED**＝正式狀態（非「未做」，經正式裁定維持）；**PARTIAL**＝部分達成；**NOT IMPLEMENTED**＝未實作（凍結邊界）。

## 0. 最終狀態速覽（五個評分項目）

| 評分項目 | 配分 | 正式狀態 | 主要證據入口 |
|---|---:|---|---|
| Skills | 6 | **VERIFIED** | `reports/assignment3_skills_image_presentation.md` §1、§4 |
| Image tasks | 4 | **VERIFIED** | `reports/assignment3_skills_image_presentation.md` §2、§4 |
| Self-Code | 10 | **PARTIAL**：決策/門禁/凍結層 VERIFIED；執行層 **CODE_EXECUTED = NOT VERIFIED、CODE_VERIFIED = NOT VERIFIED**（選項 0 正式維持） | `reports/assignment3_self_code_safety_assessment.md`、`reports/assignment3_userns_environment_assessment.md` |
| ReAct | 5 | **VERIFIED**（真實 LLM 多輪 Demo Run 1–3 持久化＋測試層） | `reports/assignment3_react_decision_evidence.md` |
| Decision evidence | 5 | **VERIFIED**（每輪決策紀錄＋raw_llm_content 逐字＋validator 拒絕實錄） | `reports/assignment3_react_decision_evidence.md` |

## 1. Self-Code 10 分——分層正式狀態（選項 0）

| 層級 | 狀態 | 證據 |
|---|---|---|
| 決策機制（R1 能力判斷 / R2 Self-Code 選擇＋Validator 門禁） | VERIFIED | `erixnet_a3/react/capability_matcher.py`（SHA `fe33c3e6`）、`decision_logger.py`（`c8a52c8b`）＋ Stage 2-C 測試（21 項＋35 項 PASS，178/3 最終回歸） |
| Production 凍結（CODEGEN_PENDING、零執行路徑） | VERIFIED（NOT IMPLEMENTED 為凍結邊界，如實標註） | `react_executor.py`（`e50c3b66`）L126-127 凍結分支＋Integration D（零 .py 產出斷言）＋Run 3 真實觸發（termination=`codegen_pending`） |
| CODE_GENERATED | **PASS** | 21:54 run Stage 7：2 次 attempt 真實生成（`c688547e`／`ff44bdb5` 2 組獨特代碼，SHA 總表見安全評估報告 §3） |
| CODE_VALIDATED（AST 驗證） | **PASS** | Stage 8：2 次 attempt 皆 0 violation（import/statement 白名單通過） |
| **CODE_EXECUTED** | **NOT VERIFIED**（選項 0 正式維持） | Stage 9：seccomp guard fail-closed exit 77（147 指令 filter 安裝 EINVAL，根因未定位、依裁定不追）；userns 環境不可行（AppArmor `apparmor_restrict_unprivileged_userns=1`＋無容器運行時＋無 VM 軟體路徑） |
| **CODE_VERIFIED** | **NOT VERIFIED**（依 CODE_EXECUTED） | result_verifier.py 已實作、未執行（驗證器就緒 ≠ 驗證完成） |

**評估報告**：
- 安全架構評估（9 層架構、安全執行路徑評估、分層狀態、最小變更範圍）：`reports/assignment3_self_code_safety_assessment.md`（SHA `5b5a8c019bb42eaa`）。
- UserNS 環境可行性（唯讀）：`reports/assignment3_userns_environment_assessment.md`（SHA `962dc5d146c615e9`）——kernel 支援 userns 但 AppArmor 阻擋；**userns 與 seccomp filter EINVAL 是兩個獨立問題，不得視為同一根因**。

**正式決策（選項 0）**：CODE_EXECUTED/CODE_VERIFIED 維持 NOT VERIFIED 為目前正式狀態；不建立 VM、不遷移、不解除 AppArmor、不修改 Sandbox、不重跑 BPF 實驗、不新增 probe、不降低隔離。

## 2. Skills 6 分——證據映射

| 子項 | 證據 | 狀態 |
|---|---|---|
| 2 個 Skills 存在且用途說明 | `skills/image_quality_analysis/{SKILL.md(8ed50b48), scripts/quality_analysis.py(0ecd0403)}`、`skills/image_geometry_transform/{SKILL.md(7fa2f06d), scripts/geometry_transform.py(b536abb1)}`、`evidence/skill_registry_list.json`（`5d3369c8`） | VERIFIED |
| 開源 AI Agent 真實測試 | `evidence/p1b_agent_skill_test/`：summary.json（Qwen3.8-27B-UD-Q4_K_M 本地開源；6 真實呼叫/12,970 tokens/3 真實 skill 執行）＋test_A/B/E trace（`llm_is_real:true`）＋run_log.txt | VERIFIED |
| 真實/模擬分類誠實標示 | summary.json 明文：A/B/E＝REAL；C/D＝SIMULATED | VERIFIED |
| 測試用途說明 | README §4.4（P1-B 任務文本→skill 選取→執行）＋截圖 01/02 | VERIFIED |

## 3. Image tasks 4 分——證據映射

| 子項 | 證據 | 狀態 |
|---|---|---|
| 任務設計與輸入 | `workspace/input/*.jpg` 真實影像；截圖 03/06 | VERIFIED |
| Agent 驅動執行（非手動直調） | P1-B workdir `workspace/output/pytest/p1b_20261127_004010_d713/`（test_A quality 報告＋test_B rotate 輸出，真實 LLM 下指令產出）；截圖 01/02 | VERIFIED |
| 11 Functions 真實執行 | `evidence/function_execution_evidence.json`（8 vision）＋`stt_tts_evidence.json`（stt/tts/record）＋`run_evidence.log` | VERIFIED |
| Agent 使用處理結果 | test_A trace（報告數據→判定說明）＋截圖 03/04/05 | VERIFIED |

Skills＋Image 詳細矩陣與 28 檔 SHA 總表：`reports/assignment3_skills_image_presentation.md` §4、§6（SHA `40ae7542f8fc1e5a`）。

## 4. ReAct 5 分＋Decision evidence 5 分——證據映射

| 子項 | 證據 | 狀態 |
|---|---|---|
| 每輪 14 候選呈現 | `capability_matcher.py`＋Run 2（12 輪）/Run 3 decisions JSONL 每輪完整 14 行；截圖 07/08/10 | VERIFIED |
| LLM 決策＋逐字原文 | `decision_logger.py`（raw_llm_content）＋Run 1–3 `react_trace.jsonl`（逐字 prompt+回應，SHA 見 demo_report.md）；截圖 08 | VERIFIED |
| Validator 結果可追溯 | 四層驗證鏈＋**真實拒絕實錄**（Run 1/Run 3 call1 enum 違規→錯誤回灌重試） | VERIFIED |
| Executor 執行＋錯誤處理 | Run 2 真實 Skill 成功（exit 0/0.91s）＋harness_error 真實失敗處理（11 輪）；截圖 09 | VERIFIED |
| Observation→下一輪 | Run 2 真實自我修正（round1 錯誤→回灌→round2 參數修正成功）；截圖 09 | VERIFIED |
| 真實 LLM 多輪 ReAct | `workspace/output/react_demo/{run1_llm_invalid_exhausted_max_tokens_1024, run2_max_rounds_param_guessing, run3_moire_codegen_gate}`＋`demo_report.md`＋`run_log.txt`＋`decisions/` | VERIFIED |

決策證據逐輪表（Run 1–3 每輪 decision/validator/observation 鏈）：`reports/assignment3_react_decision_evidence.md`（SHA `f56a52771d9b893e`）。
註：T1–T4 **正式測試集**（`scripts/run_erixnet_agent.py`）NOT_EXECUTED（未批准）——Demo 已補齊展示層證據，正式集狀態如實保留。

## 5. 關鍵檔案 SHA-256 總表（前 8/16 碼，2026-11-27 唯讀驗證）

| 檔案 | SHA-256（前碼） |
|---|---|
| `README.md` | `1ae53f1220a2c44e` |
| `reports/assignment3_final_evidence_index.md` | （本檔；self-reference 排除，SHA 於交付紀錄） |
| `reports/assignment3_evidence_index.md`（歷史版，未修改） | `bc3506e5df01a7b2` |
| `reports/assignment3_react_decision_evidence.md` | `f56a52771d9b893e` |
| `reports/assignment3_skills_image_presentation.md` | `40ae7542f8fc1e5a` |
| `reports/assignment3_self_code_safety_assessment.md` | `5b5a8c019bb42eaa` |
| `reports/assignment3_userns_environment_assessment.md` | `962dc5d146c615e9` |
| `erixnet_a3/react/capability_matcher.py` | `fe33c3e6` |
| `erixnet_a3/react/decision_logger.py` | `c8a52c8b` |
| `erixnet_a3/react/react_executor.py` | `e50c3b66` |
| `erixnet_a3/react/react_agent.py` | `cfb0229d` |
| `erixnet_a3/agent_controller.py` | `59bcb68e` |
| `erixnet_a3/function_registry.py` | `e51a16b5` |
| `erixnet_a3/function_adapters.py` | `4c64d9ed` |
| `skills/…`（4 檔，見 §2） | `8ed50b48`/`0ecd0403`/`7fa2f06d`/`b536abb1` |
| 生成代碼（21:54 run，2 組獨特） | `c688547e`（attempt 2）／`ff44bdb5`（attempt 1） |

> 生成代碼 SHA 前 8 碼；完整 16 碼與 4 檔案對照見安全評估報告 §3 SHA 總表。

## 6. 截圖清單（`docs/assignment3/screenshots/`，11 張）

| # | 檔案 | 呈現內容 | 服務評分項 |
|---|---|---|---|
| 01 | `01_p1b_real_llm_decision_A.png` | P1-B Task A 真實 LLM 原始回傳＋6 斷言 PASS | Skills 6 |
| 02 | `02_p1b_real_llm_decision_B.png` | P1-B Task B 真實 LLM 決策 | Skills 6 |
| 03 | `03_skill1_quality_report.png` | 品質報告（lap=1.21 等） | Image 4 |
| 04 | `04_skill2_rotate_io.png` | rotate 輸入/輸出對照＋SHA | Image 4 |
| 05 | `05_skill2_five_ops.png` | 5 種幾何輸出 | Image 4 |
| 06 | `06_skill1_four_reports.png` | 4 份真實品質報告 | Image 4 |
| 07 | `07_14_candidates_matcher.png` | 14 候選 matching | ReAct/Decision |
| 08 | `08_react_runs_comparison.png` | Run 1–3 對照 | ReAct/Decision |
| 09 | `09_run2_self_correction.png` | Run 2 自我修正 | ReAct/Decision |
| 10 | `10_run3_codegen_pending.png` | Run 3 codegen_pending 觸發 | Self-Code |
| 11 | `11_phase_c_pipeline_state.png` | Phase C 管線狀態（忠實呈現停止點） | Self-Code |

## 7. 限制與誠實聲明

1. **Self-Code 執行層 NOT VERIFIED 為正式狀態（選項 0），不是遺漏也不是暫定**：147 指令 seccomp filter 在本 kernel（6.8.0-146-generic）安裝失敗（EINVAL）根因未定位；依使用者裁定不追根因、不重跑。本索引不宣稱執行成功。
2. **userns 與 seccomp EINVAL 為獨立問題**（kernel 層面已澄清）；不得宣稱「解決 userns 即解決 filter」。
3. P1-B 的 C/D 為模擬 LLM（scripted double）；Stage 2 的 106 項測試使用 scripted LLM（設計要求），Integration A–D 的 Function/Skill 為真實 subprocess 執行。
4. 3 個 skipped 測試＝本地 LLM 不可達之環境條件式跳過（最終回歸 178 passed / 3 skipped，2026-11-27 Stage 2-C 紀錄；本盤點未重跑）。
5. 生成代碼 2 組皆通過 AST 驗證但**從未成功執行**——「已生成＋已驗證（AST）」與「已執行」在本索引中恆分列。
6. 本索引建立過程**零執行、零修改**：僅 `sha256sum`/`ls`/`read` 級唯讀操作。

## 8. 停止聲明

最終證據索引完成；README 對應最小 diff 已另行提出、**未應用**（等待批准）。本階段未重跑任何實驗、未新增 probe、未修改 Production/Sandbox/policy/manifest/既有證據、未 commit/push（Git HEAD 維持 `bd55b34`，A3 全部 untracked）。
