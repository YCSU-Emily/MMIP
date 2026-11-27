# Stage 2-A Step 2 — CapabilityMatcher 實作完成報告

> 授權：Step 2 Authorization（CapabilityMatcher Implementation）。
> 本階段只實作 CapabilityMatcher 與新增 Matcher 測試。未實作 Parser/Executor/Logger/Observation Loop。未啟動真實 LLM。未 git 操作。

## 1. 修改前檢查（已完成）

| 項目 | 結果 |
|---|---|
| 讀取設計文件 `docs/phase1_react_engine_design.md` | SHA `401a44c7…`（未變） |
| 讀取審計 07 / 08 | SHA `4ee65996…` / `874ed44f…`（未變） |
| 讀取 Step 1 report / checkpoint / reconciliation | 存在且 SHA 已記錄（未變） |
| 架構文件 §5.1–5.4（base 0–5、G1–G5、決策規則、規則引擎） | 已讀取（L196–232），評分依原始語義 |
| Matcher 介面（Step 1） | SHA `487830e8…`（修改前） |
| 備份 | `reports/stage2_a/backups/capability_matcher.py.pre-step2`、`…/test_react_engine.py.pre-step2` |
| 文件矛盾檢查 | **1 項**：Step 1 smoke 斷言 `match()` 必丟 `NotImplementedError` 與 Step 2 授權「實作該介面」衝突 → 見 §6 處理方式（非設計規則矛盾） |

## 2. 修改檔案（2 個，皆為 Stage 2 新/自有檔案）

| 檔案 | 修改前 SHA | 修改後 SHA | 性質 |
|---|---|---|---|
| `erixnet_a3/react/capability_matcher.py` | `487830e8…`（Step 1 介面） | `fe33c3e6253da958…` | 實作 |
| `tests/test_react_engine.py` | （Step 1 版） | `2bcc0e676a69483a…` | 新增 21 測試 + §6 斷言移除 |

**0 個保護資產被修改。**

## 3. 實作內容（capability_matcher.py，430L）

- **14 候選完整性**：`CANDIDATE_IDS` 14 個不變（2 Skills + 11 Functions + `self_code_generation`）；`CANDIDATE_TYPE` 依 Frozen Schema `type` enum（`function/skill/codegen`）。
- **Frozen capability vocabulary L**（Q-C1.3）：`CAPABILITY_LEXICON` 13 個能力域（frequency_domain + 12 個工具域），中英關鍵詞；任何增刪需新批准（測試已釘死域集合）。
- **13 工具候選**（架構 §5.1/5.2 原始語義，規則引擎 §5.4）：
  - base：原始 task 經 L 偵測 D(task)；域覆蓋完整=5、部分=4、無關=0、無域=0。
  - G1 ≤1（僅 13 工具；觸發 = task 要求 13 工具無法提供的域）；G2 ≤1（state 缺前置鍵）；G3 ≤2（`VERIFIED_LEDGER` 未驗證）；G4 =0（audio_record 無 consent）；G5 =0（state 已有等價產物）。
  - `PROVIDED_DOMAIN_UNION` 不含 frequency_domain → T4 情境 13 工具全 G1。
- **SELF_WRITE_CODE — Option B**（08 §6 正式決策）：S0 base 0 / S2 base 2 / S3 base 3（=eligibility）；`gates=[]`、`final==base` 恆成立；`subgoal_type` 零分數輸入；`is_codegen_claim_mismatch(subgoal_type, state)` 純函數 = Q-C1.4 稽核旗標（LLM 宣稱 custom_algorithm 且 authoritative state ≠ S3）。
- **LLM 資料可信度**：`CapabilityMatcher` 簽名僅 `(task, state, function_registry, skill_registry)`——無 LLM payload/候選分數/subgoal_type 參數；`CandidateScore` 無 LLM 分數欄位（結構性測試驗證）。
- **安全邊界**：無 eval/exec/subprocess/動態 import；codegen 列 `current_execution_status="pending"`（CODEGEN_PENDING 由 executor 的凍結合約負責，Step 1 已驗收）。
- `VERIFIED_LEDGER`：13 工具全 True（P1-B 正式 evidence，read-only）；codegen 缺席 → verified=False（G3 對 codegen 不適用，Q-C1.1）。

## 4. 測試（`tests/test_react_engine.py` 新增 `TestS2AStep2CapabilityMatcher`，21 項）

授權 §4 十七項覆蓋全數對應：14 IDs 完整性(1) / G1–G5 規則(2, 5 測試) / Frozen L(3) / 原始 task 為 authoritative input(4) / S0(5) / S2(6) / S3(7) / S3 feasibility 不成立拒絕升級(8) / subgoal_type 不影響分數(9) / LLM 偽造分數無效(10) / codegen_claim_mismatch(11) / CodeGen gates=[](12) / final=base(13) / R2(a)(14) / R2(b) 結構+人工界線(15) / R2(c)(16) / SELF_WRITE_CODE 只回傳 CODEGEN_PENDING 路徑(17) + 全列 schema 形狀(附加)。

### 執行結果

| 範圍 | 結果 |
|---|---|
| Matcher 專屬（`tests/test_react_engine.py`） | **30 passed**（9 Step-1 smoke + 21 Step-2）/ 0 failed |
| 全量回歸（`pytest tests/`） | **102 passed / 3 skipped / 0 failed**（19.29s，0 warnings） |

## 5. 對照 84 collected 基線 + 3 skips 釐清

- collected：84 → **105**（84 既有 node ID 全數保留 + 21 新 Matcher 測試；無舊測試被移除）。
- passed：81 → **102**（81 既有全數仍通過 + 21 新全通過）。
- 3 skipped：**完全相同**的 3 個 node ID（`test_agent_llm_integration.py:47/84/111`），reason 相同（LLM 33549 不可達的條件式跳過）——環境性，非本階段引入。
- 保護資產 SHA（本階段前後）：設計 `401a44c7…`、Schema `ff0dc73e…`、架構 `2efa39fa…`、正式 evidence `11364fa4…`、Manifest `6210a11c…`、conftest `93274b41…`、Guard `c7c97ac8…`、Controller `59bcb68e…` —— **全數不變**；`evidence/` 41 檔零變動。

## 6. 需回報之單項測試修改（Step 1 過渡斷言）

`tests/test_react_engine.py::TestS2AStep1SkeletonSmoke::test_interfaces_raise_not_implemented` 原本斷言 `CapabilityMatcher.match()` 丟 `NotImplementedError`（Step 1 骨架狀態合約）。Step 2 授權明確要求實作該介面，此斷言必然失效。

**最小處理**：僅移除該測試中 matcher 的 3 行（`m = CapabilityMatcher(...)` + `pytest.raises` 塊），**其餘 3 個介面斷言（DecisionValidator / AdvancedAgent / ReactExecutor）一字未動**；75 個既有測試零修改；備份在 `backups/test_react_engine.py.pre-step2`。如使用者不同意此處理，可自備份還原該 3 行（但 Step 2 實作下該測試將 fail）。

## 7. Evidence 狀態

- 未啟動真實 LLM（33549 仍 UNREACHABLE，未嘗試恢復）。
- 未執行任何可能寫入 `evidence/` 的測試；`evidence/` 41 檔、SHA 不變。
- 未 git add/commit/push；A3 仍全部 untracked（HEAD `bd55b34`）。

## 8. 未做（依授權禁止範圍）

Parser / Executor / Logger 實作、官方 CLI 整合、舊 Controller 修改、Sandbox/CodeGen 執行器、任意生成程式碼執行、T1–T4。

## 9. 狀態

**Step 2 完成，等待使用者驗收。** 不得自行開始 Step 3（LLM Decision Parser）。
