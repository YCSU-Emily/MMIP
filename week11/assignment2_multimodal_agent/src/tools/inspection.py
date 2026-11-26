"""inspect_image: basic image analysis (Phase 2, Function 2).

Reports width, height, channels, dtype, color space, brightness statistics,
file size and decode success.

JSON-agent contract:
  - argument: image = path string OR numpy array; source_path optional
  - return value: JSON-serializable dict
"""

import os

import cv2
import numpy as np

#: color space labels follow the OpenCV channel convention
_COLOR_BY_CHANNELS = {1: "GRAY", 3: "BGR", 4: "BGRA"}


def _inspect_array(img, file_size_bytes=None):
    """Validate + measure a numpy image. Returns (summary, error)."""
    if img is None:
        return None, "image is None (decode failed?)"
    if not isinstance(img, np.ndarray):
        return None, "unsupported input type: %s (expected str path or numpy array)" \
                     % type(img).__name__
    if img.size == 0 or 0 in img.shape:
        return None, "image is empty"
    if img.ndim == 2:
        channels = 1
    elif img.ndim == 3:
        channels = img.shape[2]
    else:
        return None, "unsupported image dimensions: ndim=%d (need 2 or 3)" % img.ndim
    if channels not in _COLOR_BY_CHANNELS:
        return None, "unsupported channel count: %d (need 1, 3 or 4)" % channels
    if img.dtype not in (np.uint8, np.int16, np.float32):
        return None, "unsupported dtype: %s" % img.dtype

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 and channels >= 3 else img
    summary = {
        "width": int(img.shape[1]),
        "height": int(img.shape[0]),
        "channels": int(channels),
        "dtype": str(img.dtype),
        "color_space": _COLOR_BY_CHANNELS[channels],
        "mean_brightness": round(float(np.mean(gray)), 4),
        "std_brightness": round(float(np.std(gray)), 4),
        "file_size_bytes": int(file_size_bytes) if file_size_bytes is not None else None,
        "decoded": True,
    }
    return summary, None


def inspect_image(image, source_path=None):
    """Analyze a single image.

    Args:
        image: path to an image file, or a numpy array (2D gray, or HxWxC
               with C in {1, 3, 4}).
        source_path: optional explicit file path for file-size reporting when
                     `image` is an array.

    Returns (JSON-serializable dict):
        {"status": "ok" | "error", "summary": {...} | None, "error": str | None}

    Handles: gray, BGR, BGRA, empty images, invalid files, bad dtypes.
    """
    file_size_bytes = None
    if isinstance(image, str):
        if not os.path.isfile(image):
            return {"status": "error", "summary": None,
                    "error": "file not found: %s" % image}
        file_size_bytes = os.path.getsize(image)
        img = cv2.imread(image, cv2.IMREAD_UNCHANGED)
        if img is None:
            return {"status": "error", "summary": None,
                    "error": "file exists but is not a decodable image: %s" % image}
    elif isinstance(image, np.ndarray):
        img = image
        if source_path and os.path.isfile(source_path):
            file_size_bytes = os.path.getsize(source_path)
    else:
        return {"status": "error", "summary": None,
                "error": "image must be a path string or numpy array, got %s"
                         % type(image).__name__}

    summary, err = _inspect_array(img, file_size_bytes)
    if err:
        return {"status": "error", "summary": None, "error": err}
    return {"status": "ok", "summary": summary, "error": None}
