"""Prompt construction for the ReAct agent (EriXNet Assignment 1, Phase 2).

Design goals (see Phase-2 spec):
  * The tool list is generated DYNAMICALLY from the Function Registry
    (names, descriptions, parameter schemas). There is exactly ONE place
    where tool definitions live — the registry. This module only renders
    them into prompt text; nothing is duplicated or hard-coded here.
  * The protocol is a strict single-JSON-object protocol, because the
    small local model (Qwen2.5-3B) handles compact structured output far
    more reliably than free-form ReAct text:

        tool step:  {"type": "tool",  "name": "<function>", "arguments": {...}}
        final step: {"type": "final", "answer": "<answer>"}

  * Prompts stay short (CPU model runs at ~2.6 tokens/s); history is
    compact, and observations are truncated by the agent before being
    inserted (the full observation is kept in the execution log).
"""
from __future__ import annotations

import json
from typing import Any, Optional

TOOL_PROTOCOL_EXAMPLE = (
    '{"type": "tool", "name": "<function_name>", "arguments": {}}'
)
FINAL_PROTOCOL_EXAMPLE = '{"type": "final", "answer": "<your answer>"}'


def _args_spec(registry: Any, name: str) -> str:
    """Render the argument spec of one function from its schema."""
    props = registry.schema(name).get("properties", {})
    required = set(registry.schema(name).get("required", []))
    if not props:
        return "no arguments"
    parts = []
    for pname, p in props.items():
        mark = "" if pname in required else " (optional)"
        parts.append(f'"{pname}": {p.get("type", "any")}{mark}')
    return ", ".join(parts)


def build_system_prompt(registry: Any, workspace_context: Optional[str] = None) -> str:
    """Build the system prompt, listing ALL registered functions.

    The list is produced from the registry at call time, so the prompt
    can never drift out of sync with what registry.call() accepts.
    *workspace_context* (optional) adds a factual description of the
    files the agent may work with — environment context, not a task
    script: the LLM still chooses every tool call and its order.
    """
    lines = [
        "You are EriXNet, a ReAct AI agent. You complete user tasks by",
        "calling tools step by step. Available functions (ONLY these may",
        "be called):",
    ]
    for i, name in enumerate(registry.names(), 1):
        lines.append(f"{i}. {name} — {registry.description(name)}")
        spec = _args_spec(registry, name)
        if spec == "no arguments":
            lines.append(f"   arguments: (none)")
        else:
            lines.append(f"   arguments: {{{spec}}}")
    lines += [
        "",
    ]
    if workspace_context:
        lines += [f"Workspace: {workspace_context}"]
    lines += [
        "At each step reply with EXACTLY ONE JSON object and nothing else:",
        f'  call a tool: {TOOL_PROTOCOL_EXAMPLE}',
        f'  finish task: {FINAL_PROTOCOL_EXAMPLE}',
        "",
        "Rules:",
        "- Use the most suitable function for the next part of the task.",
        "- Only call functions listed above; pass exactly the arguments given.",
        "- Tool results you receive are Observations. Never invent or assume",
        "  tool results; base every statement on real Observations.",
        "- If the task refers to a project, its documents or its data, first",
        "  locate the relevant files with search_local_files, read them with",
        "  read_text_file, and answer strictly from their actual content.",
        "- Never guess file paths or file contents.",
        "- If a search returns no useful matches, try a different short "
        "single-word keyword (e.g. 'README', 'project', 'experiment').",
        "  before concluding a file does not exist. Never repeat the same",
        "  keyword twice.",
        "- When the task is complete, reply with the final JSON object.",
        "- Your 'answer' must be self-contained and in the user's language.",
    ]
    return "\n".join(lines)


def build_user_prompt(
    user_task: str,
    history: list[dict],
    step: int,
    max_steps: int,
    retry_note: Optional[str] = None,
) -> str:
    """Build the per-step user prompt (task + compact history).

    *history* entries: {"action": str, "observation": str, "status": str}
    """
    lines = [f"TASK: {user_task}", f"Step: {step} of max {max_steps}", ""]
    if not history:
        lines.append("History: (none yet)")
    else:
        lines.append("History:")
        for h in history:
            lines.append(f"  action: {h['action']}")
            lines.append(f"  status: {h['status']}")
            lines.append(f"  observation: {h['observation']}")
    lines.append("")
    lines.append(
        "Reply with exactly one JSON object: either a tool call or the final answer."
    )
    if retry_note:
        lines.append("")
        lines.append(retry_note)
    return "\n".join(lines)


def make_retry_note(raw_output: str, limit: int = 220) -> str:
    """Short corrective hint appended after an invalid (non-JSON) reply."""
    snippet = raw_output.strip()
    if len(snippet) > limit:
        snippet = snippet[:limit] + "..."
    return (
        "Your previous reply was not a valid JSON action object: "
        f'"{snippet}". Reply again with EXACTLY ONE JSON object: '
        f"{TOOL_PROTOCOL_EXAMPLE} or {FINAL_PROTOCOL_EXAMPLE}"
    )


def action_to_compact(action: dict) -> str:
    """One-line rendering of a parsed action for history display."""
    if action.get("type") == "final":
        ans = action.get("answer", "")
        return f"FINAL ANSWER: {ans[:120]}"
    return (
        f"{action.get('name')} {json.dumps(action.get('arguments', {}), ensure_ascii=False)}"
    )


def observation_to_compact(tool_result: dict, limit: int = 700) -> str:
    """Compact rendering of a tool result for the prompt history.

    The agent keeps the FULL result in the log; only a truncated version
    goes into the next prompt to keep CPU generation fast.
    """
    s = json.dumps(tool_result, ensure_ascii=False, default=str)
    if len(s) > limit:
        s = s[:limit] + " ...(truncated, full result in log)"
    return s
