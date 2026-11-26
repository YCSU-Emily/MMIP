"""Unit tests for stitch_images (Function 6) + F3->F4->F5->F6 integration.

Synthetic scenes with fixed seeds. Canvas geometry is verified against
hand-computed expectations; pixel content is checked, not just success.
No network, no GPU, no real photos, no cv2.imshow.
"""

import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

from src.tools.features import detect_keypoints
from src.tools.homography import estimate_homography
from src.tools.matching import match_features
from src.tools.stitching import stitch_images


def _scene(w=640, h=480, seed=31):
    rng = np.random.default_rng(seed)
    img = rng.integers(60, 255, (h, w, 3), dtype=np.uint8)
    for _ in range(20):
        x, y = int(rng.integers(0, w - 50)), int(rng.integers(0, h - 50))
        cv2.rectangle(img, (x, y), (x + 50, y + 35),
                      tuple(int(v) for v in rng.integers(50, 255, 3)), -1)
    return img


def _public(res):
    """The agent-facing (JSON-serializable) view: strip the internal ndarray."""
    return {k: v for k, v in res.items() if k != "_internal"}


class StitchImagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_stit_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        scene = _scene()
        # img1 = top-left crop; img2 shifted +60 x, +80 y in scene coords
        self.img1 = scene[0:240, 0:320].copy()
        self.img2 = scene[80:320, 60:380].copy()
        # H maps image2 -> image1: x1 = x2 + 60, y1 = y2 + 80
        self.H = np.array([[1, 0, 60], [0, 1, 80], [0, 0, 1]], dtype=np.float64)

    def _result(self, *a, **kw):
        res = stitch_images(*a, **kw)
        json.dumps(_public(res))
        return res

    # --- normal: geometry + pixel content -----------------------------
    def test_translation_geometry(self):
        res = self._result(self.img1, self.img2, self.H)
        self.assertTrue(res["success"])
        self.assertEqual((res["panorama_width"], res["panorama_height"]), (380, 320))
        self.assertEqual(res["translation"], [0, 0])
        self.assertEqual(res["canvas_bounds"], [0.0, 0.0, 380.0, 320.0])
        self.assertGreater(res["overlap_pixels"], 0)
        self.assertEqual(res["channels"], 3)

    def test_translation_pixel_content(self):
        res = self._result(self.img1, self.img2, self.H)
        pano = res["_internal"]["panorama"]
        # non-overlap of image1: top-left corner
        np.testing.assert_array_equal(pano[10, 10], self.img1[10, 10])
        # image2-only region: x=350 (img2 col 290), y=300 (img2 row 220)
        np.testing.assert_array_equal(pano[300, 350], self.img2[220, 290])
        # overlap: both are the same scene pixel -> average equals it
        np.testing.assert_array_equal(pano[100, 100], self.img1[100, 100])
        # the union of both image rectangles is fully covered (scene >= 50):
        # img1 occupies [0:240]x[0:320], warped img2 occupies [80:320]x[60:380]
        self.assertEqual(float((pano[0:240, 0:320] > 10).mean()), 1.0)
        self.assertEqual(float((pano[80:320, 60:380] > 10).mean()), 1.0)
        # the two bounding-box corners covered by neither image are black
        np.testing.assert_array_equal(pano[0:80, 320:380], 0)   # top-right
        np.testing.assert_array_equal(pano[240:320, 0:60], 0)   # bottom-left

    def test_negative_translation(self):
        H = np.array([[1, 0, -40], [0, 1, -30], [0, 0, 1]], dtype=np.float64)
        # image2 sits 40 px right / 30 px below image1 -> canvas extends negative
        res = self._result(self.img1, self.img2, H)
        self.assertTrue(res["success"])
        self.assertEqual((res["panorama_width"], res["panorama_height"]), (360, 270))
        self.assertEqual(res["translation"], [40, 30])
        pano = res["_internal"]["panorama"]
        # img1-only strip (canvas x>=320 is outside warped img2, which spans [0,320)):
        # canvas (340,250) = image1 coords (300,220)
        np.testing.assert_array_equal(pano[250, 340], self.img1[220, 300])
        # image2-only top-left region of the canvas
        # (here image2 lands at its own coords on canvas: p2+(-40,-30)+(40,30)=p2)
        np.testing.assert_array_equal(pano[5, 5], self.img2[5, 5])

    def test_no_overlap_side_by_side(self):
        H = np.array([[1, 0, 500], [0, 1, 0], [0, 0, 1]], dtype=np.float64)
        res = self._result(self.img1, self.img2, H)
        self.assertTrue(res["success"])
        self.assertEqual((res["panorama_width"], res["panorama_height"]), (820, 240))
        self.assertEqual(res["overlap_pixels"], 0)
        pano = res["_internal"]["panorama"]
        np.testing.assert_array_equal(pano[10, 10], self.img1[10, 10])
        np.testing.assert_array_equal(pano[10, 510], self.img2[10, 10])

    def test_gray_images(self):
        g1 = cv2.cvtColor(self.img1, cv2.COLOR_BGR2GRAY)
        g2 = cv2.cvtColor(self.img2, cv2.COLOR_BGR2GRAY)
        res = self._result(g1, g2, self.H)
        self.assertTrue(res["success"])
        self.assertEqual(res["channels"], 1)
        pano = res["_internal"]["panorama"]
        self.assertEqual(pano.ndim, 2)
        self.assertEqual(pano.shape, (320, 380))

    def test_nested_list_homography(self):
        res = self._result(self.img1, self.img2, self.H.tolist())
        self.assertTrue(res["success"])
        self.assertEqual((res["panorama_width"], res["panorama_height"]), (380, 320))

    def test_file_path_input(self):
        p1 = os.path.join(self.tmp, "i1.png")
        p2 = os.path.join(self.tmp, "i2.png")
        cv2.imwrite(p1, self.img1)
        cv2.imwrite(p2, self.img2)
        res = self._result(p1, p2, self.H)
        self.assertTrue(res["success"])
        self.assertEqual((res["panorama_width"], res["panorama_height"]), (380, 320))

    def test_save_path_writes_png(self):
        out = os.path.join(self.tmp, "pano.png")
        res = self._result(self.img1, self.img2, self.H, save_path=out)
        self.assertTrue(res["success"])
        self.assertEqual(res["panorama_path"], out)
        self.assertTrue(os.path.isfile(out))
        reloaded = cv2.imread(out)
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.shape, (320, 380, 3))
        np.testing.assert_array_equal(reloaded, res["_internal"]["panorama"])

    def test_save_path_creates_dirs(self):
        out = os.path.join(self.tmp, "deep", "nested", "pano.png")
        res = self._result(self.img1, self.img2, self.H, save_path=out)
        self.assertTrue(res["success"])
        self.assertTrue(os.path.isfile(out))

    # --- failure / guard cases ----------------------------------------
    def test_bgra_rejected(self):
        bgra = cv2.cvtColor(self.img1, cv2.COLOR_BGR2BGRA)
        res = self._result(bgra, self.img2, self.H)
        self.assertFalse(res["success"])
        self.assertIn("BGRA", res["error"])

    def test_empty_image(self):
        res = self._result(np.zeros((0, 0, 3), np.uint8), self.img2, self.H)
        self.assertFalse(res["success"])
        self.assertIn("empty", res["error"])

    def test_layout_mismatch(self):
        g2 = cv2.cvtColor(self.img2, cv2.COLOR_BGR2GRAY)
        res = self._result(self.img1, g2, self.H)
        self.assertFalse(res["success"])
        self.assertIn("same layout", res["error"])

    def test_none_homography(self):
        res = self._result(self.img1, self.img2, None)
        self.assertFalse(res["success"])
        self.assertIn("None", res["error"])

    def test_singular_homography(self):
        bad = np.array([[1, 0, 0], [0, 0, 0], [0, 0, 1]], dtype=np.float64)
        res = self._result(self.img1, self.img2, bad)
        self.assertFalse(res["success"])
        self.assertIn("singular", res["error"])

    def test_nan_homography(self):
        bad = np.array([[1, 0, 0], [0, 1, float("nan")], [0, 0, 1]])
        res = self._result(self.img1, self.img2, bad)
        self.assertFalse(res["success"])
        self.assertIn("non-finite", res["error"])

    def test_wrong_shape_homography(self):
        res = self._result(self.img1, self.img2, np.eye(2))
        self.assertFalse(res["success"])
        self.assertIn("3x3", res["error"])

    def test_huge_canvas_blocked(self):
        scale = np.array([[1000, 0, 0], [0, 1000, 0], [0, 0, 1]], dtype=np.float64)
        res = self._result(self.img1, self.img2, scale)
        self.assertFalse(res["success"])
        self.assertIn("max_canvas_pixels", res["error"])
        self.assertIsNone(res["panorama_width"])

    def test_custom_max_canvas(self):
        res = self._result(self.img1, self.img2, self.H, max_canvas_pixels=10_000)
        self.assertFalse(res["success"])
        self.assertIn("exceeds", res["error"])

    def test_missing_file(self):
        res = self._result(os.path.join(self.tmp, "nope.png"), self.img2, self.H)
        self.assertFalse(res["success"])
        self.assertIn("not found", res["error"])


class StitchIntegrationTest(unittest.TestCase):
    """Full pipeline on synthetic crops: F3 -> F4 -> F5 -> F6."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_int_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        scene = _scene(w=720, h=520, seed=55)
        self.img1 = scene[0:260, 0:340].copy()
        self.img2 = scene[90:350, 70:410].copy()  # +70 x, +90 y in scene coords
        self.H_gt = np.array([[1, 0, 70], [0, 1, 90], [0, 0, 1]], dtype=np.float64)

    def test_full_pipeline_synthetic(self):
        f3a = detect_keypoints(self.img1, nfeatures=800)
        f3b = detect_keypoints(self.img2, nfeatures=800)
        self.assertTrue(f3a["success"] and f3b["success"])
        self.assertGreater(f3a["keypoint_count"], 0)

        f4 = match_features(f3a["descriptors"], f3b["descriptors"])
        self.assertTrue(f4["success"])
        self.assertGreater(f4["good_match_count"], 20)

        f5 = estimate_homography(f3a["keypoints"], f3b["keypoints"], f4["good_matches"])
        self.assertTrue(f5["success"], msg=f5["error"])
        H_est = np.array(f5["homography_matrix"])
        self.assertLess(np.max(np.abs(H_est - self.H_gt)), 0.5)
        self.assertGreater(f5["inlier_ratio"], 0.5)

        out = os.path.join(self.tmp, "panorama.png")
        f6 = stitch_images(self.img1, self.img2, f5["homography_matrix"], save_path=out)
        self.assertTrue(f6["success"], msg=f6["error"])
        pano = f6["_internal"]["panorama"]
        self.assertIsInstance(pano, np.ndarray)
        # expected canvas ~ (340+70) x (260+90) = 410 x 350 (± estimation error)
        self.assertTrue(390 <= f6["panorama_width"] <= 430, f6["panorama_width"])
        self.assertTrue(330 <= f6["panorama_height"] <= 370, f6["panorama_height"])
        self.assertGreater(f6["overlap_pixels"], 5000)
        # covered regions are fully bright (scene >= 50); use inner margins
        # because H_est (not ground truth) may shift edges by ~1 px
        self.assertEqual(float((pano[10:250, 10:330] > 10).mean()), 1.0)    # img1 area
        self.assertEqual(float((pano[100:340, 80:400] > 10).mean()), 1.0)  # img2 area
        # uncovered bounding-box corners are black
        self.assertEqual(float(pano[0:80, 350:400].max()), 0)      # top-right
        self.assertEqual(float(pano[270:340, 0:60].max()), 0)      # bottom-left
        # panorama persisted + re-readable
        self.assertTrue(os.path.isfile(out))
        reloaded = cv2.imread(out)
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.shape, pano.shape)


if __name__ == "__main__":
    unittest.main()
