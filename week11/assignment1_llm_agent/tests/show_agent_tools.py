"""Show how the ReAct agent 'sees' the five functions.

Prints the exact system prompt built DYNAMICALLY from the Function
Registry (no hard-coded copy), plus the protocol the model must follow.
Used for the Phase-2 evidence screenshot.

Run:
    ~/miniconda3/envs/mmipQuiz/bin/python tests/show_agent_tools.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import react_prompts  # noqa: E402
from react_registry import WORKSPACE_CONTEXT, build_react_registry  # noqa: E402

reg = build_react_registry()
print(f"Functions registered in the registry: {len(reg)} -> {reg.names()}")
print()
print("Exact system prompt handed to the LLM (built at runtime from the registry):")
print("-" * 72)
print(react_prompts.build_system_prompt(reg, WORKSPACE_CONTEXT))
print("-" * 72)
print()
print("Step prompt example (task + compact history + JSON instruction):")
print(react_prompts.build_user_prompt(
    "請幫我整理這個專案主要在做什麼。",
    [{"action": 'search_local_files {"directory": "data", "keyword": "README"}',
      "status": "success",
      "observation": '{"success": true, "result": {"matches": [...]}}'},
    ],
    step=2, max_steps=5,
))
print()
print("show_agent_tools done")
