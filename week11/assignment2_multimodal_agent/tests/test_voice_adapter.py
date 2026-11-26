"""Phase 6 — Voice Request Adapter tests."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.audio.voice_adapter import VoiceRequestAdapter  # noqa: E402


def stt_ok(text, lang="zh"):
    return {"success": True, "text": text, "language": lang,
            "duration": 1.0, "backend": "fake", "error": None}


class TestVoiceAdapter(unittest.TestCase):
    def setUp(self):
        self.a = VoiceRequestAdapter()

    def test_success_produces_task(self):
        text = "請幫我拼接這兩張照片"
        r = self.a.build_task(stt_ok(text))
        self.assertTrue(r["success"])
        self.assertEqual(r["task_text"], text)
        self.assertEqual(r["recognized_text"], text)
        self.assertEqual(r["language"], "zh")
        self.assertIsNone(r["error"])

    def test_task_text_is_verbatim_copy(self):
        """The recognized text must NEVER be rewritten, trimmed, or
        'improved' — byte-identical copy only."""
        texts = [
            "請幫我拼接 /home/user/a.png 和 /home/user/b.png",
            "   leading and trailing spaces   ",
            "檢查這張照片 /tmp/x.jpg 的清晰度",
            "stitch these two photos please",
            "混合中英 mix english 和中文",
        ]
        for t in texts:
            r = self.a.build_task(stt_ok(t))
            self.assertTrue(r["success"])
            self.assertEqual(r["task_text"], t, repr(t))
            self.assertEqual(r["recognized_text"], t)

    def test_no_path_fabrication(self):
        """If the user did not say a path, no path may appear."""
        r = self.a.build_task(stt_ok("拼接照片"))
        self.assertTrue(r["success"])
        self.assertEqual(r["task_text"], "拼接照片")
        self.assertNotIn("/", r["task_text"])

    def test_stt_failure_no_task(self):
        r = self.a.build_task({"success": False, "text": "", "language": None,
                               "duration": 0.0, "backend": "whisper",
                               "error": "model unavailable"})
        self.assertFalse(r["success"])
        self.assertIsNone(r["task_text"])
        self.assertIsNone(r["recognized_text"])
        self.assertIn("model unavailable", r["error"])

    def test_empty_text_no_task(self):
        for blank in ("", "   ", "\t\n", "\u3000\u3000", None):
            r = self.a.build_task(stt_ok(blank if blank is not None else ""))
            self.assertFalse(r["success"], repr(blank))
            self.assertIsNone(r["task_text"])

    def test_non_string_text_rejected(self):
        r = self.a.build_task({"success": True, "text": 12345,
                               "language": "zh", "duration": 1.0,
                               "backend": "fake", "error": None})
        self.assertFalse(r["success"])

    def test_non_dict_rejected(self):
        for bad in (None, "text", ["list"], 42):
            r = self.a.build_task(bad)
            self.assertFalse(r["success"], repr(bad))

    def test_language_preserved(self):
        r = self.a.build_task(stt_ok("hello", lang="en"))
        self.assertEqual(r["language"], "en")


if __name__ == "__main__":
    unittest.main()
