"""Phase 2 unit tests for the ReAct agent (mock LLM, real registry).

Covers (Phase-2 spec, section 8):
  1.  LLM Action JSON parsing          (test_parse_*)
  2.  Final Answer parsing             (test_parse_final*)
  3.  valid function call              (test_valid_function_call)
  4.  non-existent function            (test_unknown_function_not_faked)
  5.  invalid arguments                (test_invalid_arguments_error)
  6.  observation returned to the LLM  (test_observation_returned_to_llm)
  7.  max steps limit                  (test_max_steps_stops_loop)
  8.  invalid JSON handling            (test_invalid_json_retry / exhausted)
  9.  task completion detection        (test_completion_status)
  10. execution log completeness       (test_log_completeness)
plus: no eval/exec of model output in the agent source.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

import react_agent as ra  # noqa: E402
from registry import build_default_registry  # noqa: E402


class MockLLM:
    """Stand-in LLM: returns canned replies, records every prompt."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts: list[str] = []
        self.system_prompts: list[str] = []
        self.calls = 0
        self.backend_name = "mock-llm"

    def generate(self, prompt, system=None, max_new_tokens=128, temperature=0.0):
        self.prompts.append(prompt)
        self.system_prompts.append(system)
        self.calls += 1
        text = self.responses.pop(0) if self.responses else (
            '{"type": "final", "answer": "default done"}'
        )
        return {
            "text": text,
            "inference_seconds": 0.01,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "backend": "mock",
        }


TOOL_CALC = '{"type": "tool", "name": "calculate", "arguments": {"expression": "6*7"}}'
TOOL_UNKNOWN = '{"type": "tool", "name": "fly_to_moon", "arguments": {}}'
TOOL_BADARGS = '{"type": "tool", "name": "calculate", "arguments": {}}'
FINAL_42 = '{"type": "final", "answer": "6*7 = 42"}'
GARBAGE = "I think we should just do something, hmm."


def agent_for(responses, **kw):
    mock = MockLLM(responses)
    reg = build_default_registry()
    a = ra.ReactAgent(mock, reg, **kw)
    return a, mock


class TestParse(unittest.TestCase):
    # 1. action JSON parsing
    def test_parse_tool_plain(self):
        a = ra.parse_action(TOOL_CALC)
        self.assertEqual(a["type"], "tool")
        self.assertEqual(a["name"], "calculate")
        self.assertEqual(a["arguments"], {"expression": "6*7"})

    def test_parse_tool_with_code_fence(self):
        a = ra.parse_action("```json\n" + TOOL_CALC + "\n```")
        self.assertEqual(a["name"], "calculate")

    def test_parse_tool_with_surrounding_text(self):
        a = ra.parse_action("Sure, let me do that. " + TOOL_CALC)
        self.assertEqual(a["arguments"], {"expression": "6*7"})

    # 2. final answer parsing
    def test_parse_final_plain(self):
        a = ra.parse_action(FINAL_42)
        self.assertEqual(a["type"], "final")
        self.assertEqual(a["answer"], "6*7 = 42")

    def test_parse_final_with_trailing_text(self):
        a = ra.parse_action(FINAL_42 + " (that is all)")
        self.assertEqual(a["answer"], "6*7 = 42")

    def test_parse_final_with_raw_newlines_in_string(self):
        # small models emit raw control characters inside JSON strings
        a = ra.parse_action('{"type": "final", "answer": "第一行\n第二行"}')
        self.assertEqual(a["answer"], "第一行\n第二行")

    def test_parse_invalid_cases(self):
        for bad in ["", "   ", GARBAGE, "[]",
                    '{"type": "weird"}',
                    '{"type": "tool", "name": 5, "arguments": {}}',
                    '{"type": "tool", "name": "x", "arguments": "oops"}',
                    '{"type": "final"}']:
            with self.assertRaises(ra.ActionParseError, msg=bad):
                ra.parse_action(bad)

    def test_parse_tool_missing_arguments_defaults_to_empty(self):
        # models commonly omit "arguments" for zero-argument functions
        a = ra.parse_action('{"type": "tool", "name": "get_current_datetime"}')
        self.assertEqual(a["arguments"], {})


class TestReactLoop(unittest.TestCase):
    def test_valid_function_call(self):
        a, mock = agent_for([TOOL_CALC, FINAL_42])
        r = a.run_task("t", "calc 6*7")
        self.assertEqual(r["status"], "completed")
        self.assertEqual(r["tool_calls"], ["calculate"])
        step = r["steps"][0]
        self.assertEqual(step["tool_status"], "success")
        # the real tool result (42) is inside the observation
        self.assertIn("42", step["observation"])

    def test_unknown_function_not_faked(self):
        a, _ = agent_for([TOOL_UNKNOWN, FINAL_42])
        r = a.run_task("t", "fly")
        step = r["steps"][0]
        self.assertEqual(step["tool_status"], "error")
        self.assertIn("unknown function", step["observation"])
        self.assertEqual(step["action_name"], "fly_to_moon")
        # agent continues after the error and can still finish
        self.assertEqual(r["status"], "completed")

    def test_invalid_arguments_error(self):
        a, _ = agent_for([TOOL_BADARGS, FINAL_42])
        r = a.run_task("t", "calc")
        step = r["steps"][0]
        self.assertEqual(step["tool_status"], "error")
        self.assertIn("missing required argument", step["observation"])

    # 6. observation must go back into the LLM prompt
    def test_observation_returned_to_llm(self):
        a, mock = agent_for([TOOL_CALC, FINAL_42])
        a.run_task("t", "calc")
        # second prompt (step 2) must contain the observation of step 1
        self.assertIn("42", mock.prompts[1])
        self.assertIn("action:", mock.prompts[1])

    # 7. max steps
    def test_max_steps_stops_loop(self):
        a, mock = agent_for([TOOL_CALC] * 10, max_steps=3)
        r = a.run_task("t", "loop forever")
        self.assertEqual(r["status"], "max_steps")
        self.assertEqual(r["total_steps"], 3)
        self.assertIsNone(r["final_answer"])
        self.assertEqual(mock.calls, 3)

    # 8. invalid JSON handling
    def test_invalid_json_retry_then_success(self):
        a, mock = agent_for([GARBAGE, GARBAGE, FINAL_42], json_retries=2)
        r = a.run_task("t", "j")
        self.assertEqual(r["status"], "completed")
        self.assertEqual(r["final_answer"], "6*7 = 42")
        self.assertEqual(mock.calls, 3)
        # retry prompt carries the corrective hint
        self.assertIn("not a valid JSON action", mock.prompts[1])

    def test_invalid_json_exhausted(self):
        a, _ = agent_for([GARBAGE] * 5, json_retries=2)
        r = a.run_task("t", "j")
        self.assertEqual(r["status"], "failed_parse")
        self.assertIsNone(r["final_answer"])
        self.assertIsNotNone(r["steps"][-1]["error"])

    # 9. completion detection
    def test_completion_status(self):
        a, _ = agent_for([FINAL_42])
        r = a.run_task("t", "direct answer")
        self.assertEqual(r["status"], "completed")
        self.assertEqual(r["final_answer"], "6*7 = 42")
        self.assertEqual(r["total_steps"], 1)
        self.assertEqual(r["steps"][0]["action_name"], "FINAL")

    # 10. log completeness
    def test_log_completeness(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "run.jsonl")
            a, _ = agent_for([TOOL_CALC, FINAL_42])
            a.run_task("task-42", "calc 6*7", log_path=log)
            lines = [json.loads(x) for x in open(log, encoding="utf-8")]
        meta, step = lines[0], lines[1]
        result = lines[-1]
        self.assertEqual(meta["record"], "task_meta")
        self.assertEqual(len(lines), 4)  # meta + 2 steps + task_result
        self.assertEqual(meta["task_id"], "task-42")
        self.assertIn("calc 6*7", meta["user_prompt"])
        self.assertEqual(
            meta["available_functions"],
            ["analyze_text", "calculate", "get_current_datetime",
             "read_text_file", "search_local_files"],
        )
        for field in ("step", "decision_summary", "action_name", "action_input",
                      "tool_status", "observation", "llm_generation_seconds"):
            self.assertIn(field, step)
        self.assertEqual(step["step"], 1)
        self.assertEqual(result["record"], "task_result")
        for field in ("status", "final_answer", "total_steps", "total_seconds",
                      "llm_generation_seconds", "tool_calls"):
            self.assertIn(field, result)


class TestSourceSafety(unittest.TestCase):
    def test_no_eval_or_exec_in_agent_source(self):
        src = (HERE.parent / "src" / "react_agent.py").read_text(encoding="utf-8")
        src2 = (HERE.parent / "src" / "react_prompts.py").read_text(encoding="utf-8")
        for s in (src, src2):
            self.assertIsNone(
                re.search(r"(?<![\w.])eval\(", s), "eval( found in Phase-2 source"
            )
            self.assertIsNone(
                re.search(r"(?<![\w.])exec\(", s), "exec( found in Phase-2 source"
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
