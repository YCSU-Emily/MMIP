"""Show the final results of the three real ReAct tasks (Phase 2).

Reads the three JSONL execution logs and prints status, tool calls,
timing and the full final answer of each task. Used for the Phase-2
evidence screenshot and the summary log.

Run:
    ~/miniconda3/envs/mmipQuiz/bin/python tests/show_final_results.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
TASKS = [
    ("Task 1 / Prompt A", "react_task1_prompt_a.jsonl"),
    ("Task 1 / Prompt B", "react_task1_prompt_b.jsonl"),
    ("Task 2", "react_task2.jsonl"),
]

print("EriXNet Assignment 1 - Phase 2: final results of the three real tasks")
print("=" * 72)
for label, fname in TASKS:
    path = LOGS / fname
    final = None
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec.get("record") == "task_result":
            final = rec
    if final is None:
        print(f"[{label}] {fname}: NO task_result record found")
        continue
    print(f"[{label}]  {fname}")
    print(f"  status: {final['status']} | steps: {final['total_steps']} | "
          f"llm_gen: {final['llm_generation_seconds']}s | "
          f"total: {final['total_seconds']}s")
    print(f"  tool calls: {final['tool_calls']}")
    ans = final.get("final_answer") or "(none)"
    print("  final answer:")
    for ln in ans.splitlines():
        print(f"    {ln}")
    print("-" * 72)
print("show_final_results done")
