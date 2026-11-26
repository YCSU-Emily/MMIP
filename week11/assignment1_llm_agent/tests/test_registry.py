"""Unit tests for the Function Registry (registry.py)."""
import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

import registry  # noqa: E402
import tools  # noqa: E402

EXPECTED = [
    "get_current_datetime",
    "calculate",
    "search_local_files",
    "read_text_file",
    "analyze_text",
]


class TestRegistration(unittest.TestCase):
    def setUp(self):
        self.reg = registry.build_default_registry()

    def test_exactly_five_functions(self):
        self.assertEqual(len(self.reg), 5)

    def test_all_five_registered(self):
        self.assertEqual(self.reg.names(), sorted(EXPECTED))
        for name in EXPECTED:
            self.assertIn(name, self.reg)

    def test_every_function_has_description_and_schema(self):
        for name in EXPECTED:
            desc = self.reg.description(name)
            self.assertTrue(desc.strip())
            schema = self.reg.schema(name)
            self.assertEqual(schema["type"], "object")
            self.assertIn("properties", schema)

    def test_schemas_match_real_signatures(self):
        self.assertEqual(self.reg.schema("calculate")["required"], ["expression"])
        self.assertEqual(self.reg.schema("search_local_files")["required"],
                         ["directory", "keyword"])
        self.assertEqual(self.reg.schema("read_text_file")["required"], ["file_path"])
        self.assertEqual(self.reg.schema("analyze_text")["required"], ["text"])
        self.assertEqual(self.reg.schema("get_current_datetime")["properties"], {})

    def test_duplicate_registration_raises(self):
        with self.assertRaises(ValueError):
            self.reg.register("calculate", tools.calculate, "dup")

    def test_bad_registration_raises(self):
        with self.assertRaises(ValueError):
            self.reg.register("x", tools.calculate, "")
        with self.assertRaises(TypeError):
            self.reg.register("y", "not-callable", "d")


class TestDispatch(unittest.TestCase):
    def setUp(self):
        self.reg = registry.build_default_registry()

    def test_call_get_current_datetime(self):
        r = self.reg.call("get_current_datetime", {})
        self.assertTrue(r["success"])
        self.assertIn("date", r["result"])

    def test_call_calculate(self):
        r = self.reg.call("calculate", {"expression": "6*7"})
        self.assertTrue(r["success"])
        self.assertEqual(r["result"], 42)

    def test_call_search_and_read(self):
        r = self.reg.call("search_local_files", {"directory": "data", "keyword": "experiment"})
        self.assertTrue(r["success"])
        r2 = self.reg.call("read_text_file",
                           {"file_path": "data/experiment_data.txt"})
        self.assertTrue(r2["success"])
        self.assertIn("E007", r2["result"]["content"])

    def test_call_analyze_text(self):
        r = self.reg.call("analyze_text", {"text": "agent agent tool"})
        self.assertTrue(r["success"])
        kw = {k["keyword"]: k["count"] for k in r["result"]["top_keywords"]}
        self.assertEqual(kw.get("agent"), 2)

    def test_unknown_function_returns_error(self):
        r = self.reg.call("fly_to_moon", {})
        self.assertFalse(r["success"])
        self.assertIn("unknown function", r["error"])
        self.assertIn("calculate", r["error"])  # lists available names

    def test_missing_required_argument(self):
        r = self.reg.call("calculate", {})
        self.assertFalse(r["success"])
        self.assertIn("missing required argument", r["error"])

    def test_unknown_argument_rejected(self):
        r = self.reg.call("calculate", {"expression": "1+1", "bogus": 1})
        self.assertFalse(r["success"])
        self.assertIn("unknown argument", r["error"])

    def test_wrong_type_rejected(self):
        r = self.reg.call("calculate", {"expression": 123})
        self.assertFalse(r["success"])
        self.assertIn("must be of type 'string'", r["error"])

    def test_arguments_must_be_dict(self):
        r = self.reg.call("get_current_datetime", "oops")
        self.assertFalse(r["success"])
        self.assertIn("JSON object", r["error"])

    def test_tool_error_propagates_as_data(self):
        r = self.reg.call("calculate", {"expression": "1/0"})
        self.assertFalse(r["success"])
        self.assertIn("division by zero", r["error"])

    def test_openai_tools_export(self):
        export = self.reg.to_openai_tools()
        self.assertEqual(len(export), 5)
        for item in export:
            self.assertEqual(item["type"], "function")
            self.assertIn("name", item["function"])
            self.assertIn("parameters", item["function"])


class TestNoEvalSecurity(unittest.TestCase):
    """The registry/tools must not contain eval/exec dispatch paths."""

    def setUp(self):
        self.reg = registry.build_default_registry()

    def test_no_eval_or_exec_in_source(self):
        # Look for BARE eval(/exec( calls (the model's own
        # PyTorch model.eval() is an attribute call and is fine).
        import re
        for fname in ("tools.py", "registry.py", "llm_backend.py"):
            src = (SRC / fname).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"(?<![\w.])eval\(", src),
                               f"{fname} contains a bare eval( call")
            self.assertIsNone(re.search(r"(?<![\w.])exec\(", src),
                               f"{fname} contains a bare exec( call")

    def test_registry_never_accepts_code_text(self):
        # a model trying to 'call' python code via the registry gets data errors,
        # not execution:
        r = self.reg.call("calculate", {"expression": "open('/etc/passwd').read()"})
        self.assertFalse(r["success"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
