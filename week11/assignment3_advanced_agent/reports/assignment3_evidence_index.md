# Assignment 3 — 評分證據索引與 Gap Analysis

> 建立：2026-11-27（Documentation & Evidence Packaging，唯讀盤點後撰寫）。
> **Final Submission 更新（2026-11-27 晚間）**：REACT Demo Run 1–3（真實 LLM）執行完成並歸檔；
> Experimental CodeGen Pipeline（獨立）建立，Stage 1–5 真實執行、Stage 6 security gate 停止（OS 層隔離不可用）；
> 截圖 01–11 完成。以下矩陣已同步更新。
> 狀態定義：**VERIFIED**＝有實際檔案/可驗證紀錄支持；**PARTIAL**＝部分證據；**MISSING**＝缺必要證據；**NOT_EXECUTED**＝尚未執行；**NOT_APPLICABLE**＝不適用。
> 原則：程式碼存在 ≠ 執行成功；測試通過 ≠ 真實 LLM 已執行。

## 一、評分證據矩陣（30 分）

| 評分項目 | 配分 | 對應程式碼 | 對應測試 | 執行證據 | 截圖 | 狀態 |
|---|---:|---|---|---|---|---|
| **A1-1** 兩個 Skills 存在且用途說明 | 2 | `skills/image_quality_analysis/{SKILL.md,scripts/quality_analysis.py}`（SHA `8ed50b48…`/`0ecd0403…`）；`skills/image_geometry_transform/{SKILL.md,scripts/geometry_transform.py}`（`7fa2f06d…`/`b536abb1…`）；`evidence/skill_registry_list.json` | `tests/test_skill_registry.py`（13） | 註冊清單 JSON＋兩 SKILL.md 全文 | [TODO] | VERIFIED |
| **A1-2** 開源 AI Agent 真實測試 | 2 | `erixnet_a3/agent_controller.py`（LocalLLMClient，SHA `59bcb68e…`）＋ A2 凍結 agent | P1-B driver（正式證據跑） | `evidence/p1b_agent_skill_test/`：summary（Qwen3.8-27B-UD-Q4_K_M，本地開源，6 真實呼叫/12,970 tokens/3 真實 skill 執行）＋test_A/B/E trace（`llm_is_real:true`）＋run_log.txt | [TODO] | VERIFIED |
| **A1-3** 真實/模擬分類誠實標示 | 1 | — | — | summary.json 明文：A/B/E＝REAL LLM+REAL skill；C/D＝SIMULATED（scripted double） | — | VERIFIED |
| **A1-4** 測試用途說明（README §4.4） | 1 | `README.md` §4 | — | P1-B 任務文本（自然語言→skill 選取→執行） | [TODO] | VERIFIED |
| **A2-1** 影像處理任務設計與輸入 | 1 | Skills scripts；`workspace/input/*.jpg`（真實影像） | `tests/test_skill1_quality.py`（12）、`test_skill2_geometry.py`（19） | `evidence/skill1_outputs/`（4 真實報告：blur/lowlight/noisy/real_left）、`evidence/skill2_outputs/`（5 真實輸出） | [TODO] | VERIFIED |
| **A2-2** Agent 驅動執行（非手動直調） | 1 | `agent_controller.py`＋P1-B driver | — | `workspace/output/pytest/p1b_20261127_004010_d713/{test_A_quality_report.json, test_B_rot90.jpg}`（真實 LLM 下指令產出） | [TODO] | VERIFIED |
| **A2-3** 11 Functions 真實執行 | 1 | `erixnet_a3/function_registry.py`＋A2 `src/tools/`（唯讀）＋`function_adapters.py` | `tests/test_function_registry.py`（15） | `evidence/function_execution_evidence.json`（8 vision 指標）＋`evidence/stt_tts_evidence.json`（stt/tts/record ok）＋`run_evidence.log` | — | VERIFIED |
| **A2-4** Agent 使用處理結果 | 1 | P1-B agent 流程；ReAct `_update_state` | `TestS2CIntegration` A/B（observation token round-trip 斷言） | test_A trace（報告數據→判定說明）＋2-C 報告 §4 | [TODO] | VERIFIED |
| **A3-1** 能力判斷（S0/S2/S3 客觀） | 2 | `capability_matcher.py`（SHA `fe33c3e6…`） | `test_s0_no_domain`、`test_s2_coverable`、`test_s3_gap`、`test_s3_not_upgradable_when_gap_empty`（21 項 Step 2） | 測試 PASS 紀錄（2-C 報告 §3 U25–U28） | — | VERIFIED |
| **A3-2** Self-Code 選擇＋Validator 門禁（R2 a/b/c） | 3 | `decision_logger.py`（SHA `c8a52c8b…`）R2 節 | Step 3 35 項（`test_r2a/b/c_*`、`test_r2_all_pass_s3`）＋CE#5（`test_ce5_persistent_codegen_claim_exhausts_invalid_rounds`） | 測試 PASS 紀錄（2-C 報告 §3 U21/U25–U29） | — | VERIFIED |
| **A3-3** CODEGEN_PENDING 凍結＋零執行 | 3 | `react_executor.py`（SHA `e50c3b66…`）L126-127 凍結分支；design §6.2 | `test_codegen_returns_frozen_pending_only`、`test_no_generated_code_execution_path`、`test_codegen_round_pending_termination`、Integration D（零 .py 斷言） | 測試 PASS 紀錄＋Integration D（2-C 報告 §4） | [TODO] | VERIFIED |
| **A3-4** 真實 LLM 觸發 codegen（T4） | 1 | `scripts/run_erixnet_agent.py`（已備妥）＋`docs/assignment3/demo/run_react_demo.py` | — | **受控 Demo Run 3**（真實 LLM）：`workspace/output/react_demo/run3_moire_codegen_gate/`——13 候選 final=0、LLM 選 self_code_generation（justification/gap 齊全）、termination=**codegen_pending**（逐字 outcome 在案）；T1–T4 **正式測試集**仍未執行（未批准） | 截圖 10 | PARTIAL（Demo 觸發 VERIFIED；正式集 NOT_EXECUTED） |
| **A3-5** 程式碼生成＋Sandbox 執行＋結果驗證 | 1 | `codegen_pipeline/`（獨立 Experimental Pipeline，零生產碼修改：generator/validator/sandbox_executor/result_verifier/orchestrator） | — | **Stage 1–5 已真實執行**（task／Skills 讀取 SHA／11 Functions／14 候選 Matching／gap=True；`workspace/output/codegen_demo/stages/`）；**Stage 6 security gate 停止**（本環境 OS 層隔離不可用：userns EPERM live probe 在案）；Stage 7–10（LLM CodeGen→AST→Sandbox→驗證）**NOT_EXECUTED**（待人工批准降級模式或具隔離環境） | 截圖 11（忠實呈現停止點） | **PARTIAL（已實作、部分執行；不宣稱完整 Sandbox 安全性）** |
| **B-1** 每輪 14 候選（2S+11F+codegen）呈現 | 2 | `capability_matcher.py`＋`PromptAssembler` | `test_14_candidate_ids_complete`、`test_candidate_id_enum_alignment`、`test_all_rows_schema_shape` | 測試 PASS＋**持久化真實 Demo**：Run 2（12 輪）與 Run 3 decisions JSONL 每輪含完整 14 行候選表（final 分數） | 截圖 07/08/10 | VERIFIED（測試級＋真實持久化） |
| **B-2** LLM 決策＋逐字原文 | 2 | `decision_logger.py`（record `decision`＋`raw_llm_content`） | `test_raw_llm_content_preserved_verbatim`、`test_parse_*`（6） | 測試 PASS＋**Run 1–3 真實 LLM**：`raw_llm_content` 逐字在 decisions JSONL；24+3+2 次呼叫逐字 prompt+回應存於各 run `react_trace.jsonl`（SHA 見 demo_report.md） | 截圖 08 | VERIFIED（真實級） |
| **B-3** Validator 結果每輪可追溯 | 2 | 四層驗證鏈＋Trust Boundary（record 僅通過後綁定） | Step 3/5 共 50 項（含 `test_jsonl_lines_pass_frozen_jsonschema`、零派送系列） | 測試 PASS＋**真實驗證鏈拒絕實錄**：Run 1 call1 enum 違規（`image_analysis`∉15）、Run 3 call1 enum 違規（`image_restoration`∉15）→ 錯誤回灌重試（對照 frozen schema 逐字驗證） | — | VERIFIED（真實級） |
| **B-4** Executor 執行＋錯誤處理 | 2 | `react_executor.py` | Step 4 19 項＋Step 5 觀察系列（4） | 測試 PASS＋**真實 subprocess** Integration A–C（2-C 報告 §4）＋**Run 2 真實 Skill 成功**（quality：argv/exit 0/0.91s/報告 JSON 逐字）＋harness_error 真實失敗處理（11 輪） | 截圖 09 | VERIFIED（真實級） |
| **B-5** Observation→下一輪決策 | 1 | `_update_state`（雙視圖 state） | `test_tool_success_observation_in_next_round_prompt`＋Integration A/B token round-trip | 測試 PASS＋**Run 2 真實自我修正**：round1 錯誤 → last_observation 回灌 → round2 參數修正成功（逐輪 record 可追溯） | 截圖 09 | VERIFIED（真實級） |
| **B-6** 真實 LLM 多輪 ReAct（T1–T4 正式執行） | 1 | `scripts/run_erixnet_agent.py`＋`run_react_task` facade（`cfb0229d…`） | Stage 2-B 3 項（CLI/facade offline） | **受控 Demo Run 1–3 已執行**（真實 LLM＋全生產組件；`workspace/output/react_demo/`）；T1–T4 **正式測試集** NOT_EXECUTED（未批准） | 截圖 08 | PARTIAL（Demo VERIFIED；正式集 NOT_EXECUTED） |

**計分證據總覽（Final Submission 更新）**：A1 6/6 VERIFIED｜A2 4/4 VERIFIED｜A3 決策/門禁/凍結 8 分 VERIFIED＋真實觸發 Demo（A3-4 PARTIAL）＋Experimental Pipeline 已實作部分執行（A3-5 PARTIAL，security gate 停止待批）｜B 測試級 9 分 VERIFIED＋**真實 LLM 持久化 Demo（Run 1–3）已補齊展示層證據**（T1–T4 正式集 NOT_EXECUTED 如實保留）。

## 二、Evidence Gap Analysis（缺漏清單）

| # | 缺漏 | 影響評分 | 補證據方案（需批准後執行） |
|---|---|---|---|
| 1 | Skills 展示截圖（SKILL.md、P1-B 選取 trace） | A1（展示加分） | 截取 P1-B trace JSON 重點段＋SKILL.md 頁面 |
| 2 | 影像處理操作流程截圖（輸入→skill→輸出） | A2（展示加分） | 以 `evidence/skill2_outputs/` 既有檔案做輸入/輸出對照（無需重跑） |
| 3 | Self-Code CODEGEN_PENDING 展示截圖 | A3（展示加分） | 重跑 `pytest -k "test_integration_d"` 並保留 tmp_path 產物（或一次受控 demo）後截圖 |
| 4 | REACT 多輪執行展示紀錄（持久化） | B（展示加分） | 一次受控 demo 跑（真實組件＋scripted/prompt-driven LLM）寫入 `workspace/output/react_demo/`，保留 JSONL＋summary＋prompt 存檔 |
| 5 | JSONL 持久化紀錄 | B（展示加分） | 同 #4（同一 demo 產出） |
| 6 | README 操作流程展示圖片 | 整體 | 完成 #1–#4 後補入 README `[TODO 截圖]` 預留位 |
| 7 | 真實 LLM T1–T4 執行 | A3-4/B-6（各 1 分層級） | 待本地 LLM（33549）恢復＋正式批准；`scripts/run_erixnet_agent.py` 已備妥 |
| 8 | Self-Code 生成＋Sandbox 執行閉環 | A3-5（1 分層級） | 屬後續 CodeGen 階段（B3 安全要求）；需獨立設計審批，非本 README 任務可補 |

> 註：#1–#6 為**展示層**缺漏（不影響「機制已驗證」的判定）；#7–#8 為**功能層**缺漏（README 已如實標註 NOT_EXECUTED/NOT IMPLEMENTED）。

## 三、證據可信度限制（逐項如實）

1. P1-B C/D 兩項為**模擬 LLM**（scripted double），僅證明 registry/驗證路徑，不證明真實 LLM 行為。
2. Stage 2 全部 106 測試使用 **scripted LLM**（設計要求，純邏輯驗證）；其中 Integration A–D 的 **Function/Skill 為真實執行**（subprocess），但 LLM 非真實模型。
3. 3 個跳過測試（`test_agent_llm_integration.py`）＝本地 LLM 不可達之環境條件式跳過；LLM 恢復後應回 PASSED。
4. Integration/單元產出在 `tmp_path`（transient）——**目前無持久化 ReAct 演示檔案**；B 項展示力以測試斷言＋2-C 報告為限。
5. `function_execution_evidence.json` 為 8 vision Functions 之執行指標；3 audio 另見 `stt_tts_evidence.json`。
6. 本盤點未重新執行任何測試（遵本次任務限制）；測試數字引用 2026-11-27 Stage 2-C 最終回歸紀錄（178 passed / 3 skipped）。
