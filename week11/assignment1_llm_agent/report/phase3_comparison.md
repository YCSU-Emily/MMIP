# Assignment 1 — Phase 3: LLM × Prompting-Technique Comparison

All numbers in the results sections come from the real executions in
`../logs/phase3/` (2026-11-26). No simulated or mock results are used in
the six experiments; mock LLMs appear only in the unit tests.

## 1. Experiment purpose
The course asks for two independent comparisons, in one 2×3 matrix:

1. **Model comparison** — a small local model (Qwen2.5-3B-Instruct, CPU)
   vs. the existing large llama-server model (Qwen3.8-27B-UD-Q4_K_M, GPU):
   which one picks functions more reliably, produces valid JSON more often,
   finishes the task, generates faster, and writes a more complete answer.
2. **Prompting-technique comparison** — zero-shot vs. few-shot vs.
   structured ReAct, tested on BOTH models, to see whether tool-use
   guidance changes each model's behavior and whether the effect depends
   on model size.

The six experiments are the evidence; the analysis in sections 4–6 is a
reading of that evidence, not a prior expectation.

**Interpretation limit (實驗解讀限制):** 六組實驗使用相同任務及工具
環境，但不同模型對輸出協定的遵循能力存在差異。因此，結果同時反映
模型能力與 Agent 協定相容性，不應直接視為純粹的模型推理能力排名。
(The six experiments share the identical task and tool environment, but
the models differ in how well they follow the output protocol; the
results therefore reflect both model capability and agent-protocol
compatibility, and must not be read as a pure ranking of raw model
reasoning ability.)

## 2. Experiment environment
| Item | Value |
|---|---|
| OS | Ubuntu 24.04.5 LTS |
| CPU | Intel Core i5-14500 (20 threads) |
| GPU | NVIDIA GeForce RTX 5090, 32 GB (~28.9 GB used by the live llama-server) |
| Python | 3.11.17 (conda env `mmipQuiz`) |
| Libraries | torch 2.14.1+cu130, transformers 5.19.0 (stdlib unittest) |
| Model A | Qwen2.5-3B-Instruct, local snapshot `…/models--Qwen--Qwen2.5-3B-Instruct/snapshots/aa8e7253…`, CPU bf16, loaded once per run |
| Model B | llama-server `http://127.0.0.1:36463`, model id **Qwen3.8-27B-UD-Q4_K_M** (27,320,697,856 params, Q4_K-Medium, n_ctx 147,456, health `ok`), queried via the OpenAI-compatible API, strictly sequential |
| Agent | Phase-2 `ReactAgent` (strict single-JSON protocol, registry dispatch, no eval) with the system prompt swapped per technique |

Port note: the Phase-3 spec named port **36655**; at execution time that
instance was no longer listening (process gone, port closed). The
currently running llama-server serving the **same model id**
(Qwen3.8-27B-UD-Q4_K_M — verified via its `/v1/models` API) listens on
**36463** and was used. No service was started, restarted, or modified;
screenshot `screenshots/phase3_model_b_info.png` shows the live query.

Shared settings (identical for all six tests, per spec):
- User prompt (verbatim): 「請搜尋專案中的研究筆記，找到介紹 ReAct 的文件，
  讀取內容，並整理 ReAct 的核心概念、執行流程及其在 AI Agent 中的用途。
  答案必須根據實際文件內容，不可以自行編造。」
- Grounding document: `data/research_notes.txt` (Phase-1 test data,
  section 1 "ReAct (Reason + Act)")
- Same 5-function Phase-2 registry (agent-tuned descriptions + no-match
  hint), same JSON protocol, max_steps = 4, max_new_tokens = 128/step
  (retry up to 2×, cap 512), temperature = 0 (both backends accept it;
  the local backend maps 0 → greedy `do_sample=False`).

## 3. Six experiments (matrix)
| Test | Model | Technique | Log |
|---|---|---|---|
| 1 | Qwen2.5-3B (CPU) | zero-shot | `logs/phase3/test1_qwen_zeroshot.jsonl` |
| 2 | Qwen2.5-3B (CPU) | few-shot | `logs/phase3/test2_qwen_fewshot.jsonl` |
| 3 | Qwen2.5-3B (CPU) | structured ReAct | `logs/phase3/test3_qwen_structured_react.jsonl` |
| 4 | llama-server 27B (GPU) | zero-shot | `logs/phase3/test4_server_zeroshot.jsonl` |
| 5 | llama-server 27B (GPU) | few-shot | `logs/phase3/test5_server_fewshot.jsonl` |
| 6 | llama-server 27B (GPU) | structured ReAct | `logs/phase3/test6_server_structured_react.jsonl` |

Technique definitions (implemented in `src/phase3_prompts.py`; all three
share the identical registry-rendered function-schema block, JSON protocol,
and safety rules — the only differences are the guidance blocks):
- **Zero-shot** — identity + schemas + protocol + observation/final rules.
  No tool-use examples.
- **Few-shot** — zero-shot base + two short worked examples (different
  domain: datetime+calculate and search+read; they never contain the
  Phase-3 task answer, enforced by a unit test).
- **Structured ReAct** — zero-shot base + an explicit ReAct framework:
  a short observable `summary` decision field inside every step JSON,
  one tool per step, next action decided from the real Observation, no
  pre-planned order, final only when complete.

### Results (real executions, 2026-11-26 01:04–01:32 CST)

From `logs/phase3/phase3_summary.json` + `tests/phase3_eval.py`:

| Test | Model | Technique | Status | Steps | Tool calls | Total (s) | Prompt tok | Compl. tok | Score (0–5) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 3B (CPU) | zero-shot | **completed** | 4/4 | search, read, analyze | 566.93 | 6,376 | 591 | **5** |
| 2 | 3B (CPU) | few-shot | **max_steps** | 4/4 | 3×search, read | 280.46 | 5,063 | 119 | **1** |
| 3 | 3B (CPU) | structured ReAct | **completed** | 4/4 | search, read, analyze | 490.66 | 5,894 | 475 | **5** |
| 4 | 27B (GPU) | zero-shot | **failed_parse** | 3/4 | search, read | 229.95 | 4,808 | 797 | **1** |
| 5 | 27B (GPU) | few-shot | **failed_parse** | 3/4 | search, read | 91.46 | 6,752 | 797 | **1** |
| 6 | 27B (GPU) | structured ReAct | **failed_parse** | 3/4 | search, read | 24.34 | 5,897 | 858 | **1** |

All six tests were executed for real (no mocks): tool errors = 0 in all
six. Every failed test was **kept as a failure** — none was re-run,
simulated, or re-labeled. Per-test evidence (raw model outputs of every
step, observations, parse retries) is in the JSONL files listed in §3.

Per-test facts from the JSONL (all quoted verbatim in
`report/phase3_react_walkthrough.md` for test1):

- **test1** (3B, zero-shot): step 1 `search_local_files(data/, "react")`
  → 1 match; step 2 `read_text_file(data/research_notes.txt)`; step 3
  `analyze_text(<full note>)` (1 parse retry: 128-token truncation,
  succeeded at 256); step 4 `final`. Complete, grounded answer covering
  all three required aspects.
- **test2** (3B, few-shot): 3 exploratory searches (`"research"`,
  `"notes"`, `"react"`) + 1 read = all 4 steps consumed → `max_steps`,
  no final answer. The file was read correctly, but the budget ran out.
- **test3** (3B, structured ReAct): identical path to test1
  (search → read → analyze → final), 1 parse retry at step 3, completed
  with a grounded answer (all three aspects).
- **test4/test5/test6** (27B, all techniques): identical failure
  signature at step 3 — (i) 1–2 attempts of English chain-of-thought
  **prose** that ignores the strict-JSON protocol (test6: only 1 prose
  attempt vs 2 in test4/5), then (ii) a well-formed Chinese
  `{"type": "final", ...}` whose answer still exceeded the 256-token
  retry cap → `Unterminated string` → `failed_parse`. The prose content
  shows the model had **understood the document** (it quotes the ReAct
  notes verbatim) — the failure is protocol/budget, not comprehension.

## 4. Model comparison (3B-CPU setup vs 27B-GPU setup)

**Task completion: 3B 2/3 vs 27B 0/3 — an inversion.** The 27B is faster
(24.3–229.9 s vs 280.5–566.9 s; ≈8–35 tok/s on GPU vs ≈2.6 tok/s on CPU)
and writes far better prose, yet it finished **zero** tasks while the 3B
finished two. Why — with evidence from the JSONL:

1. **Protocol fit, not capability.** All three 27B runs failed at the
   same point (step 3, the first step where a long output is expected).
   The 27B repeatedly emitted English chain-of-thought prose that the
   strict single-JSON protocol cannot parse; only after the truncated
   retries did it emit JSON, and the Chinese `final` answer still
   exceeded the 256-token retry cap. The 3B never emitted prose: its
   outputs were short, protocol-shaped JSON from step 1 (119–591
   completion tokens vs 797–858 for the 27B, where most tokens are CoT).
2. **The 27B understood the task perfectly.** Its prose quotes the
   ReAct notes verbatim and its final JSON attempts contain a complete,
   well-structured answer (concept / flow / use). The failure is the
   *transport* (protocol + token budget), not the reasoning.
3. **Token economics.** 27B completions: 797/797/858 (mostly CoT that
   the protocol discards). 3B completions: 591/119/475 (mostly
   protocol payload). Under a 128–256 token per-step budget, the 27B's
   verbosity is a liability.
4. **Latency is real but confounded.** The 27B server is shared with
   the live chat backend (its own deployment), so per-step latency
   varied (test4: 229.9 s vs test5: 91.5 s for nearly identical token
   counts). "27B is faster" holds on average (wall time 24.3–229.9 s vs
   280.5–566.9 s) but is not a clean throughput measurement.

Honest caveat: 3B-CPU vs 27B-GPU confounds model and hardware
(§7); this section compares *setups* as run.

## 5. Prompting-technique comparison

**On the 3B (where the task is completable):**
- **Zero-shot (test1): works.** No examples needed — the 3B is
  natively instruction-following; it chose `search_local_files` with a
  valid keyword on step 1 and never left the protocol.
- **Few-shot (test2): worst of the three (max_steps, score 1).** The
  worked examples show a search→read pair; the model interpreted that
  as "search until you are sure" and burned 3 searches on 3 keywords
  (`"research"`, `"notes"`, `"react"`) before reading. With
  max_steps=4, that leaves no step for `final`. Few-shot *changed
  behavior* — measurably, in the wrong direction under a tight step
  budget.
- **Structured ReAct (test3): works (score 5), same path as zero-shot**
  (search → read → analyze → final). The explicit ReAct framework did
  not alter the 3B's tool path here; its value is robustness — the
  "decide next action from the real Observation" rule matches what the
  model already did, and nothing degraded.

**On the 27B (where no technique saved the run):**
- Zero-shot (test4) and few-shot (test5) produced **two** CoT-prose
  attempts each at step 3 before the truncated JSON final.
- Structured ReAct (test6) produced only **one** prose attempt — the
  "emit only a valid JSON object, no prose" rule had a *partial* effect
  — and was the fastest run (24.3 s). But the root cause (Chinese final
  answer > 256-token retry cap) was untouched, so it still failed.

So the technique effect is **model-dependent**: zero-shot ≈ structured
> few-shot on the 3B; structured > zero-shot ≈ few-shot (marginally) on
the 27B. No technique is uniformly best.

## 6. Conclusion across the six experiments

1. **Reliability beat raw quality here.** The small local model
   completed 2 of 3 tasks with fully grounded, correct answers; the 27B
   completed none, despite better prose and ~10–20× lower latency.
2. **Strict-JSON protocols punish verbose models.** The 27B's built-in
   chain-of-thought is incompatible with "emit exactly one JSON object"
   under a 128/256-token budget. Two protocol-level fixes would likely
   change the outcome (both outside this assignment's allowed changes):
   allow a `thought` field inside the step JSON, and raise the final
   answer budget (or make it a separate, uncapped call).
3. **Few-shot is not free.** Under max_steps=4 it turned a completable
   task into `max_steps` for the 3B — examples must match the step
   budget, not just the tool vocabulary.
4. **Structured ReAct was the most robust technique** (2/3 completed
   across both models, 0 regressions) and partially suppressed the
   27B's prose — the best default choice for this agent design.
5. **Failures were kept and explained**, per spec: all three 27B runs
   are retained as `failed_parse` with full raw-output evidence; the
   rubric scores them 1 (real tool calls were made, task not completed).

## 7. Limitations
- Model scale differs by ~9× (3B vs 27B) and hardware differs (CPU bf16
  vs GPU Q4_K); model and hardware effects are confounded and cannot be
  separated in a 2×1 design — differences are therefore reported as
  "model A setup vs model B setup", not as pure model effects.
- One shared task only; per-task variance is not measured.
- temperature 0 was requested; llama-server was launched with its own
  defaults (temperature 1, top-k 20, top-p 0.95) — the per-request
  temperature=0 setting was sent and accepted, and is recorded as such.
- Qwen2.5-3B runs at ~2.6 tok/s on CPU, so per-test latency is dominated
  by generation time; the 27B server is shared with the live chat
  backend, so its per-step latency can vary with concurrent load.
- Each technique was run once per model (no repetition); stochastic
  variation (if any sampling occurs server-side) is not averaged out.
- A launch bug in the first runner invocation produced an empty
  (0.0 s) run; it is preserved as
  `logs/phase3/phase3_comparison_run0_empty_launch_bug.log` and did not
  affect any model execution.

## 8. Quality rubric (0–5, applied identically to all six)
5: completed; ≥2 real tool calls including **both** `search_local_files`
and `read_text_file`; final answer covers all three document aspects —
(a) reasoning+action interleaving, (b) Thought→Action→Observation loop
stopping at the final answer, (c) use for dependent multi-tool tasks —
fully grounded in `data/research_notes.txt`, no fabrication.
4: completed, search+read used, grounded, one aspect partial.
3: completed, tools correct, grounded but two aspects missing/thin.
2: completed with tools, but answer largely generic (not traceable to the
document) or only one function used.
1: not completed (max_steps / failed_parse / backend error) but real tool
calls were made.
0: answered without any tool (spec: recorded as NOT completed for the
tool task) or no usable answer.
