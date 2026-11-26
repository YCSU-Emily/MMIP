"""Unit tests for the five Assignment-1 functions (tools.py).

Run from the assignment1_llm_agent directory:
    ~/miniconda3/envs/mmipQuiz/bin/python -m unittest tests.test_tools -v
"""
import sys
import time
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

import tools  # noqa: E402


class TestGetCurrentDatetime(unittest.TestCase):
    def test_success_returns_structured_fields(self):
        r = tools.get_current_datetime()
        self.assertTrue(r["success"])
        self.assertIsNone(r["error"])
        for key in ("datetime", "date", "time", "day_of_week", "timezone",
                    "utc_offset", "unix_timestamp"):
            self.assertIn(key, r["result"])

    def test_values_are_current(self):
        before = int(time.time())
        r = tools.get_current_datetime()
        after = int(time.time())
        self.assertTrue(before <= r["result"]["unix_timestamp"] <= after)
        # date has shape YYYY-MM-DD
        d = r["result"]["date"]
        self.assertEqual(len(d), 10)
        self.assertEqual(d[4], "-")
        self.assertEqual(d[7], "-")


class TestCalculate(unittest.TestCase):
    # happy paths
    def test_add(self):
        self.assertEqual(tools.calculate("2+2")["result"], 4)

    def test_precedence_and_parentheses(self):
        self.assertEqual(tools.calculate("(3+5)*2")["result"], 16)
        self.assertEqual(tools.calculate("3+5*2")["result"], 13)

    def test_division_returns_float(self):
        self.assertEqual(tools.calculate("10/4")["result"], 2.5)

    def test_floor_div_and_mod(self):
        self.assertEqual(tools.calculate("7//2")["result"], 3)
        self.assertEqual(tools.calculate("7%3")["result"], 1)

    def test_power(self):
        self.assertEqual(tools.calculate("2**10")["result"], 1024)

    def test_unary_minus(self):
        self.assertEqual(tools.calculate("-3+1")["result"], -2)

    def test_functions_whitelist(self):
        self.assertEqual(tools.calculate("sqrt(16)")["result"], 4.0)
        self.assertEqual(tools.calculate("abs(-5)")["result"], 5)
        self.assertEqual(tools.calculate("min(3, 9)")["result"], 3)
        self.assertEqual(tools.calculate("floor(2.9)")["result"], 2)

    # error paths
    def test_empty_expression(self):
        r = tools.calculate("")
        self.assertFalse(r["success"])
        self.assertIn("non-empty", r["error"])

    def test_non_string_input(self):
        for bad in (None, 123, ["2+2"]):
            r = tools.calculate(bad)
            self.assertFalse(r["success"], bad)

    def test_invalid_syntax(self):
        r = tools.calculate("1+;2")
        self.assertFalse(r["success"])
        self.assertIn("syntax", r["error"])

    def test_division_by_zero(self):
        r = tools.calculate("1/0")
        self.assertFalse(r["success"])
        self.assertIn("division by zero", r["error"])

    def test_rejects_names_and_attributes(self):
        for bad in ("__import__('os')", "os.system('id')", "a.b", "x=1"):
            r = tools.calculate(bad)
            self.assertFalse(r["success"], bad)

    def test_rejects_call_of_unknown_function(self):
        self.assertFalse(tools.calculate("print(1)")["success"])
        self.assertFalse(tools.calculate("eval('2+2')")["success"])

    def test_rejects_huge_power(self):
        self.assertFalse(tools.calculate("9**9**9")["success"])

    def test_rejects_too_long_expression(self):
        self.assertFalse(tools.calculate("1+" * 300 + "1")["success"])

    def test_success_flag_and_error_none(self):
        r = tools.calculate("6*7")
        self.assertTrue(r["success"])
        self.assertIsNone(r["error"])
        self.assertEqual(r["result"], 42)


class TestSearchLocalFiles(unittest.TestCase):
    def test_filename_match_in_data(self):
        r = tools.search_local_files("data", "experiment")
        self.assertTrue(r["success"])
        paths = [m["path"] for m in r["result"]["matches"]]
        self.assertIn("data/experiment_data.txt", paths)

    def test_content_match(self):
        r = tools.search_local_files("data", "humidity")
        self.assertTrue(r["success"])
        self.assertGreaterEqual(r["result"]["match_count"], 2)
        self.assertTrue(any(m["match_type"] == "content"
                            for m in r["result"]["matches"]))

    def test_no_match_is_success_with_zero(self):
        r = tools.search_local_files("data", "zzz_no_such_keyword_zzz")
        self.assertTrue(r["success"])
        self.assertEqual(r["result"]["match_count"], 0)

    def test_missing_keyword(self):
        r = tools.search_local_files("data", "")
        self.assertFalse(r["success"])

    def test_nonexistent_directory(self):
        r = tools.search_local_files("data/no_such_dir", "x")
        self.assertFalse(r["success"])
        self.assertIn("not found", r["error"])

    def test_directory_outside_assignment_rejected(self):
        r = tools.search_local_files("/home/emily", "x")
        self.assertFalse(r["success"])
        self.assertIn("outside", r["error"])

    def test_traversal_outside_rejected(self):
        r = tools.search_local_files("../../..", "x")
        self.assertFalse(r["success"])
        self.assertIn("outside", r["error"])

    def test_relative_subpath_allowed(self):
        r = tools.search_local_files("data/../data", "experiment")
        self.assertTrue(r["success"])
        self.assertGreaterEqual(r["result"]["match_count"], 1)


class TestReadTextFile(unittest.TestCase):
    def test_read_experiment_data(self):
        r = tools.read_text_file("data/experiment_data.txt")
        self.assertTrue(r["success"])
        self.assertIn("E001", r["result"]["content"])
        self.assertEqual(r["size_bytes"], Path(SRC.parent, "data/experiment_data.txt").stat().st_size)
        self.assertGreater(r["lines"], 5)

    def test_read_research_notes(self):
        r = tools.read_text_file("data/research_notes.txt")
        self.assertTrue(r["success"])
        self.assertIn("ReAct", r["result"]["content"])

    def test_missing_file(self):
        r = tools.read_text_file("data/nope.txt")
        self.assertFalse(r["success"])
        self.assertIn("not found", r["error"])

    def test_path_traversal_rejected(self):
        r = tools.read_text_file("../../../etc/passwd")
        self.assertFalse(r["success"])
        self.assertIn("outside", r["error"])

    def test_absolute_path_outside_rejected(self):
        r = tools.read_text_file("/etc/hostname")
        self.assertFalse(r["success"])
        self.assertIn("outside", r["error"])

    def test_empty_and_non_string_input(self):
        self.assertFalse(tools.read_text_file("")["success"])
        self.assertFalse(tools.read_text_file(None)["success"])

    def test_directory_is_not_a_file(self):
        r = tools.read_text_file("data")
        self.assertFalse(r["success"])


class TestAnalyzeText(unittest.TestCase):
    def test_basic_counts(self):
        r = tools.analyze_text("hello world hello")
        self.assertTrue(r["success"])
        self.assertEqual(r["result"]["characters"], 17)
        self.assertEqual(r["result"]["words"], 3)
        kw = {k["keyword"]: k["count"] for k in r["result"]["top_keywords"]}
        self.assertEqual(kw["hello"], 2)

    def test_lines_and_sentences(self):
        r = tools.analyze_text("one two.\nthree four!")
        self.assertEqual(r["result"]["lines"], 2)
        self.assertEqual(r["result"]["sentences"], 2)

    def test_stopwords_removed(self):
        r = tools.analyze_text("the cat and the dog")
        kw = [k["keyword"] for k in r["result"]["top_keywords"]]
        self.assertNotIn("the", kw)
        self.assertNotIn("and", kw)

    def test_cjk_text(self):
        r = tools.analyze_text("人工智能測試資料")
        self.assertTrue(r["success"])
        self.assertGreaterEqual(r["result"]["words"], 8)
        self.assertGreaterEqual(len(r["result"]["top_keywords"]), 1)

    def test_empty_and_non_string(self):
        self.assertFalse(tools.analyze_text("")["success"])
        self.assertFalse(tools.analyze_text("   ")["success"])
        self.assertFalse(tools.analyze_text(123)["success"])

    def test_too_long_text_rejected(self):
        self.assertFalse(tools.analyze_text("a" * 300_000)["success"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
