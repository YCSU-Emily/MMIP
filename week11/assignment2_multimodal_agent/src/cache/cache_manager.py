"""Disk cache manager (Phase 5).

Safe on-disk format (NO pickle):

    <cache_dir>/<key[:2]>/<key>/
        metadata.json   {"schema_version", "tool_name", "created",
                         "value": <JSON value; ndarray leaves replaced by
                                   {"__ndarray__": "arr_i", "shape", "dtype"}>}
        arrays.npz      named arrays (allow_pickle=False), only when the
                        value actually contains ndarrays

Safety properties:
  - writes are atomic (temp entry dir + os.replace), so a crash never
    leaves a half-written entry that could be read back
  - get() NEVER raises for corrupt / version-mismatched / missing
    entries: it returns (False, None, reason) and increments stats;
    corrupt entries are deleted so they cannot poison later reads
  - a disabled manager performs no I/O and does not count misses
    (a disabled cache is neither a hit nor a miss)
  - the cache directory is the only place this module writes
"""

import json
import os
import shutil
import time

import numpy as np

from src.cache.cache_key import CACHE_SCHEMA_VERSION


class CacheUnsupported(ValueError):
    """The value contains a type this cache cannot serialize safely.
    Callers must bypass the cache for that call (never crash)."""

_ARRAY_MARKER = "__ndarray__"


def _extract_arrays(value):
    """Walk `value`; replace ndarray leaves with marker dicts.
    Returns (json_skeleton, {name: ndarray})."""
    arrays = {}

    def walk(v, path):
        if isinstance(v, np.ndarray):
            name = "arr_%d" % len(arrays)
            arrays[name] = v
            return {_ARRAY_MARKER: name, "shape": list(v.shape),
                    "dtype": str(v.dtype)}
        if isinstance(v, (list, tuple)):
            return [walk(i, path + (j,)) for j, i in enumerate(v)]
        if isinstance(v, dict):
            return {k: walk(val, path + (str(k),)) for k, val in v.items()}
        if isinstance(v, np.generic):
            return v.item()
        return v

    return walk(value, ()), arrays


def _json_compatible(value):
    try:
        json.dumps(value)
        return True
    except (TypeError, ValueError):
        return False


class CacheManager:
    """Disk cache with hit/miss/write/read-error statistics."""

    def __init__(self, cache_dir=".cache/erixnet", enabled=True,
                 schema_version=CACHE_SCHEMA_VERSION):
        self.cache_dir = cache_dir
        self.enabled = bool(enabled)
        self.schema_version = schema_version
        self._stats = {
            "hits": 0, "misses": 0, "writes": 0,
            "read_errors": 0, "version_mismatches": 0,
            "unsupported": 0, "last_error": None,
        }
        if self.enabled:
            os.makedirs(self.cache_dir, exist_ok=True)

    # -- stats --------------------------------------------------------------
    def stats(self):
        s = dict(self._stats)
        s["enabled"] = self.enabled
        s["schema_version"] = self.schema_version
        s["entries"] = self._count_entries()
        return s

    def _count_entries(self):
        if not (self.enabled and os.path.isdir(self.cache_dir)):
            return 0
        n = 0
        for shard in os.listdir(self.cache_dir):
            sp = os.path.join(self.cache_dir, shard)
            if os.path.isdir(sp):
                n += len([d for d in os.listdir(sp)
                          if os.path.isdir(os.path.join(sp, d))])
        return n

    # -- paths ---------------------------------------------------------------
    def _entry_dir(self, key):
        if (not isinstance(key, str) or not key
                or key in (".", "..") or os.sep in key):
            raise ValueError("invalid cache key: %r" % (key,))
        return os.path.join(self.cache_dir, key[:2], key)

    # -- API -------------------------------------------------------------------
    def exists(self, key):
        if not self.enabled:
            return False
        d = self._entry_dir(key)
        return os.path.isfile(os.path.join(d, "metadata.json"))

    def get(self, key):
        """Return (hit, value, reason). reason in
        {"disabled","missing","corrupt","version_mismatch","unsupported"}.
        Never raises for bad on-disk state (deletes corrupt entries)."""
        if not self.enabled:
            return False, None, "disabled"
        d = self._entry_dir(key)
        meta_path = os.path.join(d, "metadata.json")
        if not os.path.isfile(meta_path):
            self._stats["misses"] += 1
            return False, None, "missing"
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if meta.get("schema_version") != self.schema_version:
                # old-version entry: a miss, but keep the file — it may
                # still be readable by the version that wrote it
                self._stats["version_mismatches"] += 1
                self._stats["misses"] += 1
                return False, None, "version_mismatch"
            value = meta["value"]
            npz_path = os.path.join(d, "arrays.npz")
            if self._value_has_marker(value):
                with np.load(npz_path, allow_pickle=False) as npz:
                    value = self._restore_arrays(value, npz)
            self._stats["hits"] += 1
            return True, value, None
        except Exception as e:
            # a cache READ must never crash the agent: any unreadable,
            # corrupt, or version-weird state degrades to a miss
            self._stats["read_errors"] += 1
            self._stats["last_error"] = "%s: %s" % (type(e).__name__, e)
            shutil.rmtree(d, ignore_errors=True)  # never trust a broken entry
            return False, None, "corrupt"

    @staticmethod
    def _value_has_marker(value):
        def has(v):
            if isinstance(v, dict):
                return _ARRAY_MARKER in v or any(has(x) for x in v.values())
            if isinstance(v, list):
                return any(has(x) for x in v)
            return False
        return has(value)

    @staticmethod
    def _restore_arrays(value, npz):
        if isinstance(value, dict):
            if _ARRAY_MARKER in value:
                a = npz[value[_ARRAY_MARKER]]
                if list(a.shape) != value["shape"] or \
                        str(a.dtype) != value["dtype"]:
                    raise ValueError("cached array shape/dtype mismatch")
                return a
            return {k: CacheManager._restore_arrays(v, npz)
                    for k, v in value.items()}
        if isinstance(value, list):
            return [CacheManager._restore_arrays(v, npz) for v in value]
        return value

    def set(self, key, value, tool_name=None, metadata=None):
        """Store `value` under `key` (atomic). Returns True on success.
        Raises CacheUnsupported for values that cannot be serialized
        safely — the caller must then bypass the cache."""
        if not self.enabled:
            return False
        skeleton, arrays = _extract_arrays(value)
        if not _json_compatible(skeleton):
            self._stats["unsupported"] += 1
            raise CacheUnsupported(
                "value is not safely serializable (unsupported objects)")
        d = self._entry_dir(key)
        tmp = d + ".tmp%d" % os.getpid()
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        meta = {
            "schema_version": self.schema_version,
            "tool_name": tool_name,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "value": skeleton,
        }
        if metadata:
            meta["metadata"] = metadata
        with open(os.path.join(tmp, "metadata.json"), "w",
                  encoding="utf-8") as f:
            json.dump(meta, f, sort_keys=True, ensure_ascii=False)
        if arrays:
            # allow_pickle=False: only real ndarrays, no code execution
            np.savez(os.path.join(tmp, "arrays.npz"), **arrays)
        # atomic swap: move the old entry aside, replace, remove the old
        old = d + ".old%d" % os.getpid()
        if os.path.isdir(d):
            os.replace(d, old)
        os.replace(tmp, d)
        shutil.rmtree(old, ignore_errors=True)
        self._stats["writes"] += 1
        return True

    def delete(self, key):
        if not self.enabled:
            return False
        d = self._entry_dir(key)
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
            return True
        return False

    def clear(self):
        """Remove ALL cache entries. Returns the number removed."""
        if not self.enabled:
            return 0
        removed = self._count_entries()
        if os.path.isdir(self.cache_dir):
            for shard in os.listdir(self.cache_dir):
                sp = os.path.join(self.cache_dir, shard)
                shutil.rmtree(sp, ignore_errors=True)
        return removed
