"""evaluate_stitch: honest quality assessment of a stitching result
(Phase 2, Function 7).

Design notes:
  - `stitch_result` is the dict returned by Function 6 (stitch_images).
    The actual panorama ndarray may arrive via the dual-layer contract:
    result["_internal"]["panorama"] (ndarray) or result["panorama_path"]
    (written PNG). Both are accepted; a raw ndarray or path string also works.
  - Quality gates are adjustable via `quality_thresholds`. A gate is only
    evaluated when its data is available; missing data produces a warning
    and the gate is SKIPPED — it is never counted as a pass, and a failure
    is never dressed up as a pass.
  - The return value is JSON-serializable: the panorama ndarray is measured
    but never copied into the result.

Honesty split (also in the return value, under "quality_assessment"):
  - objective            : values computed directly (counts, sizes, coverage).
  - indirect_signals     : numeric proxies that hint at quality but cannot
                           prove it (inlier ratio ~ alignment, overlap ~ seam).
  - manual_review_required : visual problems (ghosting, seams, local
                           distortion) that no number in this pipeline can
                           confirm or rule out.
"""

import os

import cv2
import numpy as np

DEFAULT_QUALITY_THRESHOLDS = {
    "minimum_good_matches": 30,
    "minimum_inlier_ratio": 0.5,
    "minimum_panorama_pixels": 10000,
    "require_nonempty_panorama": True,
}


def _extract_panorama(stitch_result):
    """Resolve the actual panorama ndarray from the many accepted shapes.
    Returns (ndarray or None, warning or None)."""
    if stitch_result is None:
        return None, "stitch_result is None"
    if isinstance(stitch_result, np.ndarray):
        return stitch_result, None
    if isinstance(stitch_result, str):
        if not os.path.isfile(stitch_result):
            return None, "panorama path not found: %s" % stitch_result
        img = cv2.imread(stitch_result, cv2.IMREAD_UNCHANGED)
        return (img, None) if img is not None else (None, "cannot decode panorama file")
    if isinstance(stitch_result, dict):
        internal = stitch_result.get("_internal") or {}
        pano = internal.get("panorama")
        if isinstance(pano, np.ndarray) and pano.size > 0:
            return pano, None
        path = stitch_result.get("panorama_path")
        if path and os.path.isfile(path):
            img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
            if img is not None and img.size > 0:
                return img, None
        return None, "panorama ndarray not available (no _internal['panorama'] " \
                     "or readable panorama_path)"
    return None, "stitch_result has unsupported type %s" % type(stitch_result).__name__


def evaluate_stitch(stitch_result, homography_result=None, matching_result=None,
                    quality_thresholds=None):
    """Evaluate a stitching result with explicit, adjustable quality gates.

    Args:
        stitch_result: F6 dict (with "_internal" or "panorama_path"), a
                       panorama path string, or a raw panorama ndarray.
        homography_result: F5 dict (optional) — provides inlier_count /
                           inlier_ratio.
        matching_result: F4 dict (optional) — provides good_match_count.
        quality_thresholds: dict overriding any of
                           minimum_good_matches, minimum_inlier_ratio,
                           minimum_panorama_pixels, require_nonempty_panorama.

    Returns (JSON-serializable dict):
        success (evaluation ran), quality_pass (all evaluated gates passed
        AND stitching succeeded), metrics (objective numbers only),
        quality_assessment (objective / indirect_signals / manual_review_required),
        thresholds, warnings, summary, error.
    """
    result = {
        "success": False, "quality_pass": False, "metrics": {},
        "quality_assessment": {
            "objective": {}, "indirect_signals": {},
            "manual_review_required": [
                "visible seam between the two images",
                "ghosting / double edges in the overlap",
                "local geometric distortion or warped regions",
                "color/brightness mismatch across the seam",
            ],
        },
        "thresholds": dict(DEFAULT_QUALITY_THRESHOLDS), "warnings": [],
        "summary": "", "error": None,
    }
    warn = result["warnings"].append

    if not isinstance(quality_thresholds, dict):
        quality_thresholds = {}
    for key in result["thresholds"]:
        if key in quality_thresholds:
            result["thresholds"][key] = quality_thresholds[key]
    t = result["thresholds"]

    if not isinstance(stitch_result, (dict, str, np.ndarray)):
        result["error"] = "stitch_result must be the Function 6 dict, a path, " \
                          "or an ndarray, got %s" % type(stitch_result).__name__
        result["summary"] = "evaluation failed: unusable stitch_result"
        return result

    stitching_success = None
    if isinstance(stitch_result, dict):
        stitching_success = bool(stitch_result.get("success"))
        result["metrics"]["stitching_success"] = stitching_success
        result["metrics"]["overlap_pixels"] = stitch_result.get("overlap_pixels")
        result["metrics"]["canvas_bounds"] = stitch_result.get("canvas_bounds")
        if not stitching_success:
            warn("stitching reported failure: %s" % stitch_result.get("error"))
    elif isinstance(stitch_result, (str, np.ndarray)):
        warn("stitch_result is not the Function 6 dict; stitching_success is unknown")

    pano, pano_warning = _extract_panorama(stitch_result)
    if pano_warning:
        warn(pano_warning)
    panorama_valid = isinstance(pano, np.ndarray) and pano.size > 0
    result["metrics"]["panorama_valid"] = bool(panorama_valid)
    if panorama_valid:
        h, w = pano.shape[:2]
        result["metrics"]["panorama_width"] = int(w)
        result["metrics"]["panorama_height"] = int(h)
        result["metrics"]["panorama_pixels"] = int(w * h)
        result["metrics"]["panorama_channels"] = int(pano.shape[2]) if pano.ndim == 3 else 1
        result["metrics"]["valid_pixel_coverage"] = round(float((pano > 10).mean()), 4)
    else:
        result["metrics"]["panorama_width"] = None
        result["metrics"]["panorama_height"] = None
        result["metrics"]["panorama_pixels"] = 0

    good_match_count = None
    if isinstance(matching_result, dict):
        good_match_count = matching_result.get("good_match_count")
    result["metrics"]["good_match_count"] = good_match_count

    inlier_count = None
    inlier_ratio = None
    if isinstance(homography_result, dict) and homography_result.get("success"):
        inlier_count = homography_result.get("inlier_count")
        inlier_ratio = homography_result.get("inlier_ratio")
    else:
        warn("homography data unavailable (missing or failed); "
             "inlier gates skipped")
    result["metrics"]["inlier_count"] = inlier_count
    result["metrics"]["inlier_ratio"] = inlier_ratio

    # ---- quality gates (evaluated only when data exists; missing = skip) ----
    gates = {}
    if t.get("require_nonempty_panorama", True):
        gates["nonempty_panorama"] = bool(panorama_valid)
        if not panorama_valid:
            warn("panorama is empty or missing (require_nonempty_panorama=True)")
    if good_match_count is not None:
        ok = int(good_match_count) >= int(t["minimum_good_matches"])
        gates["minimum_good_matches"] = ok
        if not ok:
            warn("good matches %d < minimum_good_matches %d"
                 % (good_match_count, t["minimum_good_matches"]))
    else:
        warn("good_match_count missing; minimum_good_matches gate skipped")
    if inlier_ratio is not None:
        ok = float(inlier_ratio) >= float(t["minimum_inlier_ratio"])
        gates["minimum_inlier_ratio"] = ok
        if not ok:
            warn("inlier ratio %.4f < minimum_inlier_ratio %s"
                 % (inlier_ratio, t["minimum_inlier_ratio"]))
    if panorama_valid and result["metrics"]["panorama_pixels"] < int(t["minimum_panorama_pixels"]):
        gates["minimum_panorama_pixels"] = False
        warn("panorama %d px < minimum_panorama_pixels %d"
             % (result["metrics"]["panorama_pixels"], t["minimum_panorama_pixels"]))
    elif panorama_valid:
        gates["minimum_panorama_pixels"] = True
    overlap = result["metrics"].get("overlap_pixels")
    if isinstance(overlap, int) and overlap <= 0 and stitching_success:
        warn("overlap_pixels is 0: the two images do not overlap; "
             "check the homography or the image pair")
    if overlap is not None and overlap > 0:
        result["quality_assessment"]["indirect_signals"]["overlap_pixels"] = {
            "value": overlap,
            "note": "overlap area exists; a seam runs through it — its visual "
                    "quality still needs manual review",
        }
    if inlier_ratio is not None:
        result["quality_assessment"]["indirect_signals"]["inlier_ratio"] = {
            "value": inlier_ratio,
            "note": "high inlier ratio suggests consistent alignment, but does "
                    "not prove absence of ghosting or seams",
        }
    result["metrics"]["gates"] = gates

    result["quality_assessment"]["objective"] = {
        k: result["metrics"].get(k) for k in
        ("stitching_success", "panorama_valid", "panorama_width",
         "panorama_height", "panorama_pixels", "valid_pixel_coverage",
         "good_match_count", "inlier_count", "inlier_ratio", "overlap_pixels")
    }

    result["success"] = True
    all_gates_pass = all(gates.values()) if gates else False
    stitch_ok = stitching_success is not False
    result["quality_pass"] = bool(all_gates_pass and stitch_ok and gates)
    if result["quality_pass"]:
        result["summary"] = ("quality PASS: all %d evaluated gates satisfied "
                             "(%s); visual checks in manual_review_required "
                             "remain for a human." % (len(gates),
                                                      ", ".join(sorted(gates))))
    else:
        failed = [g for g, v in gates.items() if not v]
        result["summary"] = ("quality FAIL: %s" %
                             (", ".join(failed) if failed else "no gates could be evaluated"))
    return result
