"""stitch_images: warp + blend two images into a panorama
(Phase 2, Function 6).

DIRECTION (whole pipeline): `homography` maps image2 -> image1, i.e.
    p1 = H @ p2.
stitch_images therefore warps IMAGE2 with H into IMAGE1's coordinate system
and composites it onto a canvas that contains both images completely.

Two-layer data contract:
  - the public dict is JSON-serializable EXCEPT the "_internal" key, which
    holds the actual panorama ndarray for the next pipeline function
    (evaluate_stitch / save_artifacts). Strip "_internal" before
    json.dumps for the agent layer.
  - with save_path set, the panorama is also written to a PNG and
    "panorama_path" reports the real written file.

Blending: float32 weighted accumulation (weight 1 per valid pixel); the
overlap is the average of both images, non-overlap regions keep the single
image, and invalid (transparent) warp pixels never enter the average.
"""

import os

import cv2
import numpy as np

DEFAULT_MAX_CANVAS_PIXELS = 40_000_000


def _load_image(image, name):
    """str path or ndarray -> uint8 2D/3D(HxWxC, C in {1,3}); BGRA rejected."""
    if isinstance(image, str):
        if not os.path.isfile(image):
            raise ValueError("%s: file not found: %s" % (name, image))
        img = cv2.imread(image, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise ValueError("%s: not a decodable image: %s" % (name, image))
    elif isinstance(image, np.ndarray):
        img = image
    else:
        raise ValueError("%s: expected path string or ndarray, got %s"
                         % (name, type(image).__name__))
    if img.size == 0 or 0 in img.shape:
        raise ValueError("%s: image is empty" % name)
    if img.ndim == 3 and img.shape[2] == 4:
        raise ValueError("%s: BGRA is not supported (convert to BGR first)" % name)
    if img.ndim == 3 and img.shape[2] not in (1, 3):
        raise ValueError("%s: unsupported channel count %d (need 1, 3)" % (name, img.shape[2]))
    if img.dtype != np.uint8:
        raise ValueError("%s: image must be uint8, got %s" % (name, img.dtype))
    return img


def _to_matrix(homography, max_canvas_pixels):
    """nested list or ndarray -> finite float32 3x3; singular rejected."""
    if homography is None:
        raise ValueError("homography is None")
    H = np.asarray(homography, dtype=np.float64)
    if H.shape != (3, 3):
        raise ValueError("homography must be 3x3, got shape %s" % (H.shape,))
    if not np.all(np.isfinite(H)):
        raise ValueError("homography contains non-finite values")
    det = H[0, 0] * H[1, 1] - H[0, 1] * H[1, 0]
    if abs(det) < 1e-9:
        raise ValueError("homography is singular (affine part not invertible)")
    return H.astype(np.float32)


def stitch_images(image1, image2, homography, max_canvas_pixels=DEFAULT_MAX_CANVAS_PIXELS,
                  save_path=None):
    """Warp image2 into image1's frame (H: image2->image1) and blend to a panorama.

    Args:
        image1: reference image (path or ndarray, uint8, gray or BGR).
        image2: image to warp (same constraints).
        homography: 3x3 (nested list or ndarray) mapping image2 -> image1.
        max_canvas_pixels: hard cap on canvas area; exceeded => error
                           (protects against degenerate matrices).
        save_path: optional PNG path; when set the panorama is written there.

    Returns: JSON-serializable dict (except "_internal" -> {"panorama": ndarray})
        with success, panorama (None in JSON view), panorama_path,
        panorama_width/height, canvas_bounds (in image1 coords),
        translation, overlap_pixels, channels, summary, error.
    """
    try:
        img1 = _load_image(image1, "image1")
        img2 = _load_image(image2, "image2")
        H = _to_matrix(homography, max_canvas_pixels)
    except ValueError as e:
        return {"success": False, "panorama": None, "panorama_path": None,
                "panorama_width": None, "panorama_height": None, "canvas_bounds": None,
                "translation": None, "overlap_pixels": 0, "channels": None,
                "summary": "input error", "error": str(e), "_internal": {}}

    h1, w1 = img1.shape[:2]
    h2, w2 = img2.shape[:2]
    ch = img1.shape[2] if img1.ndim == 3 else 1
    if img2.ndim != img1.ndim or (img1.ndim == 3 and img2.shape[2] != img1.shape[2]):
        return {"success": False, "panorama": None, "panorama_path": None,
                "panorama_width": None, "panorama_height": None, "canvas_bounds": None,
                "translation": None, "overlap_pixels": 0, "channels": None,
                "summary": "input error",
                "error": "image1 and image2 must have the same layout "
                         "(both gray or both color)",
                "_internal": {}}

    # project image2 corners into image1 coordinates -> full bounding box
    corners2 = np.array([[0, 0], [w2, 0], [w2, h2], [0, h2]], dtype=np.float32)
    corners_h = np.hstack([corners2, np.ones((4, 1), dtype=np.float32)])
    warped = (H @ corners_h.T).T
    wxy = warped[:, :2] / warped[:, 2:3]  # dehomogenize (handles projective rows)
    x0 = min(0.0, float(wxy[:, 0].min()))
    y0 = min(0.0, float(wxy[:, 1].min()))
    x1 = max(float(w1), float(wxy[:, 0].max()))
    y1 = max(float(h1), float(wxy[:, 1].max()))

    tx, ty = int(round(-x0)), int(round(-y0))
    cw = int(round(x1 - x0))
    chh = int(round(y1 - y0))
    if cw <= 0 or chh <= 0:
        return {"success": False, "panorama": None, "panorama_path": None,
                "panorama_width": None, "panorama_height": None, "canvas_bounds": None,
                "translation": None, "overlap_pixels": 0, "channels": None,
                "summary": "degenerate canvas", "error": "computed canvas is empty",
                "_internal": {}}
    if cw * chh > int(max_canvas_pixels):
        return {"success": False, "panorama": None, "panorama_path": None,
                "panorama_width": None, "panorama_height": None, "canvas_bounds": None,
                "translation": [tx, ty], "overlap_pixels": 0, "channels": None,
                "summary": "canvas too large",
                "error": "canvas %dx%d = %d px exceeds max_canvas_pixels=%d "
                         "(degenerate homography?)" % (cw, chh, cw * chh,
                                                        int(max_canvas_pixels)),
                "_internal": {}}

    # warp image2 with H translated into canvas coordinates
    T = np.array([[1, 0, tx], [0, 1, ty], [0, 0, 1]], dtype=np.float32)
    H_canvas = T @ H
    aligned2 = cv2.warpPerspective(img2, H_canvas, (cw, chh))
    mask2 = (aligned2.max(axis=2) > 0) if aligned2.ndim == 3 else (aligned2 > 0)

    canvas = np.zeros((chh, cw, 3 if img1.ndim == 3 else 1), dtype=np.float32)
    weight = np.zeros((chh, cw), dtype=np.float32)
    img1c = img1 if img1.ndim == 3 else img1[:, :, None]
    canvas[ty:ty + h1, tx:tx + w1] = img1c.astype(np.float32)
    weight[ty:ty + h1, tx:tx + w1] = 1.0
    a2c = aligned2 if aligned2.ndim == 3 else aligned2[:, :, None]
    canvas[mask2] += a2c[mask2]
    weight[mask2] += 1.0

    w = np.maximum(weight, 1.0)
    if canvas.ndim == 3:
        w = w[..., None]
    panorama = np.clip(canvas / w, 0, 255).astype(np.uint8)
    if panorama.ndim == 3 and ch == 1:
        panorama = panorama[:, :, 0]
    overlap_pixels = int((weight > 1.0).sum())

    panorama_path = None
    if save_path:
        os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
        if not cv2.imwrite(save_path, panorama):
            return {"success": False, "panorama": None, "panorama_path": None,
                    "panorama_width": None, "panorama_height": None,
                    "canvas_bounds": None, "translation": [tx, ty],
                    "overlap_pixels": overlap_pixels, "channels": ch,
                    "summary": "panorama computed but write failed",
                    "error": "cv2.imwrite failed for %s" % save_path,
                    "_internal": {}}
        panorama_path = save_path

    return {
        "success": True,
        "panorama": None,  # ndarray lives in _internal (too big for JSON)
        "panorama_path": panorama_path,
        "panorama_width": int(cw),
        "panorama_height": int(chh),
        "canvas_bounds": [round(float(x0), 3), round(float(y0), 3),
                          round(float(x1), 3), round(float(y1), 3)],
        "translation": [tx, ty],
        "overlap_pixels": overlap_pixels,
        "channels": ch,
        "summary": "panorama %dx%d (canvas offset %d,%d), overlap %d px."
                   % (cw, chh, tx, ty, overlap_pixels),
        "error": None,
        "_internal": {"panorama": panorama},
    }
