# P1-B.2 Guard Refactoring Report

Date: 2026-11-27 (CST) | Task: fixture 唯一性修復（方案 B：impl 搬移至非收集 module）
Author: Hermes Agent | Status: **PASS**（所有階段通過）

## A. BEFORE / AFTER SHA-256

| 檔案 | BEFORE | AFTER |
|---|---|---|
| `tests/evidence_guard_impl.py` | （新增） | `c7c97ac8cda403ad54c3ce5298e6875c313f8271888505e92922e7757d04847d` |
| `tests/test_evidence_integrity_guard.py` | `926d7291ffa41abc5fbedd6181b5b93873a8343dd8ce7bb4c484ac1385e9240b` | `bf791f0e1bf25da8803e2c0a1b273fa195c8ab8b4b24ff3b8480e01350b517dc` |
| `tests/conftest.py` | `d0404b5e0e4772034a4f3426da91b9d58125e654bae6812bac4577f9375da5ba` | `93274b41e6215ab56e56f1cd776d37d4ce96d6b8c6ddca04875cb1ffdc55892e` |

備份（逐位元組可還原，SHA 與 BEFORE 一致）：
- `evidence/p1b2_audit/backup/conftest.py.before_p1b2`
- `evidence/p1b2_audit/backup/test_evidence_integrity_guard.py.before_p1b2`

## B. 完整 Diff

### tests/conftest.py（僅替換檔尾 import 區塊）
```diff
@@ -89,9 +89,12 @@
         capture_output=True, text=True, cwd=str(A3_ROOT), timeout=300)
 
 
-# P1-B.1: register the session-scoped evidence integrity guard for the
-# whole tests/ tree so the snapshot is taken at pytest session start.
-# Fixture implementation stays in tests/test_evidence_integrity_guard.py.
-from tests.test_evidence_integrity_guard import (  # noqa: F401
+# P1-B.1/P1-B.2: register the session-scoped evidence integrity guard
+# for the whole tests/ tree so the snapshot is taken at pytest session
+# start. The implementation lives in tests/evidence_guard_impl.py, a
+# NON-TEST module pytest never collects (so it auto-registers nowhere);
+# this conftest import is therefore the ONLY fixture registration:
+# exactly one session snapshot and one teardown comparison per session.
+from tests.evidence_guard_impl import (  # noqa: F401
     evidence_integrity_guard,
 )
```
前 89 行與 P1-B.1 狀態逐字一致（`head -89 | diff` 驗證通過）；`timeout=300` 保留。

### tests/test_evidence_integrity_guard.py（移除 fixture 與 helper，保留 sanity test）
```diff
@@ -1,72 +1,15 @@
-"""P1-B.1 Evidence Integrity Guard (session-scoped).
+"""P1-B.2: Evidence Integrity Guard test module (sanity test only).
 
-Responsibility (per authorization): DETECT integrity changes to the
-FORMAL evidence directory during a pytest session — new, removed or
-modified files — and fail the suite with the concrete diff.
+The ``evidence_integrity_guard`` fixture is NOT defined here anymore.
+It lives in ``tests/evidence_guard_impl.py`` (a non-test module that
+pytest never collects, so it auto-registers nowhere) and is registered
+exactly once — by ``tests/conftest.py`` — as the session-scoped
+autouse guard for the whole tests/ tree.
 
-Explicit non-goals (per authorization):
-* This guard does NOT auto-restore evidence.
-* This guard does NOT auto-overwrite any formal evidence.
-* This guard does NOT claim to block all possible file writes; its
-  responsibility is to detect integrity changes and report them.
-
-The snapshot is taken at session start and compared at session end, so
-only writes that happen DURING the pytest session are flagged. Manual,
-out-of-session evidence maintenance (e.g. the explicit evidence
-generation script) is outside this check by design.
+This module keeps only the original sanity test, assertions unchanged.
 """
 
-import hashlib
-from pathlib import Path
-
-import pytest
-
-A3_ROOT = Path(__file__).resolve().parent.parent
-EVIDENCE_DIR = A3_ROOT / "evidence"
-
-
-def _evidence_hashes() -> dict:
-    """Map of relative path -> sha256 for every file under evidence/."""
-    out = {}
-    if not EVIDENCE_DIR.is_dir():
-        return out
-    for p in sorted(EVIDENCE_DIR.rglob("*")):
-        if p.is_file():
-            rel = p.relative_to(A3_ROOT).as_posix()
-            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
-    return out
-
-
-def _format_diff(before: dict, after: dict) -> str:
-    lines = ["formal evidence (evidence/) was modified during the pytest session:"]
-    modified = sorted(
-        k for k in after if k in before and before[k] != after[k])
-    added = sorted(set(after) - set(before))
-    removed = sorted(set(before) - set(after))
-    for k in modified:
-        lines.append("  MODIFIED: %s (before=%s after=%s)"
-                     % (k, before[k][:16], after[k][:16]))
-    for k in added:
-        lines.append("  ADDED:    %s" % k)
-    for k in removed:
-        lines.append("  REMOVED:  %s" % k)
-    if not (modified or added or removed):
-        lines.append("  (no difference found — should not happen)")
-    lines.append("Formal evidence must be maintained ONLY by the explicit "
-                 "evidence generation script (scripts/"
-                 "update_function_execution_evidence.py), never by tests. "
-                 "This guard detects changes; it does not restore them.")
-    return "\n".join(lines)
-
-
-@pytest.fixture(scope="session", autouse=True)
-def evidence_integrity_guard():
-    """Snapshot evidence/ at session start; assert unchanged at end."""
-    before = _evidence_hashes()
-    yield
-    after = _evidence_hashes()
-    if before != after:
-        pytest.fail(_format_diff(before, after))
+from tests.evidence_guard_impl import EVIDENCE_DIR, _evidence_hashes
 
 
 def test_guard_snapshot_sane():
```
`test_guard_snapshot_sane` 函數體（3 個 assertion）**逐字保留**，僅改為從 impl module import 所需常數/函數（§5 允許的最小必要引用調整）。

### tests/evidence_guard_impl.py（新增）
完整內容見檔案（SHA `c7c97ac8…`）：原始 docstring（新增 module 位置說明段）+ `hashlib`/`pathlib`/`pytest` imports + `A3_ROOT`/`EVIDENCE_DIR` 路徑解析 + `_evidence_hashes()` + `_format_diff()` + fixture，全部逐字搬移（見 §C）。

## C. Guard 實作保留檢查（逐項）

| 項目 | 保留狀態 |
|---|---|
| fixture 名稱 `evidence_integrity_guard` | ✅ 逐字保留（impl L72） |
| `scope="session"` / `autouse=True` | ✅ 逐字保留；實測 marker：`scope: session, autouse: True` |
| snapshot 建立方式（`_evidence_hashes`，session 開始） | ✅ 函數逐字搬移；建立時機未變（fixture setup） |
| SHA-256 計算方式（`hashlib.sha256(p.read_bytes())`） | ✅ 逐字搬移 |
| 監控範圍（`evidence/` 全部檔案，`rglob("*")`） | ✅ 逐字搬移，未排除任何檔案 |
| ADDED / REMOVED / MODIFIED 判斷（set diff） | ✅ 逐字搬移 |
| teardown 驗證（`before != after` → `pytest.fail`） | ✅ 逐字搬移 |
| 錯誤訊息格式（`_format_diff` 全行） | ✅ 逐字搬移 |
| 例外處理（`if not EVIDENCE_DIR.is_dir(): return out`） | ✅ 逐字搬移 |
| 路徑解析（`Path(__file__).resolve().parent.parent`；新檔同處 tests/，解析結果相同 = A3 root） | ✅ 逐字搬移 |
| 功能語意 | ✅ 零變更；未順手修復任何其他問題（本輪無發現） |

唯一允許的調整：無（连 import 都與原檔相同，`A3_ROOT` 解析因同目錄而保持等效）。

## D. Fixture 唯一性驗證（實測，非推論）

專案外診斷 plugin（`/home/emily/.hermes/cache/scratch/guard_diag_plugin.py`，`pytest_fixture_setup` hook，return None 不改變行為）+ 完整 suite：

```
[GUARD-DIAG] TOTAL evidence_integrity_guard setups this session: 1
[GUARD-DIAG]   #1 base=tests
============================== 75 passed in 48.09s ==============================
```

| §8 預期項目 | 預期 | 實測 |
|---|---|---|
| fixture 定義 | 1 | 1（僅 `tests/evidence_guard_impl.py:72`，grep 證實） |
| 註冊入口 | tests/conftest.py | base=tests ✅ |
| setup 次數 | 1 | **1**（P1-B.1 重構前為 2）✅ |
| scope | session | session ✅ |
| autouse | True | True ✅ |
| snapshot 建立次數 | 1 | 1（setup=1）✅ |
| teardown 比較次數 | 1 | 1 ✅ |
| test_guard_snapshot_sane | PASS | PASS（使用 conftest 提供的唯一 session fixture，無 module-level shadow）✅ |

## E. Session-start 負向 Probe

Probe 位置：**專案外 scratch**（`/home/emily/.hermes/cache/scratch/p1b2_probe/`，conftest + 單一 probe test；執行後全數刪除，repo 零新增）。
機制：probe 目錄為 pytest 第一個參數 → probe 是 **session 第一個測試**（輸出 L8，[1%]，先於所有 A3 測試）；scratch conftest 從 A3 唯一實作 `tests.evidence_guard_impl` import 同一 fixture（無重複實作）→ session 開始時即建立 snapshot；probe test body 寫入唯一暫存檔 `evidence/p1b1_session_probe_20261127_013644_68492d_TMP`；session teardown 比較。

完整輸出：`evidence/p1b2_audit/probe_run_output.txt`（SHA `6128015ca40e98976cbb7a8551d4581b78dc19202bfbea7fa1bd4229eb8bfba0`）

```
[GUARD-DIAG] TOTAL evidence_integrity_guard setups this session: 2
[GUARD-DIAG]   #1 base=.hermes/cache/scratch/p1b2_probe        ← probe（第一測試）觸發，session start
[GUARD-DIAG]   #2 base=MMIP/week11/assignment3_advanced_agent/tests
E   Failed: formal evidence (evidence/) was modified during the pytest session:
E     ADDED:    evidence/p1b1_session_probe_20261127_013644_68492d_TMP
ERROR tests/test_skill_registry.py::test_missing_skills_dir - Failed: formal ...
======================== 76 passed, 1 error in 49.21s =========================
pytest exit code: 1
```

- Guard 於 session teardown 偵測到新增檔案 ✅（ADDED 訊息與預期格式一致）
- 預期 teardown ERROR 出現；**此為診斷結果，非正式套件失敗，不宣稱 probe 為正式測試通過** ✅
- 說明：此診斷 session 有 2 個實例（scratch 樹 1 + A3 樹 1），屬診斷架構產物（scratch conftest 僅存在於專案外）；**repo 內的正式 session 實測為 1 個實例（§D）**。A3 樹實例的 snapshot 在第一個 A3 測試時建立（已含 probe 檔）故不標記；偵測來自 probe 樹實例——proof by contradiction：snapshot 建於 probe 寫入之前（probe 是 session 第一測試）⇒ session-start 語義成立。

## F. Probe 清理結果

- probe test + scratch conftest 目錄：已刪除（scratch 外）
- `evidence/p1b1_session_probe_20261127_013644_68492d_TMP`：已刪除
- 逐檔 SHA 比對（pre-probe snapshot 35 檔 vs 清理後 37 檔）：
  - modified: **NONE**
  - added: 僅本輪審計新增 2 檔（`p1b2_audit/evidence_snapshot_pre_probe.json`、`p1b2_audit/probe_run_output.txt`，snapshot 記錄後產生）
  - removed: **NONE**
  - 排除審計新檔後真實差異：**NONE**
- 正式 evidence JSON SHA：`11364fa4…` 不變 ✅
- baseline manifest SHA：`6210a11c…` 不變 ✅

## G. 正式 pytest（probe 清理後）

完整輸出：`evidence/p1b2_audit/formal_pytest_output.txt`（SHA `21dfc3ef4fe74da026ddc315b9927b4bcf500c23802e743c361ebbb71356d184`）

```
============================== 75 passed in 47.65s ==============================
pytest exit code: 0
[GUARD-DIAG] TOTAL evidence_integrity_guard setups this session: 1
[GUARD-DIAG]   #1 base=tests
tests/test_evidence_integrity_guard.py::test_guard_snapshot_sane PASSED [ 21%]
warnings: 0
```

| 驗收項 | 預期 | 實測 |
|---|---|---|
| passed / failed / errors / warnings | 75 / 0 / 0 / 0 | **75 / 0 / 0 / 0** ✅ |
| Guard setup | 1 次 | 1 次（base=tests）✅ |
| test_guard_snapshot_sane | PASS | PASS ✅ |
| 正式 evidence SHA 不變 | 11364fa4… | 不變 ✅ |
| manifest SHA 不變 | 6210a11c… | 不變 ✅ |

## H. Evidence SHA

| 時間點 | `evidence/function_execution_evidence.json` |
|---|---|
| P1-B.2 修改前 | `11364fa4a7ada263c461c4cde31164c30cc9f9a85a90c5887a0eb132c8b3ba24` |
| 修改後（§7 後） | 同左 |
| probe run 前 | 同左 |
| probe run 後（清理後） | 同左 |
| 正式 pytest 後 | 同左 |

五個時間點全部一致。

## I. Baseline Manifest

- manifest SHA 修改前：`6210a11cec13886a4cbc6b32648cb9875a13b09d64936ed449ff5d9f5473871d`
- manifest SHA 修改後：`6210a11cec13886a4cbc6b32648cb9875a13b09d64936ed449ff5d9f5473871d`（**未修改**）
- 狀態（before = after，本輪零狀態變更）：**113 OK / 2 BAD / 115**
- BAD 清單（皆為先前授權變更，如實呈現）：
  - `week11/assignment3_advanced_agent/tests/conftest.py`（P1-B.1 授權修改；manifest 記錄 `75397795…`，現值 `93274b41…`）
  - `week11/assignment3_advanced_agent/tests/test_function_registry.py`（P1-B.1 授權修改；manifest 記錄 `2206dcb6…`，現值 `c62fdba4…`）
- `tests/evidence_guard_impl.py` 與 `tests/test_evidence_integrity_guard.py` 不在 manifest 中（新檔/未保護）。
- manifest 未更新（未授權）。

## J. Git 狀態

- branch: `main`；A3 目錄全部 **untracked**（`?? week11/assignment3_advanced_agent/`）→ `git diff -- tests/conftest.py` 與 `git diff -- tests/test_evidence_integrity_guard.py` 輸出為空（無 tracked 變更）。
- `git diff --check`：exit 0。
- `git diff --stat`：僅 6 個**先前已存在**的 week4/week10 二進位檔變更（本輪未觸及）。
- A3 樹 01:28 後變動檔案盤點（排除 `__pycache__` 與 `evidence/p1b2_audit/`）：
  - 批准範圍內：`tests/conftest.py`、`tests/evidence_guard_impl.py`、`tests/test_evidence_integrity_guard.py`（3 個目標檔案）
  - 測試產物（測試設計內）：`workspace/output/pytest/<run_id>/…`（3 次完整 suite 的 out_dir 產物）、`.pytest_cache/`
  - **無任何其他檔案變動**
- git add / commit / push：未執行。

## K. 最終判定

## **PASS**

所有階段（§7 靜態 10/10、§8 唯一性實測 1 setup、§9 probe 偵測 ADDED、§10 清理零差異、§11 正式 75/0/0/0、§12 範圍稽核）全部通過。
Evidence Integrity Guard 現為整個 pytest session **唯一**的 session-scoped autouse fixture，註冊入口僅 `tests/conftest.py`，實作僅 `tests/evidence_guard_impl.py`，並已以負向 probe 證明自 session start（第一測試之前）開始監控。

**完成後停止，等待人工審核。未開始 Phase 2。**
