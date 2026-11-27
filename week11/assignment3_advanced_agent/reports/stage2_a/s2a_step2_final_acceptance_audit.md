# Stage 2-A Step 2 — Final Read-only Acceptance Audit

> 性質：**唯讀**。未修改任何程式碼/測試/Evidence/Manifest/Guard/Controller；未重新執行測試（§C 只讀取 Step 2 已存檔之執行輸出與重算 SHA）；未 git add/commit/push（本次 git 指令全為 read-only：status/ls-files/check-ignore/rev-parse）。
> 稽核對象：`erixnet_a3/react/capability_matcher.py`（SHA `fe33c3e6…`）、`tests/test_react_engine.py`（SHA `2bcc0e67…`）、`reports/stage2_a/s2a_step2_capability_matcher_report.md`（SHA `79ec6b97…`）。

## A. Matcher 實作稽核（逐項對照 設計文件 / 07 / 08 / Step 2 report）

| # | 檢查項目 | 結果 | 證據（capability_matcher.py 行號，磁碟實物） |
|---|---|---|---|
| A1 | 14 Candidate IDs 完整 | **PASS** | L49–67 `CANDIDATE_IDS` = 2 Skills + 11 Functions + `self_code_generation`；順序未變；測試釘死 == Frozen Schema enum |
| A2 | Candidate type 符合 Frozen Schema | **PASS** | L71–86 `CANDIDATE_TYPE`；codegen 用 `"codegen"`（Schema L55 enum `function/skill/codegen`；Step 1 介面註解的 `self_code` 已修正為 Schema 值） |
| A3 | Frozen vocabulary L 完整且未自行增刪 | **PASS** | L93–140 共 13 域 = Q-C1.2 批准之初值（§10.2 頻率域種子 + 13 候選能力域標籤）；測試釘死域集合與關鍵詞樣本；docstring 明載「任何增刪需新批准」 |
| A4 | 13 候選 base 與 G1–G5 語義一致 | **PASS**（附 1 項已記錄近似，見 §E） | L310–365：base 依原始 task 域覆蓋（完整=5/部分=4/無關=0/無域=0，§5.1 方向一致、§5.4 規則引擎）；G1≤1/G2≤1/G3≤2/G4=0/G5=0 為硬性邊界（L209–210 `GATE_BOUNDS` + L352–354），邊界語義與 §5.2 逐字一致 |
| A5 | G1 僅適用既有 13 候選 | **PASS** | G1 只可能於 `_tool_row`（L326–330）加入；codegen 走 `_codegen_row`（gates 恆 `[]`）；觸發條件 = task 要求 13 工具無法提供之域（08 §6） |
| A6 | CodeGen 採用 Option B | **PASS** | L367–389 + L213 `_CODEGEN_BASE`：S0=0/S2=2/S3=3，S3=eligibility（08 §6 正式決策） |
| A7 | CodeGen gates=[] | **PASS** | L385 硬編碼 `gates=[]`；3 態全數測試（test_codegen_gates_empty_and_final_equals_base） |
| A8 | CodeGen final=base | **PASS** | L386 `final=base`；同上測試 |
| A9 | S0/S2/S3 判斷依據正確 | **PASS** | L284–291 `codegen_state`：D=∅→S0；gap≠∅→S3；否則 S2；與 07 §3 / 08 §4 定義逐字一致 |
| A10 | S3 feasibility 未簡化或繞過 | **PASS**（在已批准的 Option B 框架內） | Q-C1.6/08 §6 已將 §6.1 feasibility 併入 S3 定義（gap≠∅ 即最終 eligibility）；reason 含 named gap（§5.3(b)，L377–379）；R2(c) 由 authoritative final 硬驗證（test_r2c）；Phase 1 不執行任何代碼，無 bypass 面 |
| A11 | subgoal_type 不參與評分 | **PASS** | 建構簽名僅 `(task, state, function_registry, skill_registry)`（L249–255）；`match/_tool_row/_codegen_row` 來源無 `subgoal_type`（結構性測試）；唯一消費者 = mismatch flag |
| A12 | LLM 自報候選分數無效 | **PASS** | 無 LLM 輸入參數；`CandidateScore` 無 LLM 分數欄位（L226–237）；確定性測試（同輸入 → 同輸出） |
| A13 | codegen_claim_mismatch 正確 | **PASS** | L293–301：`subgoal_type=="custom_algorithm" ∧ authoritative state≠S3` → True（07 §4/Q-C1.4）；4 案例測試（S0/S2 宣稱→True；S3 宣稱→False；非宣稱→False） |
| A14 | SELF_WRITE_CODE 不產生/執行程式碼 | **PASS** | 模組無 eval/exec/subprocess/import_module/compile（靜態掃描測試）；codegen 列 `current_execution_status="pending"`（L394–395）；CODEGEN_PENDING 凍結契約屬 executor（Step 1 已驗收） |

## B. Step 1 測試修改稽核（`backups/test_react_engine.py.pre-step2` vs `tests/test_react_engine.py`，完整 diff 已取得）

**實際被移除的行（逐行）：**

```diff
     def test_interfaces_raise_not_implemented(self):
-        from erixnet_a3.react.capability_matcher import CapabilityMatcher
         from erixnet_a3.react.decision_logger import DecisionValidator
         from erixnet_a3.react.react_agent import AdvancedAgent
         from erixnet_a3.react.react_executor import ReactExecutor
 
-        m = CapabilityMatcher("t", {}, None, None)  # type: ignore[arg-type]
-        with pytest.raises(NotImplementedError):
-            m.match()
         with pytest.raises(NotImplementedError):
             DecisionValidator().validate({})
```

即：1 行 import + 1 個 AssertionError 塊共 3 行（Step 2 報告所述「3 行」即此塊；該塊為 Step 1 骨架狀態斷言，Matcher 實作後必然失效）。另新增 5 行說明註解（不影響斷言）。

| # | 檢查 | 結果 | 證據 |
|---|---|---|---|
| B1 | 只移除因 Matcher 實作而失效的過渡斷言 | **PASS** | 上述 diff 為唯一刪除；其餘 diff 全為新增行 |
| B2 | 沒有刪除其他 Step 1 測試 | **PASS** | 9 個 Step 1 smoke 全數存在（30-pass 輸出含全部 9 個 node ID） |
| B3 | 沒有降低任何測試斷言 | **PASS** | 未修改任何既有 assert 行；僅移除失效塊 + 新增 `import inspect`（L16） |
| B4 | 新測試正面驗證 Matcher 實際行為 | **PASS** | 21 個精確值測試：G1–G5 各態、S0/S2/S3 精確 base/final、R2(a)/(b)/(c)、Option B gates/final、mismatch 4 案例、14 列 schema 形狀 |
| B5 | 原有 75 個測試沒有修改 | **PASS** | Step 2 寫入僅限 `capability_matcher.py` + `tests/test_react_engine.py` + `reports/`；`git status`：week11 下 0 個 tracked 修改；75 個既有 node ID 全數出現於 Step 2 全量執行（72 passed + 3 環境 skip，與 Step 1 完全一致）；manifest 覆蓋之測試檔 SHA 不變（C 段） |

## C. 測試與保護資產（唯讀核對；未重跑測試）

| 項目 | 結果 | 證據 |
|---|---|---|
| 30 Matcher tests | **PASS** | Step 2 檔案域執行（存檔）：`30 passed in 0.30s`（9 Step-1 + 21 Step-2） |
| 102 passed / 3 skipped | **PASS** | Step 2 全量執行存檔：`102 passed, 3 skipped in 19.29s` |
| 105 collected | **PASS** | 存檔輸出中 PASSED/SKIPPED 列 = 105（84 既有 + 21 新） |
| 3 skips 與 LLM 33549 不可達一致 | **PASS** | 同 3 個 node ID（`test_agent_llm_integration.py:47/84/111`）、reason 逐字相同：`REAL LLM integration skipped: local LLM API http://127.0.0.1:33549 unreachable…` |
| 7 項保護 SHA 不變 | **PASS** | 重算（read-only）：設計 `401a44c7…`、Schema `ff0dc73e…`、架構 `2efa39fa…`、正式 evidence `11364fa4…`、Manifest `6210a11c…`、conftest `93274b41…`、Guard `c7c97ac8…`（＋Controller `59bcb68e…`）全數與基線一致 |
| evidence/ 41 檔零變動 | **PASS** | `find evidence -type f | wc -l` = 41（Step 1 快照後無增減） |
| 無 Git 操作 | **PASS** | HEAD `bd55b34766…` = origin/main 未變；`?? week11/assignment3_advanced_agent/erixnet_a3/react/` 確認 A3 仍 untracked；week11 下 0 個 tracked 修改；本次稽核僅用 read-only git 指令 |

## D. 設計偏差檢查

1. **已記錄近似（非違規）**：13 工具 base 採 §5.4 授權的規則引擎映射（域覆蓋完整=5、部分=4、無關/無域=0），§5.1 的 1/2/3 級僅可經 gate 硬邊界（G1/G2≤1、G3≤2）降達，不會作為 base 直接發出。此映射在 Step 2 報告 §3 已披露並由測試釘死；G1–G5 硬邊界與 R2(a)/(c) 為精確執行，未見任何為特定候選操縱評分。
2. **G3 現況不可達（預期）**：`VERIFIED_LEDGER` 13 工具全 True（P1-B 正式 evidence），G3 目前僅能以合成 ledger 測試觸及——符合設計（ledger 為唯讀歷史）。
3. 其餘 A1–A14、B1–B5、C 全項無偏差。

## E. 結論

- A 段 14 項：**14 PASS / 0 FAIL**
- B 段 5 項：**5 PASS / 0 FAIL**
- C 段 7 項：**7 PASS / 0 FAIL**
- 設計偏差：1 項已記錄近似（§D.1），0 項違規。

**建議：接受 Stage 2-A Step 2（CapabilityMatcher 實作）。**
