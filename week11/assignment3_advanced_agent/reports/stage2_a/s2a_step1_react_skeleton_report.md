# Stage 2-A Step 1 — ReAct Engine 子套件最小骨架：完成報告

> 批准依據：使用者正式批准 Q-C1.1–Q-C1.6 + Stage 2（分階段 2-A/2-B/2-C），2026-11-27。
> 本步驟範圍（Part G）：**僅**建立子套件最小骨架與必要模組介面。Matcher/Parser/Executor/Logger 邏輯均未實作（介面 = `NotImplementedError`）。

## 1. 開工前保護（先於任何寫入）

- **SHA 快照**（設計 §12.1 / Part D.1）：`evidence/phase1_react_engine/sha_snapshot_pre_stage2.txt`
  SHA `c8e7efb5e706b58797e35ac4869b1f16dd67db74e7f111f0393d9a77b8d0ffdc`（266 行：manifest 115 全量 + 關鍵資產 + T4 複核 + 稽核交付件）。
- **T4 前置複核**（設計 §13①，唯讀 grep）：頻率域能力缺口 = **0 匹配**，維持屬實。
- **既有檔案修改：0 個** → 無備份需求（快照即完整前置基線）。
- 環境事件：pytest scratch venv 已被系統清理 → 重建（`--system-site-packages` 繼承 mmipQuiz，pytest 9.2.0 + jsonschema 4.26.0；scratch 目錄、非專案 dependency，不違 Q12）。

## 2. 本步驟新增檔案（7 個，全為新檔）

| # | 檔案 | 內容（骨架介面） | SHA-256（前 16） |
|---|---|---|---|
| 0 | `evidence/phase1_react_engine/sha_snapshot_pre_stage2.txt` | 開工前基線快照 | `c8e7efb5e706b587` |
| 1 | `erixnet_a3/react/__init__.py` | 子套件入口；`__all__` 15 項公開表面；設計 §1/Q10 路徑別名 `advanced_agent`（Q9 檔名 `react_agent.py` 為準、雙路徑皆可 import） | `87000b7668b1f5a6` |
| 2 | `erixnet_a3/react/capability_matcher.py` | `CANDIDATE_IDS`(14)、`CandidateScore`/`CandidateRuntimeStatus`(4 狀態) dataclass、`CapabilityMatcher.match()` 介面；文檔固化 G1–G5 原始語義 + S0/S2/S3 + Option B（gates=[]、final=base）+ L 詞表凍結約束 | `487830e802478c57` |
| 3 | `erixnet_a3/react/decision_logger.py` | `VALIDATION_CHAIN=("jsonschema","R1","R2","R3","R4")` 常數、`PromptAssembler`/`RecordBuilder`(T-B1 來源隔離簽名)/`DecisionValidator`/`DecisionLogger`(T-B2) 介面 | `2117b213916e2beb` |
| 4 | `erixnet_a3/react/react_executor.py` | `CODEGEN_PENDING_RESULT` 凍結契約常數（設計 §6.2 逐字）、`ReactExecutor.execute()` 介面（分派契約文件化） | `cca53ce6e1606635` |
| 5 | `erixnet_a3/react/react_agent.py` | `TERMINATIONS` 5 值、`ReactConfig`(12/3/40/300 = 設計 §0)、`TaskResult`、`AdvancedAgent`(LLM 注入 T-E1)、`run_react_task` facade 介面（2-B 整合） | `ad405b3d07fb95ad` |
| 6 | `tests/test_react_engine.py` | **Step-1 smoke 9 測試**（屬 2-C 之 29 unit + 4 integration 目標之外之**額外**基線測試） | `35b9e1fc96e2684c` |

**未建立**（依 Part G 不在本步驟範圍）：`scripts/run_erixnet_agent.py`（2-B）、`scripts/run_p1_react_real.py`（2-C 後、另行批准）、`tests/test_react_capability_matcher.py`（Step 2 隨 matcher）。

## 3. Smoke 測試內容（9 項，全數通過）

1. 子套件 import + 公開表面
2. `__all__` 15 項存在
3. 設計 §1/Q10 別名路徑 `erixnet_a3.react.advanced_agent.run_react_task` 可 import
4. `CANDIDATE_IDS` 14 項 == Frozen Schema 枚舉集合（對原始檔比對）
5. `ReactConfig` 預設值 == 設計 §0（12/3/40/300）
6. `CODEGEN_PENDING_RESULT` 凍結契約逐字
7. `CandidateScore`(8 欄)/`CandidateRuntimeStatus`(4 欄) 欄位順序
8. 四介面 `NotImplementedError` 邊界
9. **Phase 1 安全規則靜態斷言**：react/ 全部模組源碼無 `eval(`/`exec(`/`__import__(`/`os.system(`（Part D.6–D.9）

## 4. 測試結果（全量 pytest，非僅新測試）

**81 passed, 3 skipped, 0 failed, 0 errors**（19.4s，pytest 9.2.0）。
- 新 smoke 9/9 通過。
- 既有 72 通過 + **3 條件式 skip**（`test_agent_llm_integration.py` 真實 LLM 測試：本地 API `127.0.0.1:33549` **目前不可達** → 設計內建 skip，非回歸）。
- Evidence Guard（session-scoped）通過：本步驟在 pytest 前建立的快照檔屬 session 起點基線，未觸發 diff。
- **環境狀態（如實報告）**：LLM 服務 33549 目前 UNREACHABLE（curl 000）。不影響本步驟（純骨架 + 離線測試）；**影響後續 T1–T4 正式證據步驟**——該步驟執行前必須先恢復/確認 LLM 服務（依 Part B：T1–T4 另需批准，且 driver 有 health check 前置，不可達 = 不執行、如實回報）。

## 5. 保護資產 SHA 核對（修改後）

| 資產 | 修改前（快照） | 修改後 | 判定 |
|---|---|---|---|
| 設計文件 | `401a44c78269605d` | `401a44c78269605d` | ✅ |
| Frozen Schema | `ff0dc73ec710a244` | `ff0dc73ec710a244` | ✅ |
| 正式 evidence | `11364fa4a7ada263` | `11364fa4a7ada263` | ✅ |
| Manifest | `6210a11cec13886a` | `6210a11cec13886a` | ✅ |
| conftest / Guard / 舊 Controller | `93274b41…`/`c7c97ac8…`/`59bcb68e…` | 同 | ✅ |

Evidence 狀態：`evidence/` 新增 1 檔（快照，Q9 批准之 `phase1_react_engine/` 目錄內）；其餘 40 檔零變動。Git：A3 恆 untracked，零 git 操作。

## 6. 設計文件 §1 vs §11 命名差異（已處理、待您覆核）

設計 §1/Q10 路徑 = `erixnet_a3.react.advanced_agent`；Q9 批准檔清單（§11）= `react_agent.py`。處理：檔案名依 **Q9 清單**（`react_agent.py`），`__init__.py` 加 `sys.modules` 別名使 **Q10 路徑同時可 import**（smoke 測試 #3 已驗證）。若偏好單一路徑，Step 2 前告知即可調整。

## 7. 下一步（等待您確認後才執行）

**Stage 2-A Step 2**：`capability_matcher.py` 實作（14 候選評分、G1–G5 原始語義、S0/S2/S3 + 凍結詞表 L、四狀態、唯讀 ledger）+ `tests/test_react_capability_matcher.py` → 該步全綠後停止回報。

> 本步驟未執行真實 LLM、未 git 操作、未修改任何既有檔案。
