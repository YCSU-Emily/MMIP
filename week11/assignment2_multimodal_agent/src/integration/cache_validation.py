"""EriXNet Phase 7.4 — F6 cache stale-path protection adapter.

PROBLEM (verified by read-only analysis of the frozen Phase 5 cache):

  * `CachedToolRegistry` keys F6 (`stitch_images`) results on the
    CONTENT of the arguments only (image1/image2 byte hashes,
    homography, save_path string-or-content).  The lifetime of the
    OUTPUT file is not part of the key.
  * F6 stores the `save_path` it was given as `result["panorama_path"]`.
    The agent always passes `save_path=<work_dir>/agent_panorama_<run>.png`
    and later hands the WHOLE F6 result dict to F7 (`evaluate_stitch`),
    which reads the panorama FROM DISK via `panorama_path`.
  * A cache HIT therefore returns the path written by the ORIGINAL
    execution.  If that PNG was deleted / moved / corrupted afterwards,
    the HIT still reports success and F7 fails on the dead path.

FIX (integration adapter — ZERO changes to frozen code):

  ValidatingCachedToolRegistry wraps a CachedToolRegistry with the same
  interface.  For F6 it:

    1. lets the inner cached registry run normally;
    2. on a cache HIT whose result reports success, validates the
       panorama file (structure, path field, existence, regular file,
       OpenCV decodability, dimensions vs the declared width/height);
    3. if valid  -> returns the HIT envelope UNCHANGED (same object,
       original "hit" status, no re-execution, cache entry untouched);
    4. if stale  -> deletes the EXACT cache entry (existing
       `CacheManager.delete(key)`, key taken from the HIT envelope's
       `cache["key"]` — no fuzzy keys, no cache-wide clears) and
       re-executes F6 through the inner registry EXACTLY ONCE
       (the entry is gone, so the re-execution is a true miss — the
       same stale HIT cannot be read again);
    5. validates the fresh result too; if the fresh output is invalid
       it returns an HONEST failure envelope (success=False, real
       reasons, no faked success, no further retries).

  All other tools are complete passthroughs.

Recommended wiring (documented, not forced):

    ReActAgent(registry=
        LoggingToolRegistry(                    # Phase 7.3
            ValidatingCachedToolRegistry(      # Phase 7.4 (this file)
                CachedToolRegistry(            # Phase 5 (frozen)
                    ToolRegistry(),            # Phase 3 (frozen)
                    CacheManager(cache_dir)),
            ),
            task_logger,
        ))

  so logging observes the FINAL envelope (a stale HIT is never logged
  as a valid success) and validation finishes before the result
  reaches the agent.

Relative panorama paths are resolved against CWD by default — the same
semantics the frozen tools themselves use (`cv2.imwrite(save_path)` /
`os.path.isfile(save_path)` are CWD-relative).  An explicit `base_dir`
constructor argument can anchor resolution instead.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, Optional

import cv2

#: the only tool subject to stale-path validation (F6)
F6_TOOL_NAME = "stitch_images"
#: the result field carrying the written panorama path
F6_PATH_FIELD = "panorama_path"
#: declared panorama dimensions (cross-checked against the decoded file)
F6_DIM_FIELDS = ("panorama_width", "panorama_height")

#: stale reasons (diagnostic — a bare bool is never enough)
STALE_MISSING_PATH = "missing_path"
STALE_EMPTY_PATH = "empty_path"
STALE_FILE_NOT_FOUND = "file_not_found"
STALE_NOT_A_FILE = "not_a_file"
STALE_DECODE_FAILED = "decode_failed"
STALE_INVALID_DIMENSIONS = "invalid_dimensions"
STALE_INVALID_STRUCTURE = "invalid_result_structure"

STALE_REASONS = frozenset({
    STALE_MISSING_PATH, STALE_EMPTY_PATH, STALE_FILE_NOT_FOUND,
    STALE_NOT_A_FILE, STALE_DECODE_FAILED, STALE_INVALID_DIMENSIONS,
    STALE_INVALID_STRUCTURE,
})


@dataclass
class CacheValidationResult:
    """Outcome of a single F6 result/panorama validation.

    valid  — the result (and, when a file was promised, the file) is
             usable downstream;
    path   — the panorama path as carried in the result (may be None);
    reason — one of STALE_REASONS when invalid, else None.
    """
    valid: bool
    path: Optional[str] = None
    reason: Optional[str] = None


def _is_positive_int(value: Any) -> bool:
    return (isinstance(value, int) and not isinstance(value, bool)
            and value > 0)


def _resolve(path: str, base_dir: Optional[str]) -> str:
    """Resolve a (possibly relative) panorama path the same way the
    frozen tools resolve `save_path`: relative -> CWD (or base_dir)."""
    if os.path.isabs(path):
        return path
    base = base_dir if base_dir else os.getcwd()
    return os.path.join(base, path)


def _describe_fresh_output(result: Any) -> str:
    """Short honest description of a fresh (re-executed) F6 output."""
    if not isinstance(result, dict):
        return "fresh result is not a dict (%s)" % type(result).__name__
    err = result.get("error")
    summary = result.get("summary")
    bits = []
    if summary:
        bits.append("tool summary: %s" % summary)
    if err:
        bits.append("tool error: %s" % err)
    if not bits:
        bits.append("tool reported success but its output failed "
                    "post-validation (see reason)")
    return "; ".join(bits)


def validate_f6_result(result: Any, arguments: Optional[Dict[str, Any]] = None,
                       base_dir: Optional[str] = None) -> CacheValidationResult:
    """Validate an F6 (stitch_images) result against its panorama file.

    Rules (first failure wins, in this order):
      1. result must be a dict                              -> invalid_result_structure
      2. panorama_width / panorama_height must be positive
         integers (the tool always fills them on success)   -> invalid_result_structure
      3. if the call did NOT request a save_path, no file was
         promised -> structural checks only (a legitimate
         in-process success keeps working, unchanged)
      4. panorama_path key missing                          -> missing_path
      5. panorama_path None / non-str / empty               -> empty_path
      6. file does not exist                                -> file_not_found
      7. path exists but is not a regular file              -> not_a_file
      8. OpenCV cannot decode the file                      -> decode_failed
      9. decoded image has a zero dimension                 -> invalid_dimensions
     10. decoded dimensions disagree with the declared
         panorama_width/height                              -> invalid_dimensions
    """
    if not isinstance(result, dict):
        return CacheValidationResult(False, None, STALE_INVALID_STRUCTURE)

    width = result.get(F6_DIM_FIELDS[0])
    height = result.get(F6_DIM_FIELDS[1])
    if not _is_positive_int(width) or not _is_positive_int(height):
        return CacheValidationResult(
            False, result.get(F6_PATH_FIELD), STALE_INVALID_STRUCTURE)

    args = arguments if isinstance(arguments, dict) else {}
    save_path = args.get("save_path")
    promised = isinstance(save_path, str) and save_path.strip() != ""
    path = result.get(F6_PATH_FIELD, None)

    if not promised:
        # No file was promised by this call: nothing on disk to check.
        # (Keeps legitimate no-save_path successes working, unchanged.)
        return CacheValidationResult(True, path if isinstance(path, str)
                                     else None, None)

    if F6_PATH_FIELD not in result:
        return CacheValidationResult(False, None, STALE_MISSING_PATH)
    if not isinstance(path, str) or path.strip() == "":
        return CacheValidationResult(
            False, path if isinstance(path, str) else None,
            STALE_EMPTY_PATH)

    resolved = _resolve(path, base_dir)
    if not os.path.exists(resolved):
        return CacheValidationResult(False, path, STALE_FILE_NOT_FOUND)
    if not os.path.isfile(resolved):
        return CacheValidationResult(False, path, STALE_NOT_A_FILE)
    img = cv2.imread(resolved, cv2.IMREAD_UNCHANGED)
    if img is None:
        return CacheValidationResult(False, path, STALE_DECODE_FAILED)
    if len(img.shape) < 2 or 0 in img.shape[:2]:
        return CacheValidationResult(False, path, STALE_INVALID_DIMENSIONS)
    # width/height were verified positive ints above
    if (img.shape[1], img.shape[0]) != (width, height):
        return CacheValidationResult(False, path, STALE_INVALID_DIMENSIONS)
    return CacheValidationResult(True, path, None)


class ValidatingCachedToolRegistry:
    """Stale-path protection over a CachedToolRegistry (same interface).

    Only F6 (`stitch_images`) results are validated; every other tool
    is a byte-for-byte passthrough.  The wrapped registry must expose
    `execute_tool` plus a `cache` manager with `delete`/`exists`
    (the frozen CachedToolRegistry does — anything else is rejected
    at construction; a bypass is never faked).
    """

    def __init__(self, cached_registry: Any,
                 base_dir: Optional[str] = None,
                 tool_name: str = F6_TOOL_NAME):
        if not hasattr(cached_registry, "execute_tool"):
            raise ValueError(
                "ValidatingCachedToolRegistry requires a registry with "
                "execute_tool()")
        cache = getattr(cached_registry, "cache", None)
        if cache is None or not (hasattr(cache, "delete")
                                 and hasattr(cache, "exists")):
            raise ValueError(
                "ValidatingCachedToolRegistry requires a CachedToolRegistry"
                " (registry with a `cache` manager exposing delete()/exists())")
        self._inner = cached_registry
        self._cache = cache
        self._base_dir = base_dir
        self._tool_name = tool_name

    # -- passthroughs (identical interface to ToolRegistry) -----------------
    def list_tools(self):
        return self._inner.list_tools()

    def get_tool(self, name):
        return self._inner.get_tool(name)

    def get_tool_schema(self, name):
        return self._inner.get_tool_schema(name)

    def validate_arguments(self, name, arguments):
        return self._inner.validate_arguments(name, arguments)

    @property
    def call_log(self):
        return getattr(self._inner, "call_log", [])

    def reset_call_log(self):
        inner = getattr(self._inner, "reset_call_log", None)
        if callable(inner):
            inner()

    # -- validated execution --------------------------------------------------
    def execute_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if name != self._tool_name:
            # complete passthrough — no validation, no behavior change
            return self._inner.execute_tool(name, arguments)

        envelope = self._inner.execute_tool(name, arguments)
        if not isinstance(envelope, dict):
            return envelope

        cache_info = envelope.get("cache")
        status = cache_info.get("status") if isinstance(cache_info, dict) \
            else None
        # Only a genuine cache HIT of a tool-successful F6 result can be
        # stale.  (Failures are never cached, so a non-success envelope
        # needs no validation and is returned untouched.)
        if status != "hit" or not envelope.get("success"):
            return envelope
        key = cache_info.get("key")
        if not key:
            # defensive: no exact key -> cannot invalidate precisely ->
            # do NOT guess, do NOT re-execute; return the envelope as-is
            return envelope

        verdict = validate_f6_result(envelope.get("result"), arguments,
                                     self._base_dir)
        if verdict.valid:
            # 4.1 valid HIT: unchanged envelope, original hit status,
            # no re-execution, cache entry untouched
            return envelope

        # 4.2 / 4.3 stale HIT: reject, invalidate the EXACT entry, then
        # re-execute through the inner registry EXACTLY ONCE.
        self._cache.delete(key)
        fresh = self._inner.execute_tool(name, arguments)
        if not isinstance(fresh, dict):
            return fresh

        result = fresh.get("result")
        tool_ok = (fresh.get("success") is True
                   and isinstance(result, dict)
                   and result.get("success") is True)
        fi = fresh.get("cache")
        fi = fi if isinstance(fi, dict) else {}
        if not tool_ok:
            # 4.4 fresh execution failed: return the REAL failure
            # envelope untouched (no fabrication, no further retries)
            return fresh

        fresh_verdict = validate_f6_result(result, arguments, self._base_dir)
        if not fresh_verdict.valid:
            # 4.4 fresh output still invalid: honest failure envelope in
            # the original ToolRegistry format, both real reasons kept
            stale_reason = verdict.reason or "stale"
            return {
                "success": False,
                "tool_name": name,
                "result": None,
                "error": (
                    "stale cache entry rejected (%s); %s re-executed "
                    "once; fresh output still failed validation (%s): %s"
                    % (stale_reason, name, fresh_verdict.reason,
                       _describe_fresh_output(result))),
                "cache": {
                    "status": fi.get("status", "miss"),
                    "key": fi.get("key"),
                    "note": ("stale cache entry (%s) invalidated; "
                             "re-execution output invalid (%s)"
                             % (stale_reason, fresh_verdict.reason)),
                },
            }

        # fresh execution valid: return the fresh envelope with an
        # honest note appended (the envelope is a fresh dict per call —
        # the cache stores `result`, not the envelope — so annotating
        # its cache note is safe and does not touch any cache entry)
        note = ("stale cache entry (%s) invalidated; re-executed once"
                % (verdict.reason or "stale"))
        if isinstance(fi, dict):
            existing = fi.get("note")
            fi["note"] = (existing + "; " + note) if existing else note
        return fresh
