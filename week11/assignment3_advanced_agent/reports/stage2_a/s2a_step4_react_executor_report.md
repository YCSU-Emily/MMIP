# Stage 2-A Step 4 — ReactExecutor 完成報告

- 日期：2026-11-27
- 狀態：**完成，等待 Step 4 驗收**（依授權，未開始 Step 5）
- 授權依據：Step 4 Authorization（ReactExecutor Implementation Approval）
- 設計依據：`docs/phase1_react_engine_design.md`（SHA `401a44c7…`）§1/§6.2/§8/§9；
  audit 04（T-E1/T-D1）；Step 1 介面 docstring 凍結契約；
  實際介面：`FunctionRegistry.call`（status ∈ ok/error/refused/HARDWARE_UNAVAILABLE）、
  `SkillExecutor.execute`（rec：ok/skill_error/harness_error，300s timeout）

## 1. 實作範圍（本步完成）

實作 `erixnet_a3/react/react_executor.py`（Step 1 介面 → 完整執行器，282L）：

| 行為 | 實作 | 錨點 |
|---|---|---|
| 派送 | `chosen` ∈ 11 function ids → `FunctionRegistry.call(chosen, args)`；∈ 2 skill names → `SkillExecutor.execute(chosen, args)`；查找以**實際 registry** 為準（`list_ids()` / `registry.names()`），不猜測 CLI | 設計 §1 L45 |
| `self_code_generation` | **只回** `CODEGEN_PENDING_RESULT`（凍結常式，逐字）；args 即使含程式碼字串也不執行；零 sandbox / 零生成碼執行 | §6.2 / Part D.6–D.9 |
| `chosen=None`（finish） | 屬 agent loop 職責 → 執行器** raise `ValueError`**（合約違例，安全失敗，零派送） | §6.2 docstring |
| 未知候選 / 非 str chosen / 非 object args / 未解析 `$ref` | **安全失敗**：回結構化 `aborted` outcome，零派送（防線深度；上游 R1 已拒） | §9 項 10/11 |
| 結果 → Observation | outcome dict：`status`（對齊 Frozen Schema 4 值 enum）＋`summary`＋`candidate`＋`detail`（工具原始 rec）＋`error`（**真實錯誤原文逐字**）＋`duration_s`＋`artifacts`（`saved_files` 透傳） | §8 L238 |
| 狀態映射 | function：ok→success / error→error / refused→aborted / HARDWARE_UNAVAILABLE→environment_limited；skill：ok→success / skill_error→error / harness_error→error（timeout、exit≠0、stderr 原文保留） | 見上 |
| 不重試 / 不替換 / 不改選擇 | 單一 `_dispatch` 呼叫，無迴圈、無 LLM 諮詢、無候選替換路徑 | §8 |

**新不變量**（已寫入模組 docstring + 測試）：outcome `status="aborted"` ⇔ 未有任何工具執行（拒決/不合法決策）；`error`/`environment_limited` = 已嘗試執行而失敗。

## 2. 測試證據

- 新增 **19** 個 Executor 專屬測試（`TestS2AStep4ReactExecutor`），涵蓋授權 §三 全 9 項，
  全部驗證實際回傳值與行為（呼叫審計 fake 記錄 `calls`）：
  - 派送：function 成功 / skill 成功（各斷言 exactly-once 派送）
  - Observation：outcome schema-ready（status enum + summary）/ artifacts 透傳
  - 失敗與例外：function 錯誤**逐字**且零重試 / skill exit≠0（stderr 原文）/ harness timeout 300s / HARDWARE_UNAVAILABLE→environment_limited
  - 拒決：未知候選 / chosen=None（raise）/ 非 str chosen / 非 object args / 未解析 `$ref` — 全部零派送
  - CodeGen：`self_code_generation`（含 code 字串 args、含偽造分數 args）→ 只回凍結 `CODEGEN_PENDING_RESULT`，零執行
  - 防繞過：`execute` 簽名結構檢查（僅 chosen/args/state，無 LLM raw 輸入面）＋未驗證 LLM blob 作為 chosen → 拒決
  - **真實 registry 行為**（非 import 測試）：缺必填參數 `inspect_image {}` → 真實 TypeError 原文、`result=None` 不偽裝成功；
    `inspect_image` 於真實輸入影像 `workspace/input/blur_real.jpg` → 真實執行成功（status ok）；
    `audio_record` 無 consent → 真實 refusal → `aborted`（`recorder_touched=False`，零硬體觸碰）
- `tests/test_react_engine.py`：**84/84 passed**（9 Step-1 + 21 Step-2 + 35 Step-3 + 19 Step-4）。
- **全量回歸**：`pytest tests/` → **156 passed, 3 skipped, 0 failed**（159 collected = 140 + 19）。
  3 skipped 節點/原因與前相同（LLM 33549 環境條件）。

## 3. 原有測試保留核對

- 既有 7 個測試檔（75 測試：12+3+1+15+12+19+13）= 75/75 完整收集、全數通過；本步**零修改**。
- `tests/test_react_engine.py` 只增不減：Step 1 剩餘斷言僅 `AdvancedAgent.run`（Step 5 目標，保留）；
  Step 2/3 全 56 測試原封不動。

## 4. 保護資產核對（全部未變）

| 資產 | SHA-256（前 12） |
|---|---|
| docs/decision_record_schema.json | `ff0dc73ec710` |
| docs/phase1_react_engine_design.md | `401a44c78269` |
| docs/phase1_architecture.md | `2efa39fac548` |
| evidence/function_execution_evidence.json | `11364fa4a7ad` |
| phase3_benchmark/baseline/protected_files.sha256 | `6210a11cec13` |
| tests/conftest.py | `93274b41e621` |
| tests/evidence_guard_impl.py | `c7c97ac8cda4` |
| erixnet_a3/agent_controller.py | `59bcb68e0776` |
| erixnet_a3/react/capability_matcher.py（Step 2） | `fe33c3e6253d` |
| erixnet_a3/react/decision_logger.py（Step 3） | `c8a52c8bbd52` |

- Manifest gate（115 檔）：**113 OK / 2 BAD** — 2 BAD 為已知先前記錄之批准 diff（conftest #108、test_function_registry #110），與 Step 3 時點完全一致。
- `evidence/` 檔案數：**41**（不變）。
- Git：week11 全 untracked（`??`），0 個 tracked 修改；未執行 git add/commit/push。

## 5. 本步檔案 SHA-256

| 檔案 | SHA-256（前 16） | 備份（pre-step4 SHA） |
|---|---|---|
| erixnet_a3/react/react_executor.py | `e50c3b66d04e43a8` | `cca53ce6e1606635` |
| tests/test_react_engine.py | `73cdb372f0d90928` | `c6e246337b2c1a28` |

備份位置：`reports/stage2_a/backups/{react_executor.py,test_react_engine.py}.pre-step4`

## 6. 過渡測試調整（最小必要，同 Step 2/3 模式）

- `test_interfaces_raise_not_implemented` 移除 `ReactExecutor(...).execute(...)` 斷言（2 行 + 1 import）
  —— 已正式實作，斷言必然失效；`AdvancedAgent.run` 斷言保留。備份 + 本報告記錄。

## 7. 設計差異 / 例外聲明

1. **`aborted` 語義不變量**：設計未規定「拒決型 outcome」的 status 值；實作取
   「aborted ⇔ 零執行」以对齐 schema enum 與 §6.2 codegen 輪（status=aborted）的既有意涵。已測試固定。
2. **`args` 來源**：執行器接受引擎已解析之 args；殘留 `$ref` 一律拒決（引擎在 Step 5 傳
   `args_resolved`）。執行器自身**不做**參數解析（職責邊界）。
3. **未整合 11 Functions / 2 Skills 的 loop 級流程**（留待 Step 5）；本步只實作單一決策派送層。
4. Skill 真實 subprocess 派送測試屬 Stage 2-C 整合範圍（設計 §9 項 2）；本步 skill 路徑以
   duck-type fake + 真實 rec 形態驗證映射（零 300s 阻塞、零 subprocess 副作用）。

## 8. 計數演進

75（baseline）→ 84（Step 1 +9）→ 105（Step 2 +21）→ 140（Step 3 +35）→ **159（Step 4 +19）**；
passed：75 → 81 → 102 → 137 → **156**（3 skipped 恆定，LLM 環境條件）。

## 9. 限制聲明

- 未啟動真實 LLM、未整合 CLI、未實作 Sandbox/CodeGen 執行、未執行任何生成程式碼。
- 未開始 Observation Loop / 主迴圈（Step 5）。
- 依授權停止；**未開始 Step 5（react_agent 主迴圈）**。
