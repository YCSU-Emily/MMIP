# 04 — Audit D：14-Candidate Runtime Flow（靜態）

> 方法：對設計文件 §1/§3/§5/§7/§8 與本稽核 01/02/03 結論做流程一致性靜態檢查。未執行 LLM。

## 1. 流程（預定）

```
User Task → scripts/run_erixnet_agent.py（CLI, Q10）
  → run_react_task() → AdvancedAgent
    loop round 1..12:
      CapabilityMatcher（客觀 14 候選 × base/gates/final + 4 狀態）
        → PromptAssembler（14 候選完整表 + state + 協定；發送前自檢 14 unique ids，fail-closed）
        → LLM Decision（≤3 呼叫/輪：1 + 2 修復）
        → RecordBuilder（matcher 客觀資料 + LLM 決策欄位 → 正式紀錄）
        → Validator（jsonschema + R1–R4；通過才落盤）
        → ReactExecutor（function→FunctionRegistry.call｜skill→SkillExecutor
                          self_code→CODEGEN_PENDING stub｜null→finish）
        → Observation（真實結果/錯誤 → state）
        → DecisionLogger（JSONL append + fsync）
```

## 2. 逐項確認

| # | 檢查項 | 結果 | 依據 |
|---|---|---|---|
| D1 | 14 候選唯一 ID | ✅ Frozen 枚舉 14 項、唯一性實測 14/14；matcher 以集合→dict 構造；R1 複驗 | 01 §2、02 §1 |
| D2 | Matcher 為客觀候選資料唯一來源 | ✅ `candidates[]` frozen 欄位 + runtime_status 只准來自 matcher；RecordBuilder 簽名不接受 LLM 候選資料（T-B1） | 02 §4 |
| D3 | LLM 只提供決策，不得偽造候選狀態 | ✅ LLM 自述僅存 candidate_considerations/raw_llm_content；R2/R4 校驗對象 = matcher 輸出；無 LLM 寫入分數/狀態的路徑 | 02 §4、03 §2 |
| D4 | 不可用候選有 unavailable_reason | ✅ 雙軌：matcher 側 `runtime_status.unavailable_reason`（客觀）+ R3 要求 LLM 側 consideration 對應欄位非空（≥5 字） | 設計 C4、02 §5 |
| D5 | 最終選擇硬性驗證 | ✅ jsonschema 枚舉 + R1（14 集合）+ R4（硬阻斷候選被選 = invalid）+ $ref 解析失敗 = invalid | 02 §6 |
| D6 | 每輪最多 3 次 LLM 呼叫 | ✅ 設計 §8；每輪 attempt 全記錄於 task summary | 設計 §0 |
| D7 | max_rounds = 12 | ✅ 到達未 finish → `termination=max_rounds` | 設計 §0/§8 |
| D8 | 全域 40 次上限 | ✅ 12×3=36 ≤ 40（餘量 4，預算含修復呼叫）；超出 → `budget_exhausted`。**澄清（T-D1）**：driver 起點 LLM health check 呼叫**不計入** 40（非決策呼叫），計數範圍 = 決策/修復呼叫，task summary 逐輪記錄消耗 | 設計 §8 |
| D9 | 錯誤恢復與停止條件一致 | ✅ 執行失敗 → 真實 observation → 下輪 LLM 再決策（executor 無自動重試/替換路徑）；決策輪 3 敗 → 立即中斷（無連續輪緩衝）；三層防無限循環（12/3/40）互相不矛盾 | 設計 §8 |
| D10 | SELF_WRITE_CODE 只回 CODEGEN_PENDING | ✅ executor codegen 分支為 Phase 1 唯一 stub（回結構化 dict）；**Phase 1 不存在任何生成/執行生成碼的代碼路徑**（無 codegen 模組、無 sandbox、無 eval/exec）；被選 → 該輪 aborted + task `termination=codegen_pending` | 設計 §6.2、03 §3 |
| D11 | 正式入口 → 舊 Controller 隔離 | ✅ 兩入口並存；react/ 不 import 舊 Controller 之外的共享件外無耦合；舊入口零改動 | 01 §5 |

## 3. 判定

**PASS**，附 1 條澄清（T-D1 health check 不計入預算，寫入 Stage 2 實作說明）。無 BLOCKED 項。
