# 02 — Audit B：Frozen Schema 與 Decision Logger

> 方法：解析器逐層掃描 Frozen Schema（SHA `ff0dc73ec710a244`，未修改）+ 設計文件 §3/§7 交叉比對。

## 1. Frozen Schema 結構（實測）

- root required：`task_id, round, timestamp, task, state, candidates, decision, outcome`。
- `candidates`：`minItems=14, maxItems=14`；items required：`id, type, verified, base, gates, final, reason`；`id` 枚舉 **14 項、唯一性已驗證（14/14 unique）**。
- `decision` required：`chosen, confidence, args`；`chosen: ["string","null"]`（**null 合法 = finish**）；`args`：裸 object。
- `outcome` required：`status`（success/error/aborted/environment_limited）, `summary`。
- **全檔 `additionalProperties` 出現次數 = 0**（8 個 object 層皆缺省 → draft-07 允許額外屬性）。

## 2. 額外欄位相容性（逐一比對，無 additionalProperties 衝突風險）

| 額外欄位 | 所在層 | 該層 additionalProperties | 判定 |
|---|---|---|---|
| `raw_llm_content` | root | 缺省→允許 | ✅ |
| `candidate_considerations` | root | 缺省→允許 | ✅ |
| `candidates[].runtime_status` | candidates.items | 缺省→允許 | ✅ |
| `decision.decision_reason` / `decision.args_resolved` / `decision.self_code_gap` | decision | 缺省→允許 | ✅ |
| `args.final_answer` / `args.artifacts` | decision.args | 裸 object | ✅ |

**風險評估**：無。唯一注意點——「允許額外屬性」是 draft-07 缺省語意，validator（jsonschema 4.26，Draft7 dialect）即按此執行，**無需手寫額外規則**；手寫漂移風險由「直接 `json.load` 原始檔 + Draft7Validator」消除（設計 §7.1 ①）。

## 3. LLM Output → Frozen Record mapping 風險（設計 §3.2 複核）

- `raw_llm_content` 保存：`message.content` **原文全文**（不截斷、不改寫、不解析後重組）；解析失敗的輪次不進 JSONL（其原始文字僅入 task summary error log，與正式紀錄分離）。
- `task.*`：subgoal/subgoal_type verbatim；original 由引擎填（非 LLM）。
- `decision.*`：chosen/confidence/args/tie_break/self_code_justification verbatim；`args_resolved` 為引擎計算額外欄位（與 LLM 原文並列，稽核可比對 $ref 解析前後）。
- **風險**：無。mapping 為單向（LLM 輸出 → 指定欄位），無欄位歧義。

## 4. CapabilityMatcher 責任邊界

- `candidates[14]` 的 **全部 frozen 欄位 + `runtime_status` 只准來自 matcher 輸出**（設計 §3.2/C7）。
- 實作要求（T-B1）：`RecordBuilder` 構造 candidates 時**不得接受 LLM 物件作為來源參數**（函數簽名只吃 matcher 結果）；unit test 以「LLM 回傳候選資料 → 紀錄中候選欄位仍為 matcher 值」的反向斷言覆蓋（歸入 test_react_engine 的 R 系列測試）。
- LLM 對候選的自述僅存於 `candidate_considerations`（明確 LLM 視角）與 `raw_llm_content`。

## 5. candidate_considerations 驗證（R3，複核）

14 項 1:1 對應、`considered=true`、`applicability` minLength≥5、matcher 不可用者 `unavailable_reason` minLength≥5；缺失/不合格 → 該輪 invalid（不代補）。與 schema 相容（root 額外屬性）。

## 6. 驗證鏈先後順序（設計 §7.1，複核合理）

`jsonschema → R1 → R2 → R3 → R4 → 落盤`。理由：結構（schema）先於集合完整性（R1，防重複 id 繞過 minItems/maxItems——**schema 單用無法捕捉 14 項重複**）→ codegen 條件（R2，需當輪 matcher 分數）→ consideration（R3）→ 硬阻斷（R4）。順序無依賴衝突；任一失敗即止（短路）。

## 7. JSONL append 安全邊界

- **每 task 獨立檔案**（`decisions/<task_id>.jsonl`，task_id 含時間戳）→ 無多寫入者競爭。
- append-only：`open('a')`；一行 = 驗證通過的完整 JSON 字串 + `\n`；**單一 `write()` 後 `flush()+fsync()`**。
- 驗證失敗 → **不寫 JSONL**（錯誤原文入 task summary 的 error log 段）。
- 中斷風險：寫入中途斷電/kill → 該檔案末行可能殘留半行。恢復策略（T-B2）：driver/後續讀取時逐行 `json.loads` + 全鏈重驗，殘行標記 `corrupt_tail` 並保留原檔（不刪不改歷史行）；正式驗收只認完整通過行。
- 不覆寫既有檔案：task_id 唯一 → 無同名衝突；若同名存在（理論上不可能）→ fail-closed 拒絕啟動該 task。

## 8. 判定

**PASS**，附 2 條實作要求（T-B1 構造來源隔離、T-B2 殘行恢復策略）——均為實作細則，不改設計。
