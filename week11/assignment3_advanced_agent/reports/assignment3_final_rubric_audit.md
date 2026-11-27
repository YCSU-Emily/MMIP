# Assignment 3 — 最終評分盤點（Final Rubric Audit）

- 日期：2026-11-27
- 方法：**唯讀盤點**，只依據真實程式碼、原始 log、測試結果判斷（`read`/`ls`/`sha256sum`/JSON 解析；未重跑任何實驗或測試）。
- 前置保護已完成：Git status（HEAD `bd55b34`，A3 全 untracked、無已追蹤變更）、關鍵檔案 SHA-256 實測、既有報告與 evidence 盤點（本檔＋最終證據索引 `assignment3_final_evidence_index.md`）。
- 原則：已完成不重做；能用證據解決不改程式碼；Self-Code 未執行部分如實標註。

## 1. 十項必要檢查（老師評分標準逐項）

| # | 檢查項目 | 結果 | 真實證據（SHA 前 8/16） |
|---|---|---|---|
| 1 | 兩個 Skills 是否實際存在 | ✅ | `skills/image_quality_analysis/{SKILL.md,scripts/quality_analysis.py}`（`8ed50b48`/`0ecd0403`）；`skills/image_geometry_transform/{SKILL.md,scripts/geometry_transform.py}`（`7fa2f06d`/`b536abb1`）；`evidence/skill_registry_list.json`（`5d3369c8`） |
| 2 | 商用或開源 AI Agent 測試紀錄 | ✅ | **開源**本地 LLM `Qwen3.8-27B-UD-Q4_K_M`；P1-B：6 真實呼叫/12,970 tokens/3 真實 skill 執行，`llm_is_real:true`（`evidence/p1b_agent_skill_test/summary.json`）；C/D 為模擬且**明示** |
| 3 | Skills 用途說明 | ✅ | 兩份 SKILL.md 全文（用途/輸入/輸出/命令）＋ README §4.1 ＋ `reports/assignment3_skills_image_presentation.md` §1 |
| 4 | 影像處理任務是否實際使用 Skill | ✅ | P1-B agent 驅動：`workspace/output/pytest/p1b_20261127_004010_d713/{test_A_quality_report.json, test_B_rot90.jpg}`；`evidence/skill1_outputs/`（4 真實報告）、`evidence/skill2_outputs/`（5 真實輸出）；截圖 03–06 |
| 5 | Self-Code 能力不足判斷 | ✅ | `run_20261127_215446/stages/stage_05_capability_gap.json`（`22c1ff5b`）：`gap_determined:true`、14 候選 `top_non_codegen_final:0` vs `codegen_final:3`、reason 逐字；production 路徑 Run 3（LLM 自主選 `self_code_generation`） |
| 6 | 是否有兩次生成碼 | ✅ | `codegen_attempt_1/generated_code.py`（117L，`ff44bdb5c9a8ba0c`）；`codegen_attempt_2/generated_code.py`（69L，`c688547e84bcdd4a`）；各附 prompt/raw/reasoning/attempt_record（tokens、時長、64 位 SHA 鏈） |
| 7 | 是否有 AST PASS | ✅ | `stages/stage_08_code_validation.json`（`43908940`）：2×`passed:true, violations:[]`（78/44 statements，imports/calls 全列舉） |
| 8 | Sandbox 執行成功紀錄 | ❌ **如實：無** | `stages/stage_09_sandbox_execution.json`（`f0138298`）：2×`exit_code:77`、`seccomp_installed:false`、`output_exists:false`；stderr 逐字：`prctl(PR_SET_SECCOMP, NEW_LISTENER) failed: errno=22` → **CODE_EXECUTED = NOT VERIFIED（選項 0 正式狀態，非宣稱成功）** |
| 9 | 獨立驗證結果 | ❌ **如實：無** | `stages/stage_10_result_verification.json`（`3ee20c16`）：`skipped_codegen_failed`／`no generated code to verify` → **CODE_VERIFIED = NOT VERIFIED**（result_verifier 已實作未執行） |
| 10 | REACT 是否涵蓋 2 Skills、11 Functions、Self-Code | ✅ | `matcher_rows.json`（`c46aa161`）：14 行＝11 function＋2 skill＋1 codegen；**真實 LLM** Run 2（12 輪）/Run 3（1 輪）`react_*.jsonl` 每輪 `candidates: list[14]`＋`decision`＋`outcome`＋`candidate_considerations(14)`＋`raw_llm_content` 逐字；Run 3 實際選中 self_code_generation（門禁觸發、零執行） |

## 2. 評分矩陣（五項）

| 評分項目 | 滿分 | 已完成證據 | 缺少證據 | 是否需要修改 |
|---|---:|---|---|---|
| 1. Skills（6 分） | 6 | 兩 Skills 存在＋用途＋開源 Agent 真實測試（P1-B）＋截圖 01/02（已驗收：`assignment3_skills_image_presentation.md` SHA `40ae7542`） | 無 | **否**（已驗收，不重做） |
| 2. 影像處理任務（4 分） | 4 | 任務實際使用 Skill（P1-B agent 驅動）＋4 品質報告＋5 幾何輸出＋截圖 03–06（已驗收，同上檔 §2） | 無 | **否**（已驗收，不重做） |
| 3. Self-Code（10 分） | 10 | ①讀 Skills（stage_02，SHA 在案）②能力不足判斷（stage_05）③自行決定寫碼（gap→codegen 路徑）④LLM 生成（2 次，PASS）⑤AST PASS（2 次）。決策/門禁/凍結層＋Run 3 真實觸發（VERIFIED） | ⑥**Sandbox 實際執行**（errno=22 fail-closed，NOT VERIFIED）⑦**獨立輸出驗證**（SKIPPED，NOT VERIFIED）。根因：147 指令 seccomp filter 安裝失敗（已確認編碼根因類別已修正；修正後真實程序未測試；本環境無替代隔離環境——UserNS 評估在案） | **否（程式碼零修改）**——依選項 0 維持 NOT VERIFIED；環境需求已整理（`reports/self_code_remediation_plan.md` §5）。若取得合格隔離環境＋批准，才執行 Stage 9/10 |
| 4. REACT 展開（5 分） | 5 | 真實 LLM Run 1–3：每輪 14 候選（2S+11F+codegen）呈現、LLM 選擇＋原因（justification）、Action（真實 subprocess 成功 1 次）、Observation（真實結果）、下一輪決策（Run 2 自我修正實錄）；Run 1 validator 拒絕實錄（已驗收：`assignment3_react_decision_evidence.md` SHA `f56a5277`） | 無（T1–T4 **正式測試集** NOT_EXECUTED（未批准）——Demo 已補展示層證據，如實保留） | **否**（沿用現有 REACT 實作，不重寫架構；僅 README 導向） |
| 5. Decision evidence（5 分） | 5 | 每輪決策紀錄（decisions JSONL 14 候選表）＋`raw_llm_content` 逐字原文＋四層驗證鏈＋真實拒絕/重試實錄＋SHA 可複核（同上檔＋`demo_report.md`） | 無 | **否**（已驗收，不重做） |

## 3. 盤點結論

1. **10 項檢查：8 項 ✅、2 項 ❌（#8/#9）——2 項 ❌ 為如實狀態**（Sandbox 執行與獨立驗證未完成；選項 0 正式維持 NOT VERIFIED；不宣稱成功、不偽造、不把 exit 77 標 PASS）。
2. **五項評分中四项（Skills 6、Image 4、REACT 5、Decision 5）證據已完整且已驗收**；Self-Code 10 分的決策/生成/驗證（AST）層證據完整，執行層為環境阻斷（已充分診斷與文件化）。
3. **不需要新增任何證據、不需要修改任何程式碼**（Skills/影像/REACT 均已驗收；Self-Code 依裁定維持現狀）。
4. **唯一需要的文件工作＝README 更新**（第三階段）：使 README 能直接導向五項證據、如實呈現 Self-Code 四層狀態（LLM 生成 PASS／AST PASS／Sandbox 執行 FAIL errno=22／Stage 10 SKIPPED）。修改前已備份。

## 4. 修改清單（本計畫範圍）

| 檔案 | 動作 | 備份 |
|---|---|---|
| `README.md` | 更新（狀態同步＋證據導向＋如實 Self-Code 呈現） | `reports/backups/README.md.pre-final_rubric_audit_20261127` |
| `reports/assignment3_final_rubric_audit.md` | 新增（本檔） | —（新檔） |
| 其他 | **零修改**（evidence/Production/Sandbox/policy/manifest/既有報告全未動） | — |
