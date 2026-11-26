"""Phase 3 unit tests: prompt builders, shared schema block, leak guards,
parser compatibility with the 'summary' field, token counting wrapper,
and the evaluation rubric. All use mocks — no model, no network.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import phase3_prompts as p3           # noqa: E402
from react_registry import build_react_registry  # noqa: E402
from react_agent import parse_action, ActionParseError  # noqa: E402
from run_phase3 import CountingBackend  # noqa: E402
from phase3_eval import score_run, load_task_result  # noqa: E402

EXPECTED = sorted([
    "get_current_datetime",
    "calculate",
    "search_local_files",
    "read_text_file",
    "analyze_text",
])


def _three_prompts():
    reg = build_react_registry()
    return (
        p3.build_zero_shot(reg, p3.WORKSPACE_CONTEXT),
        p3.build_few_shot(reg, p3.WORKSPACE_CONTEXT),
        p3.build_structured_react(reg, p3.WORKSPACE_CONTEXT),
    )


class TestPromptBuilders(unittest.TestCase):
    def setUp(self):
        self.zero, self.few, self.structured = _three_prompts()

    def test_all_five_functions_listed_in_all_three(self):
        for name in EXPECTED:
            self.assertIn(name, self.zero)
            self.assertIn(name, self.few)
            self.assertIn(name, self.structured)

    def test_shared_spec_block_identical_across_techniques(self):
        """Single source of truth: the tool list text must be identical in
        all three prompts (rendered from the same registry)."""
        reg = build_react_registry()
        block = p3.tool_spec_block(reg)
        for p in (self.zero, self.few, self.structured):
            self.assertIn(block, p)

    def test_all_three_share_protocol_and_safety(self):
        for frag in ('{"type": "tool"', '{"type": "final"',
                     "Never invent or assume", "Never guess file paths"):
            for p in (self.zero, self.few, self.structured):
                self.assertIn(frag, p)

    def test_zero_shot_has_no_worked_examples(self):
        self.assertNotIn("WORKED EXAMPLES", self.zero)
        self.assertNotIn("Example 1", self.zero)

    def test_few_shot_has_two_examples(self):
        self.assertIn("WORKED EXAMPLES", self.few)
        self.assertIn("Example 1", self.few)
        self.assertIn("Example 2", self.few)

    def test_few_shot_does_not_leak_task_answer(self):
        """The examples must demonstrate the protocol but must NOT contain
        the Phase-3 task subject (ReAct) — that would leak the target
        document's content."""
        start = self.few.index("WORKED EXAMPLES")
        examples = self.few[start:]
        self.assertNotIn("react", examples.lower())
        self.assertNotIn("研究筆記", examples)

    def test_structured_requires_summary_field(self):
        self.assertIn('"summary"', self.structured)
        self.assertIn("ONE tool per step", self.structured)
        self.assertNotIn('"summary"', self.zero)

    def test_task_prompt_is_the_spec_text(self):
        self.assertIn("ReAct", p3.TASK_PROMPT)
        self.assertIn("不可以自行編造", p3.TASK_PROMPT)


class TestParserCompatibility(unittest.TestCase):
    """The structured-technique JSON adds a 'summary' field; the Phase-2
    parser must tolerate it (no Phase-2 file changes)."""

    def test_tool_with_summary_parses(self):
        a = parse_action('{"type": "tool", "name": "search_local_files", '
                         '"arguments": {"directory": "data", "keyword": "notes"}, '
                         '"summary": "I need to locate the notes first."}')
        self.assertEqual(a["type"], "tool")
        self.assertEqual(a["name"], "search_local_files")
        self.assertEqual(a["arguments"]["keyword"], "notes")

    def test_final_with_summary_parses(self):
        a = parse_action('{"type": "final", "answer": "done", "summary": "ok"}')
        self.assertEqual(a["type"], "final")
        self.assertEqual(a["answer"], "done")

    def test_plain_protocol_still_parses(self):
        a = parse_action('{"type": "tool", "name": "get_current_datetime"}')
        self.assertEqual(a["arguments"], {})


class _MockBackend:
    backend_name = "mock"

    def __init__(self, text: str = "hello", ptok: int = 10, ctok: int = 4):
        self._text = text
        self._ptok = ptok
        self._ctok = ctok
        self.calls = 0

    def generate(self, prompt, system=None, max_new_tokens=128, temperature=0.0):
        self.calls += 1
        return {"text": self._text, "inference_seconds": 0.0,
                "prompt_tokens": self._ptok, "completion_tokens": self._ctok}


class TestCountingBackend(unittest.TestCase):
    def test_accumulates_token_deltas(self):
        inner = _MockBackend(ptok=10, ctok=4)
        cb = CountingBackend(inner)
        cb.generate("x")
        cb.generate("y")
        self.assertEqual(cb.prompt_tokens, 20)
        self.assertEqual(cb.completion_tokens, 8)
        self.assertEqual(cb.backend_name, "mock")
        self.assertEqual(inner.calls, 2)


GOOD_ANSWER = (
    "ReAct (Reason + Act) 的核心概念：代理在每一步交錯執行推理與行動"
    "(interleaves reasoning traces with actions)。"
    "執行流程：Thought -> Action -> Observation 循環，直到代理輸出最終答案"
    "(the loop stops when the agent emits a final answer)。"
    "在 AI Agent 中的用途：當任務需要多步驟、依序且相互依賴的工具呼叫"
    "(several tool calls in a dependent order) 時，ReAct 表現良好。"
)
WRONG_DOC_ANSWER = (
    "這個專案是一個 Weather Tracker，collector.py 負責讀取每日溫度與濕度，"
    "目前的進度是週報計算中。"
)


class TestRubric(unittest.TestCase):
    def test_score5_perfect_run(self):
        rec = {"status": "completed",
               "tool_calls": ["search_local_files", "read_text_file"],
               "final_answer": GOOD_ANSWER}
        score, notes = score_run(rec)
        self.assertEqual(score, 5, notes)

    def test_completed_without_tools_is_zero(self):
        rec = {"status": "completed", "tool_calls": [],
               "final_answer": GOOD_ANSWER}
        score, _ = score_run(rec)
        self.assertEqual(score, 0)

    def test_not_completed_with_tools_is_one(self):
        rec = {"status": "max_steps",
               "tool_calls": ["search_local_files"],
               "final_answer": None}
        score, _ = score_run(rec)
        self.assertEqual(score, 1)

    def test_wrong_document_grounding_is_two(self):
        rec = {"status": "completed",
               "tool_calls": ["search_local_files", "read_text_file"],
               "final_answer": WRONG_DOC_ANSWER}
        score, _ = score_run(rec)
        self.assertEqual(score, 2)

    def test_only_one_function_is_two(self):
        rec = {"status": "completed", "tool_calls": ["read_text_file"],
               "final_answer": GOOD_ANSWER}
        score, _ = score_run(rec)
        self.assertEqual(score, 2)


class TestEvalOnRealLogs(unittest.TestCase):
    def test_loads_phase2_jsonl_without_error(self):
        path = ROOT / "logs" / "react_task2.jsonl"
        self.assertTrue(path.exists(), "Phase-2 acceptance log missing")
        rec = load_task_result(path)
        self.assertEqual(rec.get("status"), "completed")
        self.assertIn("tool_calls", rec)


if __name__ == "__main__":
    unittest.main()
