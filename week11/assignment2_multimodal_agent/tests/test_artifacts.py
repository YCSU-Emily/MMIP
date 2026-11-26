"""Unit tests for save_artifacts (Function 8) + full F1->F8 pipeline.

All fixtures synthetic (fixed seeds); tests run in tempfile dirs only —
the real outputs/ directory is never touched. No network, no GPU,
no cv2.imshow. The pipeline test is a SYNTHETIC test, not real photos.
"""

import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

from src.tools.acquisition import acquire_photo_pair
from src.tools.artifacts import _build_dmatches, save_artifacts
from src.tools.evaluation import evaluate_stitch
from src.tools.features import detect_keypoints
from src.tools.homography import estimate_homography
from src.tools.inspection import inspect_image
from src.tools.matching import match_features
from src.tools.stitching import stitch_images


def _scene(w=720, h=520, seed=77):
    rng = np.random.default_rng(seed)
    img = rng.integers(60, 255, (h, w, 3), dtype=np.uint8)
    for _ in range(24):
        x, y = int(rng.integers(0, w - 50)), int(rng.integers(0, h - 50))
        cv2.rectangle(img, (x, y), (x + 50, y + 35),
                      tuple(int(v) for v in rng.integers(50, 255, 3)), -1)
    return img


def _public(res):
    return {k: v for k, v in res.items() if k != "_internal"}


class SaveArtifactsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_art_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        rng = np.random.default_rng(5)
        self.pano = rng.integers(50, 255, (300, 400, 3), dtype=np.uint8)
        self.img1 = rng.integers(50, 255, (240, 320, 3), dtype=np.uint8)
        self.img2 = rng.integers(50, 255, (240, 320, 3), dtype=np.uint8)
        self.kp1 = [[10.0, 10.0, 8.0], [100.0, 50.0, 12.0], [200.0, 200.0, 10.0]]
        self.kp2 = [[20.0, 15.0, 8.0], [110.0, 45.0, 12.0], [190.0, 195.0, 10.0]]
        self.matches = [[0, 0, 2], [1, 1, 5], [2, 2, 3]]
        self.eval = {"success": True, "quality_pass": True, "metrics": {"x": 1},
                     "warnings": [], "summary": "synthetic", "error": None}

    def _run(self, **kw):
        args = dict(panorama=self.pano, evaluation_result=self.eval)
        args.update(kw)
        res = save_artifacts(output_dir=os.path.join(self.tmp, "out"), prefix="erixnet", **args)
        json.dumps(res)
        return res

    # 1. panorama saved + reloadable
    def test_panorama_saved(self):
        res = self._run()
        self.assertTrue(res["success"], res["error"])
        self.assertTrue(os.path.isfile(res["panorama_path"]))
        reloaded = cv2.imread(res["panorama_path"])
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.shape, (300, 400, 3))
        np.testing.assert_array_equal(reloaded, self.pano)

    # 2. matching visualization produced from F3/F4-style data
    def test_matching_visualization(self):
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=self.kp1, keypoints2=self.kp2,
                        good_matches=self.matches)
        self.assertTrue(res["success"], res["error"])
        self.assertIsNotNone(res["matching_visualization_path"])
        self.assertTrue(os.path.isfile(res["matching_visualization_path"]))
        viz = cv2.imread(res["matching_visualization_path"])
        self.assertIsNotNone(viz)
        # OpenCV 5.x drawMatches: images side by side, no extra gap column
        self.assertEqual(viz.shape, (240, 320 + 320, 3))
        self.assertTrue((viz > 0).any())  # not a blank canvas

    # 3. evaluation JSON round-trips
    def test_evaluation_json(self):
        res = self._run()
        with open(res["evaluation_report_path"], "r", encoding="utf-8") as f:
            loaded = json.load(f)
        self.assertEqual(loaded, self.eval)

    # 4. metadata JSON round-trips with required fields
    def test_metadata_json(self):
        res = self._run(source_metadata={"source": "synthetic://scene",
                                         "detector": "ORB",
                                         "matching_method": "BFMatcher+ratio",
                                         "ratio_threshold": 0.75})
        with open(res["metadata_path"], "r", encoding="utf-8") as f:
            meta = json.load(f)
        for field in ("project", "timestamp", "source", "images",
                      "pipeline_parameters", "evaluation"):
            self.assertIn(field, meta)
        self.assertEqual(meta["source"]["license"], "unknown")  # not provided
        self.assertEqual(meta["source"]["attribution"], "synthetic://scene")
        self.assertEqual(meta["images"]["image1"]["provided"], False)
        self.assertEqual(meta["pipeline_parameters"]["detector"], "ORB")

    # 5. output dir auto-created (deep)
    def test_output_dir_auto_created(self):
        deep = os.path.join(self.tmp, "a", "b", "c")
        res = save_artifacts(panorama=self.pano, output_dir=deep, prefix="p")
        self.assertTrue(res["success"], res["error"])
        self.assertTrue(os.path.isdir(deep))

    # 6. name collision never overwrites the old file
    def test_collision_no_overwrite(self):
        out = os.path.join(self.tmp, "out")
        os.makedirs(out)
        old = os.path.join(out, "erixnet_panorama.png")
        other = np.zeros((10, 10, 3), np.uint8)
        cv2.imwrite(old, other)
        res = save_artifacts(panorama=self.pano, output_dir=out, prefix="erixnet")
        self.assertTrue(res["success"], res["error"])
        np.testing.assert_array_equal(cv2.imread(old), other)  # old intact
        self.assertNotEqual(res["panorama_path"], old)
        self.assertTrue(os.path.isfile(res["panorama_path"]))
        np.testing.assert_array_equal(cv2.imread(res["panorama_path"]), self.pano)

    # 7/8. covered by tests 1-4 (imread + json.load on every artifact)

    # 9. missing inputs -> viz skipped with warning, rest saved
    def test_missing_inputs(self):
        res = self._run(image1=self.img1)  # no image2 / keypoints
        self.assertTrue(res["success"], res["error"])
        self.assertIsNone(res["matching_visualization_path"])
        self.assertTrue(any("visualization skipped" in w for w in res["warnings"]))
        self.assertEqual(len(res["saved_files"]), 3)

    # 10. invalid panorama -> nothing fake written
    def test_invalid_panorama(self):
        res = save_artifacts(panorama=None, output_dir=self.tmp)
        self.assertFalse(res["success"])
        self.assertIsNotNone(res["error"])
        self.assertEqual(res["saved_files"], [])
        empty = np.zeros((0, 0, 3), np.uint8)
        res2 = save_artifacts(panorama=empty, output_dir=self.tmp)
        self.assertFalse(res2["success"])

    # 11. invalid output_dir
    def test_bad_output_dir(self):
        blocker = os.path.join(self.tmp, "blocker.txt")
        with open(blocker, "w") as f:
            f.write("x")
        res = save_artifacts(panorama=self.pano, output_dir=blocker)
        self.assertFalse(res["success"])
        self.assertIsNotNone(res["error"])
        json.dumps(res)

    # 12. license stays unknown when not provided; kept verbatim when given
    def test_license_handling(self):
        res = self._run()
        with open(res["metadata_path"], encoding="utf-8") as f:
            self.assertEqual(json.load(f)["source"]["license"], "unknown")
        res2 = self._run(source_metadata={"license": "CC BY-SA 4.0"})
        with open(res2["metadata_path"], encoding="utf-8") as f:
            self.assertEqual(json.load(f)["source"]["license"], "CC BY-SA 4.0")

    # 13. JSON serialization of the result dict
    def test_json_serialization(self):
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=self.kp1, keypoints2=self.kp2,
                        good_matches=self.matches)
        json.dumps(res)
        json.dumps(save_artifacts(panorama=None, output_dir=self.tmp))

    # 14. repeat runs never destroy previous artifacts
    def test_repeat_runs(self):
        r1 = self._run()
        first_content = {p: open(p, "rb").read() for p in r1["saved_files"]}
        r2 = self._run()
        self.assertTrue(r1["success"] and r2["success"])
        for p, content in first_content.items():
            self.assertTrue(os.path.isfile(p))
            with open(p, "rb") as f:
                self.assertEqual(f.read(), content)  # untouched
        self.assertNotEqual(r2["panorama_path"], r1["panorama_path"])

    # panorama via F6-style dict (dual-layer contract)
    def test_panorama_from_f6_dict(self):
        f6 = {"success": True, "panorama_path": None,
              "_internal": {"panorama": self.pano}}
        res = save_artifacts(panorama=f6, output_dir=self.tmp, prefix="d")
        self.assertTrue(res["success"], res["error"])
        np.testing.assert_array_equal(cv2.imread(res["panorama_path"]), self.pano)


class PipelineIntegrationTest(unittest.TestCase):
    """SYNTHETIC end-to-end pipeline: F1 -> F2 -> ... -> F8.

    Explicitly synthetic (random texture, fixed seed) — NOT real photos.
    F1 uses local tempfile files (no network).
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_pipe_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        scene = _scene()
        self.img1 = scene[0:260, 0:340].copy()
        self.img2 = scene[90:350, 70:410].copy()
        self.H_gt = np.array([[1, 0, 70], [0, 1, 90], [0, 0, 1]], dtype=np.float64)
        self.p1 = os.path.join(self.tmp, "synthetic_img1.png")
        self.p2 = os.path.join(self.tmp, "synthetic_img2.png")
        cv2.imwrite(self.p1, self.img1)
        cv2.imwrite(self.p2, self.img2)

    def test_full_pipeline_synthetic(self):
        # F1: local files (kind="local" — no network involved)
        f1 = acquire_photo_pair(
            [{"source": self.p1, "name": "synthetic_img1", "license": None},
             {"source": self.p2, "name": "synthetic_img2", "license": None}],
            output_dir=os.path.join(self.tmp, "downloaded"))
        json.dumps(f1)
        self.assertEqual(f1["status"], "ok", f1)
        self.assertEqual(f1["images"][0]["license"], "unknown")  # never guessed
        path1, path2 = f1["images"][0]["file_path"], f1["images"][1]["file_path"]
        self.assertTrue(os.path.isfile(path1) and os.path.isfile(path2))

        # F2
        f2a, f2b = inspect_image(path1), inspect_image(path2)
        json.dumps(f2a)
        self.assertEqual(f2a["status"], "ok", f2a)
        self.assertEqual(f2b["status"], "ok", f2b)
        self.assertEqual(f2a["summary"]["width"], 340)

        # F3
        a1, a2 = cv2.imread(path1), cv2.imread(path2)
        f3a = detect_keypoints(a1, nfeatures=800)
        f3b = detect_keypoints(a2, nfeatures=800)
        json.dumps(f3a)
        self.assertTrue(f3a["success"] and f3b["success"])
        self.assertGreater(f3a["keypoint_count"], 0)

        # F4
        f4 = match_features(f3a["descriptors"], f3b["descriptors"])
        json.dumps(f4)
        self.assertTrue(f4["success"])
        self.assertGreater(f4["good_match_count"], 5)

        # F5
        f5 = estimate_homography(f3a["keypoints"], f3b["keypoints"], f4["good_matches"])
        json.dumps(f5)
        self.assertTrue(f5["success"], f5["error"])
        H_est = np.array(f5["homography_matrix"])
        self.assertLess(np.max(np.abs(H_est - self.H_gt)), 0.5)

        # F6
        f6 = stitch_images(a1, a2, f5["homography_matrix"])
        json.dumps(_public(f6))
        self.assertTrue(f6["success"], f6["error"])

        # F7 (synthetic noise has fewer stable features -> tuned threshold)
        f7 = evaluate_stitch(f6, f5, f4,
                             quality_thresholds={"minimum_good_matches": 5,
                                                 "minimum_inlier_ratio": 0.3})
        json.dumps(f7)
        self.assertTrue(f7["success"])
        self.assertTrue(f7["quality_pass"], f7)

        # F8
        out_dir = os.path.join(self.tmp, "artifacts")
        f8 = save_artifacts(
            f6, image1=a1, image2=a2,
            keypoints1=f3a["keypoints"], keypoints2=f3b["keypoints"],
            good_matches=f4["good_matches"], evaluation_result=f7,
            source_metadata={
                "source": "synthetic://erixnet-pipeline-test",
                "source_name": "synthetic texture pair (fixed seed 77)",
                "test_data": "synthetic test — not real photos",
                "detector": "ORB (nfeatures=800)",
                "matching_method": "BFMatcher (Hamming) + Lowe's ratio 0.75",
                "ratio_threshold": 0.75,
                "homography": {"method": "RANSAC",
                               "threshold": f5["ransac_threshold"],
                               "confidence": f5["confidence"]},
                "stitching": {"canvas": [f6["panorama_width"],
                                         f6["panorama_height"]],
                              "overlap_pixels": f6["overlap_pixels"]},
            },
            output_dir=out_dir, prefix="erixnet_pipeline")
        json.dumps(f8)
        self.assertTrue(f8["success"], f8)
        self.assertEqual(len(f8["saved_files"]), 4)

        # final artifacts really exist and reload
        self.assertTrue(os.path.isfile(f8["panorama_path"]))
        pano = cv2.imread(f8["panorama_path"])
        self.assertIsNotNone(pano)
        self.assertTrue(pano.shape[0] >= 300 and pano.shape[1] >= 350)
        with open(f8["evaluation_report_path"], encoding="utf-8") as f:
            loaded_eval = json.load(f)
        self.assertEqual(loaded_eval, f7)
        with open(f8["metadata_path"], encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta["source"]["license"], "unknown")
        self.assertEqual(meta["test_data"], "synthetic test — not real photos")
        self.assertTrue(os.path.isfile(f8["matching_visualization_path"]))
        viz = cv2.imread(f8["matching_visualization_path"])
        self.assertIsNotNone(viz)


class DMatchHotfixTest(unittest.TestCase):
    """Phase 2 Hotfix 1: OpenCV 5.0 DMatch constructor order.

    Local binding: DMatch(queryIdx, trainIdx, imgIdx, distance) — verified
    empirically. i1 indexes image1 (query), i2 indexes image2 (train).
    All fixtures synthetic; tempfile only; no network, no GPU.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_dm_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.img1 = np.random.default_rng(1).integers(
            50, 255, (240, 320, 3), dtype=np.uint8)
        self.img2 = np.random.default_rng(2).integers(
            50, 255, (240, 320, 3), dtype=np.uint8)

    def _run(self, **kw):
        args = dict(panorama=self.img1, evaluation_result={"note": "synthetic"})
        args.update(kw)
        res = save_artifacts(output_dir=os.path.join(self.tmp, "out"),
                             prefix="dm", **args)
        json.dumps(res)
        return res

    # Test 1: DMatch fields are exactly the source indices
    def test_dmatch_fields(self):
        rows = [[0, 1, 2.0], [2, 7, 5.5], [4, 3, 9.25]]
        dm, skipped = _build_dmatches(rows, 5, 8)
        self.assertEqual(skipped, [])
        self.assertEqual(len(dm), 3)
        for row, d in zip(rows, dm):
            self.assertEqual(d.queryIdx, row[0])   # i1 -> image1
            self.assertEqual(d.trainIdx, row[1])   # i2 -> image2
            self.assertEqual(d.imgIdx, 0)          # consistent single image pair
            self.assertEqual(d.distance, row[2])   # original distance kept

    # Test 2: asymmetric keypoint counts, indices applied to the right image
    def test_asymmetric_index_correctness(self):
        kp1 = [[float(10 * i + 5), float(10 * i + 8), 8.0] for i in range(10)]
        kp2 = [[float(8 * i + 4), float(12 * i + 6), 10.0] for i in range(15)]
        rows = [[2, 8, 3], [5, 12, 4], [9, 3, 7]]
        dm, skipped = _build_dmatches(rows, len(kp1), len(kp2))
        self.assertEqual(skipped, [])
        self.assertEqual([(d.queryIdx, d.trainIdx) for d in dm],
                         [(2, 8), (5, 12), (9, 3)])
        # the drawing path consumes exactly this helper output: it must
        # accept the same data (no index assertion, viz produced)
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=kp1, keypoints2=kp2, good_matches=rows)
        self.assertTrue(res["success"], res["error"])
        self.assertIsNotNone(res["matching_visualization_path"], res["warnings"])
        self.assertNotIn("skipped", str(res["warnings"]))

    # Test 3: out-of-range / negative indices never crash, always warned
    def test_out_of_range_indices(self):
        kp1 = [[5.0, 5.0, 8.0], [10.0, 10.0, 8.0], [20.0, 20.0, 8.0]]
        kp2 = [[6.0, 6.0, 8.0], [12.0, 12.0, 8.0]]
        rows = [[3, 0, 1],    # queryIdx == len(kp1) -> invalid
                [0, 2, 2],    # trainIdx == len(kp2) -> invalid
                [-1, 0, 3],   # negative queryIdx
                [0, -1, 4],   # negative trainIdx
                [1, 1, 5]]    # the only valid row
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=kp1, keypoints2=kp2, good_matches=rows)
        self.assertTrue(res["success"], res["error"])
        self.assertTrue(any("4 match(es) skipped" in w for w in res["warnings"]),
                        res["warnings"])
        self.assertIsNotNone(res["matching_visualization_path"])
        dm, skipped = _build_dmatches(rows, 3, 2)
        self.assertEqual([(d.queryIdx, d.trainIdx) for d in dm], [(1, 1)])
        self.assertEqual(len(skipped), 4)

    # Test 4: visualization is a real, reloadable PNG with OpenCV 5.0 layout
    def test_visualization_output(self):
        kp1 = [[50.0, 50.0, 8.0], [150.0, 120.0, 8.0]]
        kp2 = [[60.0, 55.0, 8.0], [160.0, 130.0, 8.0]]
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=kp1, keypoints2=kp2,
                        good_matches=[[0, 0, 2], [1, 1, 3]])
        self.assertTrue(res["success"], res["error"])
        path = res["matching_visualization_path"]
        self.assertIsNotNone(path)
        self.assertGreater(os.path.getsize(path), 0)  # not an empty file
        viz = cv2.imread(path)
        self.assertIsNotNone(viz)
        # OpenCV 5.0 layout: images side by side, width W1+W2 (no 4.x gap)
        self.assertEqual(viz.shape, (240, 640, 3))
        # drawn match lines exist: not a blank canvas
        self.assertGreater(np.count_nonzero(cv2.cvtColor(
            viz, cv2.COLOR_BGR2GRAY) > 5), 100)

    # Test 5: pre-built cv2.DMatch inputs pass through uncorrupted
    def test_prebuilt_dmatch_objects(self):
        kp1 = [[50.0, 50.0, 8.0], [150.0, 120.0, 8.0], [250.0, 90.0, 8.0]]
        kp2 = [[60.0, 55.0, 8.0], [160.0, 130.0, 8.0], [240.0, 95.0, 8.0]]
        original = [cv2.DMatch(2, 1, 0, 4.5), cv2.DMatch(0, 2, 0, 1.5)]
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=kp1, keypoints2=kp2,
                        good_matches=original)
        self.assertTrue(res["success"], res["error"])
        self.assertIsNotNone(res["matching_visualization_path"],
                             res["warnings"])
        dm, skipped = _build_dmatches(original, 3, 3)
        self.assertEqual(skipped, [])
        self.assertEqual([(d.queryIdx, d.trainIdx, d.distance)
                          for d in dm], [(2, 1, 4.5), (0, 2, 1.5)])

    # Test 6: mixed valid/invalid — valid ones still drawn, invalid warned
    def test_mixed_valid_invalid(self):
        kp1 = [[50.0, 50.0, 8.0], [150.0, 120.0, 8.0]]
        kp2 = [[60.0, 55.0, 8.0], [160.0, 130.0, 8.0], [240.0, 40.0, 8.0]]
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=kp1, keypoints2=kp2,
                        good_matches=[[0, 0, 2], [1, 99, 3], [99, 0, 4]])
        self.assertTrue(res["success"], res["error"])
        self.assertIsNotNone(res["matching_visualization_path"],
                             res["warnings"])
        self.assertTrue(any("2 match(es) skipped" in w for w in res["warnings"]),
                        res["warnings"])

    # Test 7: zero valid matches — no fake visualization, explicit warning
    def test_zero_valid_matches(self):
        kp1 = [[50.0, 50.0, 8.0]]
        kp2 = [[60.0, 55.0, 8.0]]
        res = self._run(image1=self.img1, image2=self.img2,
                        keypoints1=kp1, keypoints2=kp2,
                        good_matches=[[5, 5, 2], [9, 1, 3]])
        self.assertTrue(res["success"], res["error"])
        self.assertIsNone(res["matching_visualization_path"])
        self.assertFalse(any(p.endswith("feature_matches.png")
                             for p in res["saved_files"]))
        self.assertTrue(any("no valid matches" in w for w in res["warnings"]),
                        res["warnings"])
        # the other artifacts are still saved — viz failure is isolated
        self.assertTrue(os.path.isfile(res["panorama_path"]))
        self.assertTrue(os.path.isfile(res["evaluation_report_path"]))
        self.assertTrue(os.path.isfile(res["metadata_path"]))


if __name__ == "__main__":
    unittest.main()
