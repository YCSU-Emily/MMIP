"""Tool registry: single source of truth for the 8 functions, rendered
into the LLM prompt at runtime (Phase 2/3).

Design:
  - The registry holds, per tool: name, description, callable, a parameter
    schema (type / required / default / description) and a return
    description. Schemas mirror the REAL Python signatures of the eight
    Functions in src/tools/ — see tests/test_registry.py, which asserts
    them against inspect.signature() so they cannot drift.
  - `execute_tool(name, arguments)` is the unified entry point used by the
    (Phase 4) ReAct agent: lookup -> validation -> call -> exception
    capture -> JSON-compatible result envelope:
        {"success": bool, "tool_name": str, "result": ... , "error": ...}
    Failures are never faked as successes.
  - JSON compatibility: the Function 6 result carries a dual-layer
    "_internal" key holding the panorama ndarray. The registry is the
    agent-facing layer, so "_internal" is stripped before the result is
    returned (the panorama stays reachable via "panorama_path" when
    save_path was used, or by calling the function in-process directly).
    The sanitized result is verified with json.dumps before returning.

No ReAct logic lives here — only tool management.
"""

import json

import numpy as np

from src.tools.acquisition import acquire_photo_pair
from src.tools.artifacts import save_artifacts
from src.tools.evaluation import evaluate_stitch
from src.tools.features import detect_keypoints
from src.tools.homography import estimate_homography
from src.tools.inspection import inspect_image
from src.tools.matching import match_features
from src.tools.stitching import stitch_images


class ToolNotFoundError(KeyError):
    """Raised by get_tool/get_tool_schema for an unregistered tool name."""


# --- parameter type predicates -------------------------------------------
_TYPE_CHECKS = {
    "str": lambda v: isinstance(v, str),
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "bool": lambda v: isinstance(v, bool),
    "list": lambda v: isinstance(v, (list, tuple)),
    "dict": lambda v: isinstance(v, dict),
    # a pixel image: ndarray, path string, or (for some tools) the F6 dict
    "image": lambda v: isinstance(v, (str, np.ndarray, dict)),
    # any array-like: nested list / tuple / ndarray
    "array": lambda v: isinstance(v, (list, tuple, np.ndarray)),
}


def _spec(name, description, fn, params, returns):
    return {"name": name, "description": description, "callable": fn,
            "parameters": params, "returns": returns}


def _p(type_name, required, default, description):
    d = {"type": type_name, "required": required, "description": description}
    if not required:
        d["default"] = default
    return d


_TOOLS = {
    "acquire_photo_pair": _spec(
        "acquire_photo_pair",
        "Acquire exactly two images (URL or local path) for stitching. "
        "Verifies HTTP status, Content-Type and decode result; records "
        "source name and license (unknown when not provided). Local "
        "paths need no network.",
        acquire_photo_pair,
        {
            "sources": _p("list", True, None,
                          "list of exactly 2 sources; each a URL/path string "
                          "or dict {source, name?, license?}"),
            "output_dir": _p("str", False, None,
                             "directory where decoded images are written "
                             "(default: data/downloaded)"),
            "timeout": _p("number", False, 30.0,
                          "per-request network timeout in seconds"),
            "user_agent": _p("str", False,
                             "EriXNet-A2/1.0 (MMIP course assignment; local research use)",
                             "User-Agent header for downloads"),
            "min_image_bytes": _p("int", False, 10000,
                                  "sanity floor; smaller content is treated "
                                  "as an error page, never an image"),
        },
        "dict: {status: ok|partial|error, images: [per-image records with "
        "file_path/width/height/license...], errors: [...]}"),
    "inspect_image": _spec(
        "inspect_image",
        "Analyze one image: size, channels, dtype, color space, mean "
        "brightness, std, file size, decode status.",
        inspect_image,
        {
            "image": _p("image", True, None,
                        "path to an image file, or a numpy array"),
            "source_path": _p("str", False, None,
                              "explicit file path for file-size reporting "
                              "when `image` is an array"),
        },
        "dict: {status: ok|error, summary: {width, height, channels, dtype, "
        "color_space, mean_brightness, std, ...}, error}"),
    "detect_keypoints": _spec(
        "detect_keypoints",
        "Detect ORB keypoints + descriptors in one image (gray or BGR). "
        "May legitimately find 0 keypoints.",
        detect_keypoints,
        {
            "image": _p("image", True, None, "path or numpy array"),
            "nfeatures": _p("int", False, 1500, "max keypoints to detect"),
            "scale_factor": _p("number", False, 1.2, "ORB pyramid scale factor"),
            "nlevels": _p("int", False, 8, "ORB pyramid levels"),
        },
        "dict: {success, keypoint_count, descriptor_shape, image_width, "
        "image_height, detector, parameters, keypoints: [[x,y,size],...], "
        "descriptors: nested list, summary, error}"),
    "match_features": _spec(
        "match_features",
        "Match two ORB descriptor sets with BFMatcher (Hamming) + KNN + "
        "Lowe's ratio test. Returns index pairs into the two descriptor "
        "lists.",
        match_features,
        {
            "descriptors1": _p("array", True, None,
                               "F3 'descriptors' of image 1 (nested list or "
                               "uint8 ndarray)"),
            "descriptors2": _p("array", True, None,
                               "F3 'descriptors' of image 2"),
            "ratio_threshold": _p("number", False, 0.75,
                                  "Lowe's ratio threshold"),
        },
        "dict: {success, raw_match_count, good_match_count, "
        "ratio_threshold, match_distances, good_matches: [[i1,i2,dist],...], "
        "summary, error}"),
    "estimate_homography": _spec(
        "estimate_homography",
        "Estimate the image2->image1 homography with cv2.findHomography + "
        "RANSAC from F3 keypoints and F4 index pairs. Needs >=4 unique "
        "non-collinear point pairs; fails explicitly otherwise.",
        estimate_homography,
        {
            "keypoints1": _p("array", True, None,
                             "F3 'keypoints' of image 1 ([[x,y,size],...])"),
            "keypoints2": _p("array", True, None,
                             "F3 'keypoints' of image 2"),
            "good_matches": _p("array", True, None,
                               "F4 'good_matches' ([[i1,i2,dist],...])"),
            "ransac_threshold": _p("number", False, 5.0,
                                   "max reprojection error (px) for inliers"),
            "confidence": _p("number", False, 0.995,
                             "RANSAC confidence (0,1)"),
            "max_iters": _p("int", False, 2000, "RANSAC iteration cap"),
        },
        "dict: {success, homography_matrix (3x3 nested list, image2->image1), "
        "inlier_count, outlier_count, total_matches, inlier_ratio, "
        "ransac_threshold, confidence, max_iters, summary, error}"),
    "stitch_images": _spec(
        "stitch_images",
        "Warp image2 into image1's coordinate system with the homography "
        "(image2->image1), compute the full bounding-box canvas (negative "
        "coords handled) and blend (overlap averaging) into a panorama. "
        "Guarded by max_canvas_pixels. Use save_path to persist the "
        "panorama; the agent-facing result is JSON-only.",
        stitch_images,
        {
            "image1": _p("image", True, None,
                         "reference image (path or ndarray, uint8 gray/BGR)"),
            "image2": _p("image", True, None,
                         "image to warp (same layout constraints)"),
            "homography": _p("array", True, None,
                             "3x3 matrix (nested list or ndarray) mapping "
                             "image2 -> image1"),
            "max_canvas_pixels": _p("int", False, 40000000,
                                    "hard cap on canvas area"),
            "save_path": _p("str", False, None,
                            "optional PNG path for the panorama"),
        },
        "dict: {success, panorama (None in JSON view), panorama_path, "
        "panorama_width, panorama_height, canvas_bounds, translation, "
        "overlap_pixels, channels, summary, error; + internal '_internal' "
        "ndarray key (stripped by the registry)"),
    "evaluate_stitch": _spec(
        "evaluate_stitch",
        "Honest quality assessment of an F6 result against adjustable "
        "thresholds: objective metrics, indirect signals, and an explicit "
        "manual-review list (seams/ghosting are NOT judged numerically).",
        evaluate_stitch,
        {
            "stitch_result": _p("image", True, None,
                                "F6 result dict (with '_internal' or "
                                "'panorama_path'), a panorama path, or a "
                                "panorama ndarray"),
            "homography_result": _p("dict", False, None,
                                    "F5 result (inlier data)"),
            "matching_result": _p("dict", False, None,
                                  "F4 result (good_match_count)"),
            "quality_thresholds": _p("dict", False, None,
                                     "override minimum_good_matches / "
                                     "minimum_inlier_ratio / "
                                     "minimum_panorama_pixels / "
                                     "require_nonempty_panorama"),
        },
        "dict: {success, quality_pass, metrics, quality_assessment "
        "(objective/indirect_signals/manual_review_required), thresholds, "
        "warnings, summary, error}"),
    "save_artifacts": _spec(
        "save_artifacts",
        "Persist pipeline outputs: panorama PNG, feature-match "
        "visualization PNG, evaluation JSON and metadata JSON. Never "
        "overwrites existing files (hash-suffixed unique names); verifies "
        "every write by re-reading. License/attribution stay 'unknown' "
        "unless provided.",
        save_artifacts,
        {
            "panorama": _p("image", True, None,
                           "panorama ndarray, path, or F6 result dict"),
            "image1": _p("image", False, None,
                         "original image 1 (for the matching visualization)"),
            "image2": _p("image", False, None,
                         "original image 2 (for the matching visualization)"),
            "keypoints1": _p("array", False, None,
                             "F3 'keypoints' of image 1"),
            "keypoints2": _p("array", False, None,
                             "F3 'keypoints' of image 2"),
            "good_matches": _p("array", False, None,
                               "F4 'good_matches'"),
            "evaluation_result": _p("dict", False, None,
                                    "F7 evaluation result"),
            "source_metadata": _p("dict", False, None,
                                  "source/source_name/attribution/license/"
                                  "detector/matching_method/ratio_threshold/..."),
            "output_dir": _p("str", False, "outputs", "output directory"),
            "prefix": _p("str", False, "erixnet", "filename prefix"),
        },
        "dict: {success, saved_files, output_dir, panorama_path, "
        "matching_visualization_path, evaluation_report_path, metadata_path, "
        "warnings, summary, error}"),
}

TOOL_NAMES = tuple(_TOOLS)


class ToolRegistry:
    """Holds tool specs and provides lookup / validation / execution."""

    def __init__(self, tools=None):
        self._tools = dict(_TOOLS if tools is None else tools)

    # --- registration / lookup -------------------------------------------
    def register(self, spec):
        """Register/replace a tool spec (must contain name + callable)."""
        if not isinstance(spec, dict) or "name" not in spec \
                or "callable" not in spec:
            raise ValueError("spec must be a dict with 'name' and 'callable'")
        self._tools[spec["name"]] = spec

    def list_tools(self):
        """Sorted list of registered tool names."""
        return sorted(self._tools)

    def get_tool(self, name):
        """Full spec dict (incl. callable); raises ToolNotFoundError."""
        try:
            return self._tools[name]
        except KeyError:
            raise ToolNotFoundError(
                "unknown tool: %r (available: %s)"
                % (name, ", ".join(self.list_tools()) or "<none>"))

    def get_tool_schema(self, name):
        """JSON-serializable schema (no callable) for prompts/agents."""
        spec = self.get_tool(name)
        return {
            "name": spec["name"],
            "description": spec.get("description", ""),
            "parameters": {
                pname: {
                    "type": p["type"],
                    "required": p["required"],
                    "description": p.get("description", ""),
                    **({"default": p["default"]} if not p["required"] else {}),
                } for pname, p in spec.get("parameters", {}).items()
            },
            "returns": spec.get("returns", ""),
        }

    # --- validation --------------------------------------------------------
    def validate_arguments(self, name, arguments):
        """Return (ok, errors). Checks: tool exists, arguments is a dict,
        required params present, no undefined params, basic types."""
        if name not in self._tools:
            return False, ["unknown tool: %r (available: %s)"
                           % (name, ", ".join(self.list_tools()) or "<none>")]
        if not isinstance(arguments, dict):
            return False, ["arguments must be a dict, got %s"
                           % type(arguments).__name__]
        errors = []
        params = self._tools[name].get("parameters", {})
        for pname, spec in params.items():
            if spec["required"] and pname not in arguments:
                errors.append("missing required parameter: %r" % pname)
        for pname in arguments:
            if pname not in params:
                errors.append("undefined parameter: %r (valid: %s)"
                              % (pname, ", ".join(params) or "<none>"))
        for pname, value in arguments.items():
            spec = params.get(pname)
            if spec is None:
                continue
            check = _TYPE_CHECKS.get(spec["type"])
            if check is not None and not check(value):
                errors.append("parameter %r: expected type %s, got %s"
                              % (pname, spec["type"], type(value).__name__))
        return (len(errors) == 0), errors

    # --- execution ---------------------------------------------------------
    @staticmethod
    def _sanitize(result):
        """Make a tool result safe for the JSON agent layer.
        Strips the dual-layer "_internal" key and verifies json.dumps."""
        warnings = []
        if isinstance(result, dict) and "_internal" in result:
            result = {k: v for k, v in result.items() if k != "_internal"}
            warnings.append("_internal (ndarray channel) stripped for the "
                            "JSON agent view; use 'panorama_path' or call "
                            "the function in-process for the ndarray")
        try:
            json.dumps(result)
        except (TypeError, ValueError):
            # never fake: report what could be described, drop the rest
            keys = list(result.keys()) if isinstance(result, dict) else None
            return {"note": "tool result was not JSON-serializable; the "
                            "original object is not included",
                    "result_type": type(result).__name__,
                    "result_keys": keys}, \
                   warnings + ["result is not JSON-serializable; returned a "
                               "safe descriptor instead of the raw result"]
        return result, warnings

    def execute_tool(self, name, arguments):
        """Unified entry point. Always returns a JSON-serializable envelope:
        {"success", "tool_name", "result", "error"} (+ "warnings" if any)."""
        envelope = {"success": False, "tool_name": name, "result": None,
                    "error": None}
        ok, errors = self.validate_arguments(name, arguments)
        if not ok:
            envelope["error"] = "invalid arguments: " + "; ".join(errors)
            return envelope
        try:
            raw = self._tools[name]["callable"](**arguments)
        except Exception as e:  # capture, never crash the agent loop
            envelope["error"] = "execution error: %s: %s" % (
                type(e).__name__, e)
            return envelope
        result, warnings = self._sanitize(raw)
        envelope.update({"success": True, "result": result})
        if warnings:
            envelope["warnings"] = warnings
        return envelope


_DEFAULT_REGISTRY = ToolRegistry()


def list_tools():
    return _DEFAULT_REGISTRY.list_tools()


def get_tool(name):
    return _DEFAULT_REGISTRY.get_tool(name)


def get_tool_schema(name):
    return _DEFAULT_REGISTRY.get_tool_schema(name)


def validate_arguments(name, arguments):
    return _DEFAULT_REGISTRY.validate_arguments(name, arguments)


def execute_tool(name, arguments):
    return _DEFAULT_REGISTRY.execute_tool(name, arguments)
