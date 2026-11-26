"""Phase 5 cache tests: CacheManager, cache keys, CachedToolRegistry,
invalidation cases, and the eight-tools cache policy.

All tests use unittest + tempfile; no network, no GPU.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.cache import (  # noqa: E402
    CacheManager, CacheUnsupported, CachedToolRegistry,
    CACHE_SCHEMA_VERSION, CacheKeyError, generate_cache_key,
)
from src.tool_registry import ToolRegistry  # noqa: E402


def make_image(path, w=96, h=64, seed=1):
    rng = np.random.RandomState(seed)
    img = rng.randint(0, 256, (h, w, 3), dtype=np.uint8)
    cv2.imwrite(path, img)
    return path


class _Counter:
    """Registry-side callable counter for execution-count assertions."""

    def __init__(self, result):
        self.result = result
        self.calls = 0

    def __call__(self, **kwargs):
        self.calls += 1
        return self.result


def make_registry_with_counter():
    """A ToolRegistry holding one fake cacheable tool 'fake_tool'."""
    counter = _Counter({"success": True, "value": 42, "tag": "x"})
    spec = {
        "name": "fake_tool",
        "description": "fake",
        "callable": counter,
        "parameters": {
            "payload": {"type": "dict", "required": True,
                        "description": "x"},
            "flag": {"type": "str", "required": False, "default": "a",
                     "description": "y"},
        },
        "returns": "dict",
    }
    reg = ToolRegistry(tools={})
    reg.register(spec)
    return reg, counter


class TestCacheManager(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="erixnet_cache_test_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_init_creates_dir_and_reports_disabled(self):
        c = CacheManager(self.dir, enabled=True)
        self.assertTrue(os.path.isdir(self.dir))
        self.assertTrue(c.enabled)
        s = c.stats()
        self.assertEqual(s["hits"], 0)
        self.assertEqual(s["entries"], 0)
        c2 = CacheManager(self.dir, enabled=False)
        self.assertFalse(c2.enabled)
        # disabled manager: no I/O, no miss counting
        hit, val, reason = c2.get("anything")
        self.assertFalse(hit)
        self.assertIsNone(val)
        self.assertEqual(reason, "disabled")
        self.assertEqual(c2.stats()["misses"], 0)

    def test_set_get_roundtrip(self):
        c = CacheManager(self.dir)
        c.set("k1", {"a": 1, "b": [1, 2, 3]}, tool_name="t")
        hit, val, reason = c.get("k1")
        self.assertTrue(hit)
        self.assertEqual(val, {"a": 1, "b": [1, 2, 3]})
        self.assertIsNone(reason)
        self.assertTrue(c.exists("k1"))

    def test_miss_unknown_key(self):
        c = CacheManager(self.dir)
        hit, val, reason = c.get("nope")
        self.assertFalse(hit)
        self.assertIsNone(val)
        self.assertEqual(reason, "missing")
        self.assertEqual(c.stats()["misses"], 1)

    def test_same_key_hits(self):
        c = CacheManager(self.dir)
        c.set("key", {"n": 1})
        for _ in range(3):
            hit, val, _ = c.get("key")
            self.assertTrue(hit)
            self.assertEqual(val, {"n": 1})
        self.assertEqual(c.stats()["hits"], 3)

    def test_delete_and_clear(self):
        c = CacheManager(self.dir)
        c.set("a", 1)
        c.set("b", 2)
        self.assertTrue(c.delete("a"))
        self.assertFalse(c.exists("a"))
        self.assertTrue(c.exists("b"))
        self.assertEqual(c.clear(), 1)
        self.assertFalse(c.exists("b"))
        self.assertEqual(c.stats()["entries"], 0)

    def test_ndarray_roundtrip_values_shape_dtype(self):
        c = CacheManager(self.dir)
        arr = np.arange(24, dtype=np.float32).reshape(4, 3, 2)
        val = {"meta": 1, "matrix": arr, "nested": [arr, np.uint8(7)]}
        c.set("arrkey", val)
        hit, out, _ = c.get("arrkey")
        self.assertTrue(hit)
        self.assertEqual(out["meta"], 1)
        self.assertIsInstance(out["matrix"], np.ndarray)
        self.assertEqual(out["matrix"].shape, arr.shape)
        self.assertEqual(out["matrix"].dtype, arr.dtype)
        self.assertTrue(np.array_equal(out["matrix"], arr))
        self.assertEqual(out["nested"][1], 7)
        # storage uses the safe two-file layout (no pickle)
        entry = os.path.join(self.dir, "arrkey"[:2], "arrkey")
        self.assertTrue(os.path.isfile(os.path.join(entry, "metadata.json")))
        self.assertTrue(os.path.isfile(os.path.join(entry, "arrays.npz")))
        # metadata.json is plain JSON: the array lives behind a marker,
        # the bytes live only in arrays.npz (no pickle)
        with open(os.path.join(entry, "metadata.json"), "rb") as f:
            raw = f.read()
        meta = json.loads(raw)
        self.assertEqual(meta["value"]["matrix"]["__ndarray__"], "arr_0")
        self.assertNotIn(arr.tobytes()[:8], raw)  # no raw array bytes in JSON

    def test_unsupported_type_rejected_not_crash(self):
        c = CacheManager(self.dir)
        with self.assertRaises(CacheUnsupported):
            c.set("bad", {"obj": object()})
        self.assertEqual(c.stats()["unsupported"], 1)

    def test_corrupt_metadata_safe_degradation(self):
        c = CacheManager(self.dir)
        c.set("c1", {"v": 1})
        entry = os.path.join(self.dir, "c1"[:2], "c1")
        with open(os.path.join(entry, "metadata.json"), "w") as f:
            f.write("{not valid json!!")
        hit, val, reason = c.get("c1")
        self.assertFalse(hit)
        self.assertIsNone(val)
        self.assertEqual(reason, "corrupt")
        self.assertEqual(c.stats()["read_errors"], 1)
        self.assertFalse(c.exists("c1"))  # corrupt entry removed
        # a subsequent healthy write works (no crash residue)
        c.set("c1", {"v": 2})
        hit, val, _ = c.get("c1")
        self.assertTrue(hit)
        self.assertEqual(val, {"v": 2})

    def test_corrupt_npz_safe_degradation(self):
        c = CacheManager(self.dir)
        c.set("c2", {"m": np.zeros(3, np.int32)})
        entry = os.path.join(self.dir, "c2"[:2], "c2")
        with open(os.path.join(entry, "arrays.npz"), "wb") as f:
            f.write(b"\x00\x01garbage")
        hit, val, reason = c.get("c2")
        self.assertFalse(hit)
        self.assertEqual(reason, "corrupt")
        self.assertEqual(c.stats()["read_errors"], 1)

    def test_schema_version_mismatch_is_miss_not_crash(self):
        c1 = CacheManager(self.dir, schema_version=1)
        c1.set("v", {"x": 1})
        c2 = CacheManager(self.dir, schema_version=2)
        hit, val, reason = c2.get("v")
        self.assertFalse(hit)
        self.assertIsNone(val)
        self.assertEqual(reason, "version_mismatch")
        self.assertEqual(c2.stats()["version_mismatches"], 1)
        self.assertEqual(c2.stats()["misses"], 1)
        # the old entry is kept (a v1 reader could still use it)
        self.assertTrue(c1.exists("v"))

    def test_stats_counts(self):
        c = CacheManager(self.dir)
        c.set("s", 1)          # 1 write
        c.get("s")             # 1 hit
        c.get("missing")       # 1 miss
        s = c.stats()
        self.assertEqual((s["writes"], s["hits"], s["misses"]), (1, 1, 1))


class TestCacheKeys(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="erixnet_key_test_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_tool_name_changes_key(self):
        k1 = generate_cache_key("detect_keypoints", {"image": "a.png"})
        k2 = generate_cache_key("inspect_image", {"image": "a.png"})
        self.assertNotEqual(k1, k2)

    def test_param_changes_key(self):
        base = {"image": "a.png"}
        k1 = generate_cache_key("detect_keypoints",
                                {**base, "nfeatures": 500})
        k2 = generate_cache_key("detect_keypoints",
                                {**base, "nfeatures": 1000})
        self.assertNotEqual(k1, k2)
        self.assertEqual(generate_cache_key("detect_keypoints",
                                            {**base, "nfeatures": 500}), k1)

    def test_dict_order_irrelevant(self):
        a = generate_cache_key("t", {"x": 1, "y": 2, "z": [3, 4]})
        b = generate_cache_key("t", {"z": [3, 4], "x": 1, "y": 2})
        self.assertEqual(a, b)

    def test_same_path_different_content_different_key(self):
        p = os.path.join(self.dir, "same_name.png")
        make_image(p, seed=1)
        k_before = generate_cache_key("inspect_image", {"image": p})
        # rewrite the SAME path with different content
        make_image(p, seed=99)
        k_after = generate_cache_key("inspect_image", {"image": p})
        self.assertNotEqual(k_before, k_after)

    def test_same_content_different_path_same_key(self):
        p1 = os.path.join(self.dir, "img_a.png")
        p2 = os.path.join(self.dir, "img_b.png")
        make_image(p1, seed=5)
        shutil.copyfile(p1, p2)
        self.assertEqual(generate_cache_key("inspect_image", {"image": p1}),
                         generate_cache_key("inspect_image", {"image": p2}))

    def test_missing_file_keyed_as_plain_string(self):
        # a non-existent path must NOT be treated as a file
        k1 = generate_cache_key("t", {"image": "/no/such/file.png"})
        self.assertEqual(len(k1), 64)
        p = os.path.join(self.dir, "real.png")
        make_image(p)
        k2 = generate_cache_key("t", {"image": p})
        self.assertNotEqual(k1, k2)

    def test_ndarray_content_shape_dtype_in_key(self):
        a = np.arange(10, dtype=np.uint8)
        b = a.copy()
        c = np.arange(10, dtype=np.float32)
        d = np.arange(12, dtype=np.uint8)
        self.assertEqual(generate_cache_key("t", {"d": a}),
                         generate_cache_key("t", {"d": b}))
        self.assertNotEqual(generate_cache_key("t", {"d": a}),
                            generate_cache_key("t", {"d": c}))
        self.assertNotEqual(generate_cache_key("t", {"d": a}),
                            generate_cache_key("t", {"d": d}))
        a[3] ^= 1  # one byte changed
        self.assertNotEqual(generate_cache_key("t", {"d": a}),
                            generate_cache_key("t", {"d": b}))

    def test_numpy_scalar_consistent_with_python(self):
        self.assertEqual(generate_cache_key("t", {"r": 0.75}),
                         generate_cache_key("t", {"r": np.float64(0.75)}))
        self.assertEqual(generate_cache_key("t", {"n": 5}),
                         generate_cache_key("t", {"n": np.int32(5)}))

    def test_list_tuple_equivalent(self):
        self.assertEqual(generate_cache_key("t", {"m": [1, 2, 3]}),
                         generate_cache_key("t", {"m": (1, 2, 3)}))

    def test_unsupported_type_raises(self):
        with self.assertRaises(CacheKeyError):
            generate_cache_key("t", {"x": {1, 2, 3}})  # set
        with self.assertRaises(CacheKeyError):
            generate_cache_key("t", {"x": lambda: 1})
        with self.assertRaises(CacheKeyError):
            generate_cache_key("t", {"x": cv2.KeyPoint(1.0, 2.0, 3.0)})

    def test_schema_version_changes_key(self):
        k1 = generate_cache_key("t", {"a": 1}, schema_version=1)
        k2 = generate_cache_key("t", {"a": 1}, schema_version=2)
        self.assertNotEqual(k1, k2)
        self.assertEqual(CACHE_SCHEMA_VERSION, 1)


class TestCachedToolRegistry(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="erixnet_exec_test_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cache = CacheManager(self.dir)
        self.reg, self.counter = make_registry_with_counter()
        # fake tool is not in DEFAULT_CACHED_TOOLS -> opt in explicitly
        self.wrapper = CachedToolRegistry(self.reg, self.cache,
                                          cached_tools={"fake_tool"})
        # a wrapper over the REAL 8-tool registry for real-tool tests
        self.real_wrapper = CachedToolRegistry(ToolRegistry(), self.cache)

    def test_same_interface_as_registry(self):
        self.assertEqual(self.wrapper.list_tools(), ["fake_tool"])
        self.assertEqual(self.wrapper.get_tool("fake_tool")["name"],
                         "fake_tool")
        self.assertIn("payload",
                      self.wrapper.get_tool_schema("fake_tool")["parameters"])

    def test_invalid_arguments_never_cached_never_hit(self):
        env = self.wrapper.execute_tool("fake_tool", {})
        self.assertFalse(env["success"])
        self.assertIn("missing required parameter", env["error"])
        self.assertEqual(env["cache"]["status"], "bypass")
        self.assertIsNone(env["cache"]["key"])
        self.assertEqual(self.counter.calls, 0)
        self.assertEqual(self.cache.stats()["entries"], 0)

    def test_unknown_tool_passthrough(self):
        env = self.wrapper.execute_tool("no_such_tool", {})
        self.assertFalse(env["success"])
        self.assertIn("unknown tool", env["error"])

    def test_miss_executes_and_stores(self):
        env = self.wrapper.execute_tool(
            "fake_tool", {"payload": {"v": 1}})
        self.assertTrue(env["success"])
        self.assertEqual(env["cache"]["status"], "miss")
        self.assertEqual(self.counter.calls, 1)
        self.assertEqual(self.cache.stats()["writes"], 1)
        self.assertEqual(env["result"], {"success": True, "value": 42,
                                         "tag": "x"})

    def test_hit_does_not_reexecute_function(self):
        self.wrapper.execute_tool("fake_tool", {"payload": {"v": 1}})
        env2 = self.wrapper.execute_tool("fake_tool", {"payload": {"v": 1}})
        self.assertTrue(env2["success"])
        self.assertEqual(env2["cache"]["status"], "hit")
        self.assertEqual(self.counter.calls, 1)  # still ONE real execution
        self.assertEqual(env2["result"]["value"], 42)
        self.assertEqual(self.cache.stats()["hits"], 1)

    def test_failed_result_not_cached(self):
        failing = _Counter({"success": False, "error": "boom"})
        spec = {"name": "fail_tool", "description": "d", "callable": failing,
                "parameters": {"p": {"type": "dict", "required": True,
                                     "description": ""}},
                "returns": "dict"}
        r = ToolRegistry(tools={})
        r.register(spec)
        w = CachedToolRegistry(r, self.cache, cached_tools={"fail_tool"})
        e1 = w.execute_tool("fail_tool", {"p": {}})
        self.assertTrue(e1["success"])          # envelope ok...
        self.assertFalse(e1["result"]["success"])  # ...tool-level failure
        self.assertEqual(e1["cache"]["status"], "miss")
        self.assertEqual(self.cache.stats()["entries"], 0)  # nothing stored
        e2 = w.execute_tool("fail_tool", {"p": {}})
        self.assertEqual(failing.calls, 2)      # re-executed, not faked
        self.assertEqual(e1["cache"]["note"],
                         "not stored: envelope/tool-level failure is never "
                         "cached")

    def test_f1_f8_never_cached(self):
        for tool in ("acquire_photo_pair", "save_artifacts"):
            self.assertNotIn(tool, self.wrapper.cached_tools)
        env = self.wrapper.execute_tool(
            "acquire_photo_pair",
            {"sources": ["a.png", "b.png"]})
        self.assertEqual(env["cache"]["status"], "bypass")
        self.assertIsNone(env["cache"]["key"])
        env2 = self.wrapper.execute_tool(
            "save_artifacts", {"panorama": "p.png"})
        self.assertEqual(env2["cache"]["status"], "bypass")

    def test_real_tool_bypass_still_executes(self):
        p = os.path.join(self.dir, "img.png")
        make_image(p)
        env = self.real_wrapper.execute_tool(
            "save_artifacts", {"panorama": p,
                               "output_dir": self.dir})
        self.assertEqual(env["cache"]["status"], "bypass")
        # executed for real (success or honest failure, but NOT a hit)
        self.assertNotEqual(env["cache"]["status"], "hit")

    def test_disabled_cache_runs_functions_normally(self):
        c = CacheManager(self.dir, enabled=False)
        w = CachedToolRegistry(self.reg, c)
        env = w.execute_tool("fake_tool", {"payload": {"v": 1}})
        self.assertTrue(env["success"])
        self.assertEqual(env["cache"]["status"], "disabled")
        self.assertEqual(self.counter.calls, 1)
        s = c.stats()
        self.assertEqual(s["misses"], 0)  # disabled != miss
        self.assertEqual(s["hits"], 0)

    def test_unsafe_argument_type_bypasses_safely(self):
        # "payload" is declared dict (validation passes) but contains a set
        env = self.wrapper.execute_tool(
            "fake_tool", {"payload": {"inner": {1, 2}}})
        self.assertTrue(env["success"])
        self.assertEqual(env["cache"]["status"], "bypass")
        self.assertIn("unsafe", env["cache"]["note"])
        self.assertEqual(self.counter.calls, 1)
        self.assertEqual(self.cache.stats()["entries"], 0)

    def test_corrupt_cache_degrades_to_real_execution(self):
        p = os.path.join(self.dir, "img.png")
        make_image(p)
        env = self.real_wrapper.execute_tool("inspect_image", {"image": p})
        self.assertEqual(env["cache"]["status"], "miss")
        key = env["cache"]["key"]
        # corrupt the stored entry
        c = self.cache
        entry = os.path.join(c.cache_dir, key[:2], key)
        with open(os.path.join(entry, "metadata.json"), "w") as f:
            f.write("###corrupt###")
        env2 = self.real_wrapper.execute_tool("inspect_image", {"image": p})
        self.assertTrue(env2["success"])       # fell back to real execution
        self.assertEqual(env2["cache"]["status"], "miss")
        self.assertEqual(env2["result"]["status"], "ok")
        self.assertGreaterEqual(c.stats()["read_errors"], 1)

    def test_hit_not_possible_when_result_would_fail(self):
        # store a poisoned entry claiming success for another tool's key
        # must not happen: verify a stored F2 error result is never hit
        bad = os.path.join(self.dir, "missing.png")
        env = self.real_wrapper.execute_tool("inspect_image", {"image": bad})
        self.assertEqual(env["cache"]["status"], "miss")
        self.assertEqual(env["result"]["status"], "error")
        self.assertEqual(self.cache.stats()["entries"], 0)
        # second call: executed again (no poisoned hit)
        env2 = self.real_wrapper.execute_tool("inspect_image", {"image": bad})
        self.assertEqual(env2["cache"]["status"], "miss")

    def test_call_log_for_benchmark(self):
        self.wrapper.reset_call_log()
        self.wrapper.execute_tool("fake_tool", {"payload": {"v": 1}})
        self.wrapper.execute_tool("fake_tool", {"payload": {"v": 1}})
        log = self.wrapper.call_log
        self.assertEqual(len(log), 2)
        self.assertEqual([e["cache_status"] for e in log], ["miss", "hit"])
        self.assertTrue(all("duration_s" in e for e in log))

    def test_real_full_pair_hit_flow(self):
        """F3 detect_keypoints via the wrapper: miss then hit, results
        identical (proves reuse of a REAL function result)."""
        p = os.path.join(self.dir, "img.png")
        make_image(p, w=128, h=96, seed=3)
        e1 = self.real_wrapper.execute_tool("detect_keypoints", {"image": p})
        self.assertEqual(e1["cache"]["status"], "miss")
        e2 = self.real_wrapper.execute_tool("detect_keypoints", {"image": p})
        self.assertEqual(e2["cache"]["status"], "hit")
        self.assertEqual(e1["result"], e2["result"])
        self.assertGreater(e1["result"]["keypoint_count"], 0)


if __name__ == "__main__":
    unittest.main()
