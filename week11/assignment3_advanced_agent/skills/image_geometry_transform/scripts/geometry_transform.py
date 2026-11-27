#!/usr/bin/env python3
"""image_geometry_transform — single-image geometry operations.

Operations:
  resize       scale to target width/height (aspect preserved if one omitted)
  crop         axis-aligned crop from --box "x,y,w,h"
  rotate       rotate by --angle degrees (--expand keeps full content)
  perspective  warp with a user-supplied 3x3 homography --matrix "h0..h8"
  align        translation alignment of --input to --ref via phase
               correlation (deterministic, no RANSAC)

Safety contract:
* --input must exist; the original file is NEVER modified.
* --output must be given, must differ from --input, and must NOT already
  exist (refused, never overwritten).
* All parameter errors (bad matrix, singular transform, out-of-bounds box,
  non-positive sizes) are reported as structured errors, never crashes.

Output: JSON result on stdout (+ optional --result-json file).
Exit codes: 0 = success, 1 = operation error, 2 = usage error.
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np


def _err(op, error, input_path=None, output_path=None, **extra):
    d = {
        "status": "error",
        "op": op,
        "input": os.path.abspath(input_path) if input_path else None,
        "output": os.path.abspath(output_path) if output_path else None,
        "error": error,
        "before": None, "after": None, "params": extra or None,
    }
    return d


def _load(path):
    if not os.path.isfile(path):
        return None, "input file not found: %s" % path
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        return None, "input file is not a decodable image: %s" % path
    return img, None


def _check_output(input_path, output_path):
    """Return (abs_output, error). Enforces the no-overwrite contract."""
    out = os.path.abspath(output_path)
    if os.path.abspath(str(input_path)) == out:
        return None, "output path must differ from input path (never overwrite the original)"
    if os.path.exists(out):
        return None, "refusing to overwrite existing output: %s" % out
    parent = os.path.dirname(out)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return out, None


def _dims(img):
    h, w = img.shape[:2]
    return {"width": int(w), "height": int(h)}


# --------------------------------------------------------------------- ops
def op_resize(img, args):
    w = args.get("width")
    h = args.get("height")
    if (w is None) == (h is None):
        return _err("resize", "exactly one of --width/--height is required "
                               "(the other is derived from the aspect ratio)")
    if w is not None:
        if not isinstance(w, int) or w <= 0:
            return _err("resize", "--width must be a positive int, got %r" % (w,))
        src_w, src_h = _dims(img)["width"], _dims(img)["height"]
        new_w = w
        new_h = max(1, int(round(src_h * (w / float(src_w)))))
    else:
        if not isinstance(h, int) or h <= 0:
            return _err("resize", "--height must be a positive int, got %r" % (h,))
        src_w, src_h = _dims(img)["width"], _dims(img)["height"]
        new_h = h
        new_w = max(1, int(round(src_w * (h / float(src_h)))))
    return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)


def op_crop(img, args):
    box = args.get("box")
    if not box:
        return _err("crop", "--box is required, format 'x,y,w,h' (ints >= 0)")
    try:
        parts = [int(p) for p in str(box).split(",")]
        if len(parts) != 4:
            raise ValueError
        x, y, w, h = parts
    except (ValueError, TypeError):
        return _err("crop", "invalid --box %r (need 'x,y,w,h' with 4 ints)"
                    % (box,))
    if min(w, h) <= 0 or min(x, y) < 0:
        return _err("crop", "invalid crop box %r: w/h must be > 0, x/y >= 0"
                    % (box,))
    ih, iw = img.shape[:2]
    if x + w > iw or y + h > ih:
        return _err("crop", "crop box %r out of bounds (image is %dx%d)"
                    % (box, iw, ih))
    return img[y:y + h, x:x + w]


def op_rotate(img, args):
    angle = args.get("angle")
    if angle is None:
        return _err("rotate", "--angle (degrees) is required")
    try:
        angle = float(angle)
    except (TypeError, ValueError):
        return _err("rotate", "--angle must be a number, got %r" % (angle,))
    if not np.isfinite(angle):
        return _err("rotate", "--angle must be finite, got %r" % (angle,))
    expand = bool(args.get("expand", True))
    h, w = img.shape[:2]
    c = np.cos(np.deg2rad(angle))
    s = np.sin(np.deg2rad(angle))
    if expand:
        new_w = int(round(abs(w * c) + abs(h * s)))
        new_h = int(round(abs(w * s) + abs(h * c)))
    else:
        new_w, new_h = w, h
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    if expand:
        m[0, 2] += (new_w - w) / 2.0
        m[1, 2] += (new_h - h) / 2.0
    return cv2.warpAffine(img, m, (new_w, new_h),
                          borderMode=cv2.BORDER_CONSTANT)


def op_perspective(img, args):
    m9 = args.get("matrix")
    if not m9:
        return _err("perspective", "--matrix is required: 9 comma-separated "
                                   "numbers (3x3 row-major)")
    try:
        vals = [float(v) for v in str(m9).replace(";", ",").split(",")]
        if len(vals) != 9:
            raise ValueError
    except (ValueError, TypeError):
        return _err("perspective", "invalid --matrix %r (need 9 numbers)"
                    % (m9,))
    if not all(np.isfinite(v) for v in vals):
        return _err("perspective", "matrix contains non-finite values")
    H = np.array(vals, dtype=np.float64).reshape(3, 3)
    det = float(np.linalg.det(H))
    if not np.isfinite(det) or abs(det) < 1e-12:
        return _err("perspective", "matrix is singular (det=%.3e) — no valid "
                                   "perspective transform" % det)
    h, w = img.shape[:2]
    corners = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]
                         ).reshape(-1, 1, 2)
    dst_pts = cv2.perspectiveTransform(corners, H).reshape(-1, 2)
    x_min, y_min = dst_pts.min(axis=0)
    x_max, y_max = dst_pts.max(axis=0)
    new_w = int(round(x_max - x_min)) + 1
    new_h = int(round(y_max - y_min)) + 1
    if new_w <= 0 or new_h <= 0 or new_w > 100000 or new_h > 100000:
        return _err("perspective", "mapped canvas size invalid: %dx%d"
                    % (new_w, new_h))
    # shift so the mapped region starts at (0,0)
    H2 = np.array([[1, 0, -x_min], [0, 1, -y_min], [0, 0, 1]],
                  dtype=np.float64)
    H2 = H2 @ H
    return cv2.warpPerspective(img, H2, (new_w, new_h),
                               borderMode=cv2.BORDER_CONSTANT)


def _hann_window(height: int, width: int) -> np.ndarray:
    """Separable Hann window (np.hanwin was removed in numpy 2.0)."""
    def _h(n):
        if n <= 1:
            return np.ones(max(1, n), dtype=np.float32)
        return (0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(n) / (n - 1)))
                ).astype(np.float32)
    return np.outer(_h(height), _h(width)).astype(np.float32)


def op_align(img, args):
    ref_path = args.get("ref")
    if not ref_path:
        return _err("align", "--ref (reference image path) is required")
    ref, err = _load(ref_path)
    if ref is None:
        return _err("align", err)
    a = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    b = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY).astype(np.float32)
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]),
                       interpolation=cv2.INTER_LINEAR)
    (dx, dy), response = cv2.phaseCorrelate(
        b, a, _hann_window(b.shape[0], b.shape[1]))  # winfunc positional:
    # cv2 5.x rejects the winfunc keyword
    # dx/dy: shift of input RELATIVE to ref. Aligning input onto ref needs
    # the negated translation.
    max_offset = max(a.shape) * 0.5
    if abs(dx) > max_offset or abs(dy) > max_offset:
        return _err("align", "phase-correlation offset (%.1f, %.1f) exceeds "
                             "sanity bound %.1f — images likely unrelated"
                    % (dx, dy, max_offset))
    M = np.float32([[1, 0, -dx], [0, 1, -dy]])
    aligned = cv2.warpAffine(img, M, (img.shape[1], img.shape[0]),
                             borderMode=cv2.BORDER_CONSTANT)
    # ndarray cannot carry custom attributes (numpy 2.x): return
    # (image, translation) — run() unpacks it.
    return aligned, (float(-dx), float(-dy))


def run(input_path, output_path, op, params, result_json=None):
    """Single entry used by both CLI and Python API. Never raises."""
    op_map = {"resize": op_resize, "crop": op_crop, "rotate": op_rotate,
              "perspective": op_perspective, "align": op_align}
    if op not in op_map:
        return _err(str(op), "unknown op %r (known: %s)"
                    % (op, sorted(op_map)))
    img, err = _load(input_path)
    if img is None:
        return _err(op, err, input_path, output_path)
    out, err = _check_output(input_path, output_path)
    if err:
        return _err(op, err, input_path, output_path)

    before = _dims(img)
    try:
        result_img = op_map[op](img, params)
    except Exception as e:
        return _err(op, "operation raised %s: %s" % (type(e).__name__, e),
                    input_path, output_path, params=params)
    if isinstance(result_img, dict):
        # op returned a structured error dict — propagate it verbatim
        result_img.setdefault("input", os.path.abspath(str(input_path)))
        result_img.setdefault("output", os.path.abspath(output_path))
        result_img.setdefault("params", params)
        result_img.setdefault("before", before)
        return result_img
    align_offset = None
    if op == "align" and isinstance(result_img, tuple) and len(result_img) == 2:
        result_img, align_offset = result_img
    if not isinstance(result_img, np.ndarray) or result_img.size == 0:
        return _err(op, "operation produced no valid image",
                    input_path, output_path, params=params)

    ok = cv2.imwrite(out, result_img)
    if not ok:
        return _err(op, "cv2.imwrite failed for %s" % out,
                    input_path, output_path, params=params)

    result = {
        "status": "ok",
        "op": op,
        "input": os.path.abspath(str(input_path)),
        "output": out,
        "before": before,
        "after": _dims(result_img),
        "params": params,
    }
    if align_offset is not None:
        result["translation"] = {"dx": round(align_offset[0], 3),
                                 "dy": round(align_offset[1], 3)}
    if result_json:
        rj = os.path.abspath(result_json)
        if os.path.exists(rj):
            return _err(op, "refusing to overwrite existing result json: %s"
                        % rj, input_path, out, params=params)
        rparent = os.path.dirname(rj)
        if rparent:
            os.makedirs(rparent, exist_ok=True)
        with open(rj, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    return result


# ---------------------------------------------------------------------- CLI
def _parse_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v  # keep raw so the op can report a clean error


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="image_geometry_transform skill entrypoint")
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--op", required=True,
                    choices=["resize", "crop", "rotate", "perspective",
                             "align"])
    ap.add_argument("--width", type=_parse_int, default=None)
    ap.add_argument("--height", type=_parse_int, default=None)
    ap.add_argument("--box", default=None, help="'x,y,w,h'")
    ap.add_argument("--angle", type=float, default=None)
    ap.add_argument("--expand", action="store_true", default=True)
    ap.add_argument("--no-expand", dest="expand", action="store_false")
    ap.add_argument("--matrix", default=None, help="9 comma-separated floats")
    ap.add_argument("--ref", default=None, help="reference image for --op align")
    ap.add_argument("--result-json", default=None)
    args = ap.parse_args(argv)

    params = {"width": args.width, "height": args.height, "box": args.box,
              "angle": args.angle, "expand": args.expand,
              "matrix": args.matrix, "ref": args.ref}
    result = run(args.input, args.output, args.op, params,
                 result_json=args.result_json)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
