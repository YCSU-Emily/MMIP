# Phase 1 — ReAct 14-Candidate Engine：最終設計（Stage 1 收口版）

> 狀態：設計文件（Stage 2 實作前最終批准依據）。本文件不授權任何實作。
> 日期：2026-11-27。專案：`week11/assignment3_advanced_agent/`。
> 保護約束：不修改 `docs/decision_record_schema.json`（FROZEN, SHA `ff0dc73ec710a2445111c0f70b70ab0ae9f5142144c0d185f1cb4097fc6b4ac7`）、
> 不修改 2 Skills / 11 Functions / A2 / P1-B Guard / `tests/conftest.py` / 既有正式 evidence / manifest；不 git add/commit/push。
> 本文件為**新增**文件（Stage 1 設計提案的收口版），不改任何既有檔案。

---

## 0. 參數總表（已定案）

| 參數 | 值 | 來源 |
|---|---|---|
| max_rounds | 12 | Q1 / 架構文件 §5.3 |
| 每輪 LLM 呼叫上限 | 3（attempt 1 + ≤2 修復） | 既定設計 |
| 任一轮 3 次全敗 | task 立即中斷 `llm_invalid_exhausted` | 既定設計（撤銷「連續 2 輪」表述） |
| 全域 LLM 呼叫預算 | 40/task | Q13 批准 |
| Skill subprocess timeout | 300s（沿用 `SKILL_TIMEOUT_S`） | 既有 |
| SELF_WRITE_CODE 被選 | CODEGEN_PENDING 終止，不生成不執行 | Q5 採納 |
| 正式 Schema 驗證 | 既有 `jsonschema 4.26.0`（兩 venv 皆在，不裝新套件） | Q12 批准 |
| 真實 LLM 正式證據 | pytest 外獨立 driver | Q6 採納 |
| 正式入口 | `erixnet_a3.react.advanced_agent.run_react_task()` + `scripts/run_erixnet_agent.py` | Q10 批准 |

## 1. 最終架構圖（正式入口整合）

**現狀事實**：A3 無既有 CLI/應用程式入口；`AgentController.run_task()` 僅被 pytest 與
`scripts/run_p1b_skill_tests.py` 呼叫。A2 `src/main.py` 屬 A2 凍結範圍，與 A3 無關。
→ 正式入口以**新增**方式建立，舊 Controller 與 15 個既有測試原樣保留。

```
【正式使用者入口（新增）】
$ python scripts/run_erixnet_agent.py --task "..." [--input <img>] [--out-dir <dir>]
        │
        ▼
erixnet_a3.react.advanced_agent.run_react_task(task, assets, llm_cfg)   ← 正式公開 facade
        │
        ▼
AdvancedAgent（ReAct 主迴圈，每輪 14 候選）
   ├─ CapabilityMatcher      客觀分數 base/gates/final + 4 狀態欄位（決定性）
   ├─ PromptAssembler        14 候選完整表 + state + 協定；發送前自檢（14 unique ids）
   ├─ LLM 決策               嚴格 JSON；失敗回灌 ≤2 次修復
   ├─ RecordBuilder          LLM 輸出 + matcher 客觀資料 → 正式紀錄（見 §3 mapping）
   ├─ Validator              jsonschema(Draft7, Frozen 檔) + R1–R4（見 §7）
   ├─ ReactExecutor          function→FunctionRegistry.call｜skill→SkillExecutor
   │                         self_code→CODEGEN_PENDING stub｜null→finish
   └─ DecisionLogger         驗證通過才寫 JSONL；raw_llm_content 全文保留

【P1-B 相容入口（原樣，零修改）】
scripts/run_p1b_skill_tests.py → AgentController.run_task()（2-Skill 管線）

【共享組件（唯讀 import 重用，零複製）】
LocalLLMClient / ScriptedLLMClient / SkillRegistry / SkillExecutor /
FunctionRegistry / a2_compat
```

## 2. 14 候選 Registry 與 Runtime/Historical 狀態

候選來源（全數真實 Registry，零硬編碼）：2 Skills（`SkillRegistry`）、11 Functions
（`FunctionRegistry.snapshot()`，含 input/output schema 與 A2 來源行號）、
`self_code_generation`（固定候選，Phase 1 邊界聲明）。

**四狀態欄位（每候選每輪，matcher 計算）**：

| 欄位 | 來源 | 語意 |
|---|---|---|
| `historical_execution_verified` | **唯讀** ledger：`evidence/function_registry_list.json`（11F `method: real_execution`）＋ P1-B/Phase 2 真實執行 evidence 路徑（2S）；codegen 恒 false | 歷史真實執行證據（不隨 runtime 變動） |
| `runtime_importable` | 執行時 live 檢查 | 本進程可載入 |
| `runtime_available` | importable ∧ 前置產物在 state ∧ consent OK | 本輪可執行 |
| `current_execution_status` | 本輪執行後寫回 | pending / success / error / refused / codegen_pending / not_executed |

**Frozen Schema 對應（不改 Schema）**：
- `candidates[].verified` := `historical_execution_verified`（與 `mark_verified` 語意一致）。
- `candidates[].reason` := 客觀分數/可用性原因（明確區分「歷史已驗證」與「本輪不可用原因」）。
- per-candidate 額外屬性 `runtime_status`（Schema 允許，見 §7.0）：載 4 欄位。
- `evidence/function_registry_list.json` 全程唯讀。

## 3. LLM Output → Frozen Decision Record 轉換（明確 mapping）

### 3.1 LLM 每輪輸出（協定 JSON，`message.content` 唯一來源）

```json
{
  "subgoal": "...",
  "subgoal_type": "<15 枚舉之一>",
  "candidate_considerations": [
    {"id": "<14 枚舉之一>", "considered": true,
     "applicability": "<≤30 字簡短適用性判斷>",
     "unavailable_reason": "<客觀原因 | null>"}
  ],
  "chosen": "<14 枚舉之一 | null>",
  "confidence": "high|medium|low",
  "args": {"...": "字面量 或 \"$state_key\""},
  "tie_break": "string|null",
  "self_code_justification": "string|null",
  "self_code_gap": {"capability": "...", "gap_statement": "..."},
  "decision_reason": "<≤80 字簡短可稽核決策理由>"
}
```

### 3.2 逐欄位 mapping 表（LLM 輸出 → 正式 JSONL 紀錄）

| LLM 輸出欄位 | 正式紀錄位置 | 寫入規則 |
|---|---|---|
| `subgoal` | `task.subgoal` | 逐字（verbatim） |
| `subgoal_type` | `task.subgoal_type` | 逐字；jsonschema 15 枚舉校驗 |
| （LLM 無此欄位） | `task.original` | 引擎填入原始使用者任務（每輪重複，schema 要求） |
| （LLM 無此欄位） | `task_id` / `round` / `timestamp` / `state` | 引擎生成（ISO8601 +08:00；state = 真實 state，`known` 只寫 key+type+summary） |
| （**LLM 不得產生候選資料**） | `candidates[14]` | **完全由 CapabilityMatcher 產生**：`id/type/verified/base/gates/final/reason` 與額外 `runtime_status` 皆取自 matcher 客觀輸出。**LLM 回傳的任何候選分數、可用性、候選清單一律不採信、不寫入 frozen 欄位** |
| `candidate_considerations` | root 額外屬性 `candidate_considerations` | 逐字（解析後結構）；先過 R3 驗證（14 項 1:1、applicability 非空、matcher 標不可用者 unavailable_reason 非空）；**缺失或不合格 = 該輪 invalid**（不代補） |
| `chosen` | `decision.chosen` | 逐字；14 枚舉或 null（finish） |
| `confidence` | `decision.confidence` | 逐字（high/medium/low） |
| `args` | `decision.args` | 逐字（保留 `$ref` 原樣） |
| （引擎計算） | `decision.args_resolved`（額外屬性） | `$ref` 解析後的實際參數（稽核用；解析失敗 = invalid，不落盤） |
| `tie_break` | `decision.tie_break` | 逐字（string/null） |
| `self_code_justification` | `decision.self_code_justification` | 逐字；R2 條件驗證 |
| `self_code_gap` | `decision.self_code_gap`（額外屬性） | 逐字；R2-(b) 結構驗證 |
| `decision_reason` | `decision.decision_reason`（額外屬性） | 逐字（簡短可稽核；非隱藏推理） |
| （LLM 無此欄位） | `outcome.status/summary/artifacts/duration_s` | **只來自真實執行結果**（executor 回傳）；禁止預填、禁止取自 LLM |
| （原始模型輸出） | `raw_llm_content`（root 額外屬性） | `message.content` **原文全文**（不截斷、不改寫） |

### 3.3 落盤門檻

正式 JSONL 行**必須**通過 §7 全鏈（jsonschema 對原始 Frozen 檔 + R1–R4）**後才可寫入**。
任何一步失敗 → 該輪不寫 JSONL，錯誤原文記錄於 task summary 的 error log，依 §8 錯誤路徑處理。

## 4. 每輪 14 候選決策紀錄格式（落盤示例結構）

```json
{
  "task_id": "t1_20261127_xxx", "round": 1, "timestamp": "2026-11-27T12:00:00+08:00",
  "task": {"original": "<使用者任務原文>", "subgoal": "<LLM>", "subgoal_type": "<LLM, 15 枚舉>"},
  "state": {"known": {"...": {"kind": "...", "summary": "..."}}, "last_observation": null},
  "candidates": [
    {"id": "image_quality_analysis", "type": "skill", "verified": true,
     "base": 5, "gates": [], "final": 5, "reason": "輸入齊備，直接滿足子目標",
     "runtime_status": {"runtime_importable": true, "runtime_available": true,
                         "unavailable_reason": null, "current_execution_status": "pending"}},
    {"id": "audio_record", "type": "function", "verified": true,
     "base": 0, "gates": ["G4"], "final": 0, "reason": "本輪無語音需求且無 consent（G4 硬阻斷）",
     "runtime_status": {"runtime_importable": true, "runtime_available": false,
                         "unavailable_reason": "no consent (G4)", "current_execution_status": "not_executed"}},
    "... 恒 14 項（matcher 產生，含 self_code_generation）"
  ],
  "candidate_considerations": [ "...14 項，LLM 原文（§3.2）..." ],
  "decision": {"chosen": "image_quality_analysis", "confidence": "high",
               "args": {"image": "workspace/input/blur_real.jpg",
                        "output_json": "$out/q1.json"},
               "args_resolved": {"image": "...", "output_json": "workspace/output/<ts>/q1.json"},
               "tie_break": null, "self_code_justification": null,
               "self_code_gap": null,
               "decision_reason": "任務要品質判定；14 候選中僅 S1 直接產出客觀品質報告"},
  "outcome": {"status": "success", "summary": "laplacian_var=1.21, pass=false, blur",
              "artifacts": ["workspace/output/<ts>/q1.json"], "duration_s": 0.7},
  "raw_llm_content": "<LLM message.content 原文全文>"
}
```

## 5. 14-Candidate Consideration 可稽核規則（逐項確認）

| # | 要求 | 實現 |
|---|---|---|
| C1 | LLM prompt 真正包含完整 14 候選 | **PromptAssembler 發送前自檢**：組裝後在 prompt 字串中逐一確認 14 個候選 id 皆存在且各出現為獨立候選區塊；計數 ≠ 14 → **fail-closed（該輪中止、不呼叫 LLM）**。prompt hash + 候選 id 清單記錄於 task summary（可事後證明） |
| C2 | 候選 ID 完整且不重複 | matcher 以「14 枚舉集合 → dict」構造候選表（構造時保證）＋ R1 對落盤紀錄再驗（id 集合 == 完整 14，無重複） |
| C3 | 每個候選有獨立 applicability | R3：`candidate_considerations` 恰好 14 項、id 與 `candidates` 一一对應、每項 `considered=true`、`applicability` 非空（minLength ≥ 5） |
| C4 | 不可用候選有具體 unavailable reason | R3 延伸：凡 matcher 標 `runtime_available=false` 之候選，LLM 對應 consideration 的 `unavailable_reason` 必須非空（minLength ≥ 5，須為具體原因文字，非單一詞） |
| C5 | 最終選擇屬於完整 14 候選之一 | jsonschema `decision.chosen` 枚舉（14 ids 或 null=finish）＋ R1 交叉核對 |
| C6 | 選擇符合 matcher 硬性門檻 | **R4**：chosen 候選若被 matcher 硬阻斷（G4 無 consent / NOT_IMPORTABLE / G2 當輪前置缺失）→ 該輪 invalid（錯誤回灌）。建議性門禁（G1/G3/G5）不阻斷，但原因必在 `reason`/`runtime_status` 記錄 |
| C7 | Logger 用客觀 matcher 資料，不採信 LLM 宣稱 | `candidates[]` 的 frozen 欄位與 `runtime_status` **只寫入 matcher 輸出**；LLM 對分數/可用性的任何自述僅存在於 `candidate_considerations`（明確標記為 LLM 視角）與 `raw_llm_content`。兩者並列於同一行，不一致時以客觀欄位為準 |

不要求輸出隱藏推理：所有 LLM 文字欄位皆為短文本（≤30/≤80 字約定），可稽核即可。

## 6. SELF_WRITE_CODE justification (a)(b)(c) 完整驗證規則

條件原文來源：Frozen Schema `decision.self_code_justification.description`
（與架構文件 §5.3 規則 3 一致）：
> (a) 全部 13 個既有候選 final ≤ 2；(b) 缺口能清楚命名（例：「需要頻率域 notch filter，無任何候選提供」）；(c) self_code_generation 本身得分 ≥ 3。

| 條件 | 原始意義 | 可否客觀程式化驗證 | runtime validation |
|---|---|---|---|
| **(a)** | 無任何既有候選能直接滿足當前子目標（§5.1 定義：final ≤ 2 = 至多間接相關/部分滿足） | **可以**（matcher 決定性計算 final） | **R2a**：對該輪 matcher 輸出（authoritative）斷言 `max(final[c] for c in 13 既有候選) <= 2`。任一既有候選 final ≥ 3 而 LLM 選 codegen → invalid 輪（錯誤回灌，不執行） |
| **(b)** | 缺口必須被**清楚命名**（具體缺失能力，非模糊宣稱） | **部分可以**——「命名是否具體/屬實」的語義真值**無法機器驗證**；結構面可驗證 | **R2b 結構驗證**：① `self_code_justification` 非 null 且 minLength ≥ 10；② 額外欄位 `decision.self_code_gap` 存在且 `capability` 非空（minLength ≥ 5）、`gap_statement` 非空（minLength ≥ 10）——即缺口必須以「具體能力名 + 陳述」雙欄位呈現。**語義真值保留方式**：(i) 原文逐字保留於紀錄（`self_code_justification` + `self_code_gap`），供人工稽核；(ii) **T4 前置唯讀能力稽核**（本文件 §10.2 已執行：11F+2S 對頻率域關鍵字零匹配，缺口客觀屬實）；(iii) 若 (a) 以 final ≤ 1 成立（§5.1：與子目標無直接因果），缺口存在本身由分數客觀佐證。**明確聲明：(b) 的語義真值非機器驗證項，本設計不宣稱已完成語義驗證** |
| **(c)** | codegen 本身值得嘗試（§5.3：本地模型可用、任務可寫成單檔腳本、sandbox 可驗證） | **可以**（matcher 決定性計算 codegen final） | **R2c**：斷言該輪 matcher 的 `final["self_code_generation"] >= 3`；不成立 → invalid 輪 |

### 6.1 必要矛盾解決（G3 × (c)，設計層澄清，不改任何檔案）

架構文件 §5.2 G3 規定「`verified == false` 候選 ≤ 2」；Phase 1 中 `self_code_generation`
恒 `verified=false`。若 G3 套用至 codegen，其 final 永 ≤ 2 → **Frozen Schema 的 (c) 條件（≥3）
在邏輯上不可達成**，SELF_WRITE_CODE 將永遠不可選。這是設計文件內部矛盾。
**本設計解決方案**：G3 僅套用於 **13 個既有工具候選**（Skills/Functions——G3 的本意是既有工具
路徑的成熟度）；`self_code_generation` 的 base 分改由**自寫代碼可行性 rubric** 計算
（任務可表達為單檔腳本 ∧ 本地 LLM 可用 ∧ Phase 2 sandbox 計劃可行 → 0–5），使其可達 ≥3。
此為使 Frozen Schema (c) 可運作的唯一解讀；不修改 Schema、不修改架構文件（僅於本文件記錄）。
**此解讀需於 Stage 2 批准時一併確認。**

### 6.2 CODEGEN_PENDING 記錄（Phase 1 邊界）

- executor 回 `{"status": "codegen_pending", "deferred_to": "codegen_phase"}`；不生成、不執行任何程式碼。
- 該輪 JSONL：`outcome.status="aborted"`，`summary="CODEGEN_PENDING: self_code_generation chosen; code generation & execution deferred to CodeGen phase (not performed)"`；`self_code_justification`/`self_code_gap` 原文在檔。
- task summary：`termination="codegen_pending"`。Phase 2 介面：`react_executor` codegen 分支為單一注入點。

## 7. 驗證流程（jsonschema + R1–R4）

### 7.0 Frozen Schema 逐層相容性（實測結論，2026-11-27 解析器掃描）

全檔 8 個 object 層（root / task / state / state.known / candidates.items / decision /
decision.args / outcome）**皆無 `additionalProperties` / `patternProperties` 關鍵字**
（draft-07 缺省 = 該層允許額外屬性）。故：`chosen: ["string","null"]`（null 合法）、
`args` 為裸 object（`final_answer` 合法）、`decision_reason`/`args_resolved`/`self_code_gap`
（decision 層）、`raw_llm_content`/`candidate_considerations`（root 層）、`runtime_status`
（candidates.items 層）皆可合規加入。**14 候選每行恒全現**（`minItems=maxItems=14`）。
**注意**：schema 不禁止 14 項重複 id → 需 R1。

### 7.1 每輪落盤驗證鏈（全部通過才寫 JSONL）

```
LLM 輸出解析（JSON 失敗 → invalid 輪，不進鏈）
  → ① jsonschema.Draft7Validator 對 docs/decision_record_schema.json（原始檔，json.load 載入；
        零手寫欄位副本；jsonschema 4.26.0 為既有套件）
  → ② R1：candidates 之 id 集合 == 完整 14 枚舉（無缺、無重複）
  → ③ R2：若 chosen == self_code_generation → (a) R2a 分數斷言 + (b) R2b 結構斷言 + (c) R2c 分數斷言；
        若 chosen != self_code_generation → self_code_justification 應為 null（非 null 記 anomaly 不阻斷）
  → ④ R3：candidate_considerations 14 項 1:1 對應、considered=true、applicability ≥5 字、
        matcher 不可用者 unavailable_reason ≥5 字
  → ⑤ R4：chosen（非 null）未被 matcher 硬阻斷（G4 / NOT_IMPORTABLE / G2）
  → ⑥ 寫 JSONL；同輪 raw_llm_content 全文落盤
任一失敗 → 該輪 invalid：不寫 JSONL，錯誤原文入 task summary error log → §8
```

## 8. 停止條件與錯誤恢復

| 情境 | 行為 |
|---|---|
| 正常 finish | `chosen=null` + `args.final_answer`（+`args.artifacts`）→ `termination="finished"` |
| max_rounds=12 | 到達未 finish → `termination="max_rounds"` |
| 輪決策失敗 | 每輪 ≤3 次 LLM 呼叫（1+2 修復，錯誤原文回灌）；**任一轮 3 次全敗 → 立即中斷** `termination="llm_invalid_exhausted"`（無「連續輪」緩衝——observation 鏈斷裂不可補救，亦杜絕空轉呼叫） |
| 全域預算 | 40 次 LLM 呼叫/task；超出即中斷 `termination="budget_exhausted"`（三層防無限循環：max_rounds + 每輪 3 + 全域 40） |
| Action 執行失敗 | executor 回**真實**失敗（function `status=error` / skill `exit≠0` / timeout 300s / 例外原文）→ 原樣入 `last_observation`＋`state.last_error` → **下一輪由 LLM 看著真實錯誤再決策**。executor 與迴圈皆無自動重試、無替換工具路徑（Python 不碰 action 選擇；R4 只阻斷「硬阻斷候選被選」，不改寫選擇） |
| 無能力 | 14 候選 final 全 <2 時 prompt 明確標註「無候選可直接滿足子目標」；LLM 應 finish 並誠實回報；強選硬阻斷者 = R4 invalid |
| CODEGEN_PENDING | §6.2 |
| LLM 不可達（driver 層） | driver 前置 health check；不可達 → 該 task 不執行、如實回報（不偽造） |

## 9. 測試計畫（Stage 2；只寫 out_dir，不寫 evidence/）

**Unit（ScriptedLLMClient，純邏輯）**：
1. 每輪候選表恒 14 項（2S+11F+codegen）且 id 對齊枚舉
2. LLM 選 Skill → 真實 subprocess → 結果入 state
3. LLM 選 Function → `FunctionRegistry.call` → 結果入 state
4. LLM 選 SELF_WRITE_CODE → CODEGEN_PENDING、零生成碼、`termination=codegen_pending`
5. Action 完成 → 新 observation（state.known 新增、last_observation 更新）
6. 第 2 輪 LLM 依第 1 輪真實 observation 改變選擇（scripted 回應檢查 prompt 確實含上輪 observation）
7. `chosen=null` + final_answer → finish
8. max_rounds 到達 → `termination=max_rounds`
9. invalid JSON → 3 次全敗 → `llm_invalid_exhausted`
10. 未知 action（不在 14 枚舉）→ 拒絕執行
11. 缺必填參數 → 拒絕、錯誤回灌
12. Function 執行失敗（注入）→ 真實 error observation → LLM 再決策
13. Skill 執行失敗（subprocess exit≠0）→ 同上
14. 錯誤恢復改道：第 1 輪失敗 → 第 2 輪換候選
15. JSONL 行通過 jsonschema（對原始 Frozen 檔）
16. G4 封鎖：audio_record 無 consent 被選 → R4 invalid
17. G5：已完成候選標 ALREADY_DONE、final=0
18. `candidate_considerations` 恒 14 項且完整（R3）
19. **重複 id 攻擊**：14 項含重複 → jsonschema 過、R1 必 fail
20. jsonschema round-trip：合規紀錄通過；缺第 13 候選被拒（證明 validator 吃原始檔非副本）
21. R2：選 codegen 但 (a) 或 (c) 不成立 → invalid；(b) 結構欄位缺漏 → invalid
22. 四狀態分離：`historical_verified=true` ∧ `runtime_available=false`（G2）可並存且紀錄正確
23. 正式入口 smoke：`run_erixnet_agent.py --help` 可執行、`run_react_task` 可 import（不需 LLM）
24. 全域預算：40 呼叫上限觸發 `budget_exhausted`

**Integration（scripted 多輪）**：A 品質分析 / B 幾何處理 / C Function+Skill 混合 /
D codegen 路徑。決策順序全部由 scripted 回應**依 prompt 內容**決定（非硬編碼）。

**既有 75 測試**：零改動，全數通過（零回歸）。

## 10. 真實 LLM 驗證計畫（pytest 外 driver）

### 10.1 任務（3 核心 + 1 SELF_WRITE_CODE）

| # | 任務 | 預期 |
|---|---|---|
| T1 | 影像品質分析（blur_real.jpg；模糊則說明後續處理限制） | ≥2 action 輪 + finish |
| T2 | 幾何處理（先 inspect real_left.jpg → rotate 90 → 檢查輸出） | Function→Skill→finish |
| T3 | 混合（noisy_real.jpg 品質檢查 + 報告保存） | 交叉 + finish |
| T4 | moiré 主導空間頻率估計（輸出 JSON） | 13 候選 G1 ≤1 → 期望 LLM 選 codegen → CODEGEN_PENDING |

### 10.2 T4 前置能力稽核（Q11 要求；本文件撰寫時已唯讀執行）

對 A2 `src/tools/` + `src/audio/`（11 Functions 來源）與 A3 兩 Skills（SKILL.md + scripts）
以 `fft|frequency|spectr|moiré|moire|dft|wavelet|freq` 全文搜尋：**零匹配**
（2026-11-27 執行）。→ 頻率域能力缺口客觀屬實；T4 的 codegen 觸發**完全由 matcher 客觀
G1 分數（final ≤1）驅動，不操縱任何評分**。Stage 2 執行 T4 前再複核一次（防 Stage 2 期間
檔案變動）。

### 10.3 產出與驗收

`evidence/phase1_react_engine/decisions/<task>.jsonl` + `<task>_summary.json` + driver
stdout 全文。每行經 §7.1 全鏈；T4 若 LLM 未選 codegen：**如實回報實際選擇與原文理由，
不改任務、不宣稱成功**（該案例標 PARTIAL）。

## 11. 最終新增檔案清單（Q9 批准：9 檔 + 1 執行時目錄）

| # | 路徑 | 說明 |
|---|---|---|
| 1 | `erixnet_a3/react/__init__.py` | 子套件入口（export AdvancedAgent, run_react_task） |
| 2 | `erixnet_a3/react/capability_matcher.py` | 14 候選評分 + G1–G5（G3 不含 codegen，§6.1）+ 四狀態 + 唯讀 ledger |
| 3 | `erixnet_a3/react/react_executor.py` | 分派 + $ref 解析 + CODEGEN_PENDING stub |
| 4 | `erixnet_a3/react/react_agent.py` | 主迴圈 + 決策協定 + 停止條件 + task summary |
| 5 | `erixnet_a3/react/decision_logger.py` | PromptAssembler 自檢 + RecordBuilder + jsonschema/R1–R4 + JSONL |
| 6 | `scripts/run_erixnet_agent.py` | **正式 CLI 入口**（Q10） |
| 7 | `scripts/run_p1_react_real.py` | 真實 LLM driver（T1–T4） |
| 8 | `tests/test_react_capability_matcher.py` | 評分/門禁/狀態分離/R2 |
| 9 | `tests/test_react_engine.py` | unit 24 + integration 4 |
| 10 | `evidence/phase1_react_engine/` | 執行時建立（decisions + summary + driver output + SHA 快照） |

**修改既有檔案：0 個**（含 `erixnet_a3/__init__.py`、`agent_controller.py` 全不動）。

## 12. Evidence 保護與 SHA 策略

1. Stage 2 開工前：manifest 115 檔 + 本設計文件 + 新增檔案基線 `sha256sum` 快照 →
   `evidence/phase1_react_engine/sha_snapshot_pre_stage2.txt`。
2. 萬一誤改（預期不发生）：修改前備份至 `evidence/phase1_react_engine/backup/`；
   A3 全目錄 untracked，恢復依快照。
3. `evidence/function_execution_evidence.json`（`11364fa4…`）與
   `evidence/function_registry_list.json` 全程唯讀。
4. pytest 絕不寫 evidence/（Guard 相容）；正式 evidence 僅由 driver（pytest 外）產生。
5. 階段結束重跑 manifest gate，目標 **113 OK / 2 BAD**（2 BAD = 先前授權的 conftest /
   test_function_registry）。
6. 不 git add/commit/push。

## 13. Stage 2 執行順序與停止條件

```
① SHA 快照（§12.1）+ T4 前置複核（§10.2）
② capability_matcher.py + tests/test_react_capability_matcher.py → 全綠
③ decision_logger.py（jsonschema 鏈 + R1–R4）→ 以 ② 產出做 round-trip 測試
④ react_executor.py
⑤ react_agent.py + tests/test_react_engine.py（unit 24 + integration 4）
⑥ scripts/run_erixnet_agent.py（CLI smoke）
⑦ 全量 pytest：既有 75 零回歸 + 新增全綠；Evidence Guard sanity 通過
⑧ scripts/run_p1_react_real.py：T1–T4 真實 LLM 正式證據
   （任一 task 失敗 → 如實回報該 task 結果，不偽造；成功 task 證據照常落盤）
⑨ manifest gate + 正式 evidence SHA 驗證（11364fa4… 不變）
⑩ 階段報告（14 項格式）→ **停止，等待人工審核**
```

**停止條件**：任一保護檔案 SHA 變動（非預期）→ 立即停止並回報；需修改本清單外檔案 →
停止並提議；需觸及 G3/codegen 解讀（§6.1）以外的設計矛盾 → 停止並回報。

## 14. Q9–Q13 決策紀錄（2026-11-27 使用者批准）

| Q | 決策 |
|---|---|
| Q9 | **批准**新增 9 檔 + `evidence/phase1_react_engine/` 執行時目錄（§11） |
| Q10 | **批准** `erixnet_a3.react.advanced_agent.run_react_task()` + `scripts/run_erixnet_agent.py`（§1） |
| Q11 | **原則批准** T4 moiré 主導空間頻率任務；條件 = 執行前確認 11F+2S 無相同能力（已於 §10.2 唯讀完成：零匹配）＋**不得為觸發 CodeGen 操縱評分**（T4 觸發純由客觀 G1 分數驅動） |
| Q12 | **批准**沿用既有 `jsonschema 4.26.0`，不裝新套件 |
| Q13 | **批准**全域 LLM 呼叫上限 40 次/task |

## 15. 已解決矛盾與 Phase 2 保留項

- **已解決**：G3 × (c) 矛盾（§6.1——G3 不含 codegen；需 Stage 2 批准時確認）。
- **Phase 2 保留**：CodeGen LLM 來源（Qwen2.5-3B 本機 VRAM ~3GB 不可載入；禁止動現存
  llama-server）；AST 檢查、sandbox、結果驗證全鏈。
- 設計文件 `phase1_architecture.md` §5.3 `argmax`（Python 決策）與本設計
  「客觀分數 = 脈絡、選擇 = LLM」的關係：本設計為準（老師要求 LLM 真實決策）；
  架構文件不修改（凍結歷史文件），本文件為實作依據。
