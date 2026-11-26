# Phase 3 — ReAct 執行過程深入解釋

**案例選擇**：Test 1 — `Qwen2.5-3B-Instruct`（本機 CPU bf16）+ **Zero-shot** prompting。
選擇理由：這是六組中**第一個** status=`completed`、五個 Function 中三個被真實使用、
且完整保留四步 raw 輸出的實驗。全部證據取自
`logs/phase3/test1_qwen_zeroshot.jsonl`（本報告不引用任何模擬資料）。

- `task_id`: `test1`
- `status`: `completed`
- `total_steps`: 4 / 4
- `tool_calls`: `search_local_files`, `read_text_file`, `analyze_text`（3 次，全數 success）
- `total_seconds`: 566.93（llm_generation 566.9s）
- 自動評分（`tests/phase3_eval.py` rubric）：**5/5**（三個面向全數涵蓋、答案可回溯到文件）

---

## 1. User 的 Question（原文，六組實驗共用）

> 請搜尋專案中的研究筆記，找到介紹 ReAct 的文件，讀取內容，並整理 ReAct
> 的核心概念、執行流程及其在 AI Agent 中的用途。答案必須根據實際文件內容，
> 不可以自行編造。

任務包含三個可驗證子要求：(a) 搜尋並定位文件、(b) 讀取內容、
(c) 依文件整理三個面向。`data/` 內共有 5 個檔案（含兩個與 ReAct 無關的
干扰文件），所以「找對文件」本身就是需要工具才能驗證的事。

## 2. Agent 可用的 Functions

由 `FunctionRegistry`（Phase 1/2，未修改）動態提供，`task_meta` 記錄：

| Function | 用途（system prompt 中的描述） |
|---|---|
| `search_local_files(directory, keyword)` | 在目錄中搜尋檔案名/內容，回傳 matches |
| `read_text_file(file_path)` | 讀取單一文字檔完整內容 |
| `analyze_text(text)` | 統計字數/詞數/句數與 top keywords |
| `calculate(expression)` | 安全四則運算 |
| `get_current_datetime()` | 目前時間 |

Agent 每一步只能：(i) 輸出上述五個 function 之一的 JSON 呼叫，
或 (ii) 輸出 `{"type": "final", "answer": ...}`。無其他逃生通道
（Phase 2 `ReactAgent`，`src/react_agent.py`）。

## 3. 第一個 Function 的選擇與理由

**選擇：`search_local_files`**。Zero-shot prompt 沒有給任何範例
（只有工具描述 + JSON 協定），模型的 step-1 raw 輸出（逐字，JSONL `step 1`）：

```json
{"type": "tool", "name": "search_local_files", "arguments": {"directory": "data/", "keyword": "react"}}
```

理由（由任務文字與輸出本身推導，模型未輸出自然語言思考）：
- Question 明說「請**搜尋**專案中的研究筆記」→ 五個 function 中唯一能
  定位檔案的是 `search_local_files`；直接 `read_text_file` 需要猜路徑，
  而 Question 只說「研究筆記」未給路徑。
- `keyword: "react"` 選英文小寫：模型知道目標主題是 ReAct（文件標題為
  `1. ReAct (Reason + Act)`；搜尋為 case-insensitive 內容比對，故命中）。
- `directory: "data/"` 指向專案資料目錄（工作目錄下唯一存放研究筆記的
  目錄）。

## 4. 傳入的 Parameters

`{"directory": "data/", "keyword": "react"}` —— 參數合法、與任務相符。
（對比 test2 few-shot 同模型同任務：它先以 `"research"`、`"notes"`、
`"react"` 連續三次搜尋才讀檔，四步用盡 → `max_steps`。本案例一次命中。）

## 5. 實際回傳的 Observation（逐字）

```json
{"success": true,
 "result": {"matches": [{"path": "data/research_notes.txt",
                          "match_type": "content",
                          "first_match_line": "1. ReAct (Reason + Act)"}],
            "match_count": 1, "search_root": "data", "skipped_binary_or_large": 0},
 "error": null, "limit": 50}
```

observation 給出三個關鍵資訊：唯一匹配路徑、匹配是**內容匹配**、
以及第一行匹配文字正是 ReAct 標題——足以確認這就是 Question 說的文件。

## 6. Agent 如何根據 Observation 決定下一步

Step-2 raw 輸出（逐字）：

```json
{"type": "tool", "name": "read_text_file", "arguments": {"file_path": "data/research_notes.txt"}}
```

觀察到 observation 只有**一個** match 且其 `first_match_line` 包含
`ReAct` 標題後，模型沒有再搜尋其他關鍵字、也沒有猜測其他路徑，
而是對 observation 中**逐字回傳的路徑**執行 `read_text_file`。
這是「觀察 → 行動」的直接閉環：action 的參數完全來自 step-1 的
observation，而非來自 Question 的猜测。

## 7. 第二個 Function 的 Result（逐字，截斷）

```
Research Notes — AI Agent Architectures (EriXNet team)
=======================================================

1. ReAct (Reason + Act)
   The agent interleaves reasoning traces with actions. Each step has the
   form: Thought -> Action -> Observation. The loop stops when the agent
   emits a final answer. ReAct works well when the task needs several
   tool calls in a dependent order, because the agent can adapt each next
   action to the result of the previous one.
   ...
```

（完整內容見 `data/research_notes.txt`，14 行、91 詞。step 2 全部 4 個
工具呼叫皆 success，無 tool error。）

## 8. Agent 如何判斷任務完成

Step 3：模型沒有立即回答，而是把 step-2 讀到的**完整文件內容**傳入
`analyze_text`（對文件做結構統計：660 chars / 91 words / 14 lines，
top keywords: agent, function, react, tool...）。這是 zero-shot 下模型
自發選擇的「確認已掌握全文」動作。step 3 的 `parse_retries=1`：
第一次輸出在 128-token 預算內被截斷（長 text 參數），runner 以
256 tokens 重試成功——截斷重試機制的真實證據。

Step 4：下一步 raw 輸出（逐字，截斷）：

```json
{"type": "final", "answer": "ReAct的核心概念是AI代理在推理过程中与行动交织进行。每个步骤的形式为：Thought -> Action -> Observation。当代理发出最终答案时，循环停止。ReAct适用于需要多个工具调用且彼此依赖的任务。其执行流程包括：首先进行推理（Thought），然后执行行动（Action），最后接收观察结果（Observation）。在AI代理中，ReAct通过将推理过程和行动过程结合，使得代理能够更好地理解和适应复杂任务。"}
```

完成信號就是 JSON 協定的 `type: "final"`——agent 判定它已持有完成
Question 三個子要求所需的全部文件內容（概念、流程、用途皆可引用），
不再需要任何 observation。

## 9. 最終答案是否與文件內容一致（逐句比對）

| 最終答案（模型輸出，簡體中文） | 文件原文（`data/research_notes.txt`） |
|---|---|
| ReAct 的核心概念是 AI 代理在推理過程中與行動交織進行 | "The agent interleaves reasoning traces with actions." |
| 每個步驟的形式為 Thought -> Action -> Observation | "Each step has the form: Thought -> Action -> Observation." |
| 當代理發出最終答案時，循環停止 | "The loop stops when the agent emits a final answer." |
| ReAct 適用於需要多個工具調用且彼此依賴的任務 | "ReAct works well when the task needs several tool calls in a dependent order, because the agent can adapt each next action to the result of the previous one." |
| 執行流程：首先推理 → 執行行動 → 接收觀察結果 | 同 "Thought -> Action -> Observation" 一句的重述 |

**結論**：答案的全部事實性陳述均可回溯到文件原文（模型將英文文件
轉述為中文，未新增文件外的事實，也未漏掉 Question 要求的三個面向）。
`phase3_eval.py` 的錯文件檢查（weather/experiment 干擾內容）未命中
→ 答案不是取自 `data/` 中其他文件。

---

## 附錄：本案例的 raw 輸出統計（JSONL `step` 記錄）

| Step | Action | parse retries | 備註 |
|---|---|---|---|
| 1 | `search_local_files` | 0 | 102→128 預算內一次成功 |
| 2 | `read_text_file` | 0 | 一次成功 |
| 3 | `analyze_text` | 1 | 128-token 截斷 → 256-token 重試成功 |
| 4 | `final` | 0 | 一次成功 |

時間：total 566.93s ≈ 4 次 LLM 生成（CPU bf16，~2.6 tok/s 量級），
無工具端耗時（本地檔案 IO < 1ms）。

## 附錄 B：顯式 Thought 欄位證據（test3，structured ReAct）

本案例（test1）使用 **zero-shot** 協議：每步 JSON 只有
`type / name / arguments`，**沒有**自然語言思考欄位（§3 已說明：
決策由 raw 輸出與任務文字推導，模型本身未輸出思考文字）。

structured ReAct 技巧（`src/phase3_prompts.py`）在協議中加入一個
`summary` 決策欄位——模型須在每步 JSON 中用一句話說明本步的決策。
test3（3B + structured ReAct，status=completed）step 2 的模型
raw 輸出（`logs/phase3/test3_qwen_structured_react.jsonl`，**逐字**）：

```json
{"type": "tool", "name": "read_text_file", "arguments": {"file_path": "data/research_notes.txt"}, "summary": "Found the research notes file containing information about ReAct."}
```

模型自填的 `summary` 原句（逐字，英文原文）：

> **Found the research notes file containing information about ReAct.**

**該 summary 如何作為中間推理摘要**：它基於 step-1 的真實
observation（唯一 match：`data/research_notes.txt`，
first_match_line = "1. ReAct (Reason + Act)"）說明「為什麼」step-2
選 `read_text_file` 且參數用該路徑——即 ReAct 循環中 Thought 的
角色（觀察 → 推理摘要 → 下一個 Action），且與本案例 test1 的
step-2 行動完全一致，可交叉對照。

**明確邊界（不誇大）**：
- 這是模型生成的一句話**決策摘要**，不是完整的隱藏思考鏈
  （hidden chain-of-thought）；協議沒有要求、也沒有記錄更多推理
  細節。
- 本附錄不將任何未在 JSONL 中出現的文字歸於模型。
- 對比：test1（zero-shot）無此欄位；test3（structured ReAct）有
  此欄位——兩者差異正是 prompting technique 對輸出協議的改變，
  而非模型「想得更多」的證據。
