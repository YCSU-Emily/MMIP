# Stage 2-A Step 3 — LLM Decision Parser 完成報告

- 日期：2026-11-27
- 狀態：**完成，等待 Step 3 驗收**（依授權，未開始 Step 4）
- 授權依據：Step 3 Authorization（快速分階段；單一完整階段報告）
- 設計依據：`docs/phase1_react_engine_design.md`（SHA `401a44c7…`）§3/§7/§8；
  `reports/stage2_preimplementation_audit/02_schema_logger_audit.md`、
  `04_candidate_runtime_audit.md`

## 1. 實作範圍（本步完成）

實作 `erixnet_a3/react/decision_logger.py`（Step 1 介面 → 完整 Parser 模組）：

| 元件 | 職責 | 設計錨點 |
|---|---|---|
| `parse_llm_content(raw)` | LLM `message.content` → dict；兩段式：直接 JSON → ```json fence 恢復 → 失敗（不 throw，回傳 `(None, error)`） | §7.1 解析步 |
| `RecordBuilder.build(...)` | 正式 record 組裝；**T-B1**：candidates 只來自 Matcher；`raw_llm_content` 全量保留於根；`args_resolved` 由引擎計算（`$ref` → state lookup，失敗 = 不合法回合，`RecordBuildError`） | §3.2 欄位映射 |
| `DecisionValidator.validate(record)` | 鏈：**jsonschema → R1 → R2 → R3 → R4**（短路），回傳 `(passed, failures)`；非阻塞異常存 `last_anomalies` | §7.1 鏈 |
| `PromptAssembler.assemble(...)` | 14 候選 prompt + **C1 送前自檢**（14 個獨立候選區塊，缺 → `PromptAssemblyError` fail-closed，LLM 不被呼叫） | §3.6 / 審計 02 §3 |
| `DecisionLogger.append(...)` | **T-B2**：每 task JSONL、append-only、每行一次 write+flush+fsync | 審計 02 §5 |

R1–R4 Parser 側責任（§6/§7.1）：
- **R1**：candidates id 集合 == 完整 14（缺/重複皆拒）＋ **`chosen ∈ 14 ∪ {null}`**
- **R2**：chosen=codegen 時 (a) max(final[13])≤2 (b) justification≥10 chars＋gap(capability≥5, gap_statement≥10) (c) codegen final≥3；非 codegen 卻帶 justification → **記錄異常、非阻塞**
- **R3**：considerations 恰 14 項、id 一一對應、`considered==true`、applicability≥5；Matcher 標 unavailable 者必附 unavailable_reason≥5（不補全）
- **R4**：chosen 被 G4/G2/NOT_IMPORTABLE 硬阻 → 拒

## 2. 關鍵決定（均不修改保護資產）

1. **Frozen schema 無 `chosen` enum**（`["string","null"]`）：設計 C5 期望「schema enum + R1 交叉」。
   Schema 不可改 → **R1 側強制 `chosen ∈ 14 ∪ {null}`**（Parser 責任，測試 `test_illegal_chosen_id_rejected` 覆蓋）。
2. **Fence 政策**：設計未禁止 Markdown fence → 解析含一段恢復（先直接、後 fence），**raw 全量保留**不受影響。
3. **Step 1 過渡斷言移除**（同 Step 2 處理）：`test_interfaces_raise_not_implemented` 移除
   `DecisionValidator().validate({})` 兩行 + 1 import；其餘兩項（`AdvancedAgent.run`、`ReactExecutor.execute`）不動。
   備份：`reports/stage2_a/backups/{decision_logger.py,test_react_engine.py}.pre-step3`。
4. **`args_resolved` 的 `$ref` 解析**：Phase 1 最小確定性形式 — `state["known"]` 優先、再 top-level state；
   未解析 → 該回合不合法。模板展開（如 output 路徑）屬引擎/執行器職責（Step 5）。
5. ** Matcher 零修改**（無介面問題）；`react/__init__.py`、`react_agent.py`、`react_executor.py` 零修改。

## 3. 測試證據

- 新增 **35** 個 Parser 專屬測試（`TestS2AStep3DecisionParser`），涵蓋授權 §測試 全 13 項 + R1–R4 拒絕案例：
  合法 JSON / fence JSON / malformed / 非 object / 空內容 / 全鏈通過 / finish(chosen=null) /
  confidence 型別錯 / 缺 subgoal / 非法 subgoal_type / 不存在 candidate ID / R1 缺(13, schema 先發) / R1 重複 /
  R2a / R2b(justification) / R2b(gap) / R2c / R2 全過(S3) / R2 異常非阻塞 / R3 數目 / R3 considered/applicability /
  R3 unavailable_reason / R4-G4 / R4-G2 / raw 逐字保留 / 偽造分數不入 record(T-B1) / args $ref /
  args 未解析 → build 錯誤 / C1 OK / C1 fail-closed / JSONL append / 鏈順序常量 / validator 讀原始 schema。
- `tests/test_react_engine.py`：**65/65 passed**（9 Step-1 + 21 Step-2 + 35 Step-3）。
- **全量回歸**：`pytest tests/` → **137 passed, 3 skipped, 0 failed**（140 collected = 105 + 35）。
  3 skipped 節點與原因與 Step 2 完全相同（LLM 33549 不可達；屬環境條件，非代碼回歸）。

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

- `evidence/` 檔案數：**41**（不變）
- Git：week11 全部 untracked（`??`），**0** 個 tracked 修改；未執行 git add/commit/push。

## 5. 本步檔案 SHA-256

| 檔案 | SHA-256（前 16） | 備份（pre-step3 SHA） |
|---|---|---|
| erixnet_a3/react/decision_logger.py | `c8a52c8bbd522a75` | `2117b213916e2beb` |
| tests/test_react_engine.py | `c6e246337b2c1a28` | `2bcc0e676a69483a` |

## 6. 測試計數演進

75（baseline）→ 84（Step 1 +9）→ 105（Step 2 +21）→ **140（Step 3 +35）**；
passed：75 → 81 → 102 → **137**（3 skipped 恆定，LLM 環境條件）。

## 7. 限制聲明

- 未啟動真實 LLM、未整合 CLI、未實作 Sandbox/CodeGen 執行、未執行任何生成程式碼。
- SELF_WRITE_CODE 在本步僅於 R2 規則層驗證；執行側仍為 Step 1 凍結契約 `CODEGEN_PENDING_RESULT`。
- 依授權停止；**未開始 Step 4（ReactExecutor）**。
