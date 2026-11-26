"""match_features: BFMatcher + Lowe's ratio test (Phase 2, Function 4).

JSON-agent contract:
  - arguments: descriptors1 / descriptors2 are either numpy uint8 arrays
    (n x 32) or nested lists (as returned by detect_keypoints);
    ratio_threshold is a float in (0, 1).
  - return value is fully JSON-serializable (no cv2.DMatch objects).

Pipeline handoff (pure JSON):
  - "good_matches" entries are [index1, index2, distance]; the indices
    address the two descriptor/keypoint arrays from detect_keypoints,
    which is all estimate_homography needs to build point correspondences.
"""

import cv2
import numpy as np

DESCRIPTOR_DIM = 32


def _to_uint8_array(descriptors, name):
    """Accept ndarray or nested list; return (uint8 ndarray | None, error | None)."""
    if descriptors is None:
        return None, "%s is None" % name
    if isinstance(descriptors, (list, tuple)):
        if len(descriptors) == 0:
            return None, "%s is empty" % name
        arr = np.asarray(descriptors)
    elif isinstance(descriptors, np.ndarray):
        arr = descriptors
        if arr.size == 0 or 0 in arr.shape:
            return None, "%s is empty" % name
    else:
        return None, "%s: unsupported type %s (expected numpy array or nested list)" \
                     % (name, type(descriptors).__name__)
    if arr.ndim != 2:
        return None, "%s: expected 2-D array (n x %d), got ndim=%d" % (name, DESCRIPTOR_DIM, arr.ndim)
    if arr.shape[1] != DESCRIPTOR_DIM:
        return None, "%s: each ORB descriptor must have %d dims, got %d" \
                     % (name, DESCRIPTOR_DIM, arr.shape[1])
    if not np.issubdtype(arr.dtype, np.integer):
        return None, "%s: ORB descriptors must be integer (uint8), got dtype %s" \
                     % (name, arr.dtype)
    if arr.dtype != np.uint8 and (arr.min() < 0 or arr.max() > 255):
        return None, "%s: values out of uint8 range [0, 255]" % name
    return arr.astype(np.uint8), None


def match_features(descriptors1, descriptors2, ratio_threshold=0.75):
    """Match two ORB descriptor sets with BFMatcher (Hamming) + Lowe's ratio.

    Args:
        descriptors1 / descriptors2: (n x 32) uint8 arrays or nested lists.
        ratio_threshold: Lowe's ratio; a match is "good" when
                         best < ratio_threshold * second_best (default 0.75).

    Returns (JSON-serializable dict):
        success, raw_match_count (KNN rows = one best candidate per query),
        good_match_count, ratio_threshold, match_distances (of good matches),
        good_matches ([[i1, i2, dist], ...] indices into the two inputs),
        descriptor_count_1, descriptor_count_2, summary, error.

    Failures (None / empty / bad shape / bad dtype / bad threshold) return
    success=False with an explicit error. Zero good matches is reported as
    good_match_count=0 — never faked into a success claim.
    """
    if not isinstance(ratio_threshold, (int, float)) or not (0.0 < float(ratio_threshold) < 1.0):
        return {"success": False, "error": "ratio_threshold must be in (0, 1), got %r"
                % (ratio_threshold,), "raw_match_count": 0, "good_match_count": 0,
                "ratio_threshold": ratio_threshold, "match_distances": [],
                "good_matches": [], "descriptor_count_1": None, "descriptor_count_2": None,
                "summary": "parameter error: bad ratio_threshold", "error_detail": None}

    d1, err1 = _to_uint8_array(descriptors1, "descriptors1")
    if err1:
        return {"success": False, "error": err1, "raw_match_count": 0, "good_match_count": 0,
                "ratio_threshold": float(ratio_threshold), "match_distances": [],
                "good_matches": [], "descriptor_count_1": None, "descriptor_count_2": None,
                "summary": "input error: " + err1}
    d2, err2 = _to_uint8_array(descriptors2, "descriptors2")
    if err2:
        return {"success": False, "error": err2, "raw_match_count": 0, "good_match_count": 0,
                "ratio_threshold": float(ratio_threshold), "match_distances": [],
                "good_matches": [], "descriptor_count_1": int(d1.shape[0]),
                "descriptor_count_2": None, "summary": "input error: " + err2}

    result = {
        "success": True,
        "raw_match_count": 0,
        "good_match_count": 0,
        "ratio_threshold": float(ratio_threshold),
        "match_distances": [],
        "good_matches": [],
        "descriptor_count_1": int(d1.shape[0]),
        "descriptor_count_2": int(d2.shape[0]),
        "error": None,
    }

    k = min(2, d2.shape[0])
    if k < 2:
        # KNN cannot produce two candidates -> ratio test inapplicable.
        result["summary"] = "only %d descriptor(s) in image 2; ratio test not " \
                            "applicable, 0 good matches" % k
        return result

    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    try:
        knn = bf.knnMatch(d1, d2, k=k)
    except cv2.error as e:
        result["success"] = False
        result["error"] = "knnMatch failed: %s" % e
        result["summary"] = "matching failed"
        return result

    good = []
    for pair in knn:
        if len(pair) < 2:
            continue  # fewer than 2 candidates for this query -> no ratio
        best, second = pair
        if best.distance < ratio_threshold * second.distance:
            good.append([int(best.queryIdx), int(best.trainIdx), int(best.distance)])

    result["raw_match_count"] = len(knn)
    result["good_matches"] = good
    result["good_match_count"] = len(good)
    result["match_distances"] = [g[2] for g in good]
    if good:
        result["summary"] = "%d of %d raw matches passed Lowe's ratio %.2f." \
                            % (len(good), len(knn), ratio_threshold)
    else:
        result["summary"] = "no matches passed Lowe's ratio %.2f (raw=%d); " \
                            "downstream homography will be unavailable" \
                            % (ratio_threshold, len(knn))
    return result
