"""ReAct agent for EriXNet Assignment 1 (Phase 2).

Loop:
    user task
      -> LLM (system prompt with the registry's tool list)
      -> model replies with exactly one JSON object:
           {"type": "tool",  "name": ..., "arguments": {...}}
           {"type": "final", "answer": ...}
      -> tool: registry.call(name, arguments)  (dict dispatch, NO eval)
      -> tool result becomes the Observation and is fed back to the LLM
      -> repeat until a final answer, a parse failure, or max_steps.

Safety properties (Phase-2 spec):
  * Model output is NEVER executed. It is parsed as JSON and the function
    name/arguments are looked up in the registry; unknown names produce a
    structured error observation — never a fake success.
  * The tool order is chosen by the LLM at runtime; nothing in this module
    hard-codes a per-task call sequence.
  * max_steps bounds the loop; invalid JSON gets a limited number of
    retries and is recorded (never silently dropped).

The module is backend-agnostic: it works with LocalTransformersBackend
(real runs) or any object exposing generate(prompt, system=...,
max_new_tokens=..., temperature=...) -> dict with a 'text' key
(unit tests use a mock).
"""
from __future__ import annotations

import json
import time
from typing import Any, Callable, Optional
from datetime import datetime

import react_prompts as rp


class ActionParseError(ValueError):
    """Raised when the model output cannot be parsed into a valid action."""


# ---------------------------------------------------------------------------
# parsing
# ---------------------------------------------------------------------------
def _strip_code_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        # remove an optional language marker line (e.g. "json")
        if "\n" in t:
            first, rest = t.split("\n", 1)
            if first.strip() in ("json", "JSON", ""):
                t = rest
        else:
            first = t
            if first.strip() in ("json", "JSON"):
                t = ""
    return t.strip()


def parse_action(text: str) -> dict:
    """Parse one model reply into a ReAct action dict.

    Accepts a bare JSON object, a JSON object inside ``` fences, and a
    JSON object embedded in surrounding text (first '{' wins). Returns a
    dict with 'type' in {'tool','final'} plus the fields the protocol
    requires. Raises ActionParseError with a concrete reason otherwise.
    """
    if not isinstance(text, str) or not text.strip():
        raise ActionParseError("empty model output")
    t = _strip_code_fences(text)
    start = t.find("{")
    if start < 0:
        raise ActionParseError(f"no JSON object found in output: {t[:120]!r}")
    # Small models often emit raw newlines inside JSON strings. Try strict
    # JSON first, then a non-strict decoder that allows control characters.
    try:
        obj, _end = json.JSONDecoder().raw_decode(t[start:])
    except json.JSONDecodeError as strict_err:
        try:
            obj, _end = json.JSONDecoder(strict=False).raw_decode(t[start:])
        except json.JSONDecodeError as e:
            raise ActionParseError(
                f"invalid JSON: {e.msg} at position {e.pos}"
            ) from e
    if not isinstance(obj, dict):
        raise ActionParseError("top-level JSON must be an object")
    kind = obj.get("type")
    if kind == "tool":
        name = obj.get("name")
        args = obj.get("arguments")
        if not isinstance(name, str) or not name:
            raise ActionParseError("tool action needs a non-empty string 'name'")
        if args is None:
            args = {}  # model may omit "arguments" for zero-arg functions
        if not isinstance(args, dict):
            raise ActionParseError("tool action needs 'arguments' as a JSON object")
        return {"type": "tool", "name": name, "arguments": args}
    if kind == "final":
        ans = obj.get("answer")
        if not isinstance(ans, str) or not ans.strip():
            raise ActionParseError("final action needs a non-empty string 'answer'")
        return {"type": "final", "answer": ans.strip()}
    raise ActionParseError(f"action 'type' must be 'tool' or 'final', got {kind!r}")


# ---------------------------------------------------------------------------
# agent
# ---------------------------------------------------------------------------
class ReactAgent:
    """A step-bounded ReAct loop on top of (backend, registry)."""

    def __init__(
        self,
        backend: Any,
        registry: Any,
        max_steps: int = 5,
        max_new_tokens: int = 128,
        temperature: float = 0.0,
        json_retries: int = 2,
        observation_chars: int = 700,
        display: Optional[Callable[[str], None]] = None,
        workspace_context: Optional[str] = None,
    ):
        self.backend = backend
        self.registry = registry
        self.max_steps = max(1, int(max_steps))
        self.max_new_tokens = max(1, int(max_new_tokens))
        self.temperature = temperature
        self.json_retries = max(0, int(json_retries))
        self.observation_chars = int(observation_chars)
        self.display = display or (lambda s: None)
        # ONE system prompt per agent, built once from the registry.
        self.system_prompt = rp.build_system_prompt(registry, workspace_context)

    # -- helpers -----------------------------------------------------------
    def _llm(self, retry_note: Optional[str] = None,
             max_new_tokens: Optional[int] = None) -> dict:
        user_prompt = rp.build_user_prompt(
            self._current_task, self._history, self._step_no, self.max_steps,
            retry_note=retry_note,
        )
        if max_new_tokens is None:
            max_new_tokens = self.max_new_tokens
        try:
            res = self.backend.generate(
                user_prompt,
                system=self.system_prompt,
                max_new_tokens=max_new_tokens,
                temperature=self.temperature,
            )
        except Exception as e:  # noqa: BLE001 - generation failure is data, not a crash
            raise ActionParseError(f"LLM generation failed: {e}") from e
        return res

    # -- main loop ----------------------------------------------------------
    def run_task(self, task_id: str, user_task: str, log_path: Optional[str] = None) -> dict:
        """Run one task to completion and return a result dict.

        Result dict:
            task_id, status ('completed' | 'max_steps' | 'failed_parse'),
            final_answer (None unless completed), steps (list of step dicts),
            total_steps, total_seconds, llm_generation_seconds, tool_calls
        If log_path is given, the full execution is written as JSONL.
        """
        self._current_task = user_task
        self._history: list[dict] = []
        self._step_no = 0
        t_start = time.time()
        llm_seconds = 0.0
        tool_calls: list[str] = []
        steps: list[dict] = []
        log_lines: list[dict] = []

        log_lines.append({
            "record": "task_meta",
            "task_id": task_id,
            "user_prompt": user_task,
            "available_functions": self.registry.names(),
            "max_steps": self.max_steps,
            "max_new_tokens_per_step": self.max_new_tokens,
            "backend": getattr(self.backend, "backend_name", type(self.backend).__name__),
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        })

        self.display(f"[{task_id}] TASK: {user_task[:90]}")
        status = "max_steps"
        final_answer: Optional[str] = None

        for step_no in range(1, self.max_steps + 1):
            self._step_no = step_no
            raw_outputs: list[str] = []
            action: Optional[dict] = None
            parse_error: Optional[str] = None
            retry_note: Optional[str] = None

            for attempt in range(1, self.json_retries + 2):  # 1 + retries
                # Retries get up to 2x the token budget: the most common
                # first-attempt failure with small models is a truncated
                # final answer ("Unterminated string"), not bad tool JSON.
                step_tokens = (
                    self.max_new_tokens
                    if attempt == 1
                    else min(512, 2 * self.max_new_tokens)
                )
                res = self._llm(retry_note, max_new_tokens=step_tokens)
                raw = res.get("text", "")
                llm_seconds += float(res.get("inference_seconds", 0.0) or 0.0)
                raw_outputs.append(raw)
                try:
                    action = parse_action(raw)
                    break
                except ActionParseError as e:
                    parse_error = str(e)
                    retry_note = rp.make_retry_note(raw)

            step_record: dict[str, Any] = {
                "record": "step",
                "task_id": task_id,
                "step": step_no,
                "llm_generation_seconds": round(llm_seconds, 3),
                "raw_model_outputs": raw_outputs,
            }

            if action is None:
                # parse failed on every attempt -> record and stop honestly
                step_record.update(
                    decision_summary="PARSE FAILED after all attempts",
                    action_name=None,
                    action_input=None,
                    tool_status=None,
                    observation=None,
                    error=parse_error,
                )
                steps.append(step_record)
                log_lines.append(step_record)
                self.display(f"[step {step_no}/{self.max_steps}] PARSE FAILED: {parse_error}")
                status = "failed_parse"
                break

            if action["type"] == "final":
                step_record.update(
                    decision_summary="final answer",
                    action_name="FINAL",
                    action_input={"answer": action["answer"]},
                    tool_status=None,
                    observation=None,
                )
                steps.append(step_record)
                log_lines.append(step_record)
                final_answer = action["answer"]
                status = "completed"
                self.display(f"[final] {final_answer[:110]}")
                break

            # ---- tool action: dispatch through the registry (no eval) ----
            name, args = action["name"], action["arguments"]
            tool_result = self.registry.call(name, args)
            tool_status = "success" if tool_result.get("success") else "error"
            obs_full = json.dumps(tool_result, ensure_ascii=False, default=str)
            obs_compact = rp.observation_to_compact(tool_result, self.observation_chars)
            tool_calls.append(name)
            decision_summary = (
                f"call {name}({json.dumps(args, ensure_ascii=False)[:120]})"
            )
            step_record.update(
                decision_summary=decision_summary,
                action_name=name,
                action_input=args,
                tool_status=tool_status,
                observation=obs_full,
                parse_retries=len(raw_outputs) - 1,
            )
            steps.append(step_record)
            log_lines.append(step_record)
            self._history.append(
                {"action": rp.action_to_compact(action),
                 "status": tool_status,
                 "observation": obs_compact}
            )
            self.display(
                f"[step {step_no}/{self.max_steps}] {name} "
                f"{json.dumps(args, ensure_ascii=False)[:80]} -> {tool_status}"
            )

        total_seconds = time.time() - t_start
        result = {
            "task_id": task_id,
            "status": status,
            "final_answer": final_answer,
            "steps": steps,
            "total_steps": len(steps),
            "total_seconds": round(total_seconds, 2),
            "llm_generation_seconds": round(llm_seconds, 2),
            "tool_calls": tool_calls,
        }
        log_lines.append({
            "record": "task_result",
            "task_id": task_id,
            "status": status,
            "final_answer": final_answer,
            "total_steps": len(steps),
            "total_seconds": round(total_seconds, 2),
            "llm_generation_seconds": round(llm_seconds, 2),
            "tool_calls": tool_calls,
            "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        })

        if log_path:
            with open(log_path, "a", encoding="utf-8") as f:
                for line in log_lines:
                    f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")

        self.display(
            f"[done] status={status} steps={len(steps)} "
            f"llm_gen={llm_seconds:.1f}s total={total_seconds:.1f}s"
        )
        return result


# ---------------------------------------------------------------------------
# convenience: standard task definitions for the acceptance runs
# ---------------------------------------------------------------------------
TASKS = {
    "t1a": (
        "react_task1_prompt_a.jsonl",
        5,
        "請幫我整理這個專案主要在做什麼、有哪些主要元件，以及目前的開發進度。",
    ),
    "t1b": (
        "react_task1_prompt_b.jsonl",
        5,
        "假設我要接手這個專案，請閱讀相關說明文件，告訴我它的目的、主要模組和目前狀態，最後整理成一份摘要。",
    ),
    "t2": (
        "react_task2.jsonl",
        7,
        "請幫我確認目前日期時間，搜尋專案中的實驗數據文件，讀取數值並計算平均值，"
        "最後告訴我分析結果。",
    ),
}
