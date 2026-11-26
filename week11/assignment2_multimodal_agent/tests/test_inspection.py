"""Unit tests for inspect_image (Function 2).

No network, no GPU. All images are generated in-test (reproducible seeds).
"""

import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

from src.tools.inspection import inspect_image


class InspectImageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_insp_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _result(self, *a, **kw):
        res = inspect_image(*a, **kw)
        json.dumps(res)
        return res

    # --- normal cases -------------------------------------------------
    def test_bgr_array(self):
        img = np.full((60, 80, 3), 100, np.uint8)
        res = self._result(img)
        self.assertEqual(res["status"], "ok")
        s = res["summary"]
        self.assertEqual((s["width"], s["height"], s["channels"]), (80, 60, 3))
        self.assertEqual(s["color_space"], "BGR")
        self.assertEqual(s["dtype"], "uint8")
        # uniform BGR(100,100,100) converts to uniform gray 100.0
        self.assertAlmostEqual(s["mean_brightness"], 100.0, delta=0.1)
        self.assertAlmostEqual(s["std_brightness"], 0.0, delta=0.1)
        self.assertIsNone(s["file_size_bytes"])
        self.assertTrue(s["decoded"])

    def test_gray_array(self):
        img = np.full((32, 40), 200, np.uint8)
        res = self._result(img)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["summary"]["channels"], 1)
        self.assertEqual(res["summary"]["color_space"], "GRAY")
        self.assertAlmostEqual(res["summary"]["mean_brightness"], 200.0)

    def test_bgra_array(self):
        img = np.full((20, 30, 4), 50, np.uint8)
        res = self._result(img)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["summary"]["color_space"], "BGRA")
        self.assertEqual(res["summary"]["channels"], 4)

    def test_file_path(self):
        path = os.path.join(self.tmp, "x.png")
        img = (np.arange(40 * 60 * 3).reshape(60, 40, 3) % 256).astype(np.uint8)
        cv2.imwrite(path, img)
        res = self._result(path)
        self.assertEqual(res["status"], "ok")
        self.assertEqual((res["summary"]["width"], res["summary"]["height"]), (40, 60))
        self.assertGreater(res["summary"]["file_size_bytes"], 0)

    def test_float32_array_accepted_and_reported(self):
        img = np.full((16, 16, 3), 0.5, np.float32)
        res = self._result(img)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["summary"]["dtype"], "float32")

    def test_white_image_brightness(self):
        res = self._result(np.full((10, 10), 255, np.uint8))
        self.assertAlmostEqual(res["summary"]["mean_brightness"], 255.0)
        self.assertAlmostEqual(res["summary"]["std_brightness"], 0.0)

    def test_array_with_source_path_reports_file_size(self):
        path = os.path.join(self.tmp, "y.png")
        img = np.full((10, 10, 3), 77, np.uint8)
        cv2.imwrite(path, img)
        res = self._result(img, source_path=path)
        self.assertGreater(res["summary"]["file_size_bytes"], 0)

    # --- failure cases ------------------------------------------------
    def test_none_input(self):
        res = self._result(None)
        self.assertEqual(res["status"], "error")
        self.assertIsNone(res["summary"])
        self.assertIn("None", res["error"])

    def test_empty_array(self):
        res = self._result(np.zeros((0, 0, 3), np.uint8))
        self.assertEqual(res["status"], "error")
        self.assertIn("empty", res["error"])

    def test_unsupported_channel_count(self):
        res = self._result(np.zeros((10, 10, 5), np.uint8))
        self.assertEqual(res["status"], "error")
        self.assertIn("channel", res["error"])

    def test_unsupported_ndim(self):
        res = self._result(np.zeros((4, 10, 10, 3), np.uint8))
        self.assertEqual(res["status"], "error")
        self.assertIn("dimensions", res["error"])

    def test_unsupported_dtype(self):
        res = self._result(np.zeros((10, 10), np.int32))
        self.assertEqual(res["status"], "error")
        self.assertIn("dtype", res["error"])

    def test_missing_file(self):
        res = self._result(os.path.join(self.tmp, "missing.png"))
        self.assertEqual(res["status"], "error")
        self.assertIn("not found", res["error"])

    def test_undecodable_file(self):
        bad = os.path.join(self.tmp, "bad.png")
        with open(bad, "w") as f:
            f.write("this is not an image file at all, just plain text.\n" * 10)
        res = self._result(bad)
        self.assertEqual(res["status"], "error")
        self.assertIn("not a decodable image", res["error"])

    def test_wrong_input_type(self):
        res = self._result(12345)
        self.assertEqual(res["status"], "error")
        self.assertIn("path string or numpy array", res["error"])


if __name__ == "__main__":
    unittest.main()
