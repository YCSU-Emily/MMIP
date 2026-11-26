"""Cache-aware tool registry adapter (Phase 5).

`CachedToolRegistry` wraps an existing ToolRegistry with the SAME
interface (list_tools / get_tool / get_tool_schema / validate_arguments /
execute_tool), so the Phase 4 ReActAgent can be given the wrapper as its
registry WITHOUT any change to src/agent.py or src/tool_registry.py:

    agent = ReActAgent(registry=CachedToolRegistry(base_registry, cache))

Flow per execute_tool(name, arguments):

    1. parameter validation (delegated to the real registry — never
       bypassed; invalid arguments get the same error envelope as before)
    2. cache decision:
         - cache disabled            -> status "disabled"
         - tool not cache-eligible   -> status "bypass"
         - key not generable (unsafe types) -> status "bypass"
         - otherwise                 -> cache lookup by content key
    3. HIT  -> return the stored result envelope (the function is NOT
       re-executed; the observation carries cache.status = "hit")
       MISS -> delegate to the real registry (real execution), and store
       the result ONLY if the tool-level result reports success —
       failures are never cached.

Every envelope gains a JSON-safe "cache" field:
    {"status": "hit"|"miss"|"bypass"|"disabled", "key": ...|None,
     "reason"/"note": optional str}
so the agent trace records cache behavior per step without any agent
change. A cache failure (corrupt entry, unsupported type, I/O error)
always degrades to real function execution — never to a crash and never
to a faked success.

Which tools are cache-eligible (verified against the real code, Phase 5
pre-check):
  inspect_image, detect_keypoints, match_features, estimate_homography,
  stitch_images, evaluate_stitch  -> pure, deterministic computations
  acquire_photo_pair              -> BYPASS: network/file acquisition with
                                     write side effects; must re-run
  save_artifacts                  -> BYPASS: file-write side effects; a
                                     cache hit would skip the real save
"""

import time

from src.cache.cache_key import CacheKeyError, generate_cache_key
from src.cache.cache_manager import CacheUnsupported


#: tools whose result may be stored / reused (pure deterministic compute)
DEFAULT_CACHED_TOOLS = frozenset({
    "inspect_image", "detect_keypoints", "match_features",
    "estimate_homography", "stitch_images", "evaluate_stitch",
})
#: tools that must ALWAYS execute for real (side effects / acquisition)
DEFAULT_BYPASS_TOOLS = frozenset({"acquire_photo_pair", "save_artifacts"})


def _result_is_success(result):
    """True when a tool-level result reports success.
    The eight tools use two protocols:
      - {"success": bool, ...}   (F3-F8)
      - {"status": "ok"|"error"|"partial", ...}  (F1, F2)
    Only unambiguous successes may be stored in the cache."""
    if not isinstance(result, dict):
        return False
    if "success" in result:
        return result["success"] is True
    if "status" in result:
        return result["status"] in ("ok", "partial")
    return False


class CachedToolRegistry:
    """Drop-in cache layer over a ToolRegistry (same interface)."""

    def __init__(self, registry, cache, cached_tools=None,
                 log_calls=True):
        self._registry = registry
        self.cache = cache
        self.cached_tools = (set(DEFAULT_CACHED_TOOLS)
                             if cached_tools is None else set(cached_tools))
        self.log_calls = log_calls
        #: per-call log for the benchmark:
        #: [{tool, cache_status, duration_s, success}, ...]
        self.call_log = []

    # -- passthroughs (identical interface to ToolRegistry) ----------------
    def list_tools(self):
        return self._registry.list_tools()

    def get_tool(self, name):
        return self._registry.get_tool(name)

    def get_tool_schema(self, name):
        return self._registry.get_tool_schema(name)

    def validate_arguments(self, name, arguments):
        return self._registry.validate_arguments(name, arguments)

    # -- cached execution ----------------------------------------------------
    def reset_call_log(self):
        self.call_log = []

    def _finish(self, envelope, status, key, note=None):
        cache_info = {"status": status, "key": key}
        if note:
            cache_info["note"] = note
        envelope["cache"] = cache_info
        if self.log_calls:
            self.call_log.append({
                "tool": envelope.get("tool_name"),
                "cache_status": status,
                "success": bool(envelope.get("success")),
                "duration_s": getattr(self, "_last_duration_s", 0.0),
            })
        return envelope

    def execute_tool(self, name, arguments):
        # 1. validation first — the cache never sees invalid arguments
        ok, errors = self._registry.validate_arguments(name, arguments)
        if not ok:
            t0 = time.perf_counter()
            envelope = self._registry.execute_tool(name, arguments)
            self._last_duration_s = time.perf_counter() - t0
            return self._finish(
                envelope, "bypass", None,
                "invalid arguments; validation error: " + "; ".join(errors))

        bypass = (not self.cache.enabled)
        if not bypass:
            bypass = name not in self.cached_tools

        if bypass:
            t0 = time.perf_counter()
            envelope = self._registry.execute_tool(name, arguments)
            self._last_duration_s = time.perf_counter() - t0
            status = "disabled" if not self.cache.enabled else "bypass"
            note = ("cache disabled" if status == "disabled" else
                    "tool not cache-eligible (side effects / acquisition)")
            return self._finish(envelope, status, None, note)

        # 2. content-based key (file paths -> content hashes)
        try:
            key = generate_cache_key(name, arguments)
        except CacheKeyError as e:
            t0 = time.perf_counter()
            envelope = self._registry.execute_tool(name, arguments)
            self._last_duration_s = time.perf_counter() - t0
            self.cache._stats["unsupported"] += 1
            return self._finish(envelope, "bypass", None,
                                "unsafe argument type: %s" % e)

        # 3. lookup
        hit, value, reason = self.cache.get(key)
        if hit:
            # integrity self-check: a hit must be a dict result reporting
            # success; anything else is treated as corrupt and dropped
            if not _result_is_success(value):
                self.cache.delete(key)
                hit, reason = False, "corrupt"
        if hit:
            envelope = {"success": True, "tool_name": name,
                        "result": value, "error": None}
            self._last_duration_s = 0.0
            return self._finish(envelope, "hit", key,
                                "reused stored result; function NOT re-executed")

        # 4. miss -> real execution through the registry
        t0 = time.perf_counter()
        envelope = self._registry.execute_tool(name, arguments)
        self._last_duration_s = time.perf_counter() - t0
        if envelope.get("success") and _result_is_success(
                envelope.get("result")):
            try:
                self.cache.set(key, envelope["result"], tool_name=name)
                note = None
            except CacheUnsupported as e:
                note = "result not cacheable: %s" % e
        else:
            note = ("not stored: envelope/tool-level failure is never "
                    "cached") if envelope.get("success") else None
        return self._finish(envelope, "miss", key, note)
