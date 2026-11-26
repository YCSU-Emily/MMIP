# Assignment 1 - LLM AI Agent EriXNet

## 1. Project Overview
LLM-based AI Agent with Function Calling and ReAct workflow.
The agent uses a **local Qwen2.5-3B-Instruct** model (CPU, bf16) as the
primary LLM, a Function Registry exposing 5 tools, and (in a later phase) a
ReAct loop that interleaves reasoning and tool calls.

## 2. Objectives
- Design 5 Functions.
- Implement Function Calling.
- Implement ReAct reasoning and tool execution.
- Complete at least 2 multi-function tasks.
- Compare different LLMs and prompting techniques.

## 3. Project Structure
```
assignment1_llm_agent/
├── README.md
├── src/
│   ├── llm_backend.py    # LocalTransformersBackend (Qwen2.5-3B, CPU bf16)
│   │                     # + LlamaServerBackend (reserved 2nd-LLM interface)
│   ├── tools.py          # the 5 agent functions (safe calculate, path-locked FS)
│   ├── registry.py       # FunctionRegistry: names/desc/schema/dispatch/OpenAI export
│   ├── react_agent.py    # Phase 2: ReAct loop, strict-JSON action parser,
│   │                     #   JSONL execution log, bounded retries/steps
│   ├── react_prompts.py  # Phase 2: system/step prompt builder (tools rendered
│   │                     #   dynamically from the registry)
│   └── react_registry.py # Phase 2: agent-tuned registry (same 5 Phase-1
│                         #   callables; search wrapper adds no-match hint)
├── tests/
│   ├── test_tools.py     # unittest for the 5 functions
│   ├── test_registry.py  # unittest for the registry
│   ├── test_react.py     # Phase 2: unittest for the ReAct agent (mock LLM)
│   ├── run_function_demo.py   # demo: call each function once
│   ├── run_registry_demo.py   # demo: registry listing + dispatch samples
│   ├── run_inference_check.py # demo: load Qwen2.5-3B, 2 inferences, GPU check
│   ├── run_task.py            # Phase 2: run the real ReAct tasks (Qwen2.5-3B)
│   ├── show_agent_tools.py    # Phase 2: show the exact system prompt
│   ├── react_usage_stats.py   # Phase 2: per-function usage over the 3 logs
│   └── show_final_results.py  # Phase 2: final answers/status of the 3 tasks
├── data/                 # test documents used by the multi-step tasks
│   ├── project_readme.md   # sample project README document
│   ├── research_notes.txt  # research notes (text)
│   └── experiment_data.txt # numeric temperature/humidity samples (7 rows)
├── logs/                 # real execution outputs (Phase 1 + Phase 2)
├── screenshots/          # real terminal captures (Phase 1 + Phase 2)
├── report/               # report materials
└── backup_phase1/        # pre-Phase-2 backup of the Phase-1 tree
```

## 4. Model and Execution Device
| Item | Value |
|---|---|
| Primary LLM | Qwen2.5-3B-Instruct (local HuggingFace cache) |
| Snapshot path | `~/.cache/huggingface/hub/models--Qwen--Qwen2.5-3B-Instruct/snapshots/aa8e72537993ba99e69dfaafa59ed015b17504d1` |
| Device | **CPU, bf16** (GPU left untouched: llama-server holds ~28 GB VRAM) |
| Measured speed | ~2.6 tok/s steady-state (stage-0 smoke test); 2-token answer in ~3 s |
| 2nd LLM (reserved) | `LlamaServerBackend` → local llama-server `127.0.0.1:36655` (OpenAI-compatible, no API key). Interface exists and pings OK; not used as a dependency in Phase 1. |

Design rules implemented in `llm_backend.py`:
- The model is loaded **once** per backend instance (singleton load); every
  subsequent `generate()` reuses the loaded model (verified: 2nd call reports
  `load_seconds ≈ 0.55–0.66 s` = cached, no reload).
- `generate(prompt, max_new_tokens=..., temperature=..., top_p=...)` returns a
  dict with `text`, `backend`, `device`, `load_seconds`, `inference_seconds`,
  `prompt_tokens`, `completion_tokens`, `max_new_tokens`, `temperature`.
- All failures (missing model dir, tokenizer error, generation error) return
  `{"error": ...}` instead of raising, so the ReAct loop can degrade gracefully.

## 5. The Five Functions (`src/tools.py`)
Every function has explicit parameters, a docstring, input validation, a
structured `{"success": bool, "result": ..., "error": ...}` return, and error
handling. File-system functions are **locked to this assignment directory**
(`ASSIGNMENT_ROOT`) via `_resolve_within_assignment()` — any path resolving
outside it is rejected (path-traversal protection).

| # | Function | Purpose | Key safety |
|---|---|---|---|
| 1 | `get_current_datetime()` | Current date/time as structured dict (datetime, date, time, day_of_week, timezone, utc_offset, unix_timestamp) | none needed |
| 2 | `calculate(expression)` | Safe arithmetic (`+ - * / // % ** ( )`, `abs/min/max/round/pow`) | **AST whitelist** (`ast.walk` + allowed node classes); no `eval`/`exec` of model output |
| 3 | `search_local_files(directory, keyword)` | Search file names + text content under `directory` | root locked to assignment dir; binary/oversized files skipped; result caps |
| 4 | `read_text_file(file_path)` | Read a UTF-8 text file | path must resolve inside assignment dir; size cap; traversal rejected |
| 5 | `analyze_text(text)` | char/word/line/sentence counts + top keywords | empty input rejected |

## 6. Function Registry Design (`src/registry.py`)
`FunctionRegistry` is a dict-backed dispatcher (normal Python calls — **no
`eval` of model output anywhere**):
- `names()` / `description(name)` / `schema(name)` — the agent can enumerate
  tools, purposes, and JSON schemas.
- `call(name, args)` — type-checks required args, dispatches, and returns
  structured results; unknown functions return
  `{"success": False, "error": "unknown function '...'. Available: ..."}`.
- `to_openai_tools()` — exports all 5 functions in OpenAI `tools` format for
  the Function Calling phase.
- `build_default_registry()` registers exactly the 5 functions above.

## 7. Installation Requirements
- conda env `mmipQuiz` (Python 3.11.17) — **already installed, no new packages**
  in this phase.
- Used packages: `torch 2.14.1+cu130`, `transformers 5.19.0`,
  `huggingface-hub 2.4.0`, standard library (`ast`, `json`, `pathlib`,
  `datetime`, `re`, `unittest`, `requests` for the reserved llama-server
  backend).
- Model weights already cached locally — set `HF_HUB_OFFLINE=1` in the
  inference check; no download occurs.
- No API key required anywhere.

## 8. How to Run
All commands from `~/MMIP/week11/assignment1_llm_agent/`:

```bash
PY=~/miniconda3/envs/mmipQuiz/bin/python

# unit tests (94 tests: 58 Phase-1 + 18 Phase-2 + 18 Phase-3)
$PY -m unittest tests.test_tools tests.test_registry tests.test_react tests.test_phase3 -v

# demo: the five functions individually
$PY tests/run_function_demo.py

# demo: registry listing + dispatch samples
$PY tests/run_registry_demo.py

# demo: real Qwen2.5-3B inference on CPU (≈1 min, loads 5.8 GB bf16 model)
$PY tests/run_inference_check.py

# Phase 2: run the real ReAct tasks (one model load per process, ≈10 min each)
$PY tests/run_task.py --task t1a
$PY tests/run_task.py --task t1b
$PY tests/run_task.py --task t2
$PY tests/run_task.py --task all          # all three in one process

# Phase 2: evidence helpers (no model needed)
$PY tests/show_agent_tools.py             # exact system prompt / tool list
$PY tests/react_usage_stats.py            # per-function usage over the 3 logs
$PY tests/show_final_results.py           # final answers + timing
```

## 9. Test Results (Phase 1 — all executed 2026-11-25, real output)
1. **Unit tests: 58 run, 58 OK, 0 failed** (0.006 s).
   Covers: happy path for every function, invalid inputs (`__import__`
   rejected by AST, empty text rejected), boundary conditions (division by
   zero, huge expressions), file-path security (`../../etc/passwd` denied,
   search root escape denied), registry registration (exactly 5 functions,
   unknown-function error, missing-arg error, no `eval(` in source).
   Log: `logs/phase1_unittest.log`.
2. **Function demo**: 5/5 happy calls succeeded; all 4 negative cases
   (`__import__` calc, `../../..` search, `../../../etc/passwd` read, empty
   text) were rejected with the expected error messages.
   Log: `logs/phase1_function_demo.log`.
3. **Registry demo**: 5 functions listed with args + descriptions; dispatch
   of `calculate('6*7') → 42`, `get_current_datetime()`, `analyze_text()` all
   `success=True`; `no_such_function` and missing-arg calls returned
   structured errors; `to_openai_tools()` exports 5 entries.
   Log: `logs/phase1_registry.log`.
4. **Qwen2.5-3B inference (CPU bf16)**:
   - prompt "What is 2 + 2?" → answer text `"4"` in 3.04 s (42 prompt tokens,
     2 completion tokens).
   - second call (model already loaded, **no reload**): `'1 2 3'` in 3.95 s.
   - `model device: cpu` (asserted in script).
   - GPU before 28814 MiB / after 28865 MiB — the ~50 MiB wobble is the
     pre-existing llama-server (27.8 GB, GPU util ~90%) under normal
     background load, **not** our process: `nvidia-smi` compute-apps list
     contains only `llama-server` and the remote-desktop daemon; no Python
     process ever allocates GPU memory (model loaded with `device='cpu'`,
     `torch.device('cpu')` asserted).
   Log: `logs/phase1_inference.log`.
5. **System state**: `logs/phase1_system.log` (GPU/RAM/CPU at test time).
6. **llama-server ping** (reserved 2nd LLM, single request):
   Log: `logs/phase1_llama_server_ping.log`.

## 9b. ReAct Agent (Phase 2 — completed 2026-11-26)
`src/react_agent.py` implements the loop:

```
user task
  -> LLM (system prompt with the registry's tool list, built DYNAMICALLY)
  -> model replies with exactly one JSON object:
       {"type": "tool",  "name": ..., "arguments": {...}}
       {"type": "final", "answer": ...}
  -> registry.call(name, arguments)          # dict dispatch, NO eval
  -> tool result becomes the Observation, fed back into the next prompt
  -> repeat until final answer / parse failure / max_steps
```

Key properties:
- **Model output is never executed.** It is parsed as JSON; the name and
  arguments are looked up in the registry. Unknown names and bad arguments
  return structured error observations (never a fake success).
- **Tool selection and order are the LLM's** — no per-task call sequence is
  hard-coded. The system prompt only provides environment facts (workspace
  layout) and general strategy rules.
- **Bounded:** max 5 steps for task 1, 7 for task 2 (spec default 5,
  adjusted per task), 128 max_new_tokens per first attempt, 2 JSON retries
  (retries use up to 2× the budget, capped at 512, to recover from
  truncated final answers).
- **Robust JSON parsing:** code fences, surrounding text, missing
  `arguments` (defaults to `{}`), and raw newlines inside strings
  (non-strict decoder fallback) are all handled. Every failed attempt is
  recorded in the log (`raw_model_outputs`, `parse_retries`), never dropped.
- **Prompt budget:** observations are truncated to ~700 chars in the prompt
  (full text kept in the log) to keep the CPU model fast.
- **Execution log (JSONL):** per task a `task_meta` line (task id, user
  prompt, available functions, limits), one `step` line per step (step
  number, decision summary, action name/input, tool status, full
  observation, generation time), and a `task_result` line (status, final
  answer, totals).
- **Phase-2 registry** (`src/react_registry.py`): the same five Phase-1
  callables with agent-tuned descriptions plus a search wrapper that adds a
  hint to empty results. Phase-1 files are unmodified (backup in
  `backup_phase1/`).

### The two tasks (three real runs)
| Task | User prompt (verbatim) | Max steps | Expected (not enforced) tools |
|---|---|---|---|
| 1 / Prompt A | 請幫我整理這個專案主要在做什麼、有哪些主要元件，以及目前的開發進度。 | 5 | search → read → analyze |
| 1 / Prompt B | 假設我要接手這個專案，請閱讀相關說明文件，告訴我它的目的、主要模組和目前狀態，最後整理成一份摘要。 | 5 | search → read → analyze |
| 2 | 請幫我確認目前日期時間，搜尋專案中的實驗數據文件，讀取數值並計算平均值，最後告訴我分析結果。 | 7 | datetime → search → read → calculate |

### Actual results (all real Qwen2.5-3B CPU runs)
| Task | Status | Steps | Actual tool calls | Final answer (abridged) |
|---|---|---|---|---|
| 1A | completed | 5 | search_local_files, read_text_file, analyze_text ×2 | 專案為氣象追蹤器；元件 collector.py / report.py / notes.txt；進度：資料收集完成、週報進行中（內容全部取自 data/project_readme.md 的真實 Observation） |
| 1B | completed | 5 | search_local_files, read_text_file, analyze_text ×2 | 接手摘要：目的（Weather Tracker 測試文件）、主要模組（collector/report/notes）、目前狀態（收集 done、report in progress、下一步 weekday/weekend 比較） |
| 2 | completed | 6 | get_current_datetime ×2, search_local_files, read_text_file, calculate | 2026-11-26 00:00:41 CST；讀取 data/experiment_data.txt 七天溫度；calculate `(22.5+21.0+19.5+18.0+20.2+23.1+24.4)/7` = **21.24°C** |

All five functions were used by real ReAct runs (analyze_text ×4,
read_text_file ×3, search_local_files ×3, get_current_datetime ×2,
calculate ×1) — see `logs/phase2_summary.log` and
`tests/react_usage_stats.py`.

### Iteration record (honest failure history, all preserved)
- **run 1 (baseline prompt):** t1a completed but hallucinated (never read
  the docs); t1b looped on multi-word keywords → max_steps; t2
  `failed_parse` (model omitted `arguments` for a zero-arg function).
- **run 2:** parser fix (`arguments` defaults to `{}`) + workspace context
  + document-first rules → t2 completed (avg 21.24°C); t1a tool behavior
  correct but final answer rejected (raw newlines in JSON string); t1b
  still keyword-looped.
- **run 3:** strict=False JSON fallback + no-match search hint +
  single-word-keyword rule → **t1a and t2 completed**; t1b final answer
  truncated at 128 tokens mid-JSON-string → `failed_parse`.
- **t1b final:** adaptive 2× token retry → **t1b completed** with real
  README content.
Archived evidence: `logs/*_run1_baseline.*`, `logs/*_run2.*`,
`logs/*_run3.*`, `logs/phase2_t1b_duplicated_run_aborted*.log` (an
accidental duplicate t1b launch that was stopped; its tangled JSONL was
deleted and the task re-run cleanly).

## 9c. Test Results (Phase 2 — executed 2026-11-26, real output)
1. **Unit tests: 76 run, 76 OK, 0 failed** (0.009 s) = 58 Phase-1 +
   18 Phase-2. Phase-2 coverage (mock LLM + real registry): action JSON
   parsing (plain / fenced / embedded / missing-arguments / raw newlines),
   final-answer parsing, valid function call, unknown function (error
   observation, not faked), invalid arguments, observation returned to the
   LLM, max-steps limit, invalid-JSON retry-then-success, invalid-JSON
   exhaustion (`failed_parse`), completion detection, JSONL log
   completeness, and no `eval(`/`exec(` in the agent source.
   Log: `logs/phase2_unittest.log`.
2. **Real-model integration:** the three acceptance tasks above (real
   Qwen2.5-3B, CPU; model loaded once per process, never reloaded per
   step). Logs: `logs/react_task1_prompt_a.jsonl`,
   `logs/react_task1_prompt_b.jsonl`, `logs/react_task2.jsonl`.
3. **Usage statistics:** 5/5 functions used by real tasks, 0 tool errors
   in the final runs.
4. **Summary log:** `logs/phase2_summary.log` (results + statistics +
   iteration history + GPU state).

## 9d. LLM × Prompting-Technique Comparison (Phase 3 — 2026-11-26)
A 2×3 matrix: two models × three prompting techniques, one shared task
(find the ReAct document in `data/`, read it, summarize its core concept,
execution flow, and use in AI agents). Everything is identical across the
six runs (task, files, registry, max_steps=4, 128 tokens/step,
temperature=0); only the system prompt's technique block differs
(`src/phase3_prompts.py` — zero-shot / few-shot / structured ReAct, all
rendering the same registry-derived function-schema block).

Models:
- **A: Qwen2.5-3B-Instruct** — local, CPU bf16, loaded once per run
  (Phase-1 backend, unchanged).
- **B: llama-server Qwen3.8-27B-UD-Q4_K_M** (27.3B params, Q4_K-Medium,
  n_ctx 147,456) on `http://127.0.0.1:36463` — the spec named port 36655,
  which was no longer listening; the currently running server serving the
  **same model id** was used (verified via its `/v1/models` API; no
  service started/restarted; strictly sequential requests).
  `screenshots/phase3_model_b_info.png` shows the live query.

Runner: `tests/run_phase3.py` (one process, Qwen loaded once; token
counting via a thin wrapper so the Phase-2 `ReactAgent` is unmodified —
the system prompt is swapped per technique at runtime).
Evaluation: `tests/phase3_eval.py` (0–5 rubric, identical for all six;
`report/phase3_comparison.md` §8). Deep ReAct walkthrough of one
successful test: `report/phase3_react_walkthrough.md`.

| Test | Model | Technique | Log |
|---|---|---|---|
| 1 | Qwen2.5-3B (CPU) | zero-shot | `logs/phase3/test1_qwen_zeroshot.jsonl` |
| 2 | Qwen2.5-3B (CPU) | few-shot | `logs/phase3/test2_qwen_fewshot.jsonl` |
| 3 | Qwen2.5-3B (CPU) | structured ReAct | `logs/phase3/test3_qwen_structured_react.jsonl` |
| 4 | llama-server 27B (GPU) | zero-shot | `logs/phase3/test4_server_zeroshot.jsonl` |
| 5 | llama-server 27B (GPU) | few-shot | `logs/phase3/test5_server_fewshot.jsonl` |
| 6 | llama-server 27B (GPU) | structured ReAct | `logs/phase3/test6_server_structured_react.jsonl` |

```bash
# rerun all six (Qwen part ≈ 20–30 min on this CPU; server part ≈ 2–4 min)
$PY tests/run_phase3.py
# rerun a subset, e.g. only the llama-server tests
$PY tests/run_phase3.py --tests 4,5,6
# evaluation + comparison (no model needed)
$PY tests/phase3_eval.py
```

### Results (2026-11-26, all six executed for real; full analysis in
`report/phase3_comparison.md`)

| Test | Model | Technique | Status | Steps | Tool calls | Total (s) | Compl. tok | Score |
|---|---|---|---|---|---|---|---|---|
| 1 | 3B (CPU) | zero-shot | **completed** | 4/4 | search, read, analyze | 566.93 | 591 | **5** |
| 2 | 3B (CPU) | few-shot | **max_steps** | 4/4 | 3×search, read | 280.46 | 119 | **1** |
| 3 | 3B (CPU) | structured ReAct | **completed** | 4/4 | search, read, analyze | 490.66 | 475 | **5** |
| 4 | 27B (GPU) | zero-shot | **failed_parse** | 3/4 | search, read | 229.95 | 797 | **1** |
| 5 | 27B (GPU) | few-shot | **failed_parse** | 3/4 | search, read | 91.46 | 797 | **1** |
| 6 | 27B (GPU) | structured ReAct | **failed_parse** | 3/4 | search, read | 24.34 | 858 | **1** |

Key findings: (i) the 27B's built-in chain-of-thought collided with the
strict single-JSON protocol + 128/256-token budget — all three 27B runs
failed at step 3 (CoT prose → truncated Chinese `final` JSON), kept as
failures with full raw-output evidence; (ii) few-shot was worst on the
3B (3 exploratory searches exhausted the 4-step budget → `max_steps`);
(iii) structured ReAct was the most robust technique (2/3 completed, 0
regressions, partially suppressed the 27B's prose). Tool errors: 0 in
all six. Selected deep-dive (test1): `report/phase3_react_walkthrough.md`.

## 10. Screenshots (real terminal captures)
| File | Content |
|---|---|
| `screenshots/phase1_functions.png` | the 5 functions executed (OK + expected rejections) |
| `screenshots/phase1_registry.png` | registry: 5 registered functions + dispatch samples |
| `screenshots/phase1_unittest.png` | unittest final screen: `Ran 58 tests … OK`, `UNITTEST_EXIT=0` |
| `screenshots/phase1_inference.png` | Qwen2.5-3B CPU inference: answer "4", device cpu, GPU before/after |
| `screenshots/phase2_agent_tools.png` | the five functions as recognized by the agent (exact system prompt) |
| `screenshots/phase2_task1_prompt_a.png` | task 1 Prompt A full ReAct process (real execution log) |
| `screenshots/phase2_task1_prompt_b.png` | task 1 Prompt B full ReAct process (real execution log) |
| `screenshots/phase2_task2.png` | task 2 full ReAct process incl. calculate + average (real execution log) |
| `screenshots/phase2_usage_stats.png` | 5/5 functions used by real ReAct runs |
| `screenshots/phase2_final_results.png` | final answers + execution results of all three tasks |
| `screenshots/phase3_model_b_info.png` | Model B live query: Qwen3.8-27B-UD-Q4_K_M, 27,320,697,856 params, Q4_K-Medium, n_ctx 147,456, health ok |
| `screenshots/phase3_qwen_results.png` | Qwen2.5-3B three techniques: statuses, steps, tool calls, final answers (real JSONL) |
| `screenshots/phase3_server_results.png` | 27B three techniques: all failed_parse at step 3 + raw CoT-prose evidence (real JSONL) |
| `screenshots/phase3_comparison_table.png` | the six-experiment comparison table (report/phase3_comparison.md) |
| `screenshots/phase3_react_walkthrough.png` | test1 full ReAct execution: 4 steps, raw outputs, observations, final answer |

## 11. Phase Status
### Completed (Phase 1)
- [x] LLM backend (Qwen2.5-3B, CPU bf16, single load, timing/token metrics)
- [x] Reserved llama-server backend interface (ping-verified)
- [x] 5 functions with validation + structured returns + path safety
- [x] Function Registry (names/desc/schema/call/to_openai_tools)
- [x] Test data: project README doc, research notes TXT, numeric experiment data
- [x] 58 unit tests, all passing; real execution logs + 4 screenshots

### Completed (Phase 2)
- [x] ReAct agent (strict-JSON protocol, bounded steps/tokens, robust parser,
      JSONL execution log, mock-LLM unit tests 18/18)
- [x] Task 1 Prompt A — completed, real observations, grounded final answer
- [x] Task 1 Prompt B — completed, real observations, grounded final answer
- [x] Task 2 — completed, real data read, calculate used, average 21.24°C
- [x] 5/5 functions used by real ReAct runs; call records in JSONL logs
- [x] No hard-coded task flow; no faked tool results; failure history preserved
- [x] 76/76 unit tests; logs + 6 Phase-2 screenshots; report materials

### Completed (Phase 3 — 2026-11-26)
- [x] Second LLM verified as a genuinely different model: llama-server
      `Qwen3.8-27B-UD-Q4_K_M` (27.3B, Q4_K-Medium, GPU) vs local
      Qwen2.5-3B-Instruct (3B, CPU) — model id checked via the server's
      own `/v1/models` API (`screenshots/phase3_model_b_info.png`)
- [x] Six real experiments (2 models × 3 techniques), all executed,
      failures kept: 3B completed/max_steps/completed; 27B
      failed_parse ×3 (CoT-vs-protocol, documented in
      `report/phase3_comparison.md` §3–§4)
- [x] Three prompting techniques implemented in `src/phase3_prompts.py`
      (shared registry schema + JSON protocol; leak-guarded few-shot)
- [x] Unified task, max_steps=4, 128 tokens/step (bounded retries),
      temperature 0 — identical across all six
- [x] Auto rubric `tests/phase3_eval.py` (0–5, bilingual keywords,
      wrong-document guard) + full comparison report
- [x] One full ReAct execution explained step by step (test1):
      `report/phase3_react_walkthrough.md`
- [x] 18 new unit tests → 94/94 total (58 + 18 + 18), Phase 1/2 files
      untouched (backups in `backup_phase3/`)
- [ ] Polish `report/` into the final submission text (awaiting review)

## 12. Known Limitations
- CPU bf16 speed (~2.6 tok/s) means each ReAct step takes ~20–120 s; a full
  5-step task takes ~8–10 minutes. Step and token budgets are bounded for
  this reason (spec section 7 followed).
- The 3B model occasionally repeats a tool call (e.g. `get_current_datetime`
  twice in task 2) or produces a truncated final answer; the bounded-retry
  and max-steps machinery absorbs these, and every such event is recorded in
  the JSONL logs rather than hidden.
- `LlamaServerBackend` is ping-verified only; it is an experimental candidate,
  not a dependency.
