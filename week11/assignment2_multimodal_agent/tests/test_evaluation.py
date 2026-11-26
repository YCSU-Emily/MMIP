"""Unit tests for evaluate_stitch (Function 7).

All fixtures are synthetic (fixed seeds); every return value is checked
against json.dumps. No network, no GPU.
"""

import json
import unittest

import numpy as np

from src.tools.evaluation import evaluate_stitch


def _stitch_result(success=True, width=380, height=320, overlap=41600,
                   with_ndarray=True, seed=11, bright=True):
    """Build an F6-style stitch result with a synthetic bright panorama."""
    rng = np.random.default_rng(seed)
    pano = rng.integers(50, 255, (height, width, 3), dtype=np.uint8)
    res = {
        "success": success,
        "panorama": None,
        "panorama_path": None,
        "panorama_width": width,
        "panorama_height": height,
        "canvas_bounds": [0.0, 0.0, float(width), float(height)],
        "translation": [0, 0],
        "overlap_pixels": overlap,
        "channels": 3,
        "summary": "synthetic",
        "error": None if success else "synthetic failure",
        "_internal": {"panorama": pano} if with_ndarray else {},
    }
    return res


def _f5(inlier_count=150, total=180, success=True):
    return {"success": success, "inlier_count": inlier_count,
            "outlier_count": total - inlier_count, "total_matches": total,
            "inlier_ratio": round(inlier_count / total, 4) if total else 0.0,
            "summary": "synthetic", "error": None}


def _f4(good=120):
    return {"success": True, "good_match_count": good, "raw_match_count": 200,
            "summary": "synthetic", "error": None}


def _all(res, *a, **kw):
    out = evaluate_stitch(*a, **kw)
    json.dumps(out)
    return out


class EvaluateStitchTest(unittest.TestCase):
    # 1. normal result
    def test_normal_result(self):
        res = _all(None, _stitch_result(), _f5(), _f4())
        self.assertTrue(res["success"])
        self.assertTrue(res["quality_pass"])
        self.assertEqual(res["metrics"]["panorama_width"], 380)
        self.assertEqual(res["metrics"]["panorama_height"], 320)
        self.assertEqual(res["metrics"]["panorama_pixels"], 380 * 320)
        self.assertEqual(res["metrics"]["overlap_pixels"], 41600)
        self.assertEqual(res["metrics"]["good_match_count"], 120)
        self.assertEqual(res["metrics"]["inlier_count"], 150)
        self.assertAlmostEqual(res["metrics"]["inlier_ratio"], 150 / 180, places=4)
        self.assertIn("stitching_success", res["metrics"])

    # 2. high inlier ratio passes
    def test_high_inlier_ratio_passes(self):
        res = _all(None, _stitch_result(), _f5(175, 180), _f4())
        self.assertTrue(res["quality_pass"])
        self.assertTrue(res["metrics"]["gates"]["minimum_inlier_ratio"])

    # 3. low inlier ratio -> warning + fail (never dressed as pass)
    def test_low_inlier_ratio_fails(self):
        res = _all(None, _stitch_result(), _f5(40, 180), _f4())
        self.assertTrue(res["success"])
        self.assertFalse(res["quality_pass"])
        self.assertFalse(res["metrics"]["gates"]["minimum_inlier_ratio"])
        self.assertTrue(any("inlier ratio" in w for w in res["warnings"]))

    # 4. insufficient good matches
    def test_insufficient_good_matches(self):
        res = _all(None, _stitch_result(), _f5(), _f4(good=5))
        self.assertFalse(res["quality_pass"])
        self.assertFalse(res["metrics"]["gates"]["minimum_good_matches"])
        self.assertTrue(any("good matches 5" in w for w in res["warnings"]))

    # 5. empty panorama
    def test_empty_panorama(self):
        bad = _stitch_result()
        bad["_internal"]["panorama"] = np.zeros((0, 0, 3), np.uint8)
        res = _all(None, bad, _f5(), _f4())
        self.assertFalse(res["quality_pass"])
        self.assertFalse(res["metrics"]["panorama_valid"])
        self.assertFalse(res["metrics"]["gates"]["nonempty_panorama"])

    # 6. None / unavailable panorama (JSON-only view of F6)
    def test_panorama_unavailable(self):
        res = _all(None, _stitch_result(with_ndarray=False), _f5(), _f4())
        self.assertFalse(res["quality_pass"])
        self.assertFalse(res["metrics"]["panorama_valid"])
        self.assertTrue(any("panorama" in w.lower() for w in res["warnings"]))

    # 7. stitching failure
    def test_stitching_failure(self):
        res = _all(None, _stitch_result(success=False, with_ndarray=False),
                   _f5(), _f4())
        self.assertTrue(res["success"])          # evaluation itself ran
        self.assertFalse(res["quality_pass"])    # but quality must NOT pass
        self.assertTrue(any("failure" in w.lower() for w in res["warnings"]))

    # 8. missing homography data
    def test_missing_homography(self):
        res = _all(None, _stitch_result(), None, _f4())
        self.assertTrue(res["success"])
        self.assertIsNone(res["metrics"]["inlier_count"])
        self.assertNotIn("minimum_inlier_ratio", res["metrics"]["gates"])
        self.assertTrue(any("homography" in w for w in res["warnings"]))

    # 9. unreasonable (tiny) size
    def test_tiny_panorama_fails(self):
        res = _all(None, _stitch_result(width=4, height=4), _f5(), _f4())
        self.assertFalse(res["quality_pass"])
        self.assertFalse(res["metrics"]["gates"]["minimum_panorama_pixels"])

    # 10. custom thresholds
    def test_custom_thresholds(self):
        res = _all(None, _stitch_result(), _f5(40, 180), _f4(good=5),
                   quality_thresholds={"minimum_inlier_ratio": 0.1,
                                       "minimum_good_matches": 1})
        self.assertTrue(res["quality_pass"])
        self.assertEqual(res["thresholds"]["minimum_inlier_ratio"], 0.1)
        self.assertEqual(res["thresholds"]["minimum_good_matches"], 1)
        self.assertEqual(res["thresholds"]["minimum_panorama_pixels"], 10000)  # default kept

    # 11. warnings returned correctly (multiple)
    def test_multiple_warnings(self):
        res = _all(None, _stitch_result(success=False, with_ndarray=False, overlap=0),
                   None, None)
        self.assertGreaterEqual(len(res["warnings"]), 3)
        self.assertTrue(any("stitching" in w for w in res["warnings"]))
        self.assertTrue(any("homography" in w for w in res["warnings"]))
        self.assertTrue(any("good_match_count" in w for w in res["warnings"]))

    # 12. JSON serialization for every return variant
    def test_json_serialization(self):
        for args in (
            (_stitch_result(), _f5(), _f4()),
            (_stitch_result(success=False), _f5(), _f4()),
            (_stitch_result(width=2, height=2), None, None),
            ("nonexistent/pano.png", None, None),
            ("weird", None, None),
        ):
            json.dumps(evaluate_stitch(*args))

    # extra: ndarray input and honesty fields
    def test_ndarray_input(self):
        pano = np.random.default_rng(3).integers(50, 255, (100, 200), dtype=np.uint8)
        res = _all(None, pano, _f5(50, 50), _f4())
        self.assertTrue(res["success"])
        self.assertEqual(res["metrics"]["panorama_pixels"], 20000)
        self.assertEqual(res["metrics"]["panorama_channels"], 1)
        self.assertTrue(any("not the Function 6 dict" in w for w in res["warnings"]))

    def test_honesty_split_present(self):
        res = _all(None, _stitch_result(), _f5(), _f4())
        qa = res["quality_assessment"]
        self.assertIn("objective", qa)
        self.assertIn("indirect_signals", qa)
        self.assertTrue(any("seam" in s for s in qa["manual_review_required"]))
        self.assertTrue(any("ghosting" in s for s in qa["manual_review_required"]))
        # no ndarray may leak into the JSON view
        self.assertNotIn("_internal", res)

    def test_no_overlap_warning(self):
        res = _all(None, _stitch_result(overlap=0), _f5(), _f4())
        self.assertTrue(any("overlap" in w for w in res["warnings"]))

    def test_invalid_input_type(self):
        res = evaluate_stitch(42)
        self.assertFalse(res["success"])
        self.assertIsNotNone(res["error"])
        json.dumps(res)


if __name__ == "__main__":
    unittest.main()
