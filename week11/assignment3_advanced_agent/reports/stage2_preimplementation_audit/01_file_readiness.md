# 01 — Audit A：Stage 2 實作檔案可行性（9 檔 + 1 目錄）

> 方法：路徑存在性檢查 + AST 靜態分析（import 圖、符號存在性）。未執行任何 module import、未改任何檔案。
> 依據：設計文件 §11 清單（不更改）。

## 1. 路徑衝突（實測：全數 free）

| # | 預定路徑 | 現存？ |
|---|---|---|
| 1 | `erixnet_a3/react/__init__.py` | 不存在（`erixnet_a3/react/` 整個目錄不存在） |
| 2 | `erixnet_a3/react/capability_matcher.py` | 不存在 |
| 3 | `erixnet_a3/react/react_executor.py` | 不存在 |
| 4 | `erixnet_a3/react/react_agent.py` | 不存在 |
| 5 | `erixnet_a3/react/decision_logger.py` | 不存在 |
| 6 | `scripts/run_erixnet_agent.py` | 不存在 |
| 7 | `scripts/run_p1_react_real.py` | 不存在 |
| 8 | `tests/test_react_capability_matcher.py` | 不存在 |
| 9 | `tests/test_react_engine.py` | 不存在 |
| 10 | `evidence/phase1_react_engine/`（執行時） | 不存在 |

**無任何路徑與現有檔案衝突。** `tests/` 為 package（有 `__init__.py`），新增 `test_react_*.py` 會被 pytest 自動收集（與現有 8 個測試檔同模式）。

## 2. 所需 import 存在性（AST 確認）

| 新模組 | 所需既有符號 | AST 確認 |
|---|---|---|
| capability_matcher | `FunctionRegistry`、`get_registry`、`FunctionEntry`（function_registry）；`SkillRegistry`（skill_registry）；`a2_compat.ensure_a2_path` | ✅ 全存在 |
| react_executor | `SkillExecutor`、`LocalLLMClient`（agent_controller）；`FunctionRegistry` | ✅ 全存在 |
| decision_logger | `jsonschema.Draft7Validator`（第三方，4.26.0 兩 venv 皆在，本次 import 驗證成功）；Frozen Schema 檔（存在） | ✅ |
| react_agent | 上述三者 + `ScriptedLLMClient`（測試注入用，agent_controller 內存在） | ✅ |
| run_erixnet_agent.py（CLI） | `erixnet_a3.react.advanced_agent`（新增子套件自帶）；`argparse`（stdlib） | ✅ |

**無新增 dependency**（jsonschema 為既有；cv2/numpy/whisper/espeak 為既有套件早已依賴）。

## 3. Registry 重用

- `FunctionRegistry`（11 Functions，`snapshot()`/`call()`）→ 候選資料源 + function 執行器，**唯讀重用**。
- `SkillRegistry`（2 Skills）+ `SkillExecutor`（subprocess 執行）→ 候選資料源 + skill 執行器，**唯讀重用**。
- `FunctionRegistry.call` 已含例外捕獲與 status 正規化（ok/error/HARDWARE_UNAVAILABLE）→ 無需另建錯誤層。

## 4. 循環 import 風險（AST 圖 + 預定邊）

既有邊：`agent_controller → {erixnet_a3(pkg), skill_registry}`；`function_registry → {erixnet_a3(pkg)}`；`skill_registry → {erixnet_a3(pkg)}`；`a2_compat → {}`。
`erixnet_a3/__init__.py` 僅 docstring + `__version__`（**零 import**）→ package 邊不成環。
預定新邊：`react.* → {agent_controller, skill_registry, function_registry, a2_compat, jsonschema}`（單向，無回邊）。
**AST 環檢測結果：NONE。** 新子套件只進不出，舊模組完全不 import `react/`。

## 5. 與既有 Controller 的衝突 / 公開 API 影響

- `agent_controller.py` **零修改**；舊入口（P1-B driver + 15 測試）不變。
- `erixnet_a3/__init__.py` **零修改**；新公開表面僅為 `erixnet_a3.react.*` 與 2 個新 script，無名稱與現有符號衝突（AST 確認現無 `react` 子套件、無 `run_react_task` 符號）。
- 共享組件以 import 重用（不複製）→ 行為單一來源。

## 6. 判定

**PASS**——9 檔 + 1 目錄全部可建立；無路徑衝突、無循環 import、無新增 dependency、無 API 衝突、舊 Controller 不受影響。
（註：`reports/stage2_preimplementation_audit/` 為本稽核自身產物目錄，已建立，屬稽核交付件，不屬 Stage 2 實作清單。）
