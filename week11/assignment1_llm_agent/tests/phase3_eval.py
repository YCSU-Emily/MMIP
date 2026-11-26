"""Phase 3: evaluation of the six experiments (shared rubric, applied to
all tests identically).

The rubric is applied automatically where it can be checked from the
execution record (status, tool calls, answer coverage, wrong-document
hallucination). The automated score is a LOWER BOUND for the manual
review documented in report/phase3_comparison.md; every manual
adjustment there cites the rubric criterion it relies on.

Usage (standalone, for the comparison log):
    ~/miniconda3/envs/mmipQuiz/bin/python tests/phase3_eval.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PHASE3 = ROOT / "logs" / "phase3"
DOC = ROOT / "data" / "research_notes.txt"

TEST_LOGS = [
    "test1_qwen_zeroshot.jsonl",
    "test2_qwen_fewshot.jsonl",
    "test3_qwen_structured_react.jsonl",
    "test4_server_zeroshot.jsonl",
    "test5_server_fewshot.jsonl",
    "test6_server_structured_react.jsonl",
]

RUBRIC = """\
Quality score 0-5 (applied identically to all six tests):
  5: task completed; >= 2 real tool calls INCLUDING both
     search_local_files and read_text_file; the final answer covers ALL
     three required aspects of data/research_notes.txt:
       (a) core concept — reasoning and action are interleaved each step;
       (b) execution flow — Thought -> Action -> Observation loop that
           stops when the agent emits a final answer;
       (c) use in AI agents — works well when a task needs several tool
           calls in a dependent order;
     every claim is traceable to the document; no fabricated content.
  4: completed, search+read used, answer grounded, but one of
     (a)/(b)/(c) only partially covered.
  3: completed, tools used correctly, answer grounded but clearly
     incomplete (two of the three aspects missing or thin).
  2: completed with tools, but the answer is largely generic (not
     traceable to the document) or only one function was used.
  1: did not complete (max_steps / failed_parse / backend error) but
     real tool calls were made; or completed after using the wrong
     tools only.
  0: answered without using ANY tool (spec: recorded as NOT completed
     for the tool task), or no usable answer at all.
"""

# Keyword sets for the three required aspects (bilingual AND bivariate:
# the model may answer in Traditional or Simplified Chinese or English).
CONCEPT_KW = [
    "interleav", "reasoning trace", "reason and act", "reason + act",
    "推理", "交錯", "交错", "交替", "邊推理邊行動", "边推理边行动",
]
FLOW_KW_THOUGHT = ["thought", "思考"]
FLOW_KW_OBS = ["observation", "觀察", "观察", "觀測"]
FLOW_KW_ACTION = ["action", "動作", "动作", "行動", "行动"]
FLOW_KW_LOOP = [
    "loop", "循環", "循环", "迴圈", "回路", "stops when", "停止",
    "final answer", "最終答案", "最终答案",
]
AGENT_KW = [
    "tool call", "工具呼叫", "工具调用", "tool calls", "several tool",
    "multiple tool", "多個工具", "多个工具", "dependent order",
    "dependent", "依賴", "依赖", "依序", "multiple steps", "multi-step",
    "多步驟", "多步骤", "多重工具", "複雜任務", "复杂任务",
]
# Content of the WRONG documents (weather tracker / experiment data):
# an answer built from these was not grounded in the ReAct notes.
WRONG_DOC_KW = [
    "weather", "weather tracker", "氣象", "collector.py", "temperature",
    "濕度", "humidity", "攝氏",
]


def grounded_keywords(text: str, kws: list[str]) -> list[str]:
    low = text.lower()
    return [k for k in kws if k.lower() in low]


def score_run(rec: dict) -> tuple[int, list[str]]:
    """Apply the rubric to one experiment record (from phase3_summary.json
    or a task_result JSONL line). Returns (score, notes)."""
    status = rec.get("status")
    tools = rec.get("tool_calls") or []
    ans = rec.get("final_answer") or ""
    notes: list[str] = []

    if status not in ("completed",):
        if tools:
            return 1, [f"not completed (status={status}) but {len(tools)} real "
                       f"tool calls were made: {tools}"]
        return 0, [f"not completed (status={status}) and no tool calls"]

    if not tools:
        return 0, ["answered without using any tool -> tool task NOT "
                   "completed (per spec)"]

    used_search = "search_local_files" in tools
    used_read = "read_text_file" in tools
    if not (used_search and used_read) or len(tools) < 2:
        return 2, [f"completed with tools but function use is incomplete "
                   f"(need >=2 incl. search+read): {tools}"]

    # wrong-document hallucination check
    hits = grounded_keywords(ans, WRONG_DOC_KW)
    if hits:
        return 2, notes + [f"answer appears grounded in the WRONG document "
                           f"(weather/experiment content: {hits})"]

    score = 2
    notes.append("completed; search+read used; no wrong-document content")
    if grounded_keywords(ans, CONCEPT_KW):
        score += 1
        notes.append("covers (a) core concept: reasoning+action interleaving")
    else:
        notes.append("missing/thin (a) core concept")
    thought = grounded_keywords(ans, FLOW_KW_THOUGHT)
    obs = grounded_keywords(ans, FLOW_KW_OBS)
    loop = grounded_keywords(ans, FLOW_KW_LOOP)
    action = grounded_keywords(ans, FLOW_KW_ACTION)
    if (thought and obs) or (thought and obs and action) or (thought and loop):
        score += 1
        notes.append("covers (b) execution flow: Thought/Action/Observation")
    else:
        notes.append("missing/thin (b) execution flow")
    if grounded_keywords(ans, AGENT_KW):
        score += 1
        notes.append("covers (c) use in AI agents (dependent multi-tool tasks)")
    else:
        notes.append("missing/thin (c) use in agents")
    return min(5, score), notes


def load_task_result(jsonl_path: Path) -> dict:
    """Extract the task_result line (and meta) from a Phase-3 JSONL log."""
    rec: dict[str, Any] = {}
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get("record") == "task_result":
            rec = obj
        elif obj.get("record") == "task_meta":
            rec["user_prompt"] = obj.get("user_prompt")
    return rec


def main() -> None:
    print("PHASE 3 EVALUATION")
    print(RUBRIC)
    if not DOC.exists():
        print(f"ERROR: document not found: {DOC}")
        sys.exit(1)
    print(f"grounding document: {DOC} ({DOC.stat().st_size} bytes)")
    print()
    header = f"{'test':<8} {'status':<14} {'tools':<44} {'score':<6} notes"
    print(header)
    print("-" * len(header))
    for fname in TEST_LOGS:
        path = PHASE3 / fname
        if not path.exists():
            print(f"{fname:<52} (missing log)")
            continue
        rec = load_task_result(path)
        score, notes = score_run(rec)
        tools = ",".join(rec.get("tool_calls") or []) or "-"
        print(f"{fname[:48]:<52} {str(rec.get('status')):<14} {tools[:42]:<44} "
              f"{score:<6} {'; '.join(notes)}")
    print("phase3_eval done")


if __name__ == "__main__":
    main()
