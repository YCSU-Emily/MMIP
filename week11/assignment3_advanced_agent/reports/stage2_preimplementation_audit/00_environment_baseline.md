# 00 — Environment Baseline（Stage 2 Pre-Implementation Audit）

> 性質：純唯讀（SHA 計算、目錄盤點、git 狀態）。執行時間：2026-11-27。
> 未修改任何檔案、未執行 LLM/pytest、未 git 操作。

## 1. 設計文件

| 項 | 值 |
|---|---|
| 路徑 | `docs/phase1_react_engine_design.md` |
| SHA-256 | `401a44c78269605d83ed98a2d9bc1875c90df9c4b8e614182c6fbaf5f7897eac` |
| 比對 | ✅ 與批准前紀錄值一致 |

## 2. 關鍵保護資產 SHA（本次實測）

| 檔案 | SHA-256（前 16） | 狀態 |
|---|---|---|
| `docs/decision_record_schema.json`（FROZEN） | `ff0dc73ec710a244` | ✅ 不變 |
| `evidence/function_execution_evidence.json`（正式） | `11364fa4a7ada263` | ✅ 不變 |
| `phase3_benchmark/baseline/protected_files.sha256`（manifest） | `6210a11cec13886a` | ✅ 不變 |
| `tests/evidence_guard_impl.py`（Guard） | `c7c97ac8cda403ad` | ✅ 不變 |
| `tests/conftest.py` | `93274b41e6215ab5` | ✅ 不變（先前授權） |
| `erixnet_a3/agent_controller.py`（舊 Controller） | `59bcb68e0776a7e7` | ✅ 不變 |
| `erixnet_a3/function_registry.py` / `skill_registry.py` / `function_adapters.py` / `a2_compat.py` | 存在 | ✅ |

## 3. Manifest gate（repo 根執行）

`113 OK / 2 BAD / 115`——2 BAD = 先前授權的 `tests/conftest.py`、`tests/test_function_registry.py`。與批准前一致。

## 4. Evidence 盤點

- `evidence/` 檔案總數：**40**（含 p1b_agent_skill_test/、p1b1_audit/、p1b2_audit/、skill1/2_outputs/、正式 JSON、log、wav）。
- 正式 evidence 不變（§2）。`evidence/phase1_react_engine/` **尚不存在**（Stage 2 執行時建立）。

## 5. Git 狀態

- repo 根 `~/MMIP`，branch `main`，HEAD `bd55b34`（= 遠端 origin/main）。
- A3 整個目錄 untracked；A2 已同步。
- week10/week4 存在少量使用者其他作業的既有 tracked 修改（chroma db 等）——**非本專案產物，本次未觸及**。
- 本次稽核未執行任何 git 狀態變更。

## 6. 環境

- 專案 Python：`~/miniconda3/envs/mmipQuiz`（3.11.17）。
- pytest venv：`/home/emily/.hermes/cache/scratch/erixnet_pytest_venv`（pytest 9.2.0）。
- 兩 venv 皆有 `jsonschema 4.26.0`（本次 import 驗證成功；Q12 已批准沿用）。
- LLM 服務（33549, Qwen3.8-27B-UD-Q4_K_M）：**本次未呼叫**（唯讀約束）。

## 判定：PASS（環境基準建立，保護資產全部不變）
