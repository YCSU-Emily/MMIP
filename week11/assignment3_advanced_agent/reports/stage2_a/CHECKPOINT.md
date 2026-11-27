# CHECKPOINT — Stage 2 Implementation（2-A / 2-B / 2-C）

> 若中斷：先讀本檔，從「下一步」欄繼續；已完成階段不重做（Part F）。
> 批准：Q-C1.1–Q-C1.6 + Stage 2 分階段（2026-11-27 使用者正式批准）。

## 進度

| 階段 | 狀態 | 報告 |
|---|---|---|
| Stage 2-A Step 1：骨架 + 介面 | ✅ 完成（81 passed / 3 skipped-環境） | `reports/stage2_a/s2a_step1_react_skeleton_report.md` |
| Stage 2-A Step 2：CapabilityMatcher + matcher 測試 | ✅ 完成並驗收 PASS（102 passed / 3 skipped-環境） | `reports/stage2_a/s2a_step2_capability_matcher_report.md` |
| Stage 2-A Step 2 最終唯讀驗收稽核 | ✅ 完成（26/26 PASS；1 項已記錄近似；建議接受） | `reports/stage2_a/s2a_step2_final_acceptance_audit.md`（`fc3f61c9…`） |
| Stage 2-A Step 3：decision_logger（Parser：parse/Record/Validator/Prompt/Logger） | ✅ 完成並驗收 PASS（137 passed / 3 skipped-環境） | `reports/stage2_a/s2a_step3_llm_decision_parser_report.md` |
| Stage 2-A Step 4：react_executor（派送 + 安全失敗 + CODEGEN_PENDING 凍結分支） | ✅ 完成並驗收 PASS（156 passed / 3 skipped-環境；Trust Boundary 驗證已交付） | `reports/stage2_a/s2a_step4_react_executor_report.md` |
| Stage 2-A Step 5：react_agent 主迴圈 + engine 測試 | ✅ 完成並驗收 PASS（98 passed；全量 170 passed / 3 skipped-環境） | `reports/stage2_a/s2a_step5_advanced_agent_report.md` |
| Stage 2-B：CLI `run_erixnet_agent.py` + facade 整合 | ✅ 完成並驗收 PASS（173 passed / 3 skipped-環境；使用者 continue 驗收） | `reports/stage2_a/s2a_step2b_cli_facade_report.md` |
| Stage 2-C：29 unit + 4 integration 完成驗收 | ✅ 完成（178 passed / 3 skipped-環境；**待使用者驗收**） | `reports/stage2_a/stage2c_integration_report.md`（`fbb36e62f481cc1c`） |
| T1–T4 真實 LLM 正式證據 | ⏸ **另需正式批准**（Part B）＋ LLM 33549 目前不可達 | — |

## 下一步

**等待使用者驗收 Stage 2-C**（驗收前不動作；不開始 Stage 3 / T1–T4）。驗收後：T1–T4 真實 LLM 正式證據（另需正式批准 + LLM 33549 恢復）。

## 關鍵不變量（每步執行前後核對）

- 保護 SHA：設計 `401a44c7…`、Schema `ff0dc73e…`、正式 evidence `11364fa4…`、Manifest `6210a11c…`、conftest `93274b41…`、Guard `c7c97ac8…`、Controller `59bcb68e…`。
- 開工前快照：`evidence/phase1_react_engine/sha_snapshot_pre_stage2.txt`（`c8e7efb5…`）。
- 既有 75 測試零刪除/零降斷言；Evidence Guard 恆生效。
- CodeGen 邊界：`CODEGEN_PENDING_RESULT` 逐字（§6.2）；無 sandbox/無生成碼執行路徑（smoke #9 靜態斷言）。

## 環境備註

- pytest venv（scratch，重建）：`/home/emily/.hermes/cache/scratch/erixnet_pytest_venv`（mmipQuiz `--system-site-packages` + pytest 9.2.0）。
- **LLM 33549 目前 UNREACHABLE**（2026-11-27 Step 1 時點）→ 3 個真實 LLM 測試條件式 skip（非回歸）；T1–T4 前須恢復服務。

## 已建立/修改檔案（SHA 前 16）

**Step 1**：`erixnet_a3/react/__init__.py` `87000b7668b1f5a6`｜`capability_matcher.py`（介面版）`487830e802478c57`｜`decision_logger.py` `2117b213916e2beb`｜`react_executor.py` `cca53ce6e1606635`｜`react_agent.py` `ad405b3d07fb95ad`｜`tests/test_react_engine.py`（Step 1 版）`35b9e1fc96e2684c`

**Step 2**（2026-11-27）：`erixnet_a3/react/capability_matcher.py`（實作）`fe33c3e6253da958`｜`tests/test_react_engine.py`（+21 matcher 測試，移除 1 過渡斷言）`2bcc0e676a69483a`｜備份 `reports/stage2_a/backups/*.pre-step2`｜報告 `s2a_step2_capability_matcher_report.md`

**Step 3**（2026-11-27）：`erixnet_a3/react/decision_logger.py`（Parser 實作：parse_llm_content / RecordBuilder / DecisionValidator（jsonschema→R1→R2→R3→R4）/ PromptAssembler（C1）/ DecisionLogger（T-B2））`c8a52c8bbd522a75`｜`tests/test_react_engine.py`（+35 parser 測試，移除 1 過渡斷言；140 collected）`c6e246337b2c1a28`｜備份 `reports/stage2_a/backups/*.pre-step3`｜報告 `s2a_step3_llm_decision_parser_report.md`

**Step 4**（2026-11-27）：`erixnet_a3/react/react_executor.py`（實作：function/skill 單一派送 + 安全失敗 aborted 不變量 + CODEGEN_PENDING 凍結分支 + outcome 真實錯誤原文）`e50c3b66d04e43a8`｜`tests/test_react_engine.py`（+19 executor 測試，移除 1 過渡斷言；159 collected）`73cdb372f0d90928`｜備份 `reports/stage2_a/backups/*.pre-step4`｜報告 `s2a_step4_react_executor_report.md`

**Step 5**（2026-11-27）：`erixnet_a3/react/react_agent.py`（主迴圈 392L：Matcher→Prompt→LLM≤3→Builder→Validator→（通過後）Executor→Observation→_update_state→Logger；state 雙視圖；§8 五停止條件；record 僅驗證通過後綁定）`b2b97e6296addf4b`｜`tests/test_react_engine.py`（+15 engine 測試，移除 1 Step 1 過渡測試 `test_interfaces_raise_not_implemented`（斷言 AdvancedAgent 仍為 NotImplementedError，新實作使其確實失效；授權條款允許）；98 collected 於本檔）`291a6b6c4643ab75`｜備份 `reports/stage2_a/backups/*.pre-step5`｜報告 `s2a_step5_advanced_agent_report.md`

**Stage 2-B**（2026-11-27）：`erixnet_a3/react/react_agent.py`（+facade `run_react_task(task, assets, llm_cfg)`：llm_cfg→LocalLLMClient 注入 + out_dir；T-E1 維持）`cfb0229dd86b0755`｜`scripts/run_erixnet_agent.py`（新增 CLI，Q10；參數面 = 設計 §1：--task/--input/--out-dir；LLM 端點 env 覆蓋 ERIXNET_LLM_*；exit 0=finished/1=其他/2=usage）`896cfc0fcff0206b`｜`tests/test_react_engine.py`（+3 CLI/facade 測試；101 collected 於本檔）`46839fa35fa71f1e`｜備份 `reports/stage2_a/backups/*.pre-step2b`｜報告 `s2a_step2b_cli_facade_report.md`

**Stage 2-C**（2026-11-27）：`tests/test_react_engine.py`（+5 測試 = 1 counterexample #5 loop 級 + 4 Integration A–D 真實組件/prompt-driven fake LLM；1723L、106 collected 於本檔；**生產碼零修改**）`4c09129ffe85fc71`｜備份 `reports/stage2_a/backups/test_react_engine.py.pre-step2c`（`46839fa35fa71f1e` = 修改前）｜報告 `stage2c_integration_report.md`（`fbb36e62f481cc1c`）｜全量 178 passed / 3 skipped-環境；Protected SHA 11/11 未變；manifest 115 = 113 OK + 2 已知 BAD
