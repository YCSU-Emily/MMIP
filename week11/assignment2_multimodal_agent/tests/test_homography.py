"""Unit tests for estimate_homography (Function 5).

Synthetic point sets with fixed seeds (reproducible), ground-truth
transform verification. No network, no GPU, no real photos.
"""

import json
import unittest

import numpy as np

from src.tools.homography import estimate_homography


def _points_and_matches(H_gt, n=200, seed=5, jitter=0.0):
    """Random point cloud in image2; image1 points = H_gt applied. Returns (kp1, kp2, matches)."""
    rng = np.random.default_rng(seed)
    p2 = rng.uniform(5, 400, size=(n, 2))
    ones = np.ones((n, 1))
    p1 = (H_gt @ np.hstack([p2, ones]).T).T[:, :2]
    kp1 = [[float(x), float(y), 8.0] for x, y in p1]
    kp2 = [[float(x), float(y), 8.0] for x, y in p2]
    matches = [[i, i, 0] for i in range(n)]
    return kp1, kp2, matches


def _H(tx, ty, angle_deg=0.0):
    """Translation (+ optional rotation) matrix, image2 -> image1."""
    a = np.deg2rad(angle_deg)
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, tx], [s, c, ty], [0, 0, 1]], dtype=np.float64)


class EstimateHomographyTest(unittest.TestCase):
    def _result(self, *a, **kw):
        res = estimate_homography(*a, **kw)
        json.dumps(res)
        return res

    # --- ground truth -------------------------------------------------
    def test_known_translation(self):
        H_gt = _H(60, -30)
        kp1, kp2, m = _points_and_matches(H_gt)
        res = self._result(kp1, kp2, m)
        self.assertTrue(res["success"])
        H_est = np.array(res["homography_matrix"])
        self.assertLess(np.max(np.abs(H_est - H_gt)), 1e-2)
        self.assertEqual(res["inlier_count"], res["total_matches"])
        self.assertAlmostEqual(res["inlier_ratio"], 1.0)

    def test_known_translation_plus_rotation(self):
        H_gt = _H(40, 25, angle_deg=10.0)
        kp1, kp2, m = _points_and_matches(H_gt, seed=8)
        res = self._result(kp1, kp2, m)
        self.assertTrue(res["success"])
        H_est = np.array(res["homography_matrix"])
        self.assertLess(np.max(np.abs(H_est - H_gt)), 1e-2)

    def test_ransac_rejects_outliers(self):
        H_gt = _H(60, -30)
        kp1, kp2, m = _points_and_matches(H_gt, n=160, seed=21)
        rng = np.random.default_rng(77)
        # append 40 random garbage matches (still in range)
        for _ in range(40):
            i1 = int(rng.integers(0, 160))
            i2 = int(rng.integers(0, 160))
            if i1 != i2:
                m.append([i1, i2, int(rng.integers(50, 200))])
        res = self._result(kp1, kp2, m)
        self.assertTrue(res["success"])
        self.assertEqual(res["total_matches"], 200)
        self.assertGreaterEqual(res["inlier_count"], 150)  # most outliers rejected
        self.assertLess(res["outlier_count"], 50)
        H_est = np.array(res["homography_matrix"])
        self.assertLess(np.max(np.abs(H_est - H_gt)), 1e-1)

    def test_inlier_outlier_accounting(self):
        H_gt = _H(10, 10)
        kp1, kp2, m = _points_and_matches(H_gt, n=50, seed=3)
        res = self._result(kp1, kp2, m)
        self.assertEqual(res["inlier_count"] + res["outlier_count"], 50)
        self.assertEqual(res["inlier_count"] + res["outlier_count"], res["total_matches"])

    def test_params_echoed(self):
        H_gt = _H(0, 0)
        kp1, kp2, m = _points_and_matches(H_gt, n=10, seed=1)
        res = self._result(kp1, kp2, m, ransac_threshold=2.5, confidence=0.99, max_iters=500)
        self.assertEqual(res["ransac_threshold"], 2.5)
        self.assertEqual(res["confidence"], 0.99)
        self.assertEqual(res["max_iters"], 500)

    # --- failure cases ------------------------------------------------
    def test_fewer_than_four_matches(self):
        H_gt = _H(0, 0)
        kp1, kp2, m = _points_and_matches(H_gt, n=3, seed=2)
        res = self._result(kp1, kp2, m)
        self.assertFalse(res["success"])
        self.assertIn("at least 4", res["error"])

    def test_empty_matches(self):
        H_gt = _H(0, 0)
        kp1, kp2, _ = _points_and_matches(H_gt, n=10, seed=2)
        res = self._result(kp1, kp2, [])
        self.assertFalse(res["success"])
        self.assertIn("empty", res["error"])

    def test_index_out_of_range(self):
        H_gt = _H(0, 0)
        kp1, kp2, m = _points_and_matches(H_gt, n=10, seed=2)
        m.append([0, 999, 0])
        res = self._result(kp1, kp2, m)
        self.assertFalse(res["success"])
        self.assertIn("out of range", res["error"])

    def test_nan_coordinates(self):
        kp1 = [[0, 0, 8], [1, 1, 8], [2, 2, 8], [3, float("nan"), 8]]
        kp2 = [[0, 0, 8], [1, 1, 8], [2, 2, 8], [3, 3, 8]]
        m = [[i, i, 0] for i in range(4)]
        res = self._result(kp1, kp2, m)
        self.assertFalse(res["success"])
        self.assertIn("non-finite", res["error"])

    def test_collinear_points(self):
        kp2 = [[float(x), 10.0, 8] for x in range(10, 110, 10)]
        kp1 = [[float(x) + 50.0, 10.0, 8] for x in range(10, 110, 10)]
        m = [[i, i, 0] for i in range(len(kp2))]
        res = self._result(kp1, kp2, m)
        self.assertFalse(res["success"])
        self.assertIn("collinear", res["error"])

    def test_all_identical_points(self):
        kp1 = [[5.0, 5.0, 8]] * 6
        kp2 = [[5.0, 5.0, 8]] * 6
        m = [[i, i, 0] for i in range(6)]
        res = self._result(kp1, kp2, m)
        self.assertFalse(res["success"])
        # identical pairs deduplicate to 1 -> "not enough pairs" error
        # (degenerate point set is still rejected, never a fake matrix)
        self.assertIn("at least 4", res["error"])

    def test_duplicate_pairs_are_deduplicated(self):
        H_gt = _H(0, 0)
        kp1, kp2, m = _points_and_matches(H_gt, n=10, seed=4)
        m.extend([[0, 0, 0], [1, 1, 0]])  # duplicates of existing pairs
        res = self._result(kp1, kp2, m)
        self.assertTrue(res["success"])
        self.assertEqual(res["total_matches"], 12)  # reported as given
        self.assertEqual(res["inlier_count"] + res["outlier_count"], 10)  # unique only

    def test_malformed_match_entry(self):
        H_gt = _H(0, 0)
        kp1, kp2, m = _points_and_matches(H_gt, n=10, seed=2)
        m.append(["a", 0, 0])
        res = self._result(kp1, kp2, m)
        self.assertFalse(res["success"])
        self.assertIn("malformed", res["error"])

    def test_none_keypoints(self):
        res = self._result(None, [[0, 0, 8]], [])
        self.assertFalse(res["success"])
        self.assertIn("None", res["error"])

    def test_ndarray_input_accepted(self):
        H_gt = _H(30, 30)
        kp1, kp2, m = _points_and_matches(H_gt, n=20, seed=6)
        kp1_arr = np.array([[p[0], p[1]] for p in kp1], dtype=np.float32)
        kp2_arr = np.array([[p[0], p[1]] for p in kp2], dtype=np.float32)
        res = self._result(kp1_arr, kp2_arr, np.array(m))
        self.assertTrue(res["success"])
        self.assertGreater(res["inlier_count"], 0)

    def test_homography_matrix_is_nested_list(self):
        H_gt = _H(0, 0)
        kp1, kp2, m = _points_and_matches(H_gt, n=10, seed=1)
        res = self._result(kp1, kp2, m)
        M = res["homography_matrix"]
        self.assertIsInstance(M, list)
        self.assertEqual(len(M), 3)
        self.assertTrue(all(isinstance(row, list) and len(row) == 3 for row in M))
        json.dumps(M)


if __name__ == "__main__":
    unittest.main()
