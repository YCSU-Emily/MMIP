"""Demo: Function Registry contents + dispatch samples (compact, one
screenful). The detailed per-function schema is covered by the unit
tests; the full OpenAI-style export is in to_openai_tools().

Run:
    ~/miniconda3/envs/mmipQuiz/bin/python tests/run_registry_demo.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import registry  # noqa: E402

reg = registry.build_default_registry()

print(f"EriXNet Assignment 1 - Function Registry ({len(reg)} registered functions)")
print("  " + "-" * 68)
for i, name in enumerate(reg.names(), 1):
    props = reg.schema(name).get("properties", {})
    args = ", ".join(props) if props else "(none)"
    print(f"  {i}. {name:<22} args: {args}   :: {reg.description(name)[:52]}")
print("dispatch via registry.call():")
for call in [
    ("calculate", {"expression": "6*7"}),
    ("get_current_datetime", {}),
    ("analyze_text", {"text": "tool tool loop"}),
    ("no_such_function", {}),
    ("calculate", {}),
]:
    name, args = call
    r = reg.call(name, args)
    brief = r["result"] if r["success"] else r["error"]
    if isinstance(brief, dict):
        brief = json.dumps(brief, ensure_ascii=False, default=str)[:56]
    else:
        brief = str(brief)[:78]
    print(f"  call('{name}', {args}) -> success={r['success']} :: {brief}")
print(f"to_openai_tools() export: {len(reg.to_openai_tools())} function entries")
print("registry demo done")
