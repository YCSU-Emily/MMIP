"""Phase 3: three prompting techniques for the six-experiment comparison.

The three techniques (zero-shot / few-shot / structured ReAct) share, by
construction:
  * the same function-schema block, rendered from the Function Registry at
    runtime (one source of truth — this module never hard-codes tool
    definitions),
  * the same strict single-JSON action protocol,
  * the same observation / final-answer / safety rules.

They differ only in what guidance about tool use the model receives:
  A. Zero-shot:       identity + schemas + protocol + rules. No examples.
  B. Few-shot:        A + one to two short worked examples (different
                      domain, never containing the Phase-3 task answer).
  C. Structured ReAct: A + an explicit ReAct execution framework requiring
                      a short observable decision "summary" field in every
                      step JSON, one tool per step, next step decided from
                      the real Observation.

Note: only a SHORT, observable decision summary is required — the model is
never asked to reveal hidden chain-of-thought.
"""
from __future__ import annotations

from typing import Any, Optional

from react_prompts import TOOL_PROTOCOL_EXAMPLE, FINAL_PROTOCOL_EXAMPLE, _args_spec

# The ONE task used by all six experiments (verbatim from the Phase-3 spec).
TASK_PROMPT = (
    "請搜尋專案中的研究筆記，找到介紹 ReAct 的文件，讀取內容，"
    "並整理 ReAct 的核心概念、執行流程及其在 AI Agent 中的用途。"
    "答案必須根據實際文件內容，不可以自行編造。"
)

# Shared, factual workspace context (environment facts, not a task script:
# the model must still search for and read the document itself).
WORKSPACE_CONTEXT = (
    "This workspace is the Assignment-1 agent project directory. "
    "Several text documents live under 'data/': project documentation, "
    "research notes about AI agent architectures, and numeric experiment "
    "data. The exact file you need is NOT named for you: locate it with "
    "search_local_files (matching is case-insensitive, file names first, "
    "then file contents) and then read it with read_text_file."
)


def tool_spec_block(registry: Any) -> str:
    """Render the five registered functions (name/desc/args) from the
    registry — identical text in all three technique prompts."""
    lines = ["Available functions (ONLY these may be called):"]
    for i, name in enumerate(registry.names(), 1):
        lines.append(f"{i}. {name} — {registry.description(name)}")
        spec = _args_spec(registry, name)
        if spec == "no arguments":
            lines.append("   arguments: (none)")
        else:
            lines.append(f"   arguments: {{{spec}}}")
    return "\n".join(lines)


def _protocol_block() -> str:
    return "\n".join([
        "At each step reply with EXACTLY ONE JSON object and nothing else:",
        f"  call a tool: {TOOL_PROTOCOL_EXAMPLE}",
        f"  finish task: {FINAL_PROTOCOL_EXAMPLE}",
        "",
        "Rules:",
        "- Only call functions listed above; pass exactly the arguments given.",
        "- Tool results you receive are Observations. Never invent or assume",
        "  tool results; every statement in your final answer must be based",
        "  on real Observations you actually received.",
        "- Never guess file paths or file contents.",
        "- If a search returns no useful matches, try a different short",
        "  single-word keyword before concluding a file does not exist.",
        "  Never repeat the same keyword twice.",
        "- When the task is complete, reply with the final JSON object.",
        "- Your 'answer' must be self-contained and in the user's language.",
    ])


def build_zero_shot(registry: Any, workspace_context: Optional[str] = None) -> str:
    """Technique A: no tool-use examples at all."""
    lines = [
        "You are EriXNet, a ReAct AI agent. You complete user tasks by",
        "calling tools step by step until the task is done.",
        "",
        tool_spec_block(registry),
        "",
    ]
    if workspace_context:
        lines.append(f"Workspace: {workspace_context}")
        lines.append("")
    lines.append(_protocol_block())
    return "\n".join(lines)


_EXAMPLES = """\
WORKED EXAMPLES (illustrative only; the observations below are made up
for demonstration — in your run every observation comes from a real
tool call, so NEVER copy these values):

Example 1:
  TASK: What is today's date and time? Then compute 12*8.
  step 1: {"type": "tool", "name": "get_current_datetime", "arguments": {}}
  observation: {"success": true, "content": "2026-01-01 09:00:00 CST"}
  step 2: {"type": "tool", "name": "calculate", "arguments": {"expression": "12*8"}}
  observation: {"success": true, "content": 96}
  step 3: {"type": "final", "answer": "Today is 2026-01-01 09:00:00 CST, and 12*8 = 96."}

Example 2:
  TASK: Find the experiment data file and tell me what it contains.
  step 1: {"type": "tool", "name": "search_local_files", "arguments": {"directory": "data", "keyword": "experiment"}}
  observation: {"success": true, "content": "data/experiment_data.txt"}
  step 2: {"type": "tool", "name": "read_text_file", "arguments": {"file_path": "data/experiment_data.txt"}}
  observation: {"success": true, "content": "date, temperature_c, humidity_pct, ..."}
  step 3: {"type": "final", "answer": "The experiment data file is data/experiment_data.txt; it lists daily temperature and humidity samples."}
"""


def build_few_shot(registry: Any, workspace_context: Optional[str] = None) -> str:
    """Technique B: zero-shot base + two short worked examples (different
    domain — they never contain the Phase-3 task answer)."""
    return "\n".join([
        build_zero_shot(registry, workspace_context),
        "",
        _EXAMPLES,
    ])


_STRUCTURED = """\
ReAct execution framework (follow this exactly):
- You work in a loop: decide -> act -> observe -> decide -> ... until the
  task is complete.
- Every step starts with a SHORT decision summary (1-2 sentences: what the
  task/history tells you, and why you choose this next action). Put it in
  the SAME JSON object under the "summary" field:
    tool step:  {"type": "tool", "name": "<fn>", "arguments": {...}, "summary": "..."}
    final step: {"type": "final", "answer": "<answer>", "summary": "..."}
- Choose exactly ONE tool per step (or the final answer).
- The next action must be decided from the Observation you actually
  received; do not pre-plan the whole sequence.
- Do not fabricate Observations; never claim a tool result you have not
  received.
- Output the final answer only when the task is truly complete."""


def build_structured_react(registry: Any, workspace_context: Optional[str] = None) -> str:
    """Technique C: zero-shot base + explicit ReAct framework (summary
    field required, one tool per step, decisions grounded in observations).
    The action JSON protocol itself is unchanged; "summary" is an optional
    extra field the agent's parser already tolerates."""
    base = build_zero_shot(registry, workspace_context)
    return "\n".join([base, "", _STRUCTURED])
