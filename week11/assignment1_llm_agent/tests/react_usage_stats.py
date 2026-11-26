"""Usage statistics over the three real ReAct task logs (Phase 2).

Reads logs/react_task1_prompt_a.jsonl, react_task1_prompt_b.jsonl and
react_task2.jsonl, counts every actual tool call recorded by the agent,
and verifies that all five functions were used at least once.

Run:
    ~/miniconda3/envs/mmipQuiz/bin/python tests/react_usage_stats.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
TASK_FILES = [
    "react_task1_prompt_a.jsonl",
    "react_task1_prompt_b.jsonl",
    "react_task2.jsonl",
]
EXPECTED = ["analyze_text", "calculate", "get_current_datetime",
            "read_text_file", "search_local_files"]

print("EriXNet Assignment 1 - Phase 2: real ReAct tool-usage statistics")
print("=" * 72)
per_task: dict[str, Counter] = {}
total = Counter()
errors = 0
for fname in TASK_FILES:
    path = LOGS / fname
    if not path.exists():
        print(f"  [MISSING] {fname}")
        continue
    c = Counter()
    statuses = Counter()
    final = None
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec.get("record") == "step" and rec.get("action_name") not in (None, "FINAL"):
            c[rec["action_name"]] += 1
            statuses[rec.get("tool_status")] += 1
        if rec.get("record") == "task_result":
            final = rec
    per_task[fname] = c
    total.update(c)
    print(f"  {fname}: steps={final['total_steps'] if final else '?'} "
          f"status={final['status'] if final else '?'} tools={dict(c)} "
          f"tool_errors={statuses.get('error', 0)}")

print("-" * 72)
print("total tool calls across the three real tasks:")
for name in EXPECTED:
    mark = "OK " if total.get(name, 0) >= 1 else "NOT USED"
    print(f"  {name:<22} {total.get(name, 0):>3}   [{mark}]")
used = [n for n in EXPECTED if total.get(n, 0) >= 1]
print("-" * 72)
print(f"functions used by real ReAct runs: {len(used)}/5")
print("all five functions used: " + ("YES" if len(used) == 5 else "NO"))
print("usage stats done")
