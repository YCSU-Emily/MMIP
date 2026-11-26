"""Unit tests for match_features (Function 4).

Synthetic descriptors (fixed seeds). No network, no GPU, no real photos.
Includes the F3->F4 integration check (detect_keypoints output fed directly
into match_features). Every result is json.dumps-tested.
"""

import json
import unittest

import cv2
import numpy as np

from src.tools.features import detect_keypoints
from src.tools.matching import match_features


def _descriptors_from_image(img):
    orb = cv2.ORB_create(nfeatures=400)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    kp, des = orb.detectAndCompute(gray, None)
    return des


def _textured(w=320, h=240, seed=11):
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, (h, w, 3), dtype=np.uint8)
    for _ in range(10):
        x, y = int(rng.integers(0, w - 30)), int(rng.integers(0, h - 30))
        cv2.circle(img, (x + 15, y + 15), 15,
                   tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
    cv2.putText(img, "match test", (15, 200),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 0, 0), 2)
    return img


class MatchFeaturesTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(99)
        self.same = rng.integers(0, 255, (300, 32), dtype=np.uint8)
        self.shifted = np.roll(self.same, 4, axis=0)  # partial similarity
        rng2 = np.random.default_rng(1234)
        self.other = rng2.integers(0, 255, (300, 32), dtype=np.uint8)  # fully different

    def _result(self, *a, **kw):
        res = match_features(*a, **kw)
        json.dumps(res)
        return res

    # --- normal cases -------------------------------------------------
    def test_identical_descriptors(self):
        res = self._result(self.same, self.same)
        self.assertTrue(res["success"])
        self.assertGreater(res["raw_match_count"], 0)
        self.assertGreater(res["good_match_count"], 0)
        self.assertEqual(res["good_match_count"], len(res["good_matches"]))
        self.assertEqual(res["good_match_count"], len(res["match_distances"]))
        self.assertEqual(res["ratio_threshold"], 0.75)
        for g in res["good_matches"]:
            self.assertEqual(len(g), 3)
            self.assertTrue(0 <= g[0] < 300 and 0 <= g[1] < 300)
            self.assertGreaterEqual(g[2], 0)  # Hamming distance

    def test_identical_have_many_zero_distance(self):
        res = self._result(self.same, self.same)
        self.assertTrue(any(d == 0 for d in res["match_distances"]))

    def test_partially_similar(self):
        img = _textured(seed=5)
        d1 = _descriptors_from_image(img)
        d2 = _descriptors_from_image(np.roll(img, 20, axis=1))  # shifted copy
        res = self._result(d1, d2)
        self.assertTrue(res["success"])
        self.assertGreater(res["good_match_count"], 0)
        self.assertLessEqual(res["good_match_count"], res["raw_match_count"])

    def test_fully_different(self):
        res = self._result(self.same, self.other)
        self.assertTrue(res["success"])
        # random descriptors: most fail the ratio test
        self.assertLess(res["good_match_count"], res["raw_match_count"])
        self.assertLess(res["good_match_count"], 20)

    def test_stricter_threshold_never_increases_good(self):
        loose = self._result(self.same, self.shifted, ratio_threshold=0.95)
        strict = self._result(self.same, self.shifted, ratio_threshold=0.5)
        self.assertLessEqual(strict["good_match_count"], loose["good_match_count"])

    def test_nested_list_input(self):
        d1 = self.same.tolist()
        res = self._result(d1, d1)
        self.assertTrue(res["success"])
        self.assertGreater(res["good_match_count"], 0)
        # same answer as the ndarray form
        res_arr = self._result(self.same, self.same)
        self.assertEqual(res["good_match_count"], res_arr["good_match_count"])

    # --- edge / failure cases ----------------------------------------
    def test_none_descriptors(self):
        res = self._result(None, self.same)
        self.assertFalse(res["success"])
        self.assertIn("None", res["error"])
        res2 = self._result(self.same, None)
        self.assertFalse(res2["success"])

    def test_empty_descriptors(self):
        res = self._result(np.zeros((0, 32), np.uint8), self.same)
        self.assertFalse(res["success"])
        self.assertIn("empty", res["error"])
        res_list = self._result([], self.same)
        self.assertFalse(res_list["success"])

    def test_single_descriptor_other_side(self):
        # k=1 -> ratio test inapplicable -> honest 0 good matches
        res = self._result(self.same, self.same[:1])
        self.assertTrue(res["success"])
        self.assertEqual(res["good_match_count"], 0)
        self.assertIn("ratio test not applicable", res["summary"])

    def test_1d_shape(self):
        res = self._result(np.zeros(32, np.uint8), self.same)
        self.assertFalse(res["success"])
        self.assertIn("2-D", res["error"])

    def test_wrong_width(self):
        bad = np.zeros((50, 16), np.uint8)
        res = self._result(bad, self.same)
        self.assertFalse(res["success"])
        self.assertIn("32 dims", res["error"])

    def test_float_dtype_rejected(self):
        bad = np.zeros((50, 32), np.float32)
        res = self._result(bad, self.same)
        self.assertFalse(res["success"])
        self.assertIn("integer", res["error"])

    def test_values_out_of_range_rejected(self):
        bad = np.full((50, 32), 300, np.int32)
        res = self._result(bad, self.same)
        self.assertFalse(res["success"])
        self.assertIn("uint8 range", res["error"])

    def test_bad_ratio_threshold(self):
        for bad in (0.0, 1.0, -0.5, 1.5, "0.75"):
            res = self._result(self.same, self.same, ratio_threshold=bad)
            self.assertFalse(res["success"])
            self.assertIn("ratio_threshold", res["error"])

    def test_unsupported_type(self):
        res = self._result("not descriptors", self.same)
        self.assertFalse(res["success"])
        self.assertIn("unsupported type", res["error"])

    # --- F3 -> F4 integration -----------------------------------------
    def test_integration_f3_output_into_f4(self):
        img = _textured(seed=21)
        f3a = detect_keypoints(img)
        f3b = detect_keypoints(np.roll(img, 15, axis=1))
        self.assertTrue(f3a["success"] and f3b["success"])
        # pass the nested-list descriptors straight through (pure JSON path)
        res = self._result(f3a["descriptors"], f3b["descriptors"])
        self.assertTrue(res["success"])
        self.assertGreater(res["good_match_count"], 0)
        self.assertEqual(res["descriptor_count_1"], f3a["keypoint_count"])
        self.assertEqual(res["descriptor_count_2"], f3b["keypoint_count"])
        # indices must address the F3 keypoint arrays (for homography)
        for i1, i2, _ in res["good_matches"]:
            self.assertTrue(0 <= i1 < len(f3a["keypoints"]))
            self.assertTrue(0 <= i2 < len(f3b["keypoints"]))

    def test_integration_zero_descriptors_from_f3(self):
        black = np.zeros((100, 100, 3), np.uint8)
        f3a = detect_keypoints(black)
        self.assertTrue(f3a["success"])
        self.assertIsNone(f3a["descriptors"])
        res = self._result(f3a["descriptors"], f3a["descriptors"])
        self.assertFalse(res["success"])
        self.assertIn("None", res["error"])


if __name__ == "__main__":
    unittest.main()
