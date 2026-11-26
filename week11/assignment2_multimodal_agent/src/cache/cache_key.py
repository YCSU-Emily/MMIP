"""Cache key generation (Phase 5).

A cache key is the SHA-256 of:

    erixnet-cache-v<schema_version>|<tool_name>|<canonical(arguments)>

Canonicalization rules (deterministic, order-independent):
  - dict   -> "{" + ",".join("k:v" sorted by key) + "}"   (recursed)
  - list/tuple -> "[" + ",".join(items) + "]"             (recursed;
             list and tuple of the same items canonicalize identically,
             because the tools treat them the same)
  - str    -> "file:" + SHA-256(file bytes) when it is an existing file
             (path is NOT part of the key — same content, any path,
             same key; same path, different content, different key),
             otherwise "str:" + SHA-256(utf-8 bytes)
  - bytes  -> "bytes:" + SHA-256
  - int    -> decimal string            (bool handled first as true/false)
  - float  -> repr() (Python's shortest round-trip form, deterministic);
             numpy scalars are converted with .item() FIRST, so
             np.float64(0.75) and 0.75 canonicalize identically
  - ndarray-> "array:" + shape + "|" + dtype + "|" + SHA-256(raw bytes)
  - None / True / False -> JSON literals
  - anything else (cv2 objects, sets, callables, ...) -> CacheKeyError:
    the caller must BYPASS the cache for that call rather than build an
    unreliable key.

File content is always hashed (never mtime / size / path alone), so a
file that changes content under an unchanged path is a cache miss.
"""

import os

import numpy as np

#: bump when the entry format or canonicalization rules change; old
#: entries with a different version are treated as misses (never loaded)
CACHE_SCHEMA_VERSION = 1

KEY_PREFIX = "erixnet-cache-v%d"


class CacheKeyError(ValueError):
    """Raised when a value cannot be canonicalized reliably.
    Callers must bypass the cache (not crash, not fake a key)."""


def _hash_bytes(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def hash_file(path):
    """SHA-256 of a file's actual content (read in chunks)."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_array(arr):
    """SHA-256 over (shape, dtype, raw bytes) of an ndarray."""
    import hashlib
    a = np.ascontiguousarray(arr)
    h = hashlib.sha256()
    h.update(str(a.shape).encode("ascii"))
    h.update(b"|")
    h.update(str(a.dtype).encode("ascii"))
    h.update(b"|")
    h.update(a.tobytes())
    return h.hexdigest()


def _canonical(value, h):
    """Write the canonical encoding of `value` into hasher `h`."""
    if value is None:
        h.update(b"null")
    elif value is True:
        h.update(b"true")
    elif value is False:
        h.update(b"false")
    elif isinstance(value, np.generic):
        # numpy scalar -> python scalar, so np.float64/np.int32 hash
        # identically to their python equivalents
        _canonical(value.item(), h)
    elif isinstance(value, np.ndarray):
        h.update(b"array:")
        h.update(str(value.shape).encode("ascii"))
        h.update(b"|")
        h.update(str(value.dtype).encode("ascii"))
        h.update(b"|")
        h.update(hash_array(value).encode("ascii"))
    elif isinstance(value, (int,)):
        h.update(str(value).encode("ascii"))
    elif isinstance(value, (float,)):
        h.update(repr(value).encode("ascii"))
    elif isinstance(value, (str,)):
        if value and os.path.isfile(value):
            h.update(b"file:")
            h.update(hash_file(value).encode("ascii"))
        else:
            h.update(b"str:")
            h.update(_hash_bytes(value.encode("utf-8")).encode("ascii"))
    elif isinstance(value, (bytes, bytearray)):
        h.update(b"bytes:")
        h.update(_hash_bytes(bytes(value)).encode("ascii"))
    elif isinstance(value, (list, tuple)):
        h.update(b"[")
        for i, item in enumerate(value):
            if i:
                h.update(b",")
            _canonical(item, h)
        h.update(b"]")
    elif isinstance(value, dict):
        h.update(b"{")
        first = True
        for k in sorted(value, key=str):
            if not first:
                h.update(b",")
            first = False
            _canonical(str(k), h)
            h.update(b":")
            _canonical(value[k], h)
        h.update(b"}")
    else:
        raise CacheKeyError(
            "unsupported type for cache key: %s (bypassing cache)"
            % type(value).__name__)


def generate_cache_key(tool_name, arguments,
                       schema_version=CACHE_SCHEMA_VERSION):
    """SHA-256 hex key for (tool_name, arguments).
    Raises CacheKeyError for unsupported argument types."""
    import hashlib
    if not isinstance(tool_name, str) or not tool_name:
        raise CacheKeyError("tool_name must be a non-empty string")
    if not isinstance(arguments, dict):
        raise CacheKeyError("arguments must be a dict")
    h = hashlib.sha256()
    h.update((KEY_PREFIX % schema_version).encode("utf-8"))
    h.update(b"|")
    h.update(tool_name.encode("utf-8"))
    h.update(b"|")
    _canonical(arguments, h)
    return h.hexdigest()
