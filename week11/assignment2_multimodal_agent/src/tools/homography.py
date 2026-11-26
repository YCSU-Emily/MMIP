"""estimate_homography: RANSAC homography from matched keypoints
(Phase 2, Function 5).

CONVENTION (whole pipeline): the estimated homography H maps
    image2 -> image1
i.e.  p1 = H @ p2  for corresponding points. stitch_images relies on this
direction (it warps image2 with H into image1's coordinate system).

JSON-agent contract:
  - inputs: keypoints1/keypoints2 = the "keypoints" lists from
    detect_keypoints ([[x, y, size], ...]); good_matches = the
    "good_matches" list from match_features ([[i1, i2, dist], ...]).
    NumPy arrays are accepted as a convenience and converted.
  - return value is fully JSON-serializable (no ndarray, no OpenCV objects).
"""

import math

import cv2
import numpy as np

MIN_POINT_PAIRS = 4


def _to_points(keypoints, name):
    """keypoints: list of [x, y, (size)] or ndarray (N, >=2). Returns float32 (N,2) or raises ValueError."""
    if keypoints is None:
        raise ValueError("%s is None" % name)
    arr = np.asarray(keypoints, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] < 2:
        raise ValueError("%s: expected (N, >=2) coordinate list, got shape %s" % (name, arr.shape))
    pts = arr[:, :2]
    if not np.all(np.isfinite(pts)):
        raise ValueError("%s contains non-finite coordinates" % name)
    return pts.astype(np.float32)


def _all_collinear(pts):
    """True when every point lies on one line (or all points coincide)."""
    d = np.hypot(pts[:, None, 0] - pts[None, :, 0],
                 pts[:, None, 1] - pts[None, :, 1])
    i, j = np.unravel_index(int(np.argmax(d)), d.shape)
    if d[i, j] < 1e-9:
        return True  # all points coincide
    axis = pts[j] - pts[i]
    rel = pts - pts[i]
    crosses = rel[:, 0] * axis[1] - rel[:, 1] * axis[0]  # z of cross(rel, axis)
    return bool(np.all(np.abs(crosses) < 1e-6))


def estimate_homography(keypoints1, keypoints2, good_matches,
                        ransac_threshold=5.0, confidence=0.995, max_iters=2000):
    """Estimate the image2->image1 homography with RANSAC.

    Args:
        keypoints1 / keypoints2: F3 "keypoints" lists ([[x, y, size], ...])
                                 or (N, >=2) arrays.
        good_matches: F4 "good_matches" list ([[i1, i2, dist], ...]) where
                      i1 indexes keypoints1 and i2 indexes keypoints2.
        ransac_threshold: max reprojection error (px) for an inlier.
        confidence: RANSAC confidence (0, 1).
        max_iters: RANSAC iteration cap.

    Returns (JSON-serializable dict):
        success, homography_matrix (3x3 nested list or None),
        inlier_count, outlier_count, total_matches, inlier_ratio,
        ransac_threshold, confidence, max_iters, summary, error.

    Fails explicitly (never fakes a matrix) when: fewer than 4 valid
    non-degenerate point pairs, out-of-range indices, non-finite coords,
    collinear/duplicate point sets, or findHomography returns None.
    """
    base = {
        "success": False, "homography_matrix": None, "inlier_count": 0,
        "outlier_count": 0, "total_matches": 0, "inlier_ratio": 0.0,
        "ransac_threshold": float(ransac_threshold), "confidence": float(confidence),
        "max_iters": int(max_iters), "summary": "", "error": None,
    }

    try:
        kp1 = _to_points(keypoints1, "keypoints1")
        kp2 = _to_points(keypoints2, "keypoints2")
    except ValueError as e:
        base["error"] = str(e)
        base["summary"] = "input error: %s" % e
        return base

    if not isinstance(good_matches, (list, tuple, np.ndarray)) or len(good_matches) == 0:
        base["error"] = "good_matches is empty or not a list"
        base["summary"] = "no matches provided"
        return base

    n1, n2 = len(kp1), len(kp2)
    pairs = []
    seen = set()
    for m in good_matches:
        try:
            i1, i2 = int(m[0]), int(m[1])
        except (IndexError, TypeError, ValueError):
            base["error"] = "malformed match entry: %r" % (m,)
            base["summary"] = "input error: bad match entry"
            return base
        if not (0 <= i1 < n1) or not (0 <= i2 < n2):
            base["error"] = "match index out of range: i1=%d (n1=%d), i2=%d (n2=%d)" \
                            % (i1, n1, i2, n2)
            base["summary"] = "input error: index out of range"
            return base
        key = (kp1[i1][0], kp1[i1][1], kp2[i2][0], kp2[i2][1])
        if key in seen:
            continue  # exact duplicate point pair
        seen.add(key)
        pairs.append(key)

    total = len(good_matches)
    base["total_matches"] = int(total)
    if len(pairs) < MIN_POINT_PAIRS:
        base["error"] = "need at least %d unique valid point pairs, got %d" \
                        % (MIN_POINT_PAIRS, len(pairs))
        base["summary"] = "not enough unique point pairs"
        return base

    src = np.array([p[2:4] for p in pairs], dtype=np.float32)  # image2 points
    dst = np.array([p[0:2] for p in pairs], dtype=np.float32)  # image1 points

    # explicit degeneracy check: all points collinear -> no unique homography
    if _all_collinear(src):
        base["error"] = "point set is collinear/degenerate; homography is undefined"
        base["summary"] = "degenerate point set"
        return base

    try:
        # OpenCV 5.x python binding: kwargs are not accepted; pass positionally
        # (src, dst, method, ransacReprojThreshold, mask, maxIters, confidence)
        H, mask = cv2.findHomography(src, dst, cv2.RANSAC,
                                     float(ransac_threshold), None,
                                     int(max_iters), float(confidence))
    except cv2.error as e:
        base["error"] = "findHomography failed: %s" % e
        base["summary"] = "RANSAC failed"
        return base

    if H is None:
        base["error"] = "findHomography returned None (degenerate or insufficient points)"
        base["summary"] = "homography could not be estimated"
        return base
    if not np.all(np.isfinite(H)):
        base["error"] = "estimated homography contains non-finite values"
        base["summary"] = "numerical anomaly"
        return base

    inliers = int(mask.ravel().sum()) if mask is not None else int(len(pairs))
    base.update({
        "success": True,
        "homography_matrix": H.tolist(),
        "inlier_count": inliers,
        "outlier_count": int(len(pairs) - inliers),
        "inlier_ratio": round(inliers / len(pairs), 4),
        "summary": "RANSAC estimated image2->image1 homography: %d/%d inliers "
                   "(ratio %.2f, threshold %.2fpx)." % (inliers, len(pairs),
                                                        inliers / len(pairs),
                                                        float(ransac_threshold)),
    })
    return base
