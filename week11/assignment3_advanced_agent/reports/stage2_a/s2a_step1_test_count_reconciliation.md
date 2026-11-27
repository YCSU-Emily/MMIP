# Stage 2-A Step 1 — 測試數量唯讀核對報告

> 性質：**唯讀**（未修改任何檔案；未啟動真實 LLM；未 git 操作）。
> 報告位置 `reports/stage2_a/` 不在 `evidence/` 下 → **不在 Evidence Guard 保護範圍**（Guard 只快照 `evidence/`），建立本報告不觸及 Guard 保護資產。

## 1. 基線紀錄（Step 1 前）

- 來源：`evidence/p1b2_audit/formal_pytest_output.txt`（P1-B.2 正式記錄）＋ `evidence/p1b2_audit/p1b2_guard_refactoring_report.md` L156/L209。
- 結語：`75 passed in 47.65s`——**0 skipped**（該輸出無任何 skip 記錄）→ 基線時點 LLM 33549 可達，3 個真實 LLM 測試當時**通過**。
- 基線時 A3 測試檔 = 現 11 檔 − `test_react_engine.py`（Step 1 新建）= 10 檔。

## 2. 目前 collection（`pytest tests/ --collect-only -q`，只收集不執行）

**84 tests collected** = 75 既有 + 9 新增（`tests/test_react_engine.py`，唯一新測試檔）。無 collection error。

## 3. 新增 9 個 smoke tests（`pytest tests/test_react_engine.py -v`：9/9 PASSED）

| # | node ID（`tests/test_react_engine.py::TestS2AStep1SkeletonSmoke::`） | 狀態 |
|---|---|---|
| 1 | `test_subpackage_imports` | PASSED |
| 2 | `test_public_exports_present` | PASSED |
| 3 | `test_design_section1_q10_path_alias` | PASSED |
| 4 | `test_candidate_id_enum_alignment` | PASSED |
| 5 | `test_config_defaults_match_design_section0` | PASSED |
| 6 | `test_codegen_pending_frozen_contract` | PASSED |
| 7 | `test_candidate_score_shape` | PASSED |
| 8 | `test_interfaces_raise_not_implemented` | PASSED |
| 9 | `test_no_generated_code_execution_path` | PASSED |

## 4. 既有 75 個測試的收集與狀態（`pytest tests/ -v -rs`，逐 node ID 解析）

**75 個既有 node ID 全數被收集，0 個缺失、0 個 failed/error**：72 PASSED + 3 SKIPPED。

按檔分佈（既有 75）：

| 測試檔 | 數量 | 狀態 |
|---|---|---|
| `test_skill2_geometry.py` | 19 | 19 PASSED |
| `test_function_registry.py` | 15 | 15 PASSED |
| `test_skill_registry.py` | 13 | 13 PASSED |
| `test_agent_controller.py` | 12 | 12 PASSED |
| `test_skill1_quality.py` | 12 | 12 PASSED |
| `test_agent_llm_integration.py` | 3 | **3 SKIPPED** |
| `test_evidence_integrity_guard.py` | 1 | 1 PASSED |
| 合計 | **75** | 72 PASSED / 3 SKIPPED |

## 5. 舊測試未被修改/未被跳過（除環境 skip）的證據

1. **manifest SHA（6 檔）**：`conftest.py`、`tests/__init__.py`、`test_function_registry.py`、`test_skill1_quality.py`、`test_skill2_geometry.py`、`test_skill_registry.py` 全數在保護 manifest 內，Step 1 前後 manifest gate 皆 113 OK（SHA 未變）。
2. **紀錄基線 SHA（2 檔）**：`evidence_guard_impl.py` = `c7c97ac8…`、`test_evidence_integrity_guard.py` = `bf791f0e…`——與 P1-B.2 審計紀錄值一致。
3. **無基線 SHA 紀錄的 2 檔**（如實聲明）：`test_agent_controller.py`（現值 `a37159bb…`）、`test_agent_llm_integration.py`（現值 `cfd5a23f…`）無 manifest/紀錄基線可對。未修改依據：Step 1 工具級寫入記錄僅 6 個新路徑（5 模組 + 1 新測試檔 + 1 快照），從未開啟任何既有檔案寫入；且其收集 node ID 數（12/3）與檔內容測試定義一致、全數正常執行。
4. **算術閉合**：84 collected − 9 new = 75 = 基線數；新測試僅存在於唯一新檔 → 既有 node ID 集合完整。
5. **斷言/skip 條件未動**：既有測試檔零修改（上述 1–3）→ 斷言與 skip 條件原樣。

## 6. 3 個 skipped 的來源

| node ID | skip 位置 | reason（原文） | 存在於原始基線？ |
|---|---|---|---|
| `test_agent_llm_integration.py::test_real_llm_skill_a_selection_and_execution` | L47 | `REAL LLM integration skipped: local LLM API http://127.0.0.1:33549 unreachable (use scripts/run_p1b_skill_tests.py for the official P1-B evidence run)` | 是——基線 75 passed / 0 skipped 即含此 3 項（基線時 LLM 可達 → PASSED） |
| `…::test_real_llm_skill_b_selection_and_execution` | L84 | 同上 | 是（同上） |
| `…::test_real_llm_execution_failure_reported_honestly` | L111 | 同上 | 是（同上） |

skip 為**測試內建的環境條件式跳過**（LLM 不可達時設計為 skip 而非 fail）；Step 1 時點 LLM 33549 不可達（curl 000 實測）→ 由基線的 PASSED 轉為 SKIPPED。**此為環境狀態差異，非測試移除/降級/代碼回歸。**

## 7. 75 + 9 與 81 passed / 3 skipped 的差異解釋

```
基線:            75 passed + 0 skipped = 75 總數（LLM 可達，3 LLM 測試 PASSED）
Step 1 新增:      +9 smoke（test_react_engine.py，全 PASSED）
現在總數:         75 + 9 = 84 = 81 passed + 3 skipped ✓
其中:
  既有 75 → 72 PASSED + 3 SKIPPED（LLM 33549 目前不可達 → 環境性 skip）
  新增  9 →  9 PASSED
  81 = 72 + 9 ✓
```

**差異完全由「LLM 服務 33549 在 Step 1 時點不可達」解釋**；無任何既有測試被移除、未收集、降斷言或代碼性失敗。

## 8. SHA 與保護狀態

- 本報告：`reports/stage2_a/s2a_reconcile…`（SHA 見文末核對行，寫入後計算）。
- 保護資產（本次核對前後未變）：設計 `401a44c7…`、Schema `ff0dc73e…`、正式 evidence `11364fa4…`、Manifest `6210a11c…`、conftest `93274b41…`、Guard `c7c97ac8…`、Controller `59bcb68e…`。
- `evidence/` 零新增/零變動（本步驟唯一寫入 = 本報告於 `reports/`）。
- 詳細逐行結果存於 scratch（非 repo）：`s2a_reconcile_full.txt` / `s2a_reconcile_smoke.txt`。

## 結論

**PASS**——數字全部閉合（84 = 75+9；81 = 72+9；3 skip = 環境性、來源明確、基線存在）；既有 75 測試全數保留且未修改；**零回歸成立（代碼層），惟「81 passed」不等於基線「75 passed」的直接對等——3 項差異為 LLM 服務狀態所致，待 LLM 恢復後該 3 項應回到 PASSED（屆期應見 84 passed / 0 skipped）**。
