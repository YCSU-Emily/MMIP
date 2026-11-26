"""Tests for the Function Registry (Phase 3).

The registry is the agent-facing tool management layer: lookup, schema,
argument validation and a unified execution envelope. Schemas are
cross-checked against the REAL signatures (inspect.signature) so they
cannot drift from the Functions. Synthetic images only; no network.
"""

import inspect
import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

from src.tool_registry import (
    TOOL_NAMES, ToolNotFoundError, ToolRegistry, execute_tool, get_tool,
    get_tool_schema, list_tools, validate_arguments,
)

EXPECTED_TOOLS = {
    "acquire_photo_pair", "inspect_image", "detect_keypoints",
    "match_features", "estimate_homography", "stitch_images",
    "evaluate_stitch", "save_artifacts",
}


def _scene(w=480, h=360, seed=9):
    rng = np.random.default_rng(seed)
    img = rng.integers(60, 255, (h, w, 3), dtype=np.uint8)
    for _ in range(15):
        x, y = int(rng.integers(0, w - 40)), int(rng.integers(0, h - 40))
        cv2.rectangle(img, (x, y), (x + 40, y + 30),
                      tuple(int(v) for v in rng.integers(50, 255, 3)), -1)
    return img


class RegistryBasicsTest(unittest.TestCase):
    # 1. all eight registered
    def test_all_eight_registered(self):
        self.assertEqual(set(list_tools()), EXPECTED_TOOLS)
        self.assertEqual(len(list_tools()), 8)

    # 2. list_tools
    def test_list_tools_sorted_strings(self):
        names = list_tools()
        self.assertEqual(names, sorted(names))
        self.assertTrue(all(isinstance(n, str) for n in names))

    # 3. get_tool
    def test_get_tool(self):
        spec = get_tool("stitch_images")
        self.assertEqual(spec["name"], "stitch_images")
        self.assertTrue(spec["description"])
        self.assertTrue(spec["returns"])
        from src.tools.stitching import stitch_images
        self.assertIs(spec["callable"], stitch_images)  # the real function

    # 4. get_tool_schema
    def test_get_tool_schema(self):
        schema = get_tool_schema("detect_keypoints")
        json.dumps(schema)
        self.assertNotIn("callable", schema)
        self.assertEqual(set(schema["parameters"]),
                         {"image", "nfeatures", "scale_factor", "nlevels"})
        self.assertTrue(schema["parameters"]["image"]["required"])
        self.assertFalse(schema["parameters"]["nfeatures"]["required"])
        self.assertEqual(schema["parameters"]["nfeatures"]["default"], 1500)

    # 5. unknown function
    def test_unknown_function(self):
        with self.assertRaises(ToolNotFoundError):
            get_tool("no_such_tool")
        with self.assertRaises(ToolNotFoundError):
            get_tool_schema("no_such_tool")
        res = execute_tool("no_such_tool", {})
        self.assertFalse(res["success"])
        self.assertIn("unknown tool", res["error"])
        json.dumps(res)

    # 6. missing required parameter
    def test_missing_required(self):
        ok, errors = validate_arguments("match_features",
                                        {"descriptors1": [[0] * 32]})
        self.assertFalse(ok)
        self.assertTrue(any("descriptors2" in e for e in errors))
        res = execute_tool("match_features", {"descriptors1": [[0] * 32]})
        self.assertFalse(res["success"])
        self.assertIn("descriptors2", res["error"])

    # 7. extra parameter
    def test_extra_parameter(self):
        ok, errors = validate_arguments("inspect_image",
                                        {"image": "x", "bogus": 1})
        self.assertFalse(ok)
        self.assertTrue(any("bogus" in e for e in errors))

    # 8. wrong type
    def test_wrong_type(self):
        ok, errors = validate_arguments("inspect_image", {"image": 12345})
        self.assertFalse(ok)
        self.assertTrue(any("image" in e for e in errors))
        res = execute_tool("inspect_image", {"image": 12345})
        self.assertFalse(res["success"])
        self.assertIn("image", res["error"])
        ok2, e2 = validate_arguments("detect_keypoints",
                                     {"image": None, "nfeatures": "many"})
        self.assertFalse(ok2)  # nfeatures must be int

    # 14. schemas match the real signatures (no drift)
    def test_schemas_match_real_signatures(self):
        for name in EXPECTED_TOOLS:
            spec = get_tool(name)
            fn_params = set(inspect.signature(spec["callable"]).parameters)
            self.assertEqual(set(spec["parameters"]), fn_params, name)
            for pname, spec_p in spec["parameters"].items():
                real = inspect.signature(spec["callable"]).parameters[pname]
                self.assertEqual(spec_p["required"], real.default is inspect.Parameter.empty,
                                 "%s.%s required flag" % (name, pname))
                if real.default is not inspect.Parameter.empty:
                    self.assertEqual(spec_p["default"], real.default,
                                     "%s.%s default" % (name, pname))
            self.assertTrue(spec["description"].strip(), name)
            self.assertTrue(spec["returns"].strip(), name)

    # 15. error messages are clear
    def test_error_messages_clear(self):
        ok, errors = validate_arguments("nope", {})
        self.assertFalse(ok)
        self.assertIn("acquire_photo_pair", errors[0])  # lists available tools
        ok2, errors2 = validate_arguments("estimate_homography", {})
        self.assertTrue(any("keypoints1" in e for e in errors2))


class RegistryExecutionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_reg_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.scene = _scene()
        self.img1 = self.scene[0:180, 0:240].copy()
        self.img2 = self.scene[60:240, 40:280].copy()
        self.H = np.array([[1, 0, 40], [0, 1, 60], [0, 0, 1]], dtype=np.float64)
        self.p1 = os.path.join(self.tmp, "img1.png")
        self.p2 = os.path.join(self.tmp, "img2.png")
        cv2.imwrite(self.p1, self.img1)
        cv2.imwrite(self.p2, self.img2)

    # 9. normal call
    def test_normal_call(self):
        res = execute_tool("inspect_image", {"image": self.p1})
        self.assertTrue(res["success"], res["error"])
        self.assertEqual(res["tool_name"], "inspect_image")
        self.assertEqual(res["result"]["status"], "ok")
        self.assertIsNone(res["error"])

    # 10. execution failure is captured, never faked
    def test_execution_failure(self):
        reg = ToolRegistry()
        reg.register({"name": "boom", "description": "raises",
                      "callable": lambda: 1 / 0, "parameters": {},
                      "returns": "never"})
        res = reg.execute_tool("boom", {})
        self.assertFalse(res["success"])
        self.assertIn("execution error", res["error"])
        self.assertIn("ZeroDivisionError", res["error"])
        json.dumps(res)
        # a tool-level failure is NOT faked as success: singular homography
        # is a valid 3x3 list (passes type checks) but F6 reports failure
        res2 = execute_tool("stitch_images",
                            {"image1": self.img1, "image2": self.img2,
                             "homography": [[1, 0, 0], [0, 0, 0], [0, 0, 1]]})
        self.assertTrue(res2["success"])            # call executed without exception
        self.assertFalse(res2["result"]["success"])  # tool reported failure
        self.assertIsNotNone(res2["result"]["error"])

    # 11. JSON serialization of every envelope
    def test_json_serialization(self):
        for name, args in (
            ("inspect_image", {"image": self.p1}),
            ("detect_keypoints", {"image": self.img1, "nfeatures": 100}),
            ("match_features", {"descriptors1": [[0] * 32],
                                "descriptors2": [[0] * 32]}),
            ("estimate_homography", {"keypoints1": None}),
            ("stitch_images", {"image1": self.img1, "image2": self.img2,
                               "homography": self.H.tolist(),
                               "save_path": os.path.join(self.tmp, "p.png")}),
            ("nope", {}),
        ):
            json.dumps(execute_tool(name, args))

    # 12. all eight callable through the registry (synthetic pipeline,
    #     JSON-only handoff — no _internal passes the registry boundary)
    def test_all_eight_via_registry(self):
        r1 = execute_tool("acquire_photo_pair", {
            "sources": [{"source": self.p1, "name": "s1", "license": None},
                        {"source": self.p2, "name": "s2", "license": None}],
            "output_dir": os.path.join(self.tmp, "dl"),
        })
        json.dumps(r1)
        self.assertTrue(r1["success"], r1["error"])
        f1 = r1["result"]
        self.assertEqual(f1["status"], "ok")
        path1, path2 = f1["images"][0]["file_path"], f1["images"][1]["file_path"]

        r2 = execute_tool("inspect_image", {"image": path1})
        self.assertTrue(r2["success"], r2["error"])
        self.assertEqual(r2["result"]["status"], "ok")

        r3a = execute_tool("detect_keypoints",
                           {"image": path1, "nfeatures": 500})
        r3b = execute_tool("detect_keypoints",
                           {"image": path2, "nfeatures": 500})
        self.assertTrue(r3a["success"] and r3b["success"])
        f3a, f3b = r3a["result"], r3b["result"]
        self.assertGreater(f3a["keypoint_count"], 0)

        r4 = execute_tool("match_features",
                          {"descriptors1": f3a["descriptors"],
                           "descriptors2": f3b["descriptors"]})
        self.assertTrue(r4["success"], r4["error"])
        self.assertGreater(r4["result"]["good_match_count"], 0)

        r5 = execute_tool("estimate_homography",
                          {"keypoints1": f3a["keypoints"],
                           "keypoints2": f3b["keypoints"],
                           "good_matches": r4["result"]["good_matches"]})
        self.assertTrue(r5["success"], r5["error"])
        self.assertTrue(r5["result"]["success"], r5["result"]["error"])
        self.assertLess(np.max(np.abs(
            np.array(r5["result"]["homography_matrix"]) - self.H)), 1.0)

        pano_path = os.path.join(self.tmp, "pano.png")
        r6 = execute_tool("stitch_images",
                          {"image1": path1, "image2": path2,
                           "homography": r5["result"]["homography_matrix"],
                           "save_path": pano_path})
        self.assertTrue(r6["success"], r6["error"])
        self.assertFalse(r6["result"]["success"] is False, r6["result"]["error"])
        self.assertNotIn("_internal", r6["result"])  # stripped by registry
        self.assertEqual(r6["result"]["panorama_path"], pano_path)
        self.assertTrue(any("stripped" in w for w in r6.get("warnings", [])))
        json.dumps(r6)

        r7 = execute_tool("evaluate_stitch",
                          {"stitch_result": r6["result"],
                           "homography_result": r5["result"],
                           "matching_result": r4["result"],
                           "quality_thresholds": {"minimum_good_matches": 1,
                                                  "minimum_inlier_ratio": 0.1}})
        self.assertTrue(r7["success"], r7["error"])
        self.assertTrue(r7["result"]["success"])
        self.assertTrue(r7["result"]["quality_pass"], r7["result"])

        r8 = execute_tool("save_artifacts",
                          {"panorama": pano_path,
                           "image1": path1, "image2": path2,
                           "keypoints1": f3a["keypoints"],
                           "keypoints2": f3b["keypoints"],
                           "good_matches": r4["result"]["good_matches"],
                           "evaluation_result": r7["result"],
                           "source_metadata": {"source": "synthetic://reg",
                                               "test_data": "synthetic test"},
                           "output_dir": os.path.join(self.tmp, "art"),
                           "prefix": "reg"})
        self.assertTrue(r8["success"], r8["error"])
        # 4 artifacts when cv2.drawMatches succeeds; on scenes where it
        # aborts, F8 (Phase 2 frozen code) saves 3 and reports an honest
        # warning — never fakes the 4th file.
        self.assertGreaterEqual(len(r8["result"]["saved_files"]), 3)
        if len(r8["result"]["saved_files"]) == 3:
            self.assertTrue(any("visualization" in w
                                for w in r8["result"]["warnings"]))
        self.assertTrue(os.path.isfile(r8["result"]["panorama_path"]))
        self.assertIsNotNone(cv2.imread(r8["result"]["panorama_path"]))
        with open(r8["result"]["metadata_path"], encoding="utf-8") as f:
            self.assertEqual(json.load(f)["source"]["license"], "unknown")
        for r in (r1, r2, r3a, r3b, r4, r5, r6, r7, r8):
            json.dumps(r)  # every envelope JSON-compatible

    # 13. registry does not modify the original functions
    def test_registry_does_not_modify_functions(self):
        from src.tools import features, stitching
        before = {f: features.__dict__.get(f) for f in dir(features)
                  if callable(getattr(features, f)) and not f.startswith("_")}
        execute_tool("detect_keypoints", {"image": self.img1, "nfeatures": 50})
        execute_tool("stitch_images",
                     {"image1": self.img1, "image2": self.img2,
                      "homography": self.H.tolist()})
        after = {f: features.__dict__.get(f) for f in dir(features)
                 if callable(getattr(features, f)) and not f.startswith("_")}
        self.assertEqual(before, after)
        # behavior identical: direct call vs registry call
        direct = features.detect_keypoints(self.img1, nfeatures=200)
        via = execute_tool("detect_keypoints",
                           {"image": self.img1, "nfeatures": 200})["result"]
        self.assertEqual(direct["keypoint_count"], via["keypoint_count"])
        self.assertEqual(direct["keypoints"], via["keypoints"])
        self.assertIs(get_tool("stitch_images")["callable"], stitching.stitch_images)

    # extra: register() validation + custom registry isolation
    def test_register_and_isolation(self):
        reg = ToolRegistry()
        with self.assertRaises(ValueError):
            reg.register({"name": "x"})
        reg.register({"name": "echo", "description": "echoes",
                      "callable": lambda value: {"echo": value},
                      "parameters": {"value": {
                          "type": "str", "required": True,
                          "description": "v"}},
                      "returns": "dict"})
        self.assertIn("echo", reg.list_tools())
        self.assertNotIn("echo", list_tools())  # default registry untouched
        res = reg.execute_tool("echo", {"value": "hi"})
        self.assertTrue(res["success"])
        self.assertEqual(res["result"], {"echo": "hi"})


if __name__ == "__main__":
    unittest.main()
