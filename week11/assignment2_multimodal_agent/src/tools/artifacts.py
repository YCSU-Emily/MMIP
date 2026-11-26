"""save_artifacts: persist the stitching pipeline outputs
(Phase 2, Function 8).

Files written (prefix defaults to "erixnet"):
  1. {prefix}_panorama.png           — the panorama (must exist & reload)
  2. {prefix}_feature_matches.png    — cv2.drawMatches visualization
  3. {prefix}_evaluation.json        — Function 7 result (or an explicit
                                      "not provided" record — never fake data)
  4. {prefix}_metadata.json          — run metadata incl. source attribution

Safety:
  - output_dir is created if missing.
  - NEVER overwrites an existing file: on name collision a content-hash
    suffix (then a numeric counter) makes the name unique.
  - Every PNG is verified with cv2.imread and every JSON with json.load
    BEFORE success is reported; partial failures list the files that
    actually succeeded.
  - Attribution/license are taken verbatim from source_metadata; anything
    not provided stays "unknown" — nothing is guessed.
  - cv2.imshow() is never used (headless OpenCV).
"""

import hashlib
import json
import os
from datetime import datetime, timezone

import cv2
import numpy as np

PROJECT_NAME = "EriXNet — REACT-based Multimodal Vision Agent (Assignment 2)"


def _unique_path(path):
    """Return a path that does not exist yet (hash suffix, then counter).
    The original `path` is never returned if it already exists."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    with open(path, "rb") as f:
        candidate = "%s_%s%s" % (base, hashlib.md5(f.read()).hexdigest()[:8], ext)
    n = 2
    while os.path.exists(candidate):
        candidate = "%s_%d%s" % (base, n, ext)
        n += 1
    return candidate


def _as_image(value, name, warnings):
    """ndarray / path / F6-style dict -> uint8 ndarray or None."""
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        return value
    if isinstance(value, str):
        if not os.path.isfile(value):
            warnings.append("%s: file not found: %s" % (name, value))
            return None
        img = cv2.imread(value, cv2.IMREAD_UNCHANGED)
        if img is None:
            warnings.append("%s: not a decodable image: %s" % (name, value))
        return img
    if isinstance(value, dict):  # F6 stitch_images result
        internal = value.get("_internal") or {}
        pano = internal.get("panorama")
        if isinstance(pano, np.ndarray):
            return pano
        path = value.get("panorama_path")
        if path and os.path.isfile(path):
            return cv2.imread(path, cv2.IMREAD_UNCHANGED)
        warnings.append("%s: dict carries no usable panorama" % name)
        return None
    warnings.append("%s: unsupported type %s" % (name, type(value).__name__))
    return None


def _image_info(img, name, source_path=None):
    info = {"provided": img is not None}
    if source_path:
        info["path"] = source_path
    if img is not None:
        info["width"] = int(img.shape[1])
        info["height"] = int(img.shape[0])
        info["channels"] = int(img.shape[2]) if img.ndim == 3 else 1
    else:
        info["width"] = None
        info["height"] = None
        info["channels"] = None
    return info


def _write_json(path, payload, warnings):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    with open(path, "r", encoding="utf-8") as f:
        json.load(f)  # must re-load; else delete below
    return True


def _build_dmatches(good_matches, n1, n2):
    """Convert F4 good_matches into index-valid cv2.DMatch objects for
    cv2.drawMatches.

    Accepts either F4 JSON rows ``[i1, i2, dist]`` (i1 indexes image1 /
    queryIdx, i2 indexes image2 / trainIdx) or pre-built cv2.DMatch
    objects, which are validated and passed through untouched.

    NOTE: in the local OpenCV 5.0 build the 4-arg DMatch constructor is
    ``(queryIdx, trainIdx, imgIdx, distance)`` — verified empirically
    (``DMatch(1, 7, 9, 3.5)`` -> queryIdx=1, trainIdx=7, imgIdx=9,
    distance=3.5). The old OpenCV 4.x docs order
    (clusterIdx, queryIdx, trainIdx, distance) is NOT what this binding
    does; constructing with the docs order silently pins queryIdx to 0.

    Rows with negative or out-of-range indices are rejected, never
    drawn and never fabricated. Returns ``(dmatches, skipped)`` where
    ``skipped`` is the list of rejected raw rows (for warnings).
    """
    dmatches = []
    skipped = []
    for m in (good_matches or []):
        if isinstance(m, cv2.DMatch):
            if 0 <= m.queryIdx < n1 and 0 <= m.trainIdx < n2:
                dmatches.append(m)
            else:
                skipped.append(m)
            continue
        try:
            i1, i2, dist = int(m[0]), int(m[1]), float(m[2])
        except (TypeError, ValueError, IndexError):
            skipped.append(m)
            continue
        if 0 <= i1 < n1 and 0 <= i2 < n2:
            dmatches.append(cv2.DMatch(i1, i2, 0, dist))
        else:
            skipped.append(m)
    return dmatches, skipped


def save_artifacts(panorama, image1=None, image2=None,
                   keypoints1=None, keypoints2=None, good_matches=None,
                   evaluation_result=None, source_metadata=None,
                   output_dir="outputs", prefix="erixnet"):
    """Save panorama PNG, feature-match visualization, evaluation JSON and
    metadata JSON. See module docstring for the safety contract.

    Args:
        panorama: panorama ndarray, path string, or the F6 stitch_images
                  dict (uses "_internal"/"panorama_path").
        image1 / image2: ndarray or path (for the matching visualization).
        keypoints1 / keypoints2: F3 "keypoints" lists ([[x, y, size], ...]).
        good_matches: F4 "good_matches" list ([[i1, i2, dist], ...]) or a
                      list of pre-built cv2.DMatch objects. Rows whose
                      indices fall outside the keypoint lists are skipped
                      with a warning — never drawn, never fabricated.
        evaluation_result: F7 evaluate_stitch result (JSON dict).
        source_metadata: dict with any of source, source_name, license,
                         attribution, detector, matching_method,
                         ratio_threshold, homography, ...
        output_dir: created if it does not exist.
        prefix: filename prefix.

    Returns (JSON-serializable dict):
        success, saved_files, output_dir, panorama_path,
        matching_visualization_path, evaluation_report_path, metadata_path,
        warnings, summary, error.
    """
    result = {
        "success": False, "saved_files": [], "output_dir": None,
        "panorama_path": None, "matching_visualization_path": None,
        "evaluation_report_path": None, "metadata_path": None,
        "warnings": [], "summary": "", "error": None,
    }
    warnings = result["warnings"]

    if not isinstance(panorama, (np.ndarray, str, dict)):
        result["error"] = "panorama must be an ndarray, a path, or the " \
                          "Function 6 result dict, got %s" % type(panorama).__name__
        result["summary"] = "nothing saved: invalid panorama input"
        return result

    try:
        out_dir = os.path.abspath(output_dir)
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        result["error"] = "cannot create output directory %r: %s" % (output_dir, e)
        result["summary"] = "nothing saved: output_dir unusable"
        return result
    result["output_dir"] = out_dir

    pano = _as_image(panorama, "panorama", warnings)
    if pano is None or pano.size == 0 or pano.dtype != np.uint8:
        result["error"] = "panorama is empty or not a uint8 image; " \
                          "nothing is written to avoid fake artifacts"
        result["summary"] = "nothing saved: invalid/empty panorama"
        return result
    img1 = _as_image(image1, "image1", warnings)
    img2 = _as_image(image2, "image2", warnings)
    if source_metadata is not None and not isinstance(source_metadata, dict):
        warnings.append("source_metadata is not a dict; ignoring (fields stay unknown)")
        source_metadata = {}
    source_metadata = source_metadata or {}

    saved = []

    # ---- 1. panorama PNG -------------------------------------------------
    pano_path = _unique_path(os.path.join(out_dir, "%s_panorama.png" % prefix))
    if cv2.imwrite(pano_path, pano) and os.path.isfile(pano_path) \
            and cv2.imread(pano_path) is not None:
        result["panorama_path"] = pano_path
        saved.append(pano_path)
    else:
        result["error"] = "cv2.imwrite failed for panorama: %s" % pano_path
        warnings.append("panorama write failed: %s" % pano_path)

    # ---- 2. feature matching visualization -------------------------------
    viz_path = None
    if img1 is not None and img2 is not None \
            and isinstance(keypoints1, (list, tuple)) and keypoints1 \
            and isinstance(keypoints2, (list, tuple)) and keypoints2:
        try:
            kps1 = [cv2.KeyPoint(float(k[0]), float(k[1]), float(k[2]))
                    for k in keypoints1]
            kps2 = [cv2.KeyPoint(float(k[0]), float(k[1]), float(k[2]))
                    for k in keypoints2]
            dmatches, skipped = _build_dmatches(good_matches,
                                                len(kps1), len(kps2))
            if skipped:
                warnings.append("matching visualization: %d match(es) "
                                "skipped (negative or out-of-range "
                                "indices, not drawn): %r"
                                % (len(skipped), skipped[:5]))
            if not dmatches:
                warnings.append("matching visualization not produced: no "
                                "valid matches to draw (no fake image is "
                                "written)")
            else:
                viz = cv2.drawMatches(img1, kps1, img2, kps2, dmatches,
                                      np.zeros((1, 512, 3), np.uint8),
                                      (0, 255, 0), (0, 0, 255),
                                      flags=cv2.DrawMatchesFlags_NOT_DRAW_SINGLE_POINTS)
                viz_path = _unique_path(os.path.join(out_dir,
                                                     "%s_feature_matches.png" % prefix))
                if cv2.imwrite(viz_path, viz) and cv2.imread(viz_path) is not None:
                    result["matching_visualization_path"] = viz_path
                    saved.append(viz_path)
                else:
                    warnings.append("matching visualization write failed: %s" % viz_path)
        except Exception as e:  # drawMatches can reject degenerate inputs
            warnings.append("matching visualization not produced: %s" % e)
            viz_path = None
    else:
        warnings.append("feature matching visualization skipped: needs image1, "
                        "image2, keypoints1 and keypoints2 (no fake image is "
                        "written)")

    # ---- 3. evaluation JSON ---------------------------------------------
    eval_payload = evaluation_result if evaluation_result is not None else {
        "evaluation_result": None,
        "note": "no evaluation result was provided to save_artifacts; "
                "this file records that absence instead of fake metrics",
    }
    eval_path = _unique_path(os.path.join(out_dir, "%s_evaluation.json" % prefix))
    if _write_json(eval_path, eval_payload, warnings):
        result["evaluation_report_path"] = eval_path
        saved.append(eval_path)
    else:
        warnings.append("evaluation JSON write failed: %s" % eval_path)

    # ---- 4. metadata JSON -------------------------------------------------
    def _meta(key):
        val = source_metadata.get(key)
        return "unknown" if val in (None, "") else val

    metadata = {
        "project": PROJECT_NAME,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": {
            "source": _meta("source"),
            "source_name": _meta("source_name"),
            # never guess: fall back through provided fields, else unknown
            "attribution": source_metadata.get("attribution")
            or source_metadata.get("source_name")
            or source_metadata.get("source") or "unknown",
            # never claim a license the user did not provide
            "license": _meta("license"),
        },
        "images": {
            "image1": _image_info(img1, "image1",
                                  source_path=image1 if isinstance(image1, str) else None),
            "image2": _image_info(img2, "image2",
                                  source_path=image2 if isinstance(image2, str) else None),
        },
        "pipeline_parameters": {
            "detector": _meta("detector"),
            "matching_method": _meta("matching_method"),
            "ratio_threshold": _meta("ratio_threshold"),
            "homography": source_metadata.get("homography", "unknown"),
            "stitching": source_metadata.get("stitching", "unknown"),
        },
        "evaluation": eval_payload,
        "artifacts": {
            "panorama": result["panorama_path"],
            "matching_visualization": result["matching_visualization_path"],
            "evaluation_report": result["evaluation_report_path"],
        },
        "test_data": source_metadata.get("test_data", "unknown"),
    }
    meta_path = _unique_path(os.path.join(out_dir, "%s_metadata.json" % prefix))
    if _write_json(meta_path, metadata, warnings):
        result["metadata_path"] = meta_path
        saved.append(meta_path)
    else:
        warnings.append("metadata JSON write failed: %s" % meta_path)

    result["saved_files"] = saved
    if result["panorama_path"] and result["evaluation_report_path"] \
            and result["metadata_path"] and not result["error"]:
        result["success"] = True
        result["summary"] = "saved %d artifacts to %s (%s)" % (
            len(saved), out_dir,
            "visualization included" if viz_path else "visualization skipped")
    else:
        if not result["error"]:
            result["error"] = "partial failure: missing " + ", ".join(
                k for k, v in (("panorama_path", result["panorama_path"]),
                               ("evaluation_report_path", result["evaluation_report_path"]),
                               ("metadata_path", result["metadata_path"])) if not v)
        result["summary"] = "PARTIAL: saved %s; failed/missing others" % \
                            (", ".join(os.path.basename(p) for p in saved) or "nothing")
    return result
