"""Phase 6 — Response Formatter tests."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.audio.response_formatter import ResponseFormatter  # noqa: E402


def trace(success, error=None, quality=None, artifacts=None,
          final_answer=None):
    """Build a Phase-4-shaped trace dict (read-only fixture)."""
    steps = []
    if quality is not None:
        steps.append({
            "step": 7,
            "action": {"tool": "evaluate_stitch", "arguments": {}},
            "observation": {"success": True,
                            "result": {"quality_pass": quality}},
        })
    t = {"success": success, "steps": steps,
         "final_answer": final_answer, "error": error,
         "artifacts": artifacts or []}
    return t


class TestResponseFormatter(unittest.TestCase):
    def setUp(self):
        self.f = ResponseFormatter()

    def test_success_with_quality_and_paths(self):
        full = "/home/emily/MMIP/week11/assignment2_multimodal_agent/" \
               "outputs/panorama/run1/panorama.png"
        r = self.f.format(trace(True, quality=True, artifacts=[full]))
        self.assertTrue(r["success"])
        self.assertIn("完成", r["speech_text"])
        self.assertIn("通過", r["speech_text"])
        self.assertIn("儲存", r["speech_text"])
        # full path verbatim in structured data
        self.assertEqual(r["paths"], [full])
        self.assertIn(full, r["full_text"])
        # speech version shortens the path (no long raw path in speech)
        self.assertNotIn("/home/emily/MMIP", r["speech_text"])

    def test_success_no_quality_no_fabrication(self):
        """Without a quality field, no quality claim may appear."""
        r = self.f.format(trace(True, artifacts=[]))
        self.assertTrue(r["success"])
        self.assertNotIn("品質檢查通過", r["speech_text"])
        self.assertNotIn("品質", r["speech_text"])

    def test_success_quality_failed_stays_honest(self):
        r = self.f.format(trace(True, quality=False))
        self.assertTrue(r["success"])
        self.assertIn("未通過", r["speech_text"])
        self.assertNotIn("品質檢查通過", r["speech_text"])

    def test_failure_never_says_complete(self):
        r = self.f.format(trace(False, error="matching failed: 0 good matches"))
        self.assertFalse(r["success"])
        self.assertIn("失敗", r["speech_text"])
        self.assertNotIn("已完成", r["speech_text"])
        self.assertNotIn("成功", r["speech_text"])
        self.assertIn("0 good matches", r["speech_text"])

    def test_traceback_never_read_aloud(self):
        tb = ("Traceback (most recent call last):\n"
              "  File \"/x/src/stitching.py\", line 42, in stitch_images\n"
              "    cv2.warpPerspective(a, H, (w, h))\n"
              "cv2.error: OpenCV(5.0) error")
        r = self.f.format(trace(False, error=tb))
        self.assertFalse(r["success"])
        self.assertNotIn("Traceback", r["speech_text"])
        self.assertNotIn("stitching.py", r["speech_text"])
        self.assertNotIn("line 42", r["speech_text"])
        self.assertIn("失敗", r["speech_text"])

    def test_full_text_keeps_traceback_but_speech_does_not(self):
        """The structured full text may keep the raw error (for humans
        reading text); the SPEECH version must not."""
        tb = "Traceback (most recent call last):\n  File \"a.py\", line 1\n" \
             "ValueError: boom"
        r = self.f.format(trace(False, error=tb))
        self.assertNotIn("Traceback", r["speech_text"])
        self.assertIn("boom", r["full_text"])

    def test_original_trace_untouched(self):
        t = trace(True, quality=True, artifacts=["/tmp/p.png"])
        before = dict(t)
        self.f.format(t)
        self.assertEqual(t, before)  # formatter must not mutate

    def test_non_dict_result(self):
        r = self.f.format("not a dict")
        self.assertFalse(r["success"])
        self.assertIn("無法解讀", r["speech_text"])
        self.assertEqual(r["paths"], [])

    def test_final_answer_kept_verbatim(self):
        answer = "全景圖已儲存完成，共 2 張產物。"
        t = trace(True, final_answer=answer, artifacts=["/tmp/a.png",
                                                       "/tmp/b.png"])
        r = self.f.format(t)
        self.assertIn(answer, r["speech_text"])
        self.assertEqual(len(r["paths"]), 2)

    def test_dict_artifacts_supported(self):
        t = trace(True, artifacts=[{"path": "/tmp/p.png", "type": "panorama"}])
        r = self.f.format(t)
        self.assertEqual(r["paths"], ["/tmp/p.png"])


if __name__ == "__main__":
    unittest.main()
