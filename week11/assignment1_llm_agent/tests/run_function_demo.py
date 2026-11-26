"""Demo: call the five functions directly (one happy path + one error
case each). Prints compact real results; the full JSON also goes to
stdout so it can be tee'd into logs/.

Run:
    ~/miniconda3/envs/mmipQuiz/bin/python tests/run_function_demo.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import tools  # noqa: E402


def show(title, r):
    mark = "OK  " if r["success"] else "ERR "
    result = r["result"]
    if isinstance(result, dict):
        summary = ", ".join(f"{k}={v!r}" for k, v in list(result.items())[:4])
    else:
        summary = repr(result)
    print(f"[{mark}] {title}: {summary}")
    if r["error"]:
        print(f"        error: {r['error']}")


print("=" * 72)
print("EriXNet Assignment 1 - Phase 1: the five functions")
print("=" * 72)

r = tools.get_current_datetime()
show("1. get_current_datetime()", r)

r = tools.calculate("(22.5+21.0+19.5+18.0+20.2+23.1+24.4)/7")
show("2a. calculate('(22.5+21.0+19.5+18.0+20.2+23.1+24.4)/7')", r)
r = tools.calculate("__import__('os').system('id')")
show("2b. calculate('__import__(...)') [must be rejected]", r)

r = tools.search_local_files("data", "experiment")
show("3. search_local_files('data', 'experiment')", r)
r = tools.search_local_files("../../..", "x")
show("3b. search_local_files('../../..') [outside -> must fail]", r)

r = tools.read_text_file("data/experiment_data.txt")
if r["success"]:
    lines = r["result"]["content"].splitlines()
    print(f"[OK  ] 4. read_text_file('data/experiment_data.txt'): "
          f"lines={r['lines']}, size={r['size_bytes']}B, first={lines[0][:60]!r}")
else:
    show("4. read_text_file(...)", r)
r = tools.read_text_file("../../../etc/passwd")
show("4b. read_text_file('../../../etc/passwd') [traversal -> must fail]", r)

r = tools.analyze_text("ReAct agents interleave reasoning and actions. "
                       "Reasoning and actions improve task success.")
show("5. analyze_text('ReAct agents ...')", r)
r = tools.analyze_text("")
show("5b. analyze_text('') [empty -> must fail]", r)

print("=" * 72)
print("full JSON of each successful call (compact, one per line):")
for name, args in [
    ("get_current_datetime", {}),
    ("calculate", {"expression": "(22.5+21.0+19.5+18.0+20.2+23.1+24.4)/7"}),
    ("search_local_files", {"directory": "data", "keyword": "experiment"}),
    ("read_text_file", {"file_path": "data/experiment_data.txt"}),
    ("analyze_text", {"text": "ReAct agents interleave reasoning and actions."}),
]:
    fn = getattr(tools, name)
    r = fn(**args)
    if name == "read_text_file" and r["success"]:
        r = {**r, "result": r["result"]["content"][:80] + "..."}
    print(json.dumps({"call": name, **r}, ensure_ascii=False, default=str)[:400])
print("demo done")
