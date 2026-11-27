# Stage 2-B — 正式 CLI 入口 + run_react_task Facade 整合（實作報告）

日期：2026-11-27｜狀態：**完成，待使用者驗收**

## 一、範圍（依 audit 06 步驟⑥ / 設計 §1 Q10）

本次只完成兩件事，不重做、不擴大：
1. `erixnet_a3/react/react_agent.py` — 實作 `run_react_task(task, assets, llm_cfg)` facade（原為 `NotImplementedError` stub）。
2. 新增 `scripts/run_erixnet_agent.py` — 正式 CLI 入口（Q10 批准路徑）。

Step 1–5 的 Matcher / Parser / Executor / Logger / 主迴圈 **零修改邏輯**（僅 `react_agent.py` 內新增 facade 與 import）。

## 二、備份與 SHA

| 檔案 | 開工前備份（SHA 前 16） | 完成後（SHA 前 16） |
|---|---|---|
| `erixnet_a3/react/react_agent.py`（419L） | `b2b97e6296addf4b`（`backups/react_agent.py.pre-step2b`） | `cfb0229dd86b0755` |
| `tests/test_react_engine.py`（1463L） | `291a6b6c4643ab75`（`backups/test_react_engine.py.pre-step2b`） | `46839fa35fa71f1e` |
| `scripts/run_erixnet_agent.py`（121L） | （新增，無備份） | `896cfc0fcff0206b` |

## 三、實作

### 3.1 Facade（`run_react_task`，Q10 公開介面）
- 簽名固定：`run_react_task(task, assets, llm_cfg) -> TaskResult`（設計 §1 圖示）。
- 從 `llm_cfg` 建立 `LocalLLMClient`（只取 5 個白名單 key：`base_url`/`model_id`/`max_tokens`/`temperature`/`timeout`），其餘 key 忽略。
- `llm_cfg["out_dir"]`（預設 `"output"`）傳給 `AdvancedAgent`——writes 僅到 out_dir（`decisions/<task_id>.jsonl` + `<task_id>_summary.json`），**永不寫 evidence/**（設計 §9）。
- 注入式 LLM 契約（T-E1）維持：`AdvancedAgent` 類別本身仍**從不**自行建立 LLM client；facade 是唯一的真實 wire 點，unit 測試仍以 `ScriptedLLMClient` 全離線。
- 不讀、不存、不回顯任何 credential。

### 3.2 CLI（`scripts/run_erixnet_agent.py`，Q10）
- 參數面**精確等於**設計 §1：`--task`（必填）、`--input <img>`（可重複→`assets["input_images"]`，供 matcher G2）、`--out-dir <dir>`（預設 `output`）。無多餘參數。
- 從任意 CWD 可執行（`sys.path` 指向 assignment 根）。
- LLM endpoint = 本地 llama-server；預設來自 `erixnet_a3.agent_controller`（`DEFAULT_API_BASE`/`DEFAULT_MODEL_ID`/...），可用 env 覆蓋：`ERIXNET_LLM_BASE_URL` / `ERIXNET_LLM_MODEL` / `ERIXNET_LLM_MAX_TOKENS` / `ERIXNET_LLM_TEMPERATURE` / `ERIXNET_LLM_TIMEOUT`。
- 輸出：JSON（task_id / termination / rounds / llm_calls / summary_path）。
- Exit code：`0`=`finished`；`1`=其他 termination（max_rounds/llm_invalid_exhausted/budget_exhausted/codegen_pending）；`2`=argparse 用法錯誤。

## 四、測試（+3，`TestS2BStage2BCliFacade`；全離線，不需 LLM）

| # | 測試 | 對應設計 §9 unit 23 |
|---|---|---|
| 1 | `test_unit23_cli_help_exit_zero_no_llm` | `run_erixnet_agent.py --help` 可執行（rc=0），stdout 含 `--task`/`--input`/`--out-dir` |
| 2 | `test_unit23_run_react_task_importable_both_approved_paths` | `run_react_task` 可 import；Q10 路徑 `erixnet_a3.react.advanced_agent` 與套件匯出解析為**同一函式**；簽名 `[task, assets, llm_cfg]` |
| 3 | `test_facade_wires_llm_cfg_and_out_dir_offline` | facade 以 `base_url=http://127.0.0.1:1`（關閉端口，立即 connection-refused）跑：3 次 transport 失敗逐字入 log、`llm_invalid_exhausted`、**零派送**、summary 落在呼叫方 out_dir、預設 `max_rounds=12` 完好 |

既有測試零刪除、零降斷言。

## 五、驗證（一次完整回歸 + 一次 SHA 核對）

1. 完整 `tests/` 回歸（本次唯一一次全量）：**176 collected = 173 passed + 3 skipped**（3 skip 為既有 LLM-33549 條件式 skip，非回歸；本步 +3 全綠）。
2. 保護檔案 SHA（前 16，全部未變）：設計 `401a44c7…`、Schema `ff0dc73e…`、架構 `2efa39fa…`、evidence `11364fa4…`、Manifest `6210a11c…`、conftest `93274b41…`、Guard `c7c97ac8…`、Controller `59bcb68e…`、Matcher `fe33c3e6…`、Parser `c8a52c8b…`、Executor `e50c3b66…`。
3. Manifest gate：**115 = 113 OK + 2 FAILED**（`tests/conftest.py`、`tests/test_function_registry.py`）——與既有已知批准差異一致，本步無新增。
4. Git：無 add/commit/push；`week11/` 維持 untracked（4 行）。
5. `evidence/`：未動。

## 六、已知限制（記錄，不修——超出本步範圍）

- CLI `--input` 目前映射到 `assets["input_images"]`（G2 影像門）。其他 asset 類型（如 consent、音訊）需經 assets dict 由 facade 呼叫方傳入，非本 CLI 參數面（設計 §1 未列）。
- 真實 LLM 端到端（T1–T4）不屬本步——依 Part B 另需正式批准，且 LLM 33549 目前不可達（unit 23 依設計不需 LLM）。

## 七、交付清單

- `erixnet_a3/react/react_agent.py`（419L，`cfb0229d…`）
- `scripts/run_erixnet_agent.py`（121L，`896cfc0f…`）
- `tests/test_react_engine.py`（1463L，`46839fa3…`，+3 測試）
- 備份 ×2（`reports/stage2_a/backups/*.pre-step2b`）
- 本報告

**下一步（未執行）**：等待 Stage 2-B 驗收結果。未開始 Stage 2-C / T1–T4 / 任何 git。
