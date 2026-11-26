# Assignment 1 — 最終繳交文件審查報告（唯讀審計）

審查時間：2026-11-26（CST）。本報告**只讀**：未修改 src/、tests/、
任何 JSONL 實驗紀錄或其他報告。所有結論皆由實際檔案讀取與比對得出，
審查中唯一新增的檔案是本審計報告本身。

## 0. 審查方法
- 每項證據逐一打開原始檔案驗證（JSONL 逐行解析、log 直接 grep、
  截圖檔案存在性檢查），不引用任何記憶中的數字。
- 表格數字全部與 `logs/phase3/phase3_summary.json`、六組 JSONL 的
  `task_result` 記錄交叉比對。
- 截圖五張 Phase 3 圖已在本次工作期間以視覺方式逐張驗證（單一窗格、
  無遮擋、文字可讀、頂尾完整）。

---

## 1. 基礎 20 分 — 逐項核對

### A1. 五個 Function 的名稱、用途、輸入參數、輸出結果說明
**核對結果：符合。**
| 元素 | 位置 |
|---|---|
| 名稱 + 用途 + 輸入參數（簽名）+ 安全機制 | `README.md` §5 表格（5 行全數列出） |
| 結構化輸出契約 `{"success", "result", "error"}` | `README.md` §5 首段 + `src/tools.py` 各 function docstring |
| 每個函式**實際輸入 → 實際輸出**的完整 JSON | `logs/phase1_function_demo.log`（每支 function 一行完整 JSON，含 datetime 七欄、calculate 結果 21.242857...、search matches 三筆、read 15 行 492B、analyze 統計） |
| Registry 视角的名稱/描述/schema | `README.md` §6 + `logs/phase1_registry.log` |

備註：README 表格的「輸出」以用途欄描述（如 datetime 的七個欄位名），
完整輸出範例在 `phase1_function_demo.log`——兩者互補，教授可循 log 驗證。

### A2. 五個 Function 各自實際呼叫成功的證據
**核對結果：符合（5/5 成功 + 4 個應拒案例全數如預期被拒）。**
- `logs/phase1_function_demo.log`：
  `[OK]` ×5（get_current_datetime、calculate、search_local_files、
  read_text_file、analyze_text）＋ `[ERR]` ×4 皆為**預期拒絕**
  （`__import__` AST 拒絕、`../../..` 根逃逸拒絕、
  `../../../etc/passwd` 穿越拒絕、空文字拒絕）。
- 58 個 Phase 1 單元測試含每個函式的 happy path 與邊界
  （`logs/phase1_unittest.log`，`Ran 58 tests ... OK`）。

### A3. 至少兩個任務
**核對結果：符合（3 個真實任務，全部 completed）。**
| 任務 | 結果（JSONL task_result 實測） |
|---|---|
| Task 1 問法 A | completed，5 steps，tools: search, read, analyze×2 |
| Task 1 問法 B | completed，5 steps，tools: search, read, analyze×2 |
| Task 2 | completed，6 steps，tools: datetime×2, search, read, calculate（平均溫度 21.24°C 由真實 calculate 回傳） |

檔案：`logs/react_task1_prompt_a.jsonl`、`logs/react_task1_prompt_b.jsonl`、
`logs/react_task2.jsonl`。

### A4. 證明五個 Function 全部被使用
**核對結果：符合。**
- `tests/react_usage_stats.py` 對三份 JSONL 統計 → `logs/phase2_summary.log`：
  「functions used by real ReAct runs: **5/5** / all five functions used:
  **YES**」。
- 分佈（README §9b 亦載明）：analyze_text ×4、read_text_file ×3、
  search_local_files ×3、get_current_datetime ×2、calculate ×1。

### A5. 同一任務兩種不同問法的 ReAct 執行紀錄
**核對結果：符合。**
Task 1 以 Prompt A（專案摘要）與 Prompt B（接手摘要）兩種問法各執行
一次，各 5 步、皆 completed、各自獨立 JSONL + 截圖。這是 Phase 2 的
核心比較，兩份 log 可逐步對照。

### A6. 截圖是否足以證明以上內容
**核對結果：符合（15 張全數存在）。**
| 階段 | 截圖 |
|---|---|
| Phase 1（4） | phase1_functions / phase1_registry / phase1_unittest / phase1_inference |
| Phase 2（6） | phase2_agent_tools / phase2_task1_prompt_a / phase2_task1_prompt_b / phase2_task2 / phase2_usage_stats / phase2_final_results |
| Phase 3（5） | phase3_model_b_info / phase3_qwen_results / phase3_server_results / phase3_comparison_table / phase3_react_walkthrough |

15/15 存在性已逐檔檢查。Phase 2 六張於 Phase 2 收尾時經視覺驗證；
Phase 3 五張於本次工作期間經視覺驗證（含三張因 CJK 換行重拍後驗證）。

---

## 2. 進階 10 分 — 逐項核對

### B1. 明確介紹第二個 LLM
**核對結果：符合。**
- 真實 model id：`Qwen3.8-27B-UD-Q4_K_M`（27,320,697,856 params、
  Q4_K-Medium、n_ctx 147,456、health ok）——經該 server 自己的
  `/v1/models` API 驗證（非假設），`logs/phase3/phase3_summary.json`
  的 `model_b` 欄位全數記錄。
- 介紹位置：`README.md` §9d（含 36655→36463 埠差異的誠實說明）、
  `report/phase3_comparison.md` §2 環境表。
- 截圖：`screenshots/phase3_model_b_info.png`（真實終端機查詢畫面）。

### B2. 完整比較兩模型 × 三 Prompting 的六組實驗
**核對結果：符合。**
- 六組**全數實際執行**（單一 process 連續 28 分鐘，wall 1689.3s，
  無 Mock）：`report/phase3_comparison.md` §3 結果表 +
  `logs/phase3/phase3_summary.json` + 六組 JSONL。
- 統一參數由 summary JSON 記錄（同一 task_prompt、max_steps=4、
  max_new_tokens=128、temperature=0）。
- 三種技巧的 prompt 差異由 `src/phase3_prompts.py` 實作（共用
  Registry 動態 schema，唯一差異為 guidance block；few-shot 範例
  無洩漏任務答案——有單元測試守衛）。

### B3. 討論成功、失敗、耗時、步數及 Token
**核對結果：符合。**
比較表含：status、steps、tool calls、total seconds、prompt tokens、
completion tokens、rubric 分數——六組全數有值。
- 3B：completed 566.93s / max_steps 280.46s / completed 490.66s；
  completion tokens 591 / 119 / 475。
- 27B：failed_parse 229.95 / 91.46 / 24.34s；completion tokens
  797 / 797 / 858（絕大多數為 CoT 散文 token）。
- 耗時差異與 server 共享負載的混淆因素在 §4.4 誠實說明。

### B4. 說明大型模型 failed_parse 的實際原因
**核對結果：符合（有逐字 raw 輸出證據，非猜測）。**
`report/phase3_comparison.md` §3（per-test facts）+ §4.1：
- 27B 在 step 3（第一個需要長輸出的步驟）先輸出 1–2 次**英文 CoT
  散文**（違反 strict single-JSON 協定；JSONL `raw_model_outputs`
  保留全部原文：test4 506c+1145c、test5 525c+1172c、test6 525c）。
- 最終嘗試為格式正確的中文 `{"type":"final",...}`，但答案超過
  256-token 有界重試上限 → `Unterminated string` → failed_parse。
- 關鍵判斷（有證據）：散文內容**逐字引用研究筆記**→ 模型理解力
  無問題，失敗在協定+token 預算，不在推理。
- 附加證據：structured ReAct 的「no prose」規則把 test6 的散文嘗試
  從 2 次降到 1 次（部分有效）——見 §5。

### B5. 一組完整 ReAct 歷程（Thought、Action、Observation、Final Answer）
**核對結果：基本符合，有一項可加強（見 §3 缺少的證據）。**
`report/phase3_react_walkthrough.md` 選 test1（3B + zero-shot，
completed，5/5 分），9 點全數以 JSONL 逐字 raw 輸出支撐：
- **Action**：4 步的 raw JSON 全數逐字引用 ✓
- **Observation**：每步實際回傳（search 1 match、read 全文、
  analyze 660 chars/91 words）✓
- **Final Answer**：逐句比對表（模型句 ← 文件原文），無編造 ✓
- **Thought**：test1 為 zero-shot，協議**沒有**顯式 Thought 欄位——
  報告誠實說明「模型未輸出自然語言思考，決策由 raw 輸出推導」，
  沒有虛構 Thought。顯式 Thought 證據**存在於 test3**
  （structured ReAct）step 2 的 raw 輸出：
  `"summary": "Found the research notes file containing information
  about ReAct."`（模型自填的決策欄位）。
  → 建議在 walkthrough 補一小節引用 test3 此句作為顯式 Thought
  證據（文字修正，不需重跑實驗）。

---

## 3. 缺少的證據 / 差距

| # | 差距 | 嚴重度 | 說明 |
|---|---|---|---|
| 1 | walkthrough 未引用 test3 的顯式 `summary`（Thought）欄位 | 低 | 選定案例 test1（zero-shot）協議上無 Thought 欄位，報告已誠實說明；但若老師 strictly 要求「Thought 必須是模型輸出的文字」，應引用 test3 step 2 的 summary 原句作為證據。純文字補充 |
| 2 | `README.md` §8 line 115 仍寫「76 tests: 58 Phase-1 + 18 Phase-2」 | 低 | 過期數字：實際為 94（58+18+18）。與 §9d 及 Phase Status 的 94/94 不一致。純文字修正 |
| 3 | 27B 三組全數 failed_parse，沒有 27B 成功案例 | 非缺陷 | 這是**真實實驗結果**，已按規範保留並完整分析（§B4）。若老師期望 27B 成功案例，需要協議層修改（step JSON 加 thought 欄位 / final 答案獨立預算）——超出本作業允許修改範圍，已在 report §6 與 README 誠實標註 |
| 4 | 每技巧每模型只跑一次 | 低（已披露） | `report/phase3_comparison.md` §7 Limitations 已明列「no repetition, stochastic variation not averaged out」 |

無其他缺失。無任何虛構或誇大數字——審計中對照過的全部數字
（6 組 seconds/tokens/steps/tools、5/5 使用統計、3 任務結果、
15 截圖存在性、GPU 型號 RTX 5090 32607 MiB）皆與原始檔案一致。

---

## 4. 建議修正的報告文字（僅建議，本階段未修改）

### 修正 1：`README.md` §8（line 115）
```
- # unit tests (76 tests: 58 Phase-1 + 18 Phase-2)
+ # unit tests (94 tests: 58 Phase-1 + 18 Phase-2 + 18 Phase-3)
+ $PY -m unittest tests.test_tools tests.test_registry tests.test_react tests.test_phase3 -v
```

### 修正 2：`report/phase3_react_walkthrough.md` 新增附錄小節
（放在「附錄：raw 輸出統計」之後）
```markdown
## 附錄 B：顯式 Thought 欄位證據（test3，structured ReAct）
本案例（test1）使用 zero-shot 協議，每步 JSON 不含自然語言思考欄位
（§3 已說明）。structured ReAct 技巧（`src/phase3_prompts.py`）在
協議中加入 `summary` 決策欄位，test3 step 2 的模型 raw 輸出
（`logs/phase3/test3_qwen_structured_react.jsonl`，逐字）：

{"type": "tool", "name": "read_text_file",
 "arguments": {"file_path": "data/research_notes.txt"},
 "summary": "Found the research notes file containing
             information about ReAct."}

這是模型自己生成的 Thought 文字：它基於 step-1 的 observation
（唯一 match）說明「為什麼」選 read_text_file——與 ReAct 的
Thought → Action → Observation 結構完全對應。
```

### 修正 3（可選）：`report/phase3_comparison.md` §1 末尾加一句
```markdown
Note: the selected deep-dive (test1) uses the zero-shot protocol,
whose step JSON has no free-text thought field; the structured-ReAct
technique adds a `summary` decision field, and test3 step 2 contains
a model-generated one (quoted in
`report/phase3_react_walkthrough.md`, Appendix B).
```

---

## 5. 最終繳交前待辦清單

| # | 事項 | 狀態 |
|---|---|---|
| 1 | 六組實驗 JSONL + summary + log | ✅ 完成（未再動） |
| 2 | 94/94 單元測試 | ✅ 完成（exit 0） |
| 3 | 15 張截圖存在且驗證 | ✅ 完成 |
| 4 | README / comparison / walkthrough 數字與 JSONL 一致 | ✅ 已核對（僅 §4 兩處文字待修） |
| 5 | 修正 1（README 76→94） | ⬜ 待審批後執行 |
| 6 | 修正 2（walkthrough 附錄 B：test3 summary 原句） | ⬜ 待審批後執行 |
| 7 | 修正 3（comparison §1 註記，可選） | ⬜ 待審批後執行 |
| 8 | 繳交前最終重跑 `unittest`（確認 94/94 在修正後仍通過） | ⬜ 修正後執行 |
| 9 | 打包（README + report/ + src/ + tests/ + data/ + logs/ + screenshots/；排除 backup_*） | ⬜ 待指示 |
| 10 | Assignment 2 / Assignment 3 | 🚫 依規範未開始 |

**結論**：文件品質已達可直接繳交水準；§4 的兩處（可含一處可選）
文字修正屬打磨性質，執行後即為完整繳交包。全部實驗證據真實、
可追溯、無誇大；失敗結果（27B ×3、few-shot max_steps）依規範保留
並有完整根因分析——這反而是進階分的正向證據。
