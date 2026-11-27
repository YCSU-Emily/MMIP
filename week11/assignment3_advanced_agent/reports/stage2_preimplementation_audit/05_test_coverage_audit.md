# 05 — Audit E：測試計畫完整性

> 方法：閱讀設計文件 §9 測試計畫（unit 24 + integration 4）+ 既有 `tests/`（8 檔、75 通過）+ 本稽核 02/03/04 結論。本次僅閱讀，未執行任何測試。

## 1. 逐項檢查（對應 §7 清單 12 項）

| # | 檢查項 | 對應測試 | 判定 |
|---|---|---|---|
| 1 | Unit 涵蓋核心決策 | unit 1–7（14 候選表、Skill 真實 subprocess、FunctionRegistry.call、codegen stub、observation 更新、跨輪 observation 依 prompt 改變選擇、finish） | ✅ |
| 2 | Integration 涵蓋正式入口 | unit 23（`run_erixnet_agent.py --help` + `run_react_task` import，不需 LLM）；integration A–D 經 `run_react_task()` 正式 API 多輪 | ✅（註：CLI 全端點真實執行僅在 driver ⑧，因依賴 LLM——與 §10 計畫一致，非缺口） |
| 3 | Fake LLM 完全取代真實 API | `ScriptedLLMClient` 與 `LocalLLMClient` 同 `chat()` duck-type；既有 `test_agent_llm_integration.py` 已證明此模式可用於 Controller。Stage 2 沿用 | ✅ 附實作要求 **T-E1**：`AdvancedAgent` 必須以 **llm 參數注入**（不得內部構造 `LocalLLMClient`），否則 unit 無法完全離線 |
| 4 | 14 候選完整性 | unit 1（恒 14 項、id 對齊枚舉）、18（considerations 恒 14）、20（缺第 13 候選被 jsonschema 拒） | ✅ |
| 5 | 重複 ID 測試 | unit 19（重複 id 攻擊：jsonschema 過、R1 必 fail） | ✅（此為 schema 單用無法捕捉、必须由 R1 兜底的關鍵測試，存在且定位正確） |
| 6 | unavailable_reason 測試 | unit 16（G4 封鎖被選 → R4 invalid）、22（四狀態分離：historical_verified ∧ runtime_available=false 並存且紀錄正確） | ✅ 附 **T-E2**：確認 unit 18 fixture 含一個 unavailable 候選並斷言 R3 的 `unavailable_reason` 非空（≥5 字）；若設計實作時未含，須補入 unit 18（屬實作細則，不屬計畫缺口） |
| 7 | SELF_WRITE_CODE R2(a)(b)(c) | unit 21（選 codegen 但 (a)/(c) 不成立 → invalid；(b) 結構欄位缺漏 → invalid）+ unit 4（CODEGEN_PENDING 零生成碼） | ✅ |
| 8 | JSON Schema rejection | unit 20（合規通過 + 缺候選被拒，且驗證 validator 吃原始 Frozen 檔而非副本）+ unit 15（JSONL 行過 schema） | ✅ |
| 9 | R1–R4 rejection | R1=19、R2=21、R3=18、R4=16 | ✅ |
| 10 | 錯誤恢復 | unit 9（invalid JSON 3 敗 → llm_invalid_exhausted）、12（Function 失敗 → error observation → 再決策）、13（Skill subprocess exit≠0 同上）、14（錯誤恢復改道） | ✅ |
| 11 | max_rounds / 40 calls | unit 8（max_rounds）、24（budget_exhausted @40） | ✅ |
| 12 | Evidence 不可變性 | 既有 **P1-B.2 Guard**（`evidence_guard_impl.py` + `test_evidence_integrity_guard.py` + conftest session fixture）：任何測試觸及 evidence/ 即 session fail；新測試檔同處 conftest 管轄 → **自動受保護**；設計 §9 明文「只寫 out_dir，不寫 evidence/」 | ✅（雙層：Guard 執行層 + 設計約束層） |

## 2. 其他完整性觀察

- **零回歸保護**：既有 75 測試零改動（設計 §9）；新測試檔 `test_react_*.py` 為新增，不觸及既有 fixture。
- **Integration 非硬編碼**：A–D 決策順序全部由 scripted 回應**依 prompt 內容**決定（防「固定 Pipeline 包裝成自主決策」——用戶紅線）。
- **零新 dependency**：jsonschema 4.26.0 既有（Q12）。
- **codegen 無實作測試**：Phase 1 無 codegen 執行路徑（只測 CODEGEN_PENDING stub）→ 正確，不屬缺口（Phase 2 範圍）。

## 3. 判定

**PASS**，附 2 條實作要求（T-E1 LLM 注入、T-E2 unit 18 的 C4 sub-assertion）。無 BLOCKED。
