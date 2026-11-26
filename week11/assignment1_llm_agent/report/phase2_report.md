# Assignment 1 — Phase 2 Report Materials (ReAct Agent)

All data below comes from the real executions in `../logs/` (2026-11-25/26,
local Qwen2.5-3B-Instruct on CPU bf16). No fabricated results.

## 1. Architecture in one paragraph
The ReAct agent (`src/react_agent.py`) alternates LLM reasoning steps and
tool executions. At every step the LLM sees a compact prompt (system prompt
with the five registry functions + task + history) and must reply with
exactly one JSON object — either a tool action or the final answer. The
action is parsed (never executed as code), validated against the Function
Registry, dispatched through a dict lookup, and the structured tool result
becomes the Observation of the next step. The loop is bounded by max_steps
(5 for task 1, 7 for task 2) and per-step token budgets (128 first attempt,
2× on retry, cap 512), so a misbehaving model cannot loop forever or burn
unbounded CPU time.

## 2. The JSON protocol
```json
{"type": "tool",  "name": "<function>", "arguments": {...}}
{"type": "final", "answer": "<answer>"}
```
Parser robustness (all unit-tested): code fences, surrounding prose,
missing `arguments` (defaults to `{}`), raw newlines inside strings
(non-strict JSON fallback). Failed attempts are logged, retried (≤2), and
if all retries fail the task is honestly reported `failed_parse`.

## 3. How the five functions reach the LLM
`src/react_registry.py` registers the same five Phase-1 callables with
agent-tuned descriptions; `src/react_prompts.py` renders name + description
+ argument schema **from the registry at runtime** — there is exactly one
source of truth, so prompt and dispatch can never drift apart. The system
prompt also carries workspace facts (documents live under `data/`) and
general strategy rules (search before reading, never guess paths, short
single-word keywords, answer strictly from real observations). It never
prescribes a per-task call order.

## 4. Acceptance results (real runs)
| Task | Status | Steps | Tool calls (actual, in order) | Key evidence |
|---|---|---|---|---|
| 1A | completed | 5 | search_local_files → read_text_file → analyze_text ×2 | answer names collector.py / report.py / notes.txt and the Status section of `data/project_readme.md` — all from real observations |
| 1B | completed | 5 | search_local_files → read_text_file → analyze_text ×2 | takeover summary: purpose, modules, current status from the same document |
| 2 | completed | 6 | get_current_datetime ×2 → search_local_files → read_text_file → calculate | read `data/experiment_data.txt`, computed `(22.5+21.0+19.5+18.0+20.2+23.1+24.4)/7` via `calculate` = **21.24°C** |

- Both task-1 phrasings reached the same goal (same document, same facts).
- Task 2's average is computed by the `calculate` function from values the
  model read from the file — not hard-coded, not guessed.
- Function usage across the three runs: analyze_text ×4, read_text_file ×3,
  search_local_files ×3, get_current_datetime ×2, calculate ×1 → **5/5 used**.
  Reproduce: `python tests/react_usage_stats.py`.
- 0 tool errors in the final runs; every earlier failure is preserved in the
  archived run logs (section 6).

## 5. Prompt A vs Prompt B (task 1)
Both prompts steered the model to the same trajectory
(search → read → analyze → final) and produced factually identical content
(purpose / modules / status of the Weather Tracker). Differences: Prompt A's
answer is a short bullet list; Prompt B's answer is structured as a takeover
memo (目的 / 主要模組 / 目前狀態). Both used 5 steps; Prompt B's run needed
the adaptive 2× token retry for its longer final answer (see iteration
record). Conclusion: the agent's tool planning is stable across
rephrasings; only the answer style follows the user's wording.

## 6. Honest iteration record
| Run | t1A | t1B | t2 | What changed afterwards |
|---|---|---|---|---|
| run 1 (baseline prompt) | completed (hallucinated, docs never read) | max_steps (keyword loop) | failed_parse (missing `arguments`) | parser defaults `arguments` to `{}`; workspace context + document-first rules added |
| run 2 | failed_parse (raw newlines in final JSON) | max_steps (keyword loop) | **completed** (21.24°C) | non-strict JSON fallback; no-match search hint; single-word keyword rule |
| run 3 | **completed** | failed_parse (answer truncated at 128 tokens) | **completed** | adaptive 2× token retry on parse failure |
| t1b final | — | **completed** | — | (t1b re-run after the fix; a duplicate launch accident is documented in the logs) |

Evidence files: `logs/*_run1_baseline.jsonl`, `logs/*_run2.jsonl`,
`logs/*_run3.jsonl`, `logs/phase2_t1b_final.log`, and the final
`logs/react_task1_prompt_a.jsonl` / `react_task1_prompt_b.jsonl` /
`react_task2.jsonl`.

## 7. Performance (real measurements)
- Per-step generation: ~20–120 s (CPU bf16, ~2.6 tok/s, 128–256 token budget,
  growing history).
- Whole task: t1A 502.6 s (LLM 498.8 s), t1B 562.1 s (LLM 558.5 s),
  t2 381.5 s (LLM 381.5 s).
- Model loaded once per process; no reload between tasks/steps.
- GPU: untouched by the agent (28.9 GB already used by llama-server before
  each run; no Python process allocates GPU memory).

## 8. Test evidence
- Unit tests: 76/76 OK (58 Phase-1 + 18 Phase-2), `logs/phase2_unittest.log`.
  Phase-2 tests use a mock LLM + the real registry and cover: JSON parsing
  (6 cases incl. truncation artifacts), final-answer parsing, valid call,
  unknown function, invalid arguments, observation round-trip into the next
  prompt, max-steps limit, retry-then-success, retry exhaustion, completion
  detection, JSONL log completeness, and no eval/exec in source.
- Integration: the three acceptance tasks above (real model).
- Reproduction: `python tests/run_task.py --task all` (≈19 min on this CPU).

## 9. Safety properties (verified, not just claimed)
- Model output is parsed JSON data; dispatch is dict lookup + normal Python
  call. `tests/test_react.py::TestSourceSafety` asserts no `eval(`/`exec(`
  in the agent source; `calculate` itself uses an AST whitelist (Phase 1).
- File tools are locked to the assignment directory (Phase 1, path
  traversal unit-tested).
- Unknown functions / bad arguments produce structured error observations;
  the agent can recover and still finish (unit-tested:
  `test_unknown_function_not_faked`).

## 10. How to re-verify everything
```bash
cd ~/MMIP/week11/assignment1_llm_agent
PY=~/miniconda3/envs/mmipQuiz/bin/python
$PY -m unittest tests.test_react tests.test_tools tests.test_registry -v
$PY tests/react_usage_stats.py
$PY tests/show_final_results.py
$PY tests/run_task.py --task all        # full real re-run (≈19 min)
```
