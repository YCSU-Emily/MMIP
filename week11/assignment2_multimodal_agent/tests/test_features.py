"""Unit tests for detect_keypoints (Function 3).

Synthetic textured images with fixed seeds (reproducible). No network, no
GPU, no real photos. Every result is json.dumps-tested.
"""

import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

from src.tools.features import detect_keypoints


def _textured(w=480, h=360, seed=7):
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, (h, w, 3), dtype=np.uint8)
    for _ in range(12):
        x, y = int(rng.integers(0, w - 40)), int(rng.integers(0, h - 40))
        color = tuple(int(v) for v in rng.integers(0, 255, 3))
        cv2.rectangle(img, (x, y), (x + 40, y + 30), color, -1)
    cv2.putText(img, "erixnet orb test", (20, 320),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
    return img


class DetectKeypointsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_feat_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.img = _textured()
        self.gray = cv2.cvtColor(self.img, cv2.COLOR_BGR2GRAY)

    def _result(self, *a, **kw):
        res = detect_keypoints(*a, **kw)
        json.dumps(res)
        return res

    # --- normal cases -------------------------------------------------
    def test_bgr_textured(self):
        res = self._result(self.img)
        self.assertTrue(res["success"])
        self.assertGreater(res["keypoint_count"], 0)
        self.assertEqual(res["descriptor_shape"], [res["keypoint_count"], 32])
        self.assertEqual((res["image_width"], res["image_height"]), (480, 360))
        self.assertEqual(res["detector"], "ORB")
        self.assertEqual(res["parameters"]["nfeatures"], 1500)
        self.assertIsNone(res["error"])
        self.assertIn("ORB", res["summary"])

    def test_gray_textured(self):
        res = self._result(self.gray)
        self.assertTrue(res["success"])
        self.assertGreater(res["keypoint_count"], 0)

    def test_nfeatures_cap(self):
        res = self._result(self.img, nfeatures=25)
        self.assertTrue(res["success"])
        self.assertLessEqual(res["keypoint_count"], 25)
        self.assertEqual(res["parameters"]["nfeatures"], 25)

    def test_keypoint_format_and_bounds(self):
        res = self._result(self.img)
        for kp in res["keypoints"]:
            self.assertEqual(len(kp), 3)
            self.assertTrue(0 <= kp[0] <= 480 and 0 <= kp[1] <= 360, "out of bounds: %r" % kp)
        self.assertEqual(len(res["keypoints"]), res["keypoint_count"])

    def test_descriptors_format(self):
        res = self._result(self.img)
        self.assertEqual(len(res["descriptors"]), res["keypoint_count"])
        row = res["descriptors"][0]
        self.assertEqual(len(row), 32)
        self.assertTrue(all(isinstance(v, int) and 0 <= v <= 255 for v in row))

    def test_reproducible_same_image(self):
        r1 = self._result(self.img)
        r2 = self._result(self.img)
        self.assertEqual(r1["keypoint_count"], r2["keypoint_count"])
        self.assertEqual(r1["descriptors"], r2["descriptors"])

    def test_file_path_input(self):
        path = os.path.join(self.tmp, "tex.png")
        cv2.imwrite(path, self.img)
        res = self._result(path)
        self.assertTrue(res["success"])
        self.assertGreater(res["keypoint_count"], 0)
        self.assertEqual(res["image_width"], 480)

    # --- zero keypoints (legitimate success) --------------------------
    def test_black_image_zero_keypoints(self):
        res = self._result(np.zeros((100, 100, 3), np.uint8))
        self.assertTrue(res["success"])
        self.assertEqual(res["keypoint_count"], 0)
        self.assertIsNone(res["descriptor_shape"])
        self.assertEqual(res["keypoints"], [])
        self.assertIsNone(res["descriptors"])
        self.assertIn("0 keypoints", res["summary"])

    def test_uniform_gray_zero_keypoints(self):
        res = self._result(np.full((80, 80), 128, np.uint8))
        self.assertTrue(res["success"])
        self.assertEqual(res["keypoint_count"], 0)

    # --- failure cases ------------------------------------------------
    def test_none_input(self):
        res = self._result(None)
        self.assertFalse(res["success"])
        self.assertIn("None", res["error"])
        self.assertEqual(res["keypoint_count"], 0)

    def test_wrong_type(self):
        res = self._result(12345)
        self.assertFalse(res["success"])
        self.assertIn("unsupported input type", res["error"])

    def test_empty_image(self):
        res = self._result(np.zeros((0, 0, 3), np.uint8))
        self.assertFalse(res["success"])
        self.assertIn("empty", res["error"])

    def test_unsupported_channels(self):
        res = self._result(np.zeros((20, 20, 5), np.uint8))
        self.assertFalse(res["success"])
        self.assertIn("channel", res["error"])

    def test_unsupported_ndim(self):
        res = self._result(np.zeros((4, 20, 20, 3), np.uint8))
        self.assertFalse(res["success"])
        self.assertIn("dimensions", res["error"])

    def test_non_uint8_dtype(self):
        res = self._result(np.full((20, 20), 0.5, np.float32))
        self.assertFalse(res["success"])
        self.assertIn("uint8", res["error"])

    def test_missing_file(self):
        res = self._result(os.path.join(self.tmp, "nope.png"))
        self.assertFalse(res["success"])
        self.assertIn("not found", res["error"])

    def test_undecodable_file(self):
        bad = os.path.join(self.tmp, "bad.png")
        with open(bad, "w") as f:
            f.write("plain text, not an image\n" * 20)
        res = self._result(bad)
        self.assertFalse(res["success"])
        self.assertIn("not a decodable image", res["error"])

    def test_bad_params(self):
        for bad in (dict(nfeatures=0), dict(scale_factor=1.0), dict(nlevels=-1)):
            res = self._result(self.img, **bad)
            self.assertFalse(res["success"])
            self.assertIn("parameter error", res["summary"])


if __name__ == "__main__":
    unittest.main()
