"""detect_keypoints: ORB feature detection (Phase 2, Function 3).

JSON-agent contract:
  - arguments: image = path string or numpy array; nfeatures, scale_factor,
    nlevels are plain numbers
  - return value is fully JSON-serializable (no OpenCV KeyPoint objects,
    no numpy arrays). Keypoints are [x, y, size] lists; descriptors are
    nested lists of uint8 values.

Pipeline handoff (pure JSON, no hidden global state):
  - the "descriptors" and "keypoints" fields of this result can be passed
    directly to match_features / estimate_homography.
"""

import os

import cv2
import numpy as np

DETECTOR = "ORB"
DESCRIPTOR_DIM = 32


def _load_image(image):
    """str path -> ndarray via cv2.imread; ndarray -> as-is. Returns (img, error)."""
    if isinstance(image, str):
        if not os.path.isfile(image):
            return None, "file not found: %s" % image
        img = cv2.imread(image, cv2.IMREAD_UNCHANGED)
        if img is None:
            return None, "file exists but is not a decodable image: %s" % image
        return img, None
    if not isinstance(image, np.ndarray):
        return None, "unsupported input type: %s (expected path string or numpy array)" \
                     % type(image).__name__
    return image, None


def _validate(img):
    """ORB requirements. Returns error string or None."""
    if img is None:
        return "image is None (decode failed?)"
    if img.size == 0 or 0 in img.shape:
        return "image is empty"
    if img.ndim == 2:
        pass  # gray
    elif img.ndim == 3:
        if img.shape[2] not in (1, 3, 4):
            return "unsupported channel count: %d (need 1, 3 or 4)" % img.shape[2]
    else:
        return "unsupported image dimensions: ndim=%d (need 2 or 3)" % img.ndim
    if img.dtype != np.uint8:
        return "ORB requires uint8 images, got dtype %s" % img.dtype
    return None


def _validate_params(nfeatures, scale_factor, nlevels):
    if not isinstance(nfeatures, int) or nfeatures < 1:
        return "nfeatures must be a positive integer, got %r" % (nfeatures,)
    if not isinstance(scale_factor, (int, float)) or not (1.0 < float(scale_factor) < 10.0):
        return "scale_factor must be a number in (1, 10), got %r" % (scale_factor,)
    if not isinstance(nlevels, int) or nlevels < 1:
        return "nlevels must be a positive integer, got %r" % (nlevels,)
    return None


def detect_keypoints(image, nfeatures=1500, scale_factor=1.2, nlevels=8):
    """Detect ORB keypoints + descriptors on a gray or BGR image.

    Args:
        image: image file path or numpy array (uint8, 2D gray or 3D HxWxC,
               C in {1,3,4}).
        nfeatures: maximum number of keypoints to retain (ORB setting).
        scale_factor: ORB pyramid scale factor (> 1).
        nlevels: ORB pyramid level count.

    Returns (JSON-serializable dict):
        success, keypoint_count, descriptor_shape ([n, 32] or None),
        image_width, image_height, detector, parameters,
        keypoints ([[x, y, size], ...]),
        descriptors ([[32 x uint8], ...] or None),
        summary (one-line agent-readable text), error (None or str).

    Zero keypoints is a legitimate success (reported as 0, never faked).
    """
    err = _validate_params(nfeatures, scale_factor, nlevels)
    if err:
        return {"success": False, "error": err, "keypoint_count": 0,
                "descriptor_shape": None, "keypoints": [], "descriptors": None,
                "detector": DETECTOR, "image_width": None, "image_height": None,
                "parameters": {"nfeatures": nfeatures, "scale_factor": scale_factor,
                               "nlevels": nlevels}, "summary": "parameter error: " + err}

    img, load_err = _load_image(image)
    if load_err:
        return {"success": False, "error": load_err, "keypoint_count": 0,
                "descriptor_shape": None, "keypoints": [], "descriptors": None,
                "detector": DETECTOR, "image_width": None, "image_height": None,
                "parameters": {"nfeatures": nfeatures, "scale_factor": scale_factor,
                               "nlevels": nlevels}, "summary": "load error: " + load_err}
    val_err = _validate(img)
    if val_err:
        return {"success": False, "error": val_err, "keypoint_count": 0,
                "descriptor_shape": None, "keypoints": [], "descriptors": None,
                "detector": DETECTOR, "image_width": int(img.shape[1]) if img.ndim >= 2 else None,
                "image_height": int(img.shape[0]) if img.ndim >= 1 else None,
                "parameters": {"nfeatures": nfeatures, "scale_factor": scale_factor,
                               "nlevels": nlevels}, "summary": "validation error: " + val_err}

    if img.ndim == 2:
        gray = img
    elif img.shape[2] == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    elif img.shape[2] == 4:
        gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    else:  # (H, W, 1) single-channel
        gray = img
    orb = cv2.ORB_create(nfeatures=nfeatures, scaleFactor=float(scale_factor), nlevels=nlevels)
    kp, des = orb.detectAndCompute(gray, None)

    count = 0 if kp is None else len(kp)
    keypoints = [[round(float(k.pt[0]), 2), round(float(k.pt[1]), 2), round(float(k.size), 2)] for k in (kp or [])]
    descriptors = None if (des is None or count == 0) else des.tolist()

    result = {
        "success": True,
        "keypoint_count": count,
        "descriptor_shape": [count, DESCRIPTOR_DIM] if count > 0 else None,
        "image_width": int(img.shape[1]),
        "image_height": int(img.shape[0]),
        "detector": DETECTOR,
        "parameters": {"nfeatures": nfeatures, "scale_factor": scale_factor, "nlevels": nlevels},
        "keypoints": keypoints,
        "descriptors": descriptors,
        "error": None,
        "summary": "ORB detected %d keypoints (requested <= %d) on %dx%d image."
                   % (count, nfeatures, img.shape[1], img.shape[0]),
    }
    return result
