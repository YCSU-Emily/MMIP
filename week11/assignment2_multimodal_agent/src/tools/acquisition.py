"""acquire_photo_pair: acquire two images (network URL or local path) for
stitching, verify the download, and record source + license (Phase 2, Function 1).

JSON-agent contract:
  - arguments are JSON-compatible (list of 2 strings or dicts)
  - return value is a JSON-serializable dict (no numpy/OpenCV objects)
"""

import os
import re
import urllib.parse

import cv2
import numpy as np
import requests

DEFAULT_USER_AGENT = "EriXNet-A2/1.0 (MMIP course assignment; local research use)"
DEFAULT_TIMEOUT = 30.0
#: sanity floor for a real photo; tiny HTML error pages fall below this
MIN_IMAGE_BYTES = 10_000


def _safe_filename(source, index):
    """Deterministic safe filename derived from the source (URL or path)."""
    base = os.path.basename(urllib.parse.urlparse(source).path) if "://" in source \
        else os.path.basename(source)
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)[:80]
    if not base or "." not in base:
        base = "image_%d.png" % index
    return base


def _decode_bytes(raw):
    """Decode raw bytes to a BGR ndarray. Returns (img_or_None, error_or_None)."""
    if not raw:
        return None, "empty content"
    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        head = raw[:512].lstrip().lower()
        if head.startswith(b"<!doctype") or head.startswith(b"<html") or head.startswith(b"<"):
            return None, "content is an HTML error page, not an image (rejected)"
        return None, "bytes are not a decodable image"
    if img.size == 0:
        return None, "decoded image is empty"
    return img, None


def _normalize_source(source, index):
    """Accept a str (URL or local path) or dict {source, name?, license?}."""
    if isinstance(source, str):
        return {"source": source, "name": None, "license": None}
    if isinstance(source, dict):
        if "source" not in source:
            raise ValueError("source[%d]: dict must contain a 'source' key" % index)
        return {
            "source": str(source["source"]),
            "name": source.get("name"),
            "license": source.get("license"),
        }
    raise ValueError("source[%d]: must be a URL/path string or a dict" % index)


def _unique_path(path):
    """Never overwrite an existing artifact: append a short hash if needed."""
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    return "%s_%d%s" % (root, abs(hash(path + str(os.getpid()))) % 10**8, ext)


def _acquire_one(src, index, output_dir, timeout, user_agent, min_image_bytes):
    """Acquire a single image. Returns (record_dict, error_or_None)."""
    source = src["source"]
    record = {
        "index": index,
        "source": source,
        "source_name": src["name"] or os.path.basename(urllib.parse.urlparse(source).path or source),
        # never guess: metadata is either provided or explicitly unknown
        "license": src["license"] if src["license"] else "unknown",
        "kind": "url" if source.startswith(("http://", "https://")) else "local",
    }
    try:
        if record["kind"] == "url":
            resp = requests.get(source, timeout=timeout,
                                headers={"User-Agent": user_agent})
            record["http_status"] = resp.status_code
            if resp.status_code != 200:
                return record, "HTTP %d (not 200)" % resp.status_code
            ctype = resp.headers.get("Content-Type", "")
            if not ctype.lower().startswith("image/"):
                return record, "Content-Type %r is not an image type" % ctype
            raw = resp.content
        else:
            if not os.path.isfile(source):
                return record, "local file not found: %s" % source
            with open(source, "rb") as f:
                raw = f.read()
        if len(raw) < min_image_bytes:
            return record, "content too small (%d bytes < %d), likely an error page" \
                           % (len(raw), min_image_bytes)
        img, err = _decode_bytes(raw)
        if err:
            return record, err
        if img is None:  # defensive: _decode_bytes pairs None with an error
            return record, "decode returned no image"
        out_path = _unique_path(os.path.join(output_dir, _safe_filename(source, index)))
        if not cv2.imwrite(out_path, img):
            return record, "cv2.imwrite failed for %s" % out_path
        record.update({
            "file_path": out_path,
            "width": int(img.shape[1]),
            "height": int(img.shape[0]),
            "channels": int(img.shape[2]) if img.ndim == 3 else 1,
            "file_size_bytes": int(os.path.getsize(out_path)),
            "decoded": True,
        })
        return record, None
    except requests.RequestException as e:
        return record, "network error: %s" % e
    except Exception as e:  # keep the agent loop alive; report, never fake success
        return record, "unexpected error: %s" % e


def acquire_photo_pair(sources, output_dir=None, timeout=DEFAULT_TIMEOUT,
                       user_agent=DEFAULT_USER_AGENT, min_image_bytes=MIN_IMAGE_BYTES):
    """Acquire exactly two images for stitching.

    Args (all JSON-compatible):
        sources: list of 2. Each item is a URL string / local path string,
                 or a dict {"source": ..., "name": optional, "license": optional}.
        output_dir: where downloaded/decoded images are written
                    (default: ./data/downloaded relative to CWD; created if absent).
        timeout: per-request network timeout in seconds.
        user_agent: User-Agent header for downloads.
        min_image_bytes: sanity floor; below it the content is treated as an
                         error page, never as an image.

    Returns (JSON-serializable dict):
        {"status": "ok" | "partial" | "error",
         "images": [per-image records...], "errors": [{index, source, error}...]}

    A failure is always reported explicitly; this function never creates a
    fake image.
    """
    if not isinstance(sources, (list, tuple)) or len(sources) != 2:
        return {"status": "error", "images": [],
                "errors": [{"index": None, "source": None,
                            "error": "exactly 2 sources are required, got %r" % (sources,)}]}
    output_dir = output_dir or os.path.join("data", "downloaded")
    os.makedirs(output_dir, exist_ok=True)

    images, errors = [], []
    for i, s in enumerate(sources):
        try:
            norm = _normalize_source(s, i)
        except ValueError as e:
            errors.append({"index": i, "source": None, "error": str(e)})
            continue
        record, err = _acquire_one(norm, i, output_dir, timeout, user_agent, min_image_bytes)
        images.append(record)
        if err:
            errors.append({"index": i, "source": record["source"], "error": err})

    n_ok = len(images) - len(errors)
    status = "ok" if n_ok == 2 else ("partial" if n_ok == 1 else "error")
    return {"status": status, "images": images, "errors": errors}
