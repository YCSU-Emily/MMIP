# Stage 2-A Step 5 — AdvancedAgent 主迴圈整合（實作報告）

日期：2026-11-27｜狀態：**完成，待使用者驗收**

## 一、範圍

僅實作 Step 5：`erixnet_a3/react/react_agent.py`（AdvancedAgent 主迴圈）＋ `tests/test_react_engine.py` 新增 `TestS2AStep5AdvancedAgent`（15 測試）。
Step 1–4 模組（matcher/parser/executor）、Schema、conftest、evidence、manifest 一律未動。

## 二、備份與 SHA

| 檔案 | 開工前備份（SHA 前 16） | 完成後（SHA 前 16） |
|---|---|---|
| `erixnet_a3/react/react_agent.py`（392L） | `ad405b3d07fb95ad`（`backups/react_agent.py.pre-step5`） | `b2b97e6296addf4b` |
| `tests/test_react_engine.py`（1400L，98 tests） | `73cdb372f0d90928`（`backups/test_react_engine.py.pre-step5`） | `291a6b6c4643ab75` |

全量 SHA-256 於本報告第七節驗證序列中核對。

## 三、實作（`react_agent.py`，392L）

**每輪管線**（§1，嚴格順序，單一派送點）：
`CapabilityMatcher.match(task, state)` → `PromptAssembler.assemble`（14 候選 + 門 + 狀態 + 上輪 Observation 原文）→ LLM `chat`（≤3 次/輪：1 初試 + ≤2 修復，修復提示附**逐字**驗證錯誤原文）→ `parse_llm_content` → `RecordBuilder.build`（候選來源僅為 matcher rows；$ref 由引擎解析）→ `DecisionValidator.validate`（jsonschema→R1→R2→R3→R4）→ **通過後**才 `ReactExecutor.execute` → Observation → `_update_state` → `DecisionLogger`（decisions JSONL + summary）。

**State 雙視圖**：`state = {**assets, "known": dict(assets), "last_observation": None, "last_error": None}`——頂層鍵供 matcher G2/G4/G5 讀取；`known` 子字典供 schema/$ref。`_update_state` 每輪同步 `last_observation`（outcome.summary 原文）、`last_error`、`known.last_result`、`known.artifacts`（累積）。

**停止條件**（§8）：`finished`（chosen=null，不呼叫 Executor）／`max_rounds=12`／`llm_invalid_exhausted`（單輪 3 次全失敗，立即中止任務）／`budget_exhausted`（40 次 LLM/任務；driver 健康檢查不計入，audit 04 T-D1）／`codegen_pending`。

## 四、Trust Boundary（§三 十條）的結構性落實

1. LLM raw 只進 Parser（`parse_llm_content`）——raw 不進入任何其他元件。
2. Parser 通過後才進 `RecordBuilder` → `DecisionValidator`。
3. 僅驗證通過的 record 才到 Executor：**`record` 變數只在 `validate()` 回傳 True 後才綁定**（builder 產出先存局部 `candidate_record`）。
4/5/6. 驗證失敗 → 零派送：無 `record` 即無 `execute` 呼叫；raw 與未驗證 candidate 在管線上無任何路徑到 Executor。
7. 偽造 score 無效：R1–R4 完全不讀 LLM 自帶分數（Step 3 已凍結，本步未動）。
8. Validator 失敗原文（逐字）進入 repair 提示與 error_log。
9. `chosen=null` → Finish，Executor 零呼叫。
10. 無假成功：Executor 安全失敗不變量（Step 4 凍結）原樣透傳（aborted/error/environment_limited + 原文 reason）。

另：`matcher` 若回傳 13 行（非 14）→ **fail-closed**，LLM 零呼叫。

**本步發現並修復的兩個實作缺陷**（均在 Step 5 範圍內，由新測試捕獲）：
- (a) State 初版僅有 `known` 視圖 → matcher G2/G4/G5（讀頂層鍵）誤阻 → 改雙視圖。
- (b) **Trust Boundary 結構缺陷**：初版 `record = builder.build(...)` 在 validate 前綁定；驗證失敗時 `record` 非 None，被拒絕的 record 仍會派送。修復：綁定移至驗證通過之後（§四.3）。`test_r1/r2/r4_*_zero_dispatch` 三測直接鎖定此性質（Executor  spy 呼叫次數 = 0）。

## 五、測試（15 新增；spy/mock，無危險操作）

`TestS2AStep5AdvancedAgent`（`_S5Agent` 注入 fake FunctionRegistry/SkillExecutor + `ScriptedLLMClient` + **真實** `CapabilityMatcher` + 真實 Validator/Builder/Logger）：

| # | 測試 | 對應 §六 |
|---|---|---|
| 1 | `test_valid_decision_dispatched_exactly_once_then_finish` | Validator 通過 → 恰好 1 次派送 |
| 2 | `test_parser_failure_zero_dispatch_error_logged` | Parser 失敗 → 0 派送，錯誤入 log |
| 3 | `test_r1_unknown_chosen_zero_dispatch` | R1 失敗 → 0 派送 |
| 4 | `test_r4_g4_hard_block_zero_dispatch` | R4（G4 hard block）→ 0 派送 |
| 5 | `test_r2_forged_score_cannot_bypass_validator` | 偽造 score 不能繞過 R1–R4 |
| 6 | `test_finish_null_no_executor_call` | chosen=null → Finish，Executor 0 次 |
| 7 | `test_codegen_round_pending_termination` | SELF_WRITE_CODE → `codegen_pending`，無沙箱執行 |
| 8 | `test_tool_success_observation_in_next_round_prompt` | 成功 → Observation 進下一輪 Prompt |
| 9 | `test_tool_error_verbatim_preserved` | 工具錯誤 → 原文保留 |
| 10 | `test_environment_limited_preserved` | environment_limited → 原文保留 |
| 11 | `test_aborted_refusal_reason_preserved` | aborted → 拒絕原因保留 |
| 12 | `test_max_rounds_hard_stop` | 12 輪硬停（每輪恰 1 派送，不多不少） |
| 13 | `test_budget_exhausted_with_custom_config` | 預算耗盡（自訂 4/任務） |
| 14 | `test_jsonl_lines_pass_frozen_jsonschema` | JSONL 每行過凍結 Schema |
| 15 | `test_prompt_assembly_fail_closed_no_llm_call` | 13 行 matcher → fail-closed，LLM 0 呼叫 |

既有測試零刪除、零降斷言。唯一移除：Step 1 過渡測試 `test_interfaces_raise_not_implemented`（斷言 `AdvancedAgent` 仍為 NotImplementedError 骨架——新實作使其確實失效，授權條款允許；該測試為 Step 1 九測試中唯一與骨架斷言綁定者，已備份於 `backups/test_react_engine.py.pre-step5`）。

## 六、已知限制（記錄，不修——超出本步範圍）

- G5 的產物鍵（如 `state["inspection"]`）只由初始 assets/頂層 state 餵入；主迴圈將結果併入 `known.last_result`，未自動回寫 G5 頂層鍵。跨輪 G5 等價判定目前依賴初始 state。
- 直接呼叫 `ReactExecutor.execute()` 仍無运行时屏障（Step 4 已定論：trusted-engine 模式，系統級強制即本步單一派送點 + 管線順序 + 本節 spy 測試）。

## 七、驗證（一次完整回歸 + 一次 SHA 核對）

1. `tests/test_react_engine.py`：**98/98 passed**（8+21+35+19+15）。
2. 完整 `tests/` 回歸（本次唯一一次全量）：**173 collected = 170 passed + 3 skipped**（3 skip 為既有 LLM-33549 條件式 skip，非回歸）。
3. 保護檔案 SHA（前 16，全部未變）：設計 `401a44c7…`、Schema `ff0dc73e…`、架構 `2efa39fa…`、evidence `11364fa4…`、Manifest `6210a11c…`、conftest `93274b41…`、Guard `c7c97ac8…`、Controller `59bcb68e…`、Matcher `fe33c3e6…`、Parser `c8a52c8b…`、Executor `e50c3b66…`。
4. Manifest gate：115 = 113 OK + 2 FAILED（`tests/conftest.py`、`tests/test_function_registry.py`）——與 Step 1–4 期間已記錄的已知批准差異一致，本步無新增。
5. Git：無 add/commit/push；`week11/` 維持既有 untracked 狀態；repo 內 week4/week10 的 `M` 行為先前階段已記錄的既有修改，與本作業無關。
6. `evidence/`：41 檔未動。

## 八、交付清單

- `erixnet_a3/react/react_agent.py`（392L，`b2b97e62…`）
- `tests/test_react_engine.py`（1400L，`291a6b6c…`，98 tests）
- 備份 ×2（`reports/stage2_a/backups/*.pre-step5`）
- 本報告

**下一步（未執行）**：等待 Step 5 驗收結果。未開始 Step 6 / Stage 2-B / T1–T4。
