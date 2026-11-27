# 06 — Audit F：Stage 2 最安全執行順序

> 依據設計文件 §13 十步，逐步補全 §8 要求的六欄（預定修改檔案 / 目的 / 前置條件 / 預期測試 / 回滾方式 / 停止條件）。
> 核心原則：**0 個既有檔案被修改** → 任何一步的回滾 = 刪除該步新建檔案（無版本混亂風險）。

## 0. 全局回滾與保護機制

- 既有檔案零修改 → 回滾永遠是「刪除新增檔」，舊 Controller/75 測試/Guard/Evidence 恆不受影響。
- ①建立 SHA 快照（§12.1）→ 後續任一步可用快照比對，確認「只新增、未改動」。
- 每步結束重跑 manifest gate，目標恆為 **113 OK / 2 BAD**（2 BAD = 先前授權）。
- 不 git add/commit/push（A3 恆 untracked）。

## 1. 逐步計畫

| 步 | 預定新建檔案 | 目的 | 前置條件 | 預期測試 | 回滾 | 停止條件 |
|---|---|---|---|---|---|---|
| ① | `evidence/phase1_react_engine/sha_snapshot_pre_stage2.txt` + T4 複核記錄 | 基線快照；§10.2 頻率域缺口複核（防 Stage 2 期間檔案變動） | Q-C1 批准（03 報告 §4） | 無（唯讀） | 刪除快照檔 | T4 複核出現新能力匹配 → 停止回報（T4 前提失效） |
| ② | `erixnet_a3/react/__init__.py`、`react/capability_matcher.py`、`tests/test_react_capability_matcher.py` | 14 候選評分 + G1–G5（G3 不含 codegen，§6.1）+ 四狀態 + 唯讀 ledger + codegen rubric | ①完成；01 報告 PASS | matcher 測試全綠（含 codegen rubric 確切分數固定測試——防調參） | 刪除 3 檔 | 既有 11F/2S 介面與設計假設不符 → 停止 |
| ③ | `erixnet_a3/react/decision_logger.py` | PromptAssembler 自檢 + RecordBuilder（T-B1 來源隔離）+ jsonschema/R1–R4 鏈 + JSONL（T-B2） | ②全綠（以 ② 產出做 round-trip） | round-trip 測試全綠 | 刪除此檔 | validator 與 Frozen Schema 行為不符 → 停止（不得改 Schema） |
| ④ | `erixnet_a3/react/react_executor.py` | 分派 + $ref 解析 + CODEGEN_PENDING stub | ③全綠 | 納入 ⑤ 的 unit（12/13/14/22） | 刪除此檔 | FunctionRegistry.call 行為與設計假設不符 → 停止 |
| ⑤ | `erixnet_a3/react/react_agent.py`、`tests/test_react_engine.py` | 主迴圈 + 決策協定 + 停止條件 + task summary；unit 24 + integration 4（T-E1 LLM 注入、T-E2 C4 sub-assertion） | ④完成 | unit 24 + integration 4 全綠 | 刪除 2 檔 | 任何 unit 需改動既有檔案才能通過 → 停止（設計假設失效） |
| ⑥ | `scripts/run_erixnet_agent.py` | 正式 CLI 入口（Q10） | ⑤全綠 | unit 23（--help + import，不需 LLM） | 刪除此檔 | CLI 參數與設計 §1 不符 → 停止 |
| ⑦ | （無新檔） | 全量 pytest：既有 75 零回歸 + 新增全綠；Evidence Guard sanity | ⑥完成 | 全綠 + Guard pass | 不需（只讀執行） | 任一既有測試失敗 → 停止並回報（零回歸破損） |
| ⑧ | `scripts/run_p1_react_real.py` + 正式 evidence（decisions/summary/driver output） | T1–T4 真實 LLM 正式證據 | ⑦全綠；LLM 服務健康（33549） | 每行經 §7.1 全鏈；T4 期望 CODEGEN_PENDING | 刪除 driver + 該 task 未通過的 evidence | 任一 task 失敗 → 如實回報該 task（不偽造）；成功 task 證據照常落盤；T4 LLM 未選 codegen → 該案例標 PARTIAL |
| ⑨ | （無新檔） | manifest gate + 正式 evidence SHA 驗證 | ⑧完成 | 11364fa4… 不變；113/2/115 | 不需 | 正式 evidence SHA 變動（非預期）→ 立即停止 |
| ⑩ | 階段報告（14 項格式） | 交付；**停止，等待人工審核** | ⑨通過 | 無 | 不需 | — |

## 2. 特別注意項（§8 紅線）逐項確認

- **不一次修改所有檔案**：②–⑥ 每步 1–3 檔、逐步全綠才進下一步。✅
- **不先實作 CodeGen**：codegen 僅 CODEGEN_PENDING stub（④）；生成/執行碼全鏈 = Phase 2。✅
- **不直接修改舊 Controller**：`agent_controller.py` 全不動（0 修改檔案總原則）。✅
- **優先建立獨立 ReAct Engine**：`erixnet_a3/react/` 子套件獨立、舊入口並存。✅
- **每階段保留原始版本及 SHA-256**：①快照 + 每步 manifest gate 比對 + ⑨終驗。✅
- **保護 75 測試 + 歷史 Evidence**：⑦零回歸門 + P1-B.2 Guard 全程 + evidence 唯讀（正式 evidence 僅 ⑧ driver 產新目錄）。✅

## 3. 判定

**PASS**。步驟 ①–⑩ 安全、可回滾、有明確停止條件；與設計 §13 一致，無新增設計矛盾。
